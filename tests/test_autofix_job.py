"""The bundled `recurring/autofix` job: problem lines from the logs, then drafts.

The script half (`packaged.autofix`, the job's `ticket.py`) selects problem
lines from every event log in its window and writes them to the run
blackboard; `packaged.autofix_draft` (`draft.py`) files one draft per problem
for the agent half. The sweep's ordering and the no-TTY block are covered with
the runner in `test_recurring_enter_exit.py`.
"""

from __future__ import annotations

import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from coga.cli import app
from coga.config import load_config
from coga.create import create_task
from coga.logfile import encode_log_message
from coga.recurring import LAUNCH_LAST, DueScan, DueTask, create_named
from coga.taskfile import read_blackboard
from coga.tasks import read_ticket, resolve_task
from coga.text import TRACEBACK_HEADER
from packaged import autofix, autofix_draft

REPO_ROOT = Path(__file__).resolve().parents[1]
SEEDED_REPO = REPO_ROOT / "tests" / "fixtures" / "seeded-repo"
NOW = datetime(2026, 12, 9, 12, 0)
TRACEBACK = (
    f"{TRACEBACK_HEADER}\n  File \"ticket.py\", line 3, in <module>\n"
    "    main()\nKeyError: 'COGA_TASK_SLUG'"
)


@pytest.fixture
def seeded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A throwaway copy of the seeded fixture repo with the job selected."""
    dest = tmp_path / "example"
    shutil.copytree(
        SEEDED_REPO, dest,
        ignore=shutil.ignore_patterns(".claude", ".codex", ".git", ".venv*", "venv"),
        ignore_dangling_symlinks=True,
    )
    (dest / "coga" / "recurring" / "jobs.toml").write_text(
        "[jobs]\nautofix = true\n", encoding="utf-8", newline="\n"
    )
    for log in (dest / "coga").rglob("*.log"):
        log.unlink()
    for key in ("COGA_TASK_BLACKBOARD", "COGA_TASK_SLUG", "COGA_TASK_TICKET", "COGA_TASK_DIR"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(dest / "coga")
    return dest / "coga"


def _event(path: Path, when: datetime, ref: str, actor: str, message: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(f"{when:%Y-%m-%d %H:%M} v1 [{ref}] [{actor}] {encode_log_message(message)}\n")


def _session(root: Path) -> Path:
    return root / "log" / "20261209T000000Z-aaaaaaaaaaaa.log"


def _run(root: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create the autofix run and point the ticket environment at it."""
    cfg = load_config(root)
    ref = create_named(cfg, "autofix", now=NOW).ref
    monkeypatch.setenv("COGA_TASK_SLUG", ref.id_slug)
    monkeypatch.setenv("COGA_TASK_BLACKBOARD", str(ref.ticket_path))
    return ref.ticket_path


def test_no_problem_lines_writes_nothing(seeded: Path, monkeypatch) -> None:
    _event(_session(seeded), NOW - timedelta(hours=1), "some/task", "human:marc", "launched (operator=claude)")
    ticket = _run(seeded, monkeypatch)
    before = ticket.read_bytes()

    assert autofix.build(load_config(seeded), NOW) is False
    assert ticket.read_bytes() == before


def test_empty_run_scans_and_completes_in_its_selected_workspace(seeded: Path) -> None:
    # Launch runs ticket.py from this parent. Discovering config there
    # would select the other workspace for both the scan and its bump.
    (seeded.parent / "coga.toml").write_text("version = 999\n", encoding="utf-8")
    ref = create_named(load_config(seeded), "autofix").ref
    result = CliRunner().invoke(app, ["launch", ref.id_slug])
    assert result.exit_code == 0, result.output
    assert not ref.path.exists()
    retired = seeded / "log" / "retired" / "recurring" / "autofix.log"
    assert "[system] task done" in retired.read_text(encoding="utf-8")


