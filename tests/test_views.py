"""`coga.views` — the render substance extracted from the `show`/`status` heads.

These unit-test the module directly (typer-free renders + typed errors); the
end-to-end CLI paths stay covered by `tests/test_status.py`.
"""

from __future__ import annotations

import io
from pathlib import Path
from textwrap import dedent

import pytest
from rich.console import Console

from coga.config import load_config
from coga.recurring import TemplateStatus
from coga.tasks import TaskNotFoundError, TaskRef, UnknownDirectoryError
from report_helpers import report_module

status_report = report_module("status")
render_show = report_module("show").render_show
ViewError = status_report.ViewError
_print_recurring_templates = status_report._print_recurring_templates
render_status = status_report.render_status


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


TICKET = """
---
title: X
status: draft
owner: marc
agent: claude
workflow: null
---

## Description
"""


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    company = tmp_path / "coga"
    _write(
        company / "coga.toml",
        """
        version = 1
        default_status = "draft"
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(company / "coga.local.toml", 'user = "marc"\n')
    monkeypatch.chdir(company)
    return company


def _task(company: Path, rel: str) -> Path:
    task_dir = company / "tasks" / rel
    task_dir.mkdir(parents=True)
    _write(task_dir / "ticket.md", TICKET)
    return task_dir


def _recording_console() -> Console:
    # Fixed width so ellipsizing/narrow branches are deterministic across hosts.
    return Console(file=io.StringIO(), width=120)


# --- render_show -----------------------------------------------------------


def test_render_show_prints_ticket_and_log_rules(repo: Path) -> None:
    _task(repo, "fix-retry-logic")
    console = _recording_console()

    render_show(load_config(repo), "fix-retry-logic", console=console)

    out = console.file.getvalue()
    assert "fix-retry-logic/ticket.md" in out
    assert "event log" in out


@pytest.mark.parametrize("ref", ["bootstrap/orient", "recurring/report"])
def test_show_reads_matching_session_events(repo: Path, ref: str) -> None:
    from coga.logfile import append_session_log

    if ref.startswith("recurring/"):
        _task(repo, ref)
    cfg = load_config(repo)
    append_session_log(cfg, ref, "system", "visible session event")
    append_session_log(cfg, "other", "system", "unrelated session event")
    console = _recording_console()
    render_show(cfg, ref, console=console)
    assert "visible session event" in console.file.getvalue()
    assert "unrelated session event" not in console.file.getvalue()


def test_render_show_unknown_task_raises(repo: Path) -> None:
    _task(repo, "fix-retry-logic")

    with pytest.raises(TaskNotFoundError):
        render_show(load_config(repo), "does-not-exist", console=_recording_console())


# --- render_status ---------------------------------------------------------


def test_render_status_lists_tasks(repo: Path) -> None:
    _task(repo, "fix-retry-logic")
    _task(repo, "ship-it")
    console = _recording_console()

    render_status(
        load_config(repo),
        directory=None,
        no_recurse=False,
        order_by="updated",
        reverse=False,
        show_all=False,
        dirs=False,
        blocked=False,
        console=console,
    )

    out = console.file.getvalue()
    assert "fix-retry-logic" in out
    assert "ship-it" in out


def _render(repo: Path) -> Console:
    console = _recording_console()
    render_status(
        load_config(repo),
        directory=None,
        no_recurse=False,
        order_by="updated",
        reverse=False,
        show_all=False,
        dirs=False,
        blocked=False,
        console=console,
    )
    return console










def test_render_status_is_silent_without_a_feature_sync_plan(
    repo: Path, capsys
) -> None:
    _render(repo)
    assert capsys.readouterr().err == ""


def test_render_status_bad_order_by_raises(repo: Path) -> None:
    _task(repo, "fix-retry-logic")

    with pytest.raises(ViewError) as exc:
        render_status(
            load_config(repo),
            directory=None,
            no_recurse=False,
            order_by="bogus",
            reverse=False,
            show_all=False,
            dirs=False,
            blocked=False,
            console=_recording_console(),
        )

    assert "--order-by" in str(exc.value)


def test_render_status_unknown_directory_raises(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")

    with pytest.raises(UnknownDirectoryError):
        render_status(
            load_config(repo),
            directory="sales",
            no_recurse=False,
            order_by="updated",
            reverse=False,
            show_all=False,
            dirs=False,
            blocked=False,
            console=_recording_console(),
        )


def test_render_status_dirs_unknown_directory_raises(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")

    with pytest.raises(UnknownDirectoryError):
        render_status(
            load_config(repo),
            directory="sales",
            no_recurse=False,
            order_by="updated",
            reverse=False,
            show_all=False,
            dirs=True,
            blocked=False,
            console=_recording_console(),
        )


def test_render_status_dirs_lists_directories(repo: Path, capsys) -> None:
    # --dirs prints plain paths via print(); capsys captures stdout.
    _task(repo, "fix-retry-logic")  # a task, not a directory — must not appear
    _task(repo, "marketing/digest-sweep")
    _task(repo, "ops/rotate-keys")

    render_status(
        load_config(repo),
        directory=None,
        no_recurse=False,
        order_by="updated",
        reverse=False,
        show_all=False,
        dirs=True,
        blocked=False,
    )

    lines = capsys.readouterr().out.split()
    assert lines == ["marketing", "ops"]
    assert "fix-retry-logic" not in lines


# --- recurring footer -----------------------------------------------------------


def _template(
    name: str,
    *,
    instance: str | None = None,
    instance_status: str | None = None,
    error: str | None = None,
    stale_done: bool = False,
    serviced: bool = False,
) -> TemplateStatus:
    """A synthetic `list_templates` row; `instance` is the period task's leaf
    under `tasks/recurring/`, and the period fields the footer never reads
    are left `None`."""
    ref = (
        TaskRef(slug=instance, path=Path("coga/tasks") / "recurring" / instance, directory="recurring")
        if instance is not None
        else None
    )
    return TemplateStatus(
        name=name,
        schedule=None if error else "0 9 * * 1",
        last_fire=None,
        next_fire=None,
        period_key=None,
        target_slug=f"recurring/{name}",
        instance=ref,
        instance_status=instance_status,
        error=error,
        stale_done=stale_done,
        serviced=serviced,
    )


def _footer(templates: list[TemplateStatus]) -> list[str]:
    console = _recording_console()
    _print_recurring_templates(console, templates, leading_blank=False)
    return console.file.getvalue().splitlines()


def test_recurring_footer_is_silent_without_templates() -> None:
    assert _footer([]) == []


def test_recurring_footer_counts_period_states_via_template_due() -> None:
    """Due is `TemplateStatus.due`, not a rescan: a stale prior-period `done`
    instance counts as due (the next sweep replaces it), a serviced period
    whose task Dream reaped does not, and a live instance covers its period.
    None of them earns a named line."""
    rows = [
        _template("fresh"),
        _template("stale", instance="stale", instance_status="done", stale_done=True),
        _template("reaped", serviced=True),
        _template("live", instance="live", instance_status="active"),
    ]
    assert _footer(rows) == ["Recurring: 4 templates · 2 due — coga recurring list"]


def test_recurring_footer_uses_singular_nouns() -> None:
    assert _footer([_template("only")]) == [
        "Recurring: 1 template · 1 due — coga recurring list"
    ]


def test_recurring_footer_names_errors_and_unreadable_instances() -> None:
    """Exceptions are never reduced to a count: every load error and every
    `unknown` instance gets its own line under the summary, sorted by name,
    while the healthy templates stay summarized."""
    rows = [
        _template("healthy"),
        _template("zeta", error="missing schedule"),
        _template("mystery", instance="mystery", instance_status="unknown"),
        _template("alpha", error="bad cron"),
    ]
    assert _footer(rows) == [
        "Recurring: 4 templates · 1 due · 2 errors — coga recurring list",
        "  error: alpha — bad cron",
        "  error: zeta — missing schedule",
        "  warning: mystery — instance recurring/mystery is unreadable (status unknown)",
    ]


# --- per-ticket logs: equivalence and read budget -------------------------------

from datetime import date  # noqa: E402

from coga import logfile  # noqa: E402
from coga.recurring_activity import check_activity  # noqa: E402
from coga.usage import load_records, rollup  # noqa: E402
from coga.views import last_updated_map  # noqa: E402

_USAGE = (
    '{"agent":"claude","cache_creation_input_tokens":0,"cache_read_input_tokens":0,'
    '"cli":"claude","input_tokens":%d,"model":"m","output_tokens":1,"provider":"anthropic",'
    '"schema":2,"session_id":"%s","slug":"%s","step":"s","title":"T",'
    '"ts":"2026-06-0%dT10:00:00Z","usage_status":"ok"}'
)
_LINES = [
    ("alpha", "2026-06-01 10:00 v1 [alpha] [human:marc] created (status=draft)"),
    ("beta", "2026-06-01 11:00 v1 [beta] [human:marc] created (status=draft)"),
    ("alpha", "2026-06-02 10:00 v1 [alpha] [system] " + _USAGE % (5, "s1", "alpha", 2)),
    ("gone", "2026-06-02 12:00 v1 [gone] [human:marc] created (status=draft)"),
    ("beta", "2026-06-03 10:00 v1 [beta] [agent:claude] advanced to step 2 (x)"),
    ("gone", "2026-06-03 11:00 v1 [gone] [system] " + _USAGE % (7, "s2", "gone", 3)),
    ("system", "2026-06-04 09:00 v1 [system] [system] no ticket"),
    ("alpha", "2026-06-05 10:00 v1 [alpha] [agent:claude] task done"),
]


def _readers(repo: Path) -> tuple:
    from coga.tasks import list_tasks

    cfg = load_config(repo)
    refs = list_tasks(cfg)
    return (
        {slug: logfile.task_log_lines(cfg, slug) for slug in ("alpha", "beta")},
        rollup(load_records(cfg)),
        last_updated_map(cfg, refs),
        check_activity(cfg, date(2026, 6, 20)),
    )


def test_split_logs_read_the_same_as_the_shared_log(repo: Path) -> None:
    _task(repo, "alpha")
    _task(repo, "beta")
    shared = repo / "log.md"
    shared.write_text("".join(line + "\n" for _, line in _LINES), encoding="utf-8")
    before = _readers(repo)

    shared.write_text("".join(line + "\n" for ref, line in _LINES if ref == "system"))
    for slug in ("alpha", "beta"):
        (repo / "tasks" / slug / "events.log").write_text(
            "".join(line + "\n" for ref, line in _LINES if ref == slug))
    retired = repo / "log" / "retired" / "gone.log"
    retired.parent.mkdir(parents=True)
    retired.write_text("".join(line + "\n" for ref, line in _LINES if ref == "gone"))

    assert _readers(repo) == before


@pytest.mark.parametrize(("order", "legacy_ticket", "legacy_template", "shared_reads"), [
    ("updated", True, False, 1),
    ("created", False, False, 1),
    ("created", True, False, 2),
    ("updated", False, True, 2),
    ("created", True, True, 3),
])
def test_status_log_reads_follow_displayed_rows_and_legacy_fallbacks(
    repo: Path, monkeypatch: pytest.MonkeyPatch, order, legacy_ticket, legacy_template, shared_reads,
) -> None:
    for slug in ("alpha", "beta", "hidden"):
        _task(repo, slug)
        (repo / "tasks" / slug / "events.log").write_text(
            f"2026-06-01 10:00 v1 [{slug}] [human:marc] created\n")
    for slug in ("alpha", "beta"):
        if slug == "alpha" and legacy_ticket:
            continue
        path = repo / "tasks" / slug / "ticket.md"
        path.write_text(path.read_text().replace("status: draft", "status: draft\ncreated: 2026-01-01 10:00"))
    if legacy_template:
        _write(repo / "recurring" / "nightly" / "ticket.md",
               '---\nschedule: "0 9 * * *"\ntitle: Nightly\n---\n\n<!-- coga:blackboard -->\n')
    hidden = repo / "tasks/hidden/ticket.md"
    hidden.write_text(hidden.read_text().replace("status: draft", "status: done"))
    (repo / "log.md").write_text("2026-06-01 10:00 v1 [system] [system] x\n")
    (repo / "log" / "retired").mkdir(parents=True)
    (repo / "log" / "retired" / "gone.log").write_text("x\n")
    (repo / "log" / "session.log").write_text("x\n")
    opened: list[Path] = []
    real_read_text = Path.read_text

    def recording(self: Path, *args, **kwargs):
        if self.suffix in (".log", ".md") and self.name != "ticket.md":
            opened.append(self)
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", recording)
    render_status(load_config(repo), directory=None, no_recurse=False, order_by=order,
                  reverse=False, show_all=False, dirs=False, blocked=False, console=_recording_console())

    names = sorted(p.relative_to(repo).as_posix() for p in opened)
    assert names == ["log.md"] * shared_reads + ["tasks/alpha/events.log", "tasks/beta/events.log"]


def test_mixed_history_reports_the_same_ref_across_all_four_sources(repo: Path) -> None:
    cfg = load_config(repo)
    live = _task(repo, "alpha") / "events.log"
    retired = repo / "log/retired/alpha.log"
    retired.parent.mkdir(parents=True)
    shared = repo / "log.md"
    files = [retired, live, shared, repo / "log/session.log"]
    lines = [
        f"2026-06-0{day} 10:00 v1 [alpha] [system] " + _USAGE % (day, f"s{day}", "alpha", day)
        for day in range(1, 5)
    ]
    shared.write_text("\n".join(lines) + "\n", encoding="utf-8")
    expected = rollup(load_records(cfg))
    for path, line in zip(files, lines, strict=True):
        path.write_text(line, encoding="utf-8")

    assert rollup(load_records(cfg)) == expected
    assert logfile.last_activity_map(cfg)["alpha"].isoformat() == "2026-06-04T10:00:00"
    assert logfile.task_log_lines(cfg, "alpha") == lines[1:]
