"""`coga launch bootstrap/migrate-removed-statuses` rewrites `draft` and `paused` tickets."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest

from conftest import ticket_log_text

from coga.blackboard import parse_blockers_text
from coga.config import load_config
from coga.create import create_task
from coga.taskfile import split_body
from coga.ticket import Ticket
from coga.validate import run
from packaged import migrate_removed_statuses as migrate


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    company = tmp_path / "coga"
    _write(
        company / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(company / "coga.local.toml", 'user = "marc"\n')
    _write(
        company / "workflows" / "code.md",
        """
        ---
        name: code
        description: tiny.
        steps:
          - name: implement
            assignee: agent
          - name: review
            assignee: owner
        ---

        ## implement
        Write the code.

        ## review
        Review it.
        """,
    )
    monkeypatch.chdir(company)
    return company


def _legacy_task(
    repo: Path, title: str, status: str, *, workflow: bool = True, agent: bool = True
) -> Path:
    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title=title,
        workflow_name="code" if workflow else None,
        contexts=[],
        owner="marc",
        agent="claude" if agent else None,
        status="active",
        description="Do the work.",
    )
    path = Path(ref["path"]) / "ticket.md"
    ticket = Ticket.read(path)
    ticket.frontmatter["status"] = status
    if not agent:
        ticket.frontmatter.pop("agent", None)
    ticket.write(path)
    return path


def _park(path: Path, repo: Path) -> Path:
    parked = repo / "tasks" / "_v2" / path.parent.name
    parked.parent.mkdir(parents=True, exist_ok=True)
    path.parent.rename(parked)
    return parked / "ticket.md"


def test_report_mode_lists_parked_tickets_without_writing(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = _legacy_task(repo, "Draft", "draft")
    paused = _park(_legacy_task(repo, "Paused", "paused"), repo)
    _legacy_task(repo, "Current", "active")
    before = draft.read_bytes(), paused.read_bytes()

    assert migrate.main([]) == 0

    out = capsys.readouterr().out
    assert "draft: draft → active" in out
    assert "_v2/paused: paused → blocked" in out
    assert "current" not in out
    assert "--apply" in out
    assert (draft.read_bytes(), paused.read_bytes()) == before


def test_apply_migrates_keeps_step_records_blocker_and_validates(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = _legacy_task(repo, "Draft", "draft", workflow=False)
    paused = _legacy_task(repo, "Paused", "paused")
    parked = _park(_legacy_task(repo, "Parked", "draft"), repo)
    cfg = load_config(repo)
    assert any(i.kind == "invalid-status" for i in run(cfg).issues)
    paused_step = Ticket.read(paused).step

    assert migrate.main(["--apply"]) == 0

    assert Ticket.read(draft).status == "active"
    assert Ticket.read(parked).status == "active"
    ticket = Ticket.read(paused)
    assert (ticket.status, ticket.step) == ("blocked", paused_step)
    blockers = parse_blockers_text(split_body(ticket.body)[1] or "")
    assert [(b.actor, b.reason) for b in blockers] == [("system", "migrated from paused")]
    assert "[paused] [system] migrated (paused → blocked)" in ticket_log_text(paused.parent)
    assert "[draft] [system] migrated (draft → active)" in ticket_log_text(draft.parent)
    assert "[_v2/parked] [system] migrated (draft → active)" in ticket_log_text(parked.parent)
    assert not any(i.kind == "invalid-status" for i in run(cfg).issues)

    capsys.readouterr()
    assert migrate.main(["--apply"]) == 0
    assert "No `draft` or `paused` tickets." in capsys.readouterr().out


def test_apply_backfills_the_default_agent_on_a_stepped_ticket(repo: Path) -> None:
    stepped = _legacy_task(repo, "Stepped", "draft", agent=False)
    stepless = _legacy_task(repo, "Stepless", "draft", workflow=False, agent=False)
    assert Ticket.read(stepped).step is not None
    assert Ticket.read(stepped).agent is None

    assert migrate.main(["--apply"]) == 0

    assert Ticket.read(stepped).agent == "claude"
    assert Ticket.read(stepless).agent is None
    issues = run(load_config(repo)).issues
    assert not any(i.kind == "missing-main-agent" for i in issues), issues


def test_migration_skips_reserved_templates_at_every_depth(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = _legacy_task(repo, "Real", "draft")
    templates = [repo / "tasks" / parent / "_template" for parent in ("", "_v2")]
    before = draft.read_bytes()
    for directory in templates:
        directory.mkdir(parents=True)
        (directory / "ticket.md").write_bytes(before)

    for args in ([], ["--apply"]):
        assert migrate.main(args) == 0
        assert "_template" not in capsys.readouterr().out
    assert Ticket.read(draft).status == "active"
    for directory in templates:
        assert (directory / "ticket.md").read_bytes() == before
        assert not (directory / "events.log").exists()


def test_a_failed_audit_append_restores_the_ticket_for_retry(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    paused = _legacy_task(repo, "Paused", "paused")
    before = paused.read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8")
    paused.write_bytes(before)
    log = paused.with_name("events.log")
    log_before = log.read_bytes()

    def fail(*args: object) -> None:
        raise OSError("cannot append migration event")

    with monkeypatch.context() as patch:
        patch.setattr(migrate, "append_log", fail)
        assert migrate.main(["--apply"]) == 1
    assert "paused: cannot append migration event" in capsys.readouterr().err
    assert paused.read_bytes() == before
    assert log.read_bytes() == log_before

    assert migrate.main(["--apply"]) == 0
    assert Ticket.read(paused).status == "blocked"
    assert log.read_bytes().count(b"migrated (") == 1


def test_a_paused_ticket_without_a_blackboard_fails_loud_and_others_migrate(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = _legacy_task(repo, "Broken", "paused")
    broken.write_text(
        broken.read_text(encoding="utf-8").replace("<!-- coga:blackboard -->", ""),
        encoding="utf-8",
    )
    before = broken.read_bytes()
    other = _legacy_task(repo, "Other", "draft")

    assert migrate.main([]) == 0
    assert "broken: paused → blocked" in capsys.readouterr().out
    assert broken.read_bytes() == before

    assert migrate.main(["--apply"]) == 1

    assert "broken: ticket.md is missing its blackboard fence" in capsys.readouterr().err
    assert broken.read_bytes() == before
    assert Ticket.read(other).status == "active"


def test_path_limits_the_run_to_one_ticket(repo: Path) -> None:
    first = _legacy_task(repo, "First", "draft")
    second = _legacy_task(repo, "Second", "paused")
    untouched = second.read_bytes()

    assert migrate.main(["--apply", "--path", str(first)]) == 0

    assert Ticket.read(first).status == "active"
    assert second.read_bytes() == untouched
    assert migrate.main(["--path", str(repo / "nope.md")]) == 2


NAME = "bootstrap/migrate-removed-statuses"


def _launch(cwd: Path, *args: str, read_only: bool = False) -> subprocess.CompletedProcess[str]:
    """Run the migration through `coga launch`, as an operator would."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("COGA_") and k != "SLACK_WEBHOOK_URL"}
    env.update(CI="true", PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
    launch = ["launch", "--read-only"] if read_only else ["launch"]
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", *launch, NAME, "--", *args],
        cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


def test_launch_help_read_only_refusal_and_apply(repo: Path) -> None:
    first = _legacy_task(repo, "First", "paused")
    before = first.read_bytes()

    help_ = _launch(repo, "--help")
    assert help_.returncode == 0, help_.stdout + help_.stderr
    assert "coga launch bootstrap/migrate-removed-statuses --" in help_.stdout

    refused = _launch(repo, "--apply", read_only=True)
    assert refused.returncode == 2
    assert "--apply requires ordinary launch" in refused.stdout + refused.stderr
    assert first.read_bytes() == before

    report = _launch(repo, read_only=True)
    assert report.returncode == 0, report.stdout + report.stderr
    assert "first: paused → blocked" in report.stdout
    assert first.read_bytes() == before

    applied = _launch(repo, "--apply")
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert Ticket.read(first).status == "blocked"