@pytest.mark.parametrize(("message", "actor", "why"), [
    (f"script exited with code 1: {TRACEBACK}", "system", "traceback"),
    ("crashed: coga status\nValueError: boom", "system", "crash"),
    ("script exited with code 2: push failed", "system", "script failed"),
    ("run 2026-12-09 failed (the runner blocked it: ticket.py exited 1)", "system:recurring", "recurring run failed"),
    ("run 2026-12-09 skipped (open run (blocked))", "system:recurring", "recurring run skipped"),
    ("post failed: ConnectionError: DNS/name-resolution failure", "slack", "error"),
    ("Error: disk full", "system", "error"),
    ("Exception: aborted", "system", "error"),
    ("job timeout", "system", "timeout"),
    ('{"usage_status":"ok","exit_code":2}', "system", "session exit code 2"),
    ('{"usage_status":"ok","outcome_status":"failed","exit_kind":"natural"}', "system", "session failed"),
    ('{"usage_status":"ok","outcome_status":"completed","exit_kind":"crash"}', "system", "session exit crash"),
    ('{"usage_status":"unknown","usage_reason":"no transcript"}', "system", "usage unparsed (no transcript)"),
])
def test_problem_lines_are_selected(seeded: Path, message: str, actor: str, why: str) -> None:
    _event(_session(seeded), NOW - timedelta(hours=1), "some/task", actor, message)

    _, found = autofix.select_problems(load_config(seeded), NOW)

    assert [(p.why, p.message) for p in found] == [(why, message)]
    assert found[0].source == "log/20261209T000000Z-aaaaaaaaaaaa.log"


@pytest.mark.parametrize("message", [
    "script exited with code 0",
    "run 2026-12-09 ok",
    '{"usage_status":"ok","outcome_status":"completed","exit_kind":"natural"}',
    '{"usage_status":"ok","outcome_status":"interrupted","exit_kind":"natural"}',
    "launched (operator=claude, liveness_interval=900)",
    "blocked: what timeout should we use?",
    '{"usage_status":"ok","outcome_status":"interrupted","exit_kind":"crash","exit_code":130}',
    '{"usage_status":"ok","exit_code":0,"request":"Explain Traceback (most recent call last):"}',
])
def test_ordinary_lines_are_not_problems(seeded: Path, message: str) -> None:
    actor = "system:recurring" if message.startswith("run ") else "system"
    _event(_session(seeded), NOW - timedelta(hours=1), "some/task", actor, message)

    assert autofix.select_problems(load_config(seeded), NOW)[1] == []


def test_ticket_and_retired_logs_are_read(seeded: Path) -> None:
    cfg = load_config(seeded)
    ref = resolve_task(cfg, create_task(
        cfg=cfg, title="Broken job", workflow_name=None, contexts=[], owner="marc", status="active",
    )["slug"])
    _event(ref.path / "events.log", NOW - timedelta(hours=2), ref.id_slug, "system", "script exited with code 3")
    _event(seeded / "log" / "retired" / "recurring" / "old.log", NOW - timedelta(hours=1),
           "recurring/old", "system", f"script exited with code 1: {TRACEBACK}")

    _, found = autofix.select_problems(cfg, NOW)

    assert [(p.ref, p.why) for p in found] == [
        (ref.id_slug, "script failed"), ("recurring/old", "traceback"),
    ]


def test_legacy_traceback_continuation_stays_with_its_event(seeded: Path) -> None:
    old = seeded / "log" / "20261201T000000Z-000000000000.log"
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text(
        f"2026-12-09 11:00 [old/task] [system] child diagnostic\n{TRACEBACK}\n"
        "2026-12-09 11:01 [next/task] [system] finished\n", encoding="utf-8",
    )
    _, [problem] = autofix.select_problems(load_config(seeded), NOW)
    assert (problem.source, problem.ref, problem.why) == (
        "log/20261201T000000Z-000000000000.log", "old/task", "traceback",
    )
    assert problem.message == "child diagnostic\n" + TRACEBACK


def test_window_starts_at_the_last_ok_outcome(seeded: Path) -> None:
    log = _session(seeded)
    _event(log, NOW - timedelta(days=2), "a/task", "system", "script exited with code 1")
    _event(log, NOW - timedelta(days=1), "before/task", "system", "Error: already triaged")
    _event(log, NOW - timedelta(days=1), "recurring/autofix", "system:recurring", "run 2026-12-08 ok")
    _event(log, NOW - timedelta(days=1), "after/task", "system", "Error: new failure")
    _event(seeded / "log" / "20261201T000000Z-000000000000.log", NOW - timedelta(days=1),
           "other/task", "system", "Error: same minute")
    _event(log, NOW - timedelta(hours=3), "b/task", "system", "script exited with code 1")

    start, found = autofix.select_problems(load_config(seeded), NOW)

    assert start == (NOW - timedelta(days=1)).replace(second=0, microsecond=0)
    assert [p.ref for p in found] == ["other/task", "after/task", "b/task"]


def test_window_falls_back_to_seven_days(seeded: Path) -> None:
    log = _session(seeded)
    _event(log, NOW - timedelta(days=8), "old/task", "system", "script exited with code 1")
    _event(log, NOW - timedelta(days=6), "new/task", "system", "script exited with code 1")
    # Another job's `ok` line does not move autofix's window.
    _event(log, NOW - timedelta(days=5), "recurring/dream", "system:recurring", "run 2026-W49 ok")

    start, found = autofix.select_problems(load_config(seeded), NOW)

    assert start == NOW - timedelta(days=autofix.FALLBACK_DAYS)
    assert [p.ref for p in found] == ["new/task"]


