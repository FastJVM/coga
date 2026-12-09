"""`coga launch bootstrap/migrate-in-progress` rewrites removed-status tickets."""

from __future__ import annotations

import os
import subprocess
import sys

from conftest import ticket_log_text

from pathlib import Path
from textwrap import dedent

import pytest

from coga.config import load_config
from coga.create import create_task
from coga.ticket import Ticket
from coga.validate import run
from packaged import migrate_in_progress as migrate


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


def _legacy_task(repo: Path, title: str) -> Path:
    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title=title,
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    path = Path(ref["path"]) / "ticket.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("status: active", "status: in_progress", 1)
        .replace("step: 1 (implement)", "step: 2 (review)", 1),
        encoding="utf-8",
        newline="\n",
    )
    return path


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("status: in_progress", "status: active"),
        ("status: 'in_progress'", "status: 'active'"),
        ('status: "in_progress"  # launched', 'status: "active"  # launched'),
    ],
)
def test_rewrite_status_changes_only_the_frontmatter_line(line: str, expected: str) -> None:
    text = f"---\ntitle: X\n{line}\nstep: 2 (review)\n---\n\nstatus: in_progress\n"
    assert migrate.rewrite_status(text) == (
        f"---\ntitle: X\n{expected}\nstep: 2 (review)\n---\n\nstatus: in_progress\n"
    )


def test_rewrite_status_ignores_other_statuses() -> None:
    assert migrate.rewrite_status("---\nstatus: active\n---\n") is None


def test_report_mode_lists_without_writing(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _legacy_task(repo, "Legacy")
    before = path.read_bytes()

    assert migrate.main([]) == 0

    out = capsys.readouterr().out
    assert "legacy: in_progress → active" in out
    assert "--apply" in out
    assert path.read_bytes() == before


def test_apply_rewrites_keeps_step_logs_and_validates(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _legacy_task(repo, "Legacy")
    cfg = load_config(repo)
    assert any(i.kind == "invalid-status" for i in run(cfg).issues)

    assert migrate.main(["--apply"]) == 0

    ticket = Ticket.read(path)
    assert (ticket.status, ticket.step) == ("active", "2 (review)")
    log = ticket_log_text(path.parent)
    assert "[legacy] [system] migrated (in_progress → active)" in log
    assert not any(i.kind == "invalid-status" for i in run(cfg).issues)

    assert migrate.main(["--apply"]) == 0
    assert "No `in_progress` tickets." in capsys.readouterr().out


def test_path_limits_the_run_to_one_ticket(repo: Path) -> None:
    first = _legacy_task(repo, "First")
    second = _legacy_task(repo, "Second")
    untouched = second.read_bytes()

    assert migrate.main(["--apply", "--path", str(first)]) == 0

    assert Ticket.read(first).status == "active"
    assert second.read_bytes() == untouched
    assert migrate.main(["--path", str(repo / "nope.md")]) == 2


def test_apply_preserves_crlf_and_the_rest_of_the_ticket(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _legacy_task(repo, "Legacy")
    before = path.read_bytes().replace(b"\n", b"\r\n")
    path.write_bytes(before)

    def _no_text_write(self: Path, *args: object, **kwargs: object) -> int:
        # A text-mode rewrite translates newlines on Windows (CRLF -> CRCRLF).
        raise AssertionError(f"text-mode write of {self}")

    monkeypatch.setattr(Path, "write_text", _no_text_write)

    assert migrate.main(["--apply"]) == 0

    assert path.read_bytes() == before.replace(b"status: in_progress", b"status: active", 1)


NAME = "bootstrap/migrate-in-progress"


def _launch(cwd: Path, *args: str, read_only: bool = False) -> subprocess.CompletedProcess[str]:
    """Run the migration through `coga launch`, as an operator would."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("COGA_") and k != "SLACK_WEBHOOK_URL"}
    env.update(CI="true", PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
    launch = ["launch", "--read-only"] if read_only else ["launch"]
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", *launch, NAME, "--", *args],
        cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


def test_launch_resolves_a_relative_path_against_the_invocation_directory(repo: Path) -> None:
    first = _legacy_task(repo, "First")
    second = _legacy_task(repo, "Second")
    untouched = second.read_bytes()
    sub = repo / "tasks"
    relative = os.path.relpath(first, sub)

    result = _launch(sub, "--apply", "--path", relative)

    assert result.returncode == 0, result.stdout + result.stderr
    assert Ticket.read(first).status == "active"
    assert second.read_bytes() == untouched


def test_launch_help_and_read_only_apply_refusal(repo: Path) -> None:
    first = _legacy_task(repo, "First")
    before = first.read_bytes()

    help_ = _launch(repo, "--help")
    assert help_.returncode == 0, help_.stdout + help_.stderr
    assert "coga launch bootstrap/migrate-in-progress --" in help_.stdout

    refused = _launch(repo, "--apply", read_only=True)
    assert refused.returncode == 2
    assert "--apply requires ordinary launch" in refused.stdout + refused.stderr
    assert first.read_bytes() == before

    report = _launch(repo, read_only=True)
    assert report.returncode == 0, report.stdout + report.stderr
    assert first.read_bytes() == before
