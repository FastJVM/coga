"""Show report policy, owned by this command ticket."""

from __future__ import annotations

import base64
import re
import sys
from dataclasses import replace
from datetime import date, datetime
from typing import Any

import typer
from markdown_it import MarkdownIt
from rich.console import Console, ConsoleOptions, RenderResult
from rich.markdown import Heading, Markdown, TableElement
from rich.table import Table
from rich.text import Text

from coga.config import Config, ConfigError, load_config
from coga.logfile import LogEvent, parse_events, task_log_lines
from coga.taskfile import (
    TaskFileError, body_sections, split_body, without_html_comments,
)
from coga.tasks import (
    BootstrapRef, TargetRef, TaskLayoutError, TaskNotFoundError, read_ticket,
    resolve_target,
)
from coga.ticket import CANONICAL_TICKET_KEYS, Ticket, TicketError
from coga.usage import RollupRow, UsageRecord, rollup
from coga.validate import validate_task
from coga.views import operator_cell

EMPTY = "-"
SECTION_CHAR = "━"
SUBSECTION_CHAR = "─"
# Header order; every other field follows in file order.
LEADING_FIELDS = ("title", "status", "step", "owner", "agent", "created")
STEP_COLUMNS = ("name", "assignee", "requires", "run")


def render_show(cfg: Config, task: str, console: Console | None = None) -> None:
    """Print a target's fields, validation, history, usage and text.

    Everything is read before anything prints, so a malformed ticket raises
    (`TicketError`, `TaskFileError`) without a partial report. An unresolvable
    target raises `TaskNotFoundError` or `TaskLayoutError`.
    """
    ref = resolve_target(cfg, task)
    ticket = read_ticket(ref)
    is_task = not isinstance(ref, BootstrapRef)
    body, blackboard = split_body(ticket.body, blackboard_required=is_task)
    raw_log = "".join(f"{line}\n" for line in task_log_lines(cfg, ref.id_slug))
    history = [_history_entry(event) for event in parse_events(raw_log.encode("utf-8"))]

    console = console or Console()
    console.print(_Header(Text(ref.id_slug)))
    _print_fields(console, cfg, ref, ticket)

    console.print()
    console.print(_Header(Text("History")))
    _print_history(console, history)

    console.print()
    console.print(_Header(Text("Usage")))
    _print_usage(console, [record for *_, record in history if record is not None])

    _print_text(console, without_html_comments(body))
    if blackboard is not None:
        console.print()
        console.print(_Header(Text("Blackboard")))
        if blackboard.strip():
            console.print(_TicketMarkdown(blackboard, SUBSECTION_CHAR))
        else:
            _print_dim(console, "(empty blackboard)")


# --- layout helpers -----------------------------------------------------------