def test_worklist_written_once_and_recomputed_on_relaunch(seeded: Path, monkeypatch) -> None:
    _event(_session(seeded), NOW - timedelta(hours=1), "some/task", "system", f"script exited with code 1: {TRACEBACK}")
    cfg = load_config(seeded)
    open_ref = resolve_task(cfg, create_task(
        cfg=cfg, title="Fix the slug lookup", workflow_name=None, contexts=[],
        owner="marc", status="active", directory="autofix",
    )["slug"])
    ticket = _run(seeded, monkeypatch)

    assert autofix.build(cfg, NOW) is True
    first = read_blackboard(ticket)
    assert autofix.build(cfg, NOW) is True
    second = read_blackboard(ticket)

    assert first == second
    assert second.count(autofix.WORKLIST_HEADING) == 1
    assert "1 problem line(s)" in second
    assert "KeyError: 'COGA_TASK_SLUG'" in second
    assert f"`{open_ref.id_slug}` — Fix the slug lookup (active)" in second
    assert "draft.py --title" in second
    assert "The blackboard is a notepad" in second  # earlier notes survive


def test_problem_lines_without_a_run_blackboard_fail_loud(seeded: Path) -> None:
    _event(_session(seeded), NOW - timedelta(hours=1), "some/task", "system", "script exited with code 1")

    with pytest.raises(RuntimeError, match="requires COGA_TASK_BLACKBOARD"):
        autofix.build(load_config(seeded), NOW)


def test_dream_then_autofix_launch_after_every_other_job() -> None:
    def task(name: str, hour: int) -> DueTask:
        return DueTask(
            template=name, ref=None, last_fire=datetime(2026, 12, 9, hour),
            created=True, status="active", period_key="p",
        )

    scan = DueScan([task("autofix", 1), task("dream", 2), task("late", 9), task("early", 3)], [])

    assert LAUNCH_LAST == ("dream", "autofix")
    assert [t.template for t in scan.due] == ["early", "late", "dream", "autofix"]


# --- draft.py -----------------------------------------------------------------


def test_draft_command_files_in_the_selected_workspace(seeded: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("COGA_COGA_OS_ROOT", str(seeded))
    monkeypatch.chdir(seeded.parent)
    (seeded.parent / "coga.toml").write_text("version = 999\n", encoding="utf-8")
    description = seeded.parent / "diagnostic.md"
    description.write_text("A recurring run failed.", encoding="utf-8")
    assert autofix_draft.main(["--title", "Fix the run", "--description-file", str(description)]) == 0
    ref = resolve_task(load_config(seeded), capsys.readouterr().out.strip())
    assert read_ticket(ref).status == "active"


def test_draft_attaches_contexts_demotes_headings_and_follows_the_peer_rule(
    seeded: Path, monkeypatch,
) -> None:
    toml = seeded / "coga.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8") + '\n[autofix]\ncontexts = ["coga/architecture"]\n',
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(seeded)
    description = "# What failed\n\nA traceback.\n\n## Evidence\n\n```\n# not a heading\n```\n"

    ref_id = autofix_draft.file_draft(cfg, "Fix the slug lookup", description)

    ticket = read_ticket(resolve_task(cfg, ref_id))
    assert ref_id.startswith("autofix/")
    assert ticket.status == "active"
    assert ticket.frontmatter["contexts"] == ["coga/architecture"]
    workflow = ticket.workflow
    assert (workflow["name"] if isinstance(workflow, dict) else workflow) == autofix_draft.autofix_workflow(cfg)
    assert "### What failed" in ticket.body and "#### Evidence" in ticket.body
    assert "# not a heading" in ticket.body


def test_draft_workflow_without_a_peer(seeded: Path, monkeypatch) -> None:
    from coga.bump import OperatorResolutionError

    def no_peer(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise OperatorResolutionError("no peer")

    monkeypatch.setattr(autofix_draft, "resolve_other_agent", no_peer)
    assert autofix_draft.autofix_workflow(load_config(seeded)) == "code/with-self-review"


@pytest.mark.parametrize(("body", "expected"), [
    ("plain text\n", "plain text\n"),
    ("### Already deep\n", "### Already deep\n"),
    ("# Top\n## Next\n", "### Top\n#### Next\n"),
    ("##### Deep\n# Top\n", "###### Deep\n### Top\n"),
])
def test_demote_headings(body: str, expected: str) -> None:
    assert autofix_draft.demote_headings(body) == expected
