"""Repository migrations for adopting repos, owned by bootstrap/migrate.

An ordered list of steps. Each step plans its changes from the work tree
(`plan`); applying runs the planned changes in order. Report mode prints the
plan and writes nothing; `--apply` performs it. Every step plans before any
step applies, and a step whose plan has conflicts refuses the whole run before
anything is written. A second `--apply` plans nothing.

The migration never calls task discovery (`list_tasks`): it must run on a
tree discovery refuses. It uses no Git; Git sees the changes when the user
stages them.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Callable

import typer

from coga.atomicio import atomic_write_text
from coga.config import Config, ConfigError, load_config
from coga.logfile import decode_log_message, log_lines
from coga.paths import log_path, tasks_dir
from coga.recurring import (
    ORIGIN_PACKAGE,
    period_key_at_least,
    resolve_template_source,
    valid_template_name,
)
from coga.recurring_state import (
    RecurringStateError,
    read_serviced_period,
    write_serviced_period,
)
from coga.task_env import SCRIPT_READ_ONLY_ENV
from coga.tasks import loose_ticket_paths
from coga.ticket import CREATED_FORMAT, Ticket, TicketError, parse_created

app = typer.Typer(add_completion=False)


@dataclass(frozen=True)
class Change:
    """One planned change: `action` (`move`, `set`, ...) of `detail`.

    Report mode prints `would <action> <detail>`, apply prints
    `<done> <detail>` after `perform` ran.
    """

    action: str
    done: str
    detail: str
    perform: Callable[[], None]


@dataclass
class Plan:
    changes: list[Change] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# --- tickets-to-directories ---------------------------------------------------


def _tree_files(root: Path, plan: Plan) -> list[str]:
    """List relative file paths, pruning task contents and linked directories."""
    files: list[str] = []

    def report_error(exc: OSError) -> None:
        plan.conflicts.append(str(exc))

    for current, dirs, names in os.walk(root, followlinks=False, onerror=report_error):
        base = Path(current)
        if base != root and (base / "ticket.md").is_file():
            files.append((base / "ticket.md").relative_to(root).as_posix())
            dirs.clear()
            continue
        for name in dirs:
            entry = base / name
            if entry.is_symlink():
                rel = entry.relative_to(root).as_posix()
                if entry.suffix == ".md" and name not in {"README.md", "ticket.md"}:
                    files.append(rel)
                else:
                    plan.notes.append(
                        f"Skipped linked directory {rel}. Migrate its tickets in the owning workspace."
                    )
        files.extend(
            (base / name).relative_to(root).as_posix()
            for name in names if name != "ticket.md"
        )
    return files


def _move(source: Path, target: Path) -> None:
    target.parent.mkdir()
    try:
        os.replace(source, target)
    except OSError:
        target.parent.rmdir()
        raise


def plan_tickets_to_directories(cfg: Config) -> Plan:
    """Plan `X/<slug>.md -> X/<slug>/ticket.md` for every loose ticket.

    Parked (`_`-prefixed) trees are converted too. A conflict is a target
    `X/<slug>` that already exists, as a file or a directory (a plain group
    directory of that name would swallow its children into a task), or a
    symlinked ticket, which is reported rather than moved.
    """
    root = tasks_dir(cfg)
    plan = Plan()
    if root.is_symlink():
        plan.conflicts.append(f"{_show(cfg, root)} is a symlink; run the migration in the owning workspace")
        return plan
    if not root.is_dir():
        return plan
    for rel in loose_ticket_paths(_tree_files(root, plan), include_parked=True):
        source = root / rel
        target_dir = source.with_suffix("")
        if source.is_symlink():
            plan.conflicts.append(f"{_show(cfg, source)}: a symlinked ticket; move it by hand")
            continue
        if os.path.lexists(target_dir):
            kind = "directory" if target_dir.is_dir() else "file"
            plan.conflicts.append(
                f"{_show(cfg, source)}: {_show(cfg, target_dir)} already exists as a {kind}"
            )
            continue
        target = target_dir / "ticket.md"
        plan.changes.append(Change(
            action="move", done="moved",
            detail=f"{_show(cfg, source)} -> {_show(cfg, target)}",
            perform=partial(_move, source, target),
        ))
    return plan


# --- the legacy shared log ----------------------------------------------------
#
# `coga/log.md` is read here for the last time. Its content is best-effort:
# an unreadable file reads as empty, bytes that are not UTF-8 decode with
# replacement characters, and a line this parser does not recognize is
# skipped. Nothing in it is a conflict. Private copies of the retired line
# format, so this ticket does not depend on the core readers ticket 6 deletes.

_LINE_RE = re.compile(
    r"^(?P<stamp>\d{4}-\d{2}-\d{2} \d{2}:\d{2}) (?P<version>v1 )?"
    r"\[(?P<ref>[^\]]*)\](?: \[[^\]]*\] (?P<message>.*))?"
)
_LEDGER_RE = re.compile(r"^(?:created|reused)\s+(?P<ref>\S+)\s+for(?:\s+(?P<period>.*))?$")


@dataclass
class _Ledger:
    """Greatest valid period and malformed records, per `recurring/<name>`."""

    periods: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def add(self, ref: str, message: str) -> None:
        if not ref.startswith("recurring/"):
            return
        match = _LEDGER_RE.match(message)
        if match is None:
            if re.match(r"^(?:created|reused)\s+recurring/", message):
                self.notes.append(f"{ref}: malformed ledger message; skipped")
            return
        if match["ref"] != ref:
            self.notes.append(f"{ref}: ledger message names {match['ref']!r}; skipped")
            return
        period = (match.group("period") or "").strip()
        try:
            period_key_at_least(period, period)  # validates the shape
        except ValueError:
            self.notes.append(f"{ref}: malformed ledger period {period!r} ignored")
            return
        current = self.periods.get(ref)
        if current is None or not period_key_at_least(current, period):
            self.periods[ref] = period


@dataclass
class _LegacyLog:
    first_activity: dict[str, datetime] = field(default_factory=dict)
    ledger: _Ledger = field(default_factory=_Ledger)
    notes: list[str] = field(default_factory=list)


def _read_legacy_log(cfg: Config) -> _LegacyLog:
    """Parse `coga/log.md` into first activity per ref and the ledger.

    First activity is the minimum parseable timestamp of any line per ref,
    the rule `service_order.creation_times` falls back to, so a backfilled
    `created:` keeps the ticket's order.
    """
    out = _LegacyLog()
    path = log_path(cfg)
    if path.is_symlink() or not path.is_file():
        return out
    try:
        data = path.read_bytes()
    except OSError as exc:
        out.notes.append(f"Cannot read {_show(cfg, path)} ({exc}); treated as empty.")
        return out
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("utf-8", errors="replace")
        out.notes.append(
            f"{_show(cfg, path)} holds bytes that are not UTF-8; they read as replacement characters."
        )
    malformed_lines = 0
    for line in log_lines(text):
        match = _LINE_RE.match(line)
        if not match:
            malformed_lines += 1
            continue
        ref = match.group("ref")
        try:
            stamp = datetime.strptime(match.group("stamp"), CREATED_FORMAT)
        except ValueError:
            malformed_lines += 1
            continue
        previous = out.first_activity.get(ref)
        if previous is None or stamp < previous:
            out.first_activity[ref] = stamp
        message = match.group("message")
        if message is not None:
            out.ledger.add(ref, decode_log_message(message) if match.group("version") else message)
        else:
            malformed_lines += 1
    if malformed_lines:
        out.notes.append(f"{_show(cfg, path)} contains {malformed_lines} malformed log line(s).")
    return out


# --- created-backfill ---------------------------------------------------------


def _insert_created(text: str, value: str) -> str | None:
    """Insert one `created:` line into the frontmatter, else None.

    After the top-level `owner:` entry, else after `status:`, else just
    before the closing `---`. Every other byte is unchanged.
    """
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return None
    close = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if close is None:
        return None
    newline = lines[0][len(lines[0].rstrip("\r\n")):] or "\n"
    at = close
    for key in ("owner:", "status:"):
        index = next((i for i in range(1, close) if lines[i].startswith(key)), None)
        if index is not None:
            at = index + 1
            while at < close and lines[at][:1] in (" ", "\t"):
                at += 1
            break
    if at > 0 and not lines[at - 1].endswith(("\n", "\r")):
        return None
    return "".join(lines[:at]) + f"created: {value}{newline}" + "".join(lines[at:])


def _ticket_sources(root: Path) -> Iterator[tuple[Path, str]]:
    """Pair each current path with its ticket ref, including loose and parked tickets."""
    files = _tree_files(root, Plan())  # tickets-to-directories reports walk problems
    tickets = [rel for rel in files if rel.endswith("/ticket.md")]
    tickets += loose_ticket_paths(files, include_parked=True)
    for rel in sorted(tickets):
        source = root / rel
        ref = rel.removesuffix("/ticket.md") if rel.endswith("/ticket.md") else rel.removesuffix(".md")
        yield source, ref


def plan_created_backfill(cfg: Config, backfilled: dict[Path, str]) -> Plan:
    """Plan `created: <first log line>` for every ticket without the key.

    Covers directory, loose and parked tickets; a loose ticket is written at
    its post-move `<slug>/ticket.md`, since tickets-to-directories applies
    first. Anything that cannot be backfilled cheaply is a note.
    """
    plan = Plan()
    root = tasks_dir(cfg)
    if not log_path(cfg).is_file():
        return plan  # nothing to backfill from, and nothing to report
    legacy = _read_legacy_log(cfg)
    plan.notes.extend(legacy.notes)
    if root.is_symlink() or not root.is_dir():
        return plan
    for source, ref in _ticket_sources(root):
        shown = _show(cfg, source)
        if source.is_symlink():
            plan.notes.append(f"{shown}: a linked ticket; created: not set")
            continue
        try:
            text = source.read_bytes().decode("utf-8")
            frontmatter = Ticket.parse(text).frontmatter
        except (OSError, UnicodeError, TicketError) as exc:
            plan.notes.append(f"{shown}: frontmatter does not parse ({exc}); created: not set")
            continue
        if "created" in frontmatter:
            if parse_created(frontmatter["created"]) is None:
                plan.notes.append(f"{shown}: invalid created: {frontmatter['created']!r}; left as is")
            continue
        first = legacy.first_activity.get(ref)
        if first is None:
            plan.notes.append(f"{shown}: no log line for {ref}; created: not set")
            continue
        value = first.strftime(CREATED_FORMAT)
        updated = _insert_created(text, value)
        try:
            reparsed = Ticket.parse(updated).frontmatter if updated is not None else None
        except TicketError:
            reparsed = None
        if reparsed != {**frontmatter, "created": value}:
            plan.notes.append(f"{shown}: cannot insert created: as one line; created: not set")
            continue
        target = root / ref / "ticket.md"
        backfilled[source] = updated
        plan.changes.append(Change(
            action="set", done="set",
            detail=f"created: {value} in {_show(cfg, target)}",
            perform=partial(atomic_write_text, target, updated),
        ))
    return plan


# --- recurring-ledger ---------------------------------------------------------


def plan_recurring_ledger(cfg: Config) -> Plan:
    """Plan each template's greatest ledger period as its `serviced_period:`.

    Never lowers an existing value. A package-backed job's carrier is seeded
    from its package ticket. Anything else is a note.
    """
    plan = Plan()
    ledger = _read_legacy_log(cfg).ledger
    plan.notes.extend(ledger.notes)
    for ref, period in sorted(ledger.periods.items()):
        name = ref.split("/", 1)[1]
        if not valid_template_name(name):
            plan.notes.append(f"{ref}: invalid template name; skipped")
            continue
        try:
            src = resolve_template_source(cfg, name)
        except OSError as exc:
            plan.notes.append(f"{ref}: cannot resolve template ({exc}); skipped")
            continue
        if src.error is not None or src.definition_dir is None:
            plan.notes.append(f"{ref}: {src.refusal()}; skipped")
            continue
        if not src.enabled:
            plan.notes.append(f"{ref}: template is {src.selection}; skipped")
            continue
        try:
            state = read_serviced_period(cfg, name)
        except RecurringStateError as exc:
            plan.notes.append(f"{ref}: {exc}; skipped")
            continue
        if state.section and state.period is None:
            plan.notes.append(f"{ref}: missing serviced_period: in {_show(cfg, state.path)}; skipped")
            continue
        if state.period is not None:
            try:
                if period_key_at_least(state.period, period):
                    continue
            except ValueError:
                plan.notes.append(
                    f"{ref}: `serviced_period: {state.period}` in {_show(cfg, state.path)} "
                    "is malformed; skipped"
                )
                continue
        seed = src.ticket_path if src.origin == ORIGIN_PACKAGE else None
        plan.changes.append(Change(
            action="write", done="wrote",
            detail=f"serviced_period: {period} in {_show(cfg, state.path)}",
            perform=partial(write_serviced_period, cfg, name, period, seed_ticket=seed),
        ))
    return plan


# --- drop-shared-log ----------------------------------------------------------


def plan_drop_shared_log(cfg: Config) -> Plan:
    """Plan deleting `coga/log.md`, tracked or not, clean or dirty."""
    plan = Plan()
    path = log_path(cfg)
    if not os.path.lexists(path):
        return plan
    if path.is_symlink() or not path.is_file():
        plan.conflicts.append(f"{_show(cfg, path)} is not a regular file; remove it by hand")
        return plan
    plan.changes.append(Change(
        action="delete", done="deleted", detail=_show(cfg, path), perform=path.unlink,
    ))
    return plan


# --- drop-deleted-step-contexts -------------------------------------------------

# Step contexts the package no longer ships. A frozen workflow snapshot that
# still lists one fails `coga validate` (`broken-context`) and compose.
DELETED_STEP_CONTEXTS: frozenset[str] = frozenset({
    "coga/steps/code/address-pr-comments",
})


def _without_deleted_contexts(frontmatter: dict) -> dict | None:
    """The frontmatter with deleted refs dropped from frozen steps, else None."""
    workflow = frontmatter.get("workflow")
    if not isinstance(workflow, dict) or not isinstance(workflow.get("steps"), list):
        return None
    changed = False
    steps = []
    for step in workflow["steps"]:
        contexts = step.get("contexts") if isinstance(step, dict) else None
        if isinstance(contexts, list) and all(isinstance(ref, str) for ref in contexts):
            kept = [ref for ref in contexts if ref not in DELETED_STEP_CONTEXTS]
            if kept != contexts:
                step = {k: v for k, v in step.items() if k != "contexts"}
                if kept:
                    step["contexts"] = kept
                changed = True
        steps.append(step)
    if not changed:
        return None
    return {**frontmatter, "workflow": {**workflow, "steps": steps}}


def _drop_context_lines(text: str) -> str | None:
    """Delete each block-list line naming a deleted ref, and a `contexts:` key it empties.

    Every other byte is unchanged. None when the frontmatter is not fenced.
    """
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return None
    close = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if close is None:
        return None
    items = {f"- {ref}" for ref in DELETED_STEP_CONTEXTS}
    head = [line for line in lines[1:close] if line.strip() not in items]
    out: list[str] = []
    for index, line in enumerate(head):
        if line.strip() == "contexts:":
            indent = len(line) - len(line.lstrip())
            following = head[index + 1] if index + 1 < len(head) else ""
            child = len(following) - len(following.lstrip())
            if not (following.lstrip().startswith("- ") and child >= indent):
                continue
        out.append(line)
    return lines[0] + "".join(out) + "".join(lines[close:])


def plan_drop_deleted_step_contexts(cfg: Config, backfilled: dict[Path, str]) -> Plan:
    """Plan against the text after created-backfill, writing to the post-move path."""
    plan = Plan()
    root = tasks_dir(cfg)
    if root.is_symlink() or not root.is_dir():
        return plan
    for source, ref in _ticket_sources(root):
        if source.is_symlink():
            continue
        target = root / ref / "ticket.md"
        shown = _show(cfg, target)
        try:
            text = backfilled.get(source)
            if text is None:
                text = source.read_bytes().decode("utf-8")
            frontmatter = Ticket.parse(text).frontmatter
        except (OSError, UnicodeError, TicketError):
            continue  # validate reports an unreadable ticket on its own
        expected = _without_deleted_contexts(frontmatter)
        if expected is None:
            continue
        updated = _drop_context_lines(text)
        try:
            reparsed = Ticket.parse(updated).frontmatter if updated is not None else None
        except TicketError:
            reparsed = None
        if reparsed != expected:
            plan.notes.append(f"{shown}: cannot drop the deleted step context by line; remove it by hand")
            continue
        plan.changes.append(Change(
            action="drop", done="dropped",
            detail=f"deleted step context from {shown}",
            perform=partial(atomic_write_text, target, updated),
        ))
    return plan


# --- command -------------------------------------------------------------------


def _show(cfg: Config, path: Path) -> str:
    try:
        return path.relative_to(cfg.repo_root).as_posix()
    except ValueError:
        return str(path)


@app.command()
def migrate(
    apply: bool = typer.Option(
        False, "--apply", help="Perform the planned changes (default: report only).",
    ),
) -> None:
    """Report, or with --apply perform, the migrations this repo still needs."""
    if os.environ.get("COGA_SCRIPT_HELP") == "1":
        raise typer.Exit(2)
    if apply and os.environ.get(SCRIPT_READ_ONLY_ENV) == "1":
        typer.echo("--apply requires ordinary launch. Omit --read-only to perform the migration.", err=True)
        raise typer.Exit(2)
    try:
        cfg = load_config(Path(os.environ["COGA_COGA_OS_ROOT"]), require_user=False)
    except ConfigError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(2)

    # All steps plan before the first write. Carry forward any pending ticket
    # edits so the last writer cannot undo the recovered creation timestamp.
    backfilled: dict[Path, str] = {}
    plans = [
        ("tickets-to-directories", plan_tickets_to_directories(cfg)),
        ("created-backfill", plan_created_backfill(cfg, backfilled)),
        ("recurring-ledger", plan_recurring_ledger(cfg)),
        ("drop-shared-log", plan_drop_shared_log(cfg)),
        ("drop-deleted-step-contexts", plan_drop_deleted_step_contexts(cfg, backfilled)),
    ]
    for step, plan in plans:
        for note in sorted(plan.notes):
            typer.echo(f"{step}: {note}", err=True)
    total = sum(len(plan.changes) for _, plan in plans)
    conflicts = [(step, c) for step, plan in plans for c in plan.conflicts]

    if conflicts:
        for step, plan in plans:
            for change in plan.changes:
                typer.echo(f"{step}: would {change.action} {change.detail}")
        typer.echo("Conflicts (resolve by hand, then run again):", err=True)
        for step, conflict in conflicts:
            typer.echo(f"  {step}: {conflict}", err=True)
        typer.echo(f"{total} change(s) planned, {len(conflicts)} conflict(s).", err=True)
        if apply:
            typer.echo("Nothing was changed.", err=True)
        raise typer.Exit(1)

    if total == 0:
        typer.echo("Nothing to do.")
        return
    for step, plan in plans:
        for change in plan.changes:
            if apply:
                try:
                    change.perform()
                except (OSError, RecurringStateError) as exc:
                    typer.echo(f"{step}: {exc}. Inspect the changes and run again.", err=True)
                    raise typer.Exit(1)
                typer.echo(f"{step}: {change.done} {change.detail}")
            else:
                typer.echo(f"{step}: would {change.action} {change.detail}")
    if apply:
        typer.echo(
            f"{total} change(s) applied. Stage them with "
            f"`git add -A {os.path.relpath(cfg.repo_root)}` and commit."
        )
    else:
        typer.echo(f"{total} change(s) planned. Run with --apply to perform them.")


if __name__ == "__main__":
    app(prog_name="coga launch bootstrap/migrate --")