class _Header:
    """`━━ title ━━━━`; a title too long for one line wraps above the rule."""

    def __init__(self, title: Text, char: str = SECTION_CHAR) -> None:
        self.title = title
        self.char = char

    def __rich_console__(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        width = options.max_width
        title = self.title.copy()
        title.stylize("bold")
        room = width - title.cell_len - 4
        if room < 0:
            title.overflow = "fold"
            yield title
            yield Text(self.char * width)
        else:
            yield Text.assemble(self.char * 2, " ", title, " ", self.char * room)


class _TicketHeading(Heading):
    """Render `##` as a section header; leave other levels to Rich."""

    char = SECTION_CHAR

    @classmethod
    def create(cls, markdown: Markdown, token: Any) -> _TicketHeading:
        heading = cls(token.tag)
        heading.char = getattr(markdown, "section_char", SECTION_CHAR)
        return heading

    def __rich_console__(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        if self.tag == "h2":
            yield _Header(self.text, self.char)
        else:
            yield from super().__rich_console__(console, options)


class _FoldingTable(TableElement):
    """Wrap long words in table cells, which Rich otherwise cuts."""

    def __rich_console__(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        for table in super().__rich_console__(console, options):
            for column in table.columns:
                column.overflow = "fold"
            yield table


class _TicketMarkdown(Markdown):
    """Markdown that keeps `<ref>` text and link targets visible."""

    elements = {
        **Markdown.elements,
        "heading_open": _TicketHeading,
        "table_open": _FoldingTable,
    }

    def __init__(self, markup: str, section_char: str = SECTION_CHAR) -> None:
        super().__init__(markup, hyperlinks=False)
        self.section_char = section_char
        parser = MarkdownIt("commonmark", {"html": False})
        self.parsed = parser.enable(["strikethrough", "table"]).parse(markup)


def _print_dim(console: Console, message: str) -> None:
    console.print(Text(message, style="dim"))


def _grid(*max_widths: int | None) -> Table:
    """A borderless table whose cells wrap and are never cut."""
    grid = Table.grid(padding=(0, 2, 0, 0))
    for width in max_widths:
        grid.add_column(overflow="fold", max_width=width)
    return grid


def _newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


# --- fields -------------------------------------------------------------------


def _scalar(value: Any) -> str:
    if value is None:
        return EMPTY
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")
    text = _newlines(str(value)).rstrip("\n")
    return text if text.strip() else EMPTY


def _value_lines(value: Any) -> list[str]:
    """`value` as readable lines: one per list item, nested values indented."""
    if isinstance(value, dict) and value:
        lines = []
        for key, item in value.items():
            nested = _value_lines(item)
            if isinstance(item, (dict, list, tuple, set)) and item or len(nested) > 1:
                lines.append(f"{_scalar(key)}:")
                lines += [f"  {line}" for line in nested]
            else:
                lines.append(f"{_scalar(key)}: {nested[0]}")
        return lines
    if isinstance(value, (list, tuple, set)) and value:
        lines = []
        for item in value:
            first, *rest = _value_lines(item)
            lines.append(f"- {first}")
            lines += [f"  {line}" for line in rest]
        return lines
    if isinstance(value, (dict, list, tuple, set)):
        return [EMPTY]
    return _scalar(value).split("\n")


def _print_fields(
    console: Console, cfg: Config, ref: TargetRef, ticket: Ticket
) -> None:
    fields = ticket.frontmatter
    steps = _workflow_steps(ticket)
    grid = _grid(24, None)

    def add(key: Any, lines: list[str]) -> None:
        label = key.capitalize() if key in CANONICAL_TICKET_KEYS else _scalar(key)
        grid.add_row(Text(label, style="bold"), Text("\n".join(lines)))

    def add_operator() -> None:
        if not isinstance(ref, BootstrapRef):
            operator = operator_cell(cfg, ref, ticket)
            grid.add_row(Text("Operator", style="bold"), Text(f"{operator} (derived)"))

    for key in LEADING_FIELDS:
        if key in fields:
            value = fields[key]
            if key == "step" and steps and ticket.current_step() is not None:
                match = re.fullmatch(r"(\d+)\s*\((.*)\)\s*", value)
                if match:
                    value = f"{match[1]} of {len(steps)}, {match[2]}"
            add(key, _value_lines(value))
        if key == "step":
            add_operator()
    for key, value in fields.items():
        if key not in LEADING_FIELDS and not (key == "workflow" and steps):
            add(key, _value_lines(value))

    if not isinstance(ref, BootstrapRef):
        issues = validate_task(cfg, ref.id_slug).issues
        findings = Text("\n").join(
            Text.assemble(
                (issue.severity, "red" if issue.severity == "error" else "yellow"),
                f" {issue.kind}: {_newlines(issue.message)}",
            )
            for issue in issues
        )
        grid.add_row(
            Text("Validation", style="bold"),
            findings if issues else Text("clean", style="green"),
        )
    console.print(grid)
    if steps:
        _print_workflow(console, fields["workflow"], steps, ticket.current_step())


def _workflow_steps(ticket: Ticket) -> list[dict[str, Any]]:
    """The frozen steps, or empty when `workflow` is not shaped as a table.

    Any other shape prints as an ordinary field.
    """
    workflow = ticket.workflow
    steps = workflow.get("steps") if isinstance(workflow, dict) else None
    if isinstance(steps, list) and all(isinstance(step, dict) for step in steps):
        return steps
    return []


def _print_workflow(
    console: Console,
    workflow: dict[str, Any],
    steps: list[dict[str, Any]],
    current: dict[str, Any] | None,
) -> None:
    console.print()
    heading = _grid(None, None)
    metadata = {key: value for key, value in workflow.items() if key != "steps"}
    # Only compact single-line strings into the workflow title. Other YAML
    # shapes need the same labels and indentation as ordinary fields.
    lines = []
    if all(
        isinstance(value, str) and "\n" not in _newlines(value)
        for key, value in metadata.items() if key in ("name", "enter", "exit")
    ):
        title = _scalar(metadata.pop("name", None))
        scripts = [
            f"{key} {_scalar(metadata.pop(key))}"
            for key in ("enter", "exit") if key in metadata
        ]
        lines.append(f"{title}   ({', '.join(scripts)})" if scripts else title)
    if metadata:
        lines.extend(_value_lines(metadata))
    heading.add_row(Text("Workflow", style="bold"), Text("\n".join(lines)))
    console.print(heading)

    table = _grid(None, None, None, None)
    for number, step in enumerate(steps, start=1):
        active = step is current
        notes = []
        if "requires" in step:
            notes.append(f"requires {_inline(step['requires'])}")
        if "run" in step:
            notes.append(f"runs {_inline(step['run'])}")
        lines = [", ".join(notes)] if notes else []
        lines += [
            line
            for key, value in step.items() if key not in STEP_COLUMNS
            for line in _step_extra(key, value)
        ]
        table.add_row(
            Text(f"{'▶' if active else ' '} {number}"),
            Text(_inline(step.get("name"))),
            Text(_inline(step.get("assignee"))),
            Text("\n".join(lines)),
            style="bold" if active else "",
        )
    console.print(table)


def _inline(value: Any) -> str:
    if isinstance(value, list) and value and not any(
        isinstance(item, (dict, list)) for item in value
    ):
        return ", ".join(_scalar(item) for item in value)
    return "\n".join(_value_lines(value))


def _step_extra(key: Any, value: Any) -> list[str]:
    text = _inline(value)
    if "\n" in text or isinstance(value, dict) and value:
        return _value_lines({key: value})
    return [f"{_scalar(key)}: {text}"]


# --- history ------------------------------------------------------------------

_HistoryEntry = tuple[str, str, str, "UsageRecord | None"]


def _history_entry(event: LogEvent) -> _HistoryEntry:
    """One event as time, actor, message and its session record, if any."""
    raw = _newlines(event.raw.decode("utf-8")).rstrip("\n")
    if event.timestamp is None:
        return "", "", raw, None
    message = event.message or ""
    if event.version is None:
        # `LogEvent.message` holds only the first line of a legacy event.
        message = "\n".join([message, *raw.split("\n")[1:]])
    try:
        record = UsageRecord.from_json(message)
    except ValueError:
        record = None
    else:
        message = _session_summary(record)
        # rollup filters by timestamp even without date bounds. Use History's
        # event time so it counts every displayed session, including a record
        # whose embedded timestamp is invalid.
        record = replace(record, ts=event.timestamp.isoformat())
    actor = (event.actor or "").removeprefix("human:").removeprefix("agent:")
    return (
        event.timestamp.strftime("%Y-%m-%d %H:%M"),
        actor,
        _newlines(message).rstrip("\n"),
        record,
    )


def _session_summary(record: UsageRecord) -> str:
    elapsed = record.elapsed_seconds
    parts = [
        record.agent, record.model, record.step, record.exit_kind,
        None if elapsed is None else _elapsed(elapsed),
    ]
    lines = ["session: " + ", ".join(part for part in parts if part)]
    unknown_usage = record.usage_status == "unknown"
    if unknown_usage or record.outcome_status != "completed":
        if record.outcome_status:
            lines.append(f"outcome: {record.outcome_status}")
        if unknown_usage:
            lines.append("usage: unknown")
        for label, detail in (
            ("usage reason", record.usage_reason),
            ("failure", record.failure_exception),
            ("last output", record.failure_output),
        ):
            if detail:
                first, *rest = _newlines(detail).strip("\n").split("\n")
                lines.append(f"{label}: {first}")
                lines += [f"  {line}" for line in rest]
    return "\n".join(lines)


def _elapsed(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h{minutes:02d}m"
    return f"{minutes}m{secs:02d}s" if minutes else f"{secs}s"


def _print_history(console: Console, history: list[_HistoryEntry]) -> None:
    if not history:
        _print_dim(console, "(no events)")
        return
    grid = _grid(None, 20, None)
    grid.columns[0].no_wrap = True
    for stamp, actor, message, _ in history:
        grid.add_row(Text(stamp), Text(actor), Text(message))
    console.print(grid)


# --- usage --------------------------------------------------------------------


def _tokens(count: float) -> str:
    for unit in ("", "k", "M", "B"):
        if count < 999.5 or unit == "B":
            break
        count /= 1000
    return f"{count:.0f}{unit}" if not unit or count >= 99.95 else f"{count:.1f}{unit}"


def _print_usage(console: Console, records: list[UsageRecord]) -> None:
    if not records:
        _print_dim(console, "(no recorded usage)")
        return
    table = Table(box=None, pad_edge=False, padding=(0, 2, 0, 0))
    table.add_column("", overflow="fold")
    for name in ("sessions", "input", "output", "cache read", "cache write"):
        table.add_column(name, justify="right", no_wrap=True)

    def add(label: str, row: RollupRow, style: str = "") -> None:
        table.add_row(
            Text(label), str(row.sessions), _tokens(row.input_tokens),
            _tokens(row.output_tokens), _tokens(row.cache_read_input_tokens),
            _tokens(row.cache_creation_input_tokens), style=style,
        )

    by_step = rollup(records, by="step")
    for row in by_step.groups:
        add(row.key, row)
    table.add_row()
    for agent in sorted({record.agent for record in records}):
        mine = [record for record in records if record.agent == agent]
        for row in rollup(mine, by="model").groups:
            add(f"{agent}, {row.key}", row)
    table.add_row()
    add("Total", by_step.overall, style="bold")
    console.print(table)
    unknown = by_step.overall.unknown_sessions
    if unknown:
        console.print(Text(
            f"Usage is unknown for {unknown} of {by_step.overall.sessions} "
            "session(s), so these totals are a minimum.",
            style="yellow",
        ))


# --- text ---------------------------------------------------------------------


def _print_text(console: Console, body: str) -> None:
    if not body.strip():
        return
    sections = body_sections(body)
    console.print()
    if body[: sections[0].start if sections else len(body)].strip():
        # Without this, text above the first `##` would read as part of Usage.
        console.print(_Header(Text("Text")))
    console.print(_TicketMarkdown(body))


app = typer.Typer(add_completion=False)


@app.command()
def show(
    task: str = typer.Argument(..., help="Task ID, id-slug, or `bootstrap/<name>`."),
) -> None:
    """Print a ticket's fields, validation, history, token usage and text."""
    try:
        cfg = load_config(require_user=False)
    except ConfigError as exc:
        _bail(str(exc))

    try:
        render_show(cfg, task)
    except (TaskNotFoundError, TaskLayoutError) as exc:
        _bail(str(exc))
    except (TicketError, TaskFileError) as exc:
        _bail(f"{task}: {exc}")


def _bail(msg: str) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    sys.exit(2)


if __name__ == "__main__":
    app(prog_name="coga show")
