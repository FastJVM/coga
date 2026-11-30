from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest
from typer.testing import CliRunner

from conftest import seed_direct_body_workflow
from coga.cli import app


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


def _write_task(
    repo: Path, *, slug: str, title: str, status: str = "active", workflow: str = "null"
) -> Path:
    task_dir = repo / "tasks" / slug
    task_dir.mkdir(parents=True)
    path = task_dir / "ticket.md"
    _write(path, f"""
        ---
        title: {title}
        status: {status}
        owner: marc
        agent: claude
        workflow: {workflow}
        ---

        ## Description

        ## Context

        <!-- coga:blackboard -->

        # Blackboard
    """)
    return path


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    company = tmp_path / "coga"
    _write(
        company / "coga.toml",
        """
        version = 1
        default_status = "draft"
        [notification.slack]
        webhook = "env:SLACK_WEBHOOK_URL"
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(company / "coga.local.toml", 'user = "marc"\n')
    seed_direct_body_workflow(company)
    monkeypatch.chdir(company)
    return company


def test_launch_rejects_removed_autonomy_option(repo: Path) -> None:
    _write_task(repo, slug="agent-run", title="Agent run")

    result = CliRunner().invoke(
        app, ["launch", "agent-run", "--autonomy", "interactive"]
    )

    assert result.exit_code != 0
    assert "--autonomy" in result.output


def test_prompt_report_tolerates_legacy_null_script_key(repo: Path) -> None:
    _write_task(repo, slug="agent-run", title="Agent run")

    result = CliRunner().invoke(app, ["launch", "agent-run", "--prompt-report"])

    assert result.exit_code == 0, result.output
    assert "Prompt report for agent-run" in result.output


@pytest.mark.parametrize(
    ("status", "options"),
    [
        ("draft", []),
        ("draft", ["--prompt-report"]),
        ("in_progress", []),
        ("in_progress", ["--prompt-report"]),
    ],
)
def test_launch_refuses_workflow_group(repo: Path, status: str, options: list[str]) -> None:
    ticket_path = _write_task(
        repo, slug="agent-run", title="Agent run", status=status, workflow="code"
    )
    source = ticket_path.read_text(encoding="utf-8")

    result = CliRunner().invoke(app, ["launch", "agent-run", *options])

    assert result.exit_code != 0
    assert isinstance(result.exception, SystemExit), result.exception
    assert len(result.output.splitlines()) == 1, result.output
    assert "'code' is a workflow group; use one of: code/agent-merge" in result.output
    assert ticket_path.read_text(encoding="utf-8") == source
