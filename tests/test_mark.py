"""Tests for `coga mark <state>`."""

from __future__ import annotations

import threading
from dataclasses import replace
from pathlib import Path
from textwrap import dedent

import pytest
from typer.testing import CliRunner

from coga.blackboard import append_blocker, open_blockers
from report_helpers import command_cli
from conftest import derived_operator, event_log_text, hold_by_agent, hold_by_owner, ticket_log_text
from coga.cli import app
from coga.config import load_config
from coga.compose import compose_prompt
from coga.create import create_task
from coga.mark import (
    CancellationError,
    mark_active,
    mark_canceled,
    mark_paused,
)
from coga.taskfile import read_blackboard, replace_blackboard
from coga.tasks import read_ticket, resolve_task
from coga.ticket import Ticket
from coga.validate import run as validate_run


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
        default_status = "draft"
        [notification.slack]
        webhook = "env:SLACK_WEBHOOK_URL"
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
          - name: pr
            assignee: agent
          - name: merge
            assignee: agent
        ---

        ## implement
        Write the code.

        ## pr
        Open the pull request.

        ## merge
        Merge the change.
        """,
    )
    monkeypatch.chdir(company)
    return company


def _make_task(repo: Path, *, workflow: str | None = "code", status: str = "draft") -> tuple[str, Path]:
    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title="Work",
        workflow_name=workflow,
        contexts=[],
        owner="marc",
        agent="claude",
        status=status,
    )
    return ref["slug"], ref["path"] / "ticket.md"


def _read_log(repo: Path) -> str:
    """Every event log: ticket `events.log` files, `coga/log.md`, retired logs."""
    return event_log_text(repo)


# --- mark active --------------------------------------------------------------


def test_mark_active_from_draft(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="draft")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 0, result.output
    t = Ticket.read(task_path)
    assert t.status == "active"
    log = _read_log(repo)
    assert "activated (draft → active)" in log


def test_mark_active_from_paused(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="paused")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 0, result.output
    t = Ticket.read(task_path)
    assert t.status == "active"
    log = _read_log(repo)
    assert "activated (paused → active)" in log


def test_mark_active_refuses_authoring_blackboard_before_mutating(
    repo: Path,
) -> None:
    slug, task_path = _make_task(repo, status="draft")
    t = Ticket.read(task_path)
    t.frontmatter["workflow"] = "code"
    t.write(task_path)
    before_blackboard = "\n" + dedent(
        """\
        The blackboard is a notepad to be written to often as the human and
        agent works through a task.

        ---

        ## Evaluator review

        stale scratch

        ---

        ## Proposals

        maybe do this

        ---

        ## Dev

        branch: work
        """
    )
    replace_blackboard(task_path, before_blackboard)

    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])

    assert result.exit_code == 2
    combined = result.output + (result.stderr or "")
    assert "pre-launch notes" in combined
    assert (
        "Merge the important parts into `## Description` / `## Context`"
        in combined
    )
    assert "`## Production notes`" in combined
    after = Ticket.read(task_path)
    assert after.status == "draft"
    assert after.workflow == "code"
    assert read_blackboard(task_path) == before_blackboard
    assert "activated (draft" not in _read_log(repo)


@pytest.mark.parametrize("heading", ["Production notes", "Superseded designs"])
def test_mark_active_preserves_intentional_blackboard(repo: Path, heading: str) -> None:
    slug, task_path = _make_task(repo, status="draft")
    before = f"\n## {heading}\n\n" + "Retained context. " * 60 + "\n"
    replace_blackboard(task_path, before)

    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])

    assert result.exit_code == 0, result.output
    assert Ticket.read(task_path).status == "active"
    assert read_blackboard(task_path) == before


@pytest.mark.parametrize("scratch", ["", "\n## Evaluator review\nLive authoring scratch.\n"])
def test_mark_active_preserves_archives_but_checks_live_scratch(repo: Path, scratch: str) -> None:
    slug, task_path = _make_task(repo, status="draft")
    archive = (
        "\n## Superseded designs\n\n### 2026-09-18 — Old plan\n\n"
        "Superseded by: Current plan\n\nReason: Simpler implementation\n\n"
        "#### Prior requirements\n\n"
        + "Archived implementation detail. " * 60
        + "\n```markdown\n## Evaluator review\nArchived review.\n```\n"
        + "\n## Superseded designs\nAnother archived alternative.\n"
    )
    replace_blackboard(task_path, archive + scratch)
    before = task_path.read_bytes()
    cfg = load_config(repo)

    report = validate_run(cfg)
    synthesis_issues = [
        issue for issue in report.issues if issue.kind == "unsynthesized-draft-blackboard"
    ]
    assert bool(synthesis_issues) == bool(scratch)
    assert task_path.read_bytes() == before
    result = CliRunner().invoke(app, ["mark", "active", slug])

    assert read_blackboard(task_path) == archive + scratch
    if scratch:
        assert result.exit_code == 2
        assert task_path.read_bytes() == before
        assert "activated (draft" not in _read_log(repo)
    else:
        assert result.exit_code == 0, result.output
        assert Ticket.read(task_path).status == "active"
        ref = resolve_task(cfg, slug)
        prompt = compose_prompt(cfg, ref, read_ticket(ref))
        assert "Archived implementation detail." not in prompt
        assert "Archived review." not in prompt
        assert "Another archived alternative." not in prompt
        assert str(task_path) in prompt


def test_mark_active_from_paused_does_not_recheck_blackboard(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="paused")
    before = "\n## Evaluator review\n\nAlready launched work notes.\n"
    replace_blackboard(task_path, before)

    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])

    assert result.exit_code == 0, result.output
    assert Ticket.read(task_path).status == "active"
    assert read_blackboard(task_path) == before


def test_mark_active_already_active_errors(repo: Path) -> None:
    slug, _ = _make_task(repo, status="active")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 2
    assert "already 'active'" in result.output


def test_mark_active_from_done_errors(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="active")
    # Hand-set to done.
    t = Ticket.read(task_path)
    t.frontmatter["status"] = "done"
    t.write(task_path)
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 2
    assert "'done'" in result.output


def test_mark_active_refuses_workflow_less_ticket(repo: Path) -> None:
    """A draft with no workflow can't be activated — it would have no steps
    and could never be advanced by `coga bump`."""
    slug, task_path = _make_task(repo, workflow=None, status="draft")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 2
    assert "no workflow" in result.output
    t = Ticket.read(task_path)
    assert t.status == "draft"


def test_mark_active_freezes_string_workflow(repo: Path) -> None:
    """A draft carrying `workflow:` as a bare string ref is frozen into its
    snapshot on activation, and seeded at step 1."""
    slug, task_path = _make_task(repo, workflow=None, status="draft")
    # Hand-author a bare-string workflow ref, as guided authoring would.
    t = Ticket.read(task_path)
    t.frontmatter["workflow"] = "code"
    t.write(task_path)

    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 0, result.output

    t = Ticket.read(task_path)
    assert t.status == "active"
    assert isinstance(t.workflow, dict)
    assert t.workflow["name"] == "code"
    assert t.step == "1 (implement)"


def test_mark_active_resolves_step_one_assignee(repo: Path) -> None:
    """Activation resolves step 1's `assignee:` role token the way creation
    does, so a hand-authored draft lands on an agent-owned step wearing the
    agent rather than the human `assignee:` it was created with."""
    _write(
        repo / "workflows" / "review.md",
        """
        ---
        name: review
        steps:
          - name: implement
            assignee: agent
          - name: review
            assignee: owner
        ---

        ## implement
        Write the code.

        ## review
        Review the code.
        """,
    )
    slug, task_path = _make_task(repo, workflow=None, status="draft")
    t = Ticket.read(task_path)
    t.frontmatter["workflow"] = "review"
    t.frontmatter.pop("agent", None)
    t.write(task_path)

    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 0, result.output

    t = Ticket.read(task_path)
    assert t.step == "1 (implement)"
    # Activation freezes the snapshot, seeds step 1, and selects the configured
    # default main agent — and writes no assignment, because step 1's `agent`
    # role is what routes it.
    assert t.agent == "claude"
    assert "assignee" not in t.frontmatter
    assert derived_operator(repo, slug) == "claude"


def test_mark_active_refuses_an_unresolvable_step_one_role(repo: Path) -> None:
    """A step-1 role token that can't resolve fails loud at activation rather
    than deferring a contradictory refusal to launch."""
    _write(
        repo / "workflows" / "peer.md",
        """
        ---
        name: peer
        steps:
          - name: implement
            assignee: other-agent
        ---

        ## implement
        Write the code.
        """,
    )
    slug, task_path = _make_task(repo, workflow=None, status="draft")
    t = Ticket.read(task_path)
    t.frontmatter["workflow"] = "peer"
    t.write(task_path)

    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 2
    assert "assignee='other-agent'" in result.output

    t = Ticket.read(task_path)
    assert t.status == "draft"
    assert t.workflow == "peer"
    assert t.step is None


def test_mark_active_leaves_an_existing_frozen_step_alone(repo: Path) -> None:
    """Nothing re-freezes a ticket that already carries a step.

    Its position and its frozen roles are left exactly as they stand, so the
    derived operator is unchanged by the status flip.
    """
    _write(
        repo / "workflows" / "review.md",
        """
        ---
        name: review
        steps:
          - name: implement
            assignee: agent
        ---

        ## implement
        Write the code.
        """,
    )
    slug, task_path = _make_task(repo, status="paused")
    t = Ticket.read(task_path)
    t.frontmatter["workflow"] = {
        "name": "review",
        "steps": [{"name": "implement", "skills": [], "assignee": "agent"}],
    }
    t.frontmatter["step"] = "1 (implement)"
    hold_by_owner(t)
    t.write(task_path)

    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 0, result.output

    t = Ticket.read(task_path)
    assert t.status == "active"
    assert t.step == "1 (implement)"
    assert t.current_step()["assignee"] == "owner"
    assert derived_operator(repo, slug) == "marc"


def test_mark_active_refuses_unknown_string_workflow(repo: Path) -> None:
    """A bare-string `workflow:` ref that names no known workflow is refused
    at activation, when the freeze fails."""
    slug, task_path = _make_task(repo, workflow=None, status="draft")
    t = Ticket.read(task_path)
    t.frontmatter["workflow"] = "no-such-workflow"
    t.write(task_path)

    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 2
    assert "could not" in result.output
    t = Ticket.read(task_path)
    assert t.status == "draft"


def test_mark_active_blocks_on_required_extension_empty(repo: Path) -> None:
    """`mark active` refuses a draft whose `required = true` extension fields
    are empty."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + (
            "\n[ticket.fields.docket]\n"
            'description = "USPTO docket"\n'
            "required = true\n"
        ),
        encoding="utf-8", newline="\n",
    )
    slug, task_path = _make_task(repo, status="draft")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 2
    assert "required extension field" in result.output
    assert "docket" in result.output
    t = Ticket.read(task_path)
    assert t.status == "draft"


def test_mark_active_allows_filled_required_extension(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + (
            "\n[ticket.fields.docket]\n"
            'description = "USPTO docket"\n'
            "required = true\n"
        ),
        encoding="utf-8", newline="\n",
    )
    slug, task_path = _make_task(repo, status="draft")
    t = Ticket.read(task_path)
    t.frontmatter["docket"] = "55-12345"
    t.write(task_path)

    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 0, result.output
    t = Ticket.read(task_path)
    assert t.status == "active"
    assert t.frontmatter["docket"] == "55-12345"


def test_mark_active_ignores_required_when_not_required(repo: Path) -> None:
    """Empty non-required extension fields don't block activation."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[ticket.fields.docket]\ndescription = "x"\n',
        encoding="utf-8", newline="\n",
    )
    slug, _ = _make_task(repo, status="draft")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 0, result.output


# --- mark paused --------------------------------------------------------------


def test_mark_paused_from_active(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="active")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "paused", slug])
    assert result.exit_code == 0, result.output
    t = Ticket.read(task_path)
    assert t.status == "paused"
    log = _read_log(repo)
    assert "paused (active → paused)" in log


def test_mark_paused_preserves_step(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="active")
    # Advance to step 2.
    runner = CliRunner()
    runner.invoke(app, ["bump", slug])
    t = Ticket.read(task_path)
    assert t.step == "2 (pr)"
    # Pausing preserves the step.
    result = runner.invoke(app, ["mark", "paused", slug])
    assert result.exit_code == 0, result.output
    t = Ticket.read(task_path)
    assert t.status == "paused"
    assert t.step == "2 (pr)"


def test_mark_paused_from_draft_errors(repo: Path) -> None:
    slug, _ = _make_task(repo, status="draft")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "paused", slug])
    assert result.exit_code == 2


def test_mark_paused_already_paused_errors(repo: Path) -> None:
    slug, _ = _make_task(repo, status="paused")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "paused", slug])
    assert result.exit_code == 2
    assert "already 'paused'" in result.output


# --- mark done ----------------------------------------------------------------


def _unset_selected_webhook(repo: Path) -> None:
    """Keep Slack selected but make its webhook unresolvable.

    `env:UNSET_SLACK_WEBHOOK` resolves to None, which is the shape of a repo
    that selected Slack and forgot to export the variable.
    """
    config_path = repo / "coga.toml"
    config_path.write_text(
        config_path.read_text(encoding="utf-8").replace(
            "env:SLACK_WEBHOOK_URL", "env:UNSET_SLACK_WEBHOOK"
        ),
        encoding="utf-8", newline="\n",
    )


def test_mark_done_preflights_notification_before_mutation(repo: Path) -> None:
    """An ordinary `mark done` refuses a misconfigured live channel up front.

    The outcome posts live with `fatal=False`, so a missing webhook found
    after the write would be reported and dropped. The preflight is the only
    gate that can still refuse, and it must not be reserved for assist paths.
    """
    slug, task_path = _make_task(repo, status="active")
    _unset_selected_webhook(repo)
    before = task_path.read_bytes()

    result = CliRunner().invoke(app, ["mark", "done", slug])

    assert result.exit_code == 1, result.output
    assert "no webhook is configured" in result.output
    assert task_path.read_bytes() == before
    assert "task done" not in _read_log(repo)


def test_mark_canceled_preflights_notification_before_mutation(
    repo: Path,
) -> None:
    slug, task_path = _make_task(repo, status="active")
    _unset_selected_webhook(repo)
    before = task_path.read_bytes()

    result = CliRunner().invoke(
        app, ["mark", "canceled", slug, "--message", "Owner declined"]
    )

    assert result.exit_code == 1, result.output
    assert "no webhook is configured" in result.output
    assert task_path.read_bytes() == before
    assert "canceled" not in _read_log(repo)



def test_mark_done_from_active_clears_step(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="active")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "done", slug])
    assert result.exit_code == 0, result.output
    t = Ticket.read(task_path)
    assert t.status == "done"
    assert t.step is None
    log = _read_log(repo)
    assert "task done" in log


def test_mark_done_from_draft_errors(repo: Path) -> None:
    slug, _ = _make_task(repo, status="draft")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "done", slug])
    assert result.exit_code == 2


def test_mark_done_from_paused_errors(repo: Path) -> None:
    slug, _ = _make_task(repo, status="paused")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "done", slug])
    assert result.exit_code == 2


def test_mark_done_already_done_errors(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="active")
    t = Ticket.read(task_path)
    t.frontmatter["status"] = "done"
    t.write(task_path)
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "done", slug])
    assert result.exit_code == 2
    assert "already 'done'" in result.output


# --- mark canceled ------------------------------------------------------------


@pytest.mark.parametrize(
    "status", ["draft", "active", "blocked", "paused"]
)
def test_mark_canceled_from_every_non_terminal_status(
    repo: Path, status: str
) -> None:
    slug, task_path = _make_task(repo, status=status)

    result = CliRunner().invoke(
        app,
        ["mark", "canceled", slug, "--message", "Decision no longer fits"],
    )

    assert result.exit_code == 0, result.output
    ticket = Ticket.read(task_path)
    assert ticket.status == "canceled"
    assert ticket.step is None
    assert (
        f"canceled ({status} → canceled): Decision no longer fits"
        in _read_log(repo)
    )


def test_mark_canceled_accepts_workflow_less_draft(repo: Path) -> None:
    slug, task_path = _make_task(repo, workflow=None, status="draft")

    result = CliRunner().invoke(
        app, ["mark", "canceled", slug, "--message", "Dream finding declined"]
    )

    assert result.exit_code == 0, result.output
    ticket = Ticket.read(task_path)
    assert ticket.status == "canceled"
    assert ticket.workflow is None
    assert ticket.step is None


def test_mark_canceled_requires_non_empty_reason(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="draft")
    runner = CliRunner()

    missing = runner.invoke(app, ["mark", "canceled", slug])
    blank = runner.invoke(
        app, ["mark", "canceled", slug, "--message", "   "]
    )

    assert missing.exit_code == 2
    assert blank.exit_code == 2
    assert "--message cannot be empty" in blank.output
    assert Ticket.read(task_path).status == "draft"
    assert "→ canceled" not in _read_log(repo)


def test_shared_mark_canceled_requires_reason_before_mutating(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="active")
    cfg = load_config(repo)
    ref = resolve_task(cfg, slug)

    with pytest.raises(CancellationError, match="reason cannot be empty"):
        mark_canceled(
            cfg,
            ref,
            read_ticket(ref),
            actor="human:marc",
            reason="   ",
            slack_text="unused",
        )

    assert Ticket.read(task_path).status == "active"


def test_mark_canceled_validates_before_writing_terminal_state(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="active")
    ticket = Ticket.read(task_path)
    ticket.frontmatter["contexts"] = ["missing/context"]
    ticket.write(task_path)
    before = ticket.render()

    result = CliRunner().invoke(
        app,
        ["mark", "canceled", slug, "--message", "No longer wanted"],
    )

    assert result.exit_code == 2
    assert "missing/context" in result.output
    assert task_path.read_text(encoding="utf-8") == before
    assert Ticket.read(task_path).status == "active"
    assert "No longer wanted" not in _read_log(repo)


@pytest.mark.parametrize("status", ["done", "canceled"])
def test_mark_canceled_rejects_terminal_status(repo: Path, status: str) -> None:
    slug, task_path = _make_task(repo, status=status)

    result = CliRunner().invoke(
        app, ["mark", "canceled", slug, "--message", "No longer wanted"]
    )

    assert result.exit_code == 2
    assert status in result.output
    assert Ticket.read(task_path).status == status


def test_mark_canceled_from_blocked_preserves_historical_blocker(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="blocked")
    append_blocker(task_path, "agent:claude", "Which retry ceiling?")
    before_blackboard = read_blackboard(task_path)

    result = CliRunner().invoke(
        app, ["mark", "canceled", slug, "--message", "Declined by owner"]
    )

    assert result.exit_code == 0, result.output
    assert Ticket.read(task_path).status == "canceled"
    assert read_blackboard(task_path) == before_blackboard
    blockers = open_blockers(task_path)
    assert len(blockers) == 1
    assert blockers[0].reason == "Which retry ceiling?"


def test_mark_active_from_canceled_errors(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="canceled")

    result = CliRunner().invoke(app, ["mark", "active", slug])

    assert result.exit_code == 2
    assert "'canceled'" in result.output
    assert Ticket.read(task_path).status == "canceled"


def test_shared_mark_active_refuses_canceled_ticket(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="canceled")
    cfg = load_config(repo)
    ref = resolve_task(cfg, slug)

    with pytest.raises(CancellationError, match="cannot be reactivated"):
        mark_active(
            cfg,
            ref,
            read_ticket(ref),
            actor="human:marc",
            log_message="must not land",
        )

    assert Ticket.read(task_path).status == "canceled"


# --- --message ----------------------------------------------------------------


def test_mark_active_message_appended(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="draft")
    runner = CliRunner()
    result = runner.invoke(
        app, ["mark", "active", slug, "--message", "kicking off"]
    )
    assert result.exit_code == 0, result.output
    log = _read_log(repo)
    assert "activated (draft → active) — kicking off" in log


def test_mark_paused_message_appended(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="active")
    runner = CliRunner()
    result = runner.invoke(
        app, ["mark", "paused", slug, "--message", "blocked on review"]
    )
    assert result.exit_code == 0, result.output
    log = _read_log(repo)
    assert "paused (active → paused) — blocked on review" in log


def test_mark_done_message_appended(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="active")
    runner = CliRunner()
    result = runner.invoke(
        app, ["mark", "done", slug, "--message", "shipped"]
    )
    assert result.exit_code == 0, result.output
    log = _read_log(repo)
    assert "task done — shipped" in log


def test_mark_rejects_empty_message(repo: Path) -> None:
    slug, _ = _make_task(repo, status="draft")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug, "--message", ""])
    assert result.exit_code == 2


# --- prefix resolution --------------------------------------------------------


def test_mark_resolves_prefix(repo: Path) -> None:
    slug, _ = _make_task(repo, status="draft")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug[:4]])
    assert result.exit_code == 0, result.output


def test_mark_unknown_task_errors(repo: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", "no-such-task-xyz"])
    assert result.exit_code == 2


# --- slack text ---------------------------------------------------------------


def test_mark_active_is_silent(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    slug, _ = _make_task(repo, status="draft")
    posts: list[str] = []

    def _capture(url, json=None, timeout=None):
        posts.append(json["text"])
        class R:
            status_code = 200
            text = "ok"
        return R()

    monkeypatch.setattr("requests.post", _capture)

    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", slug])
    assert result.exit_code == 0, result.output
    assert posts == []


def test_mark_paused_is_silent(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    slug, _ = _make_task(repo, status="active")
    posts: list[str] = []

    def _capture(url, json=None, timeout=None):
        posts.append(json["text"])
        class R:
            status_code = 200
            text = "ok"
        return R()

    monkeypatch.setattr("requests.post", _capture)

    runner = CliRunner()
    result = runner.invoke(app, ["mark", "paused", slug])
    assert result.exit_code == 0, result.output
    assert posts == []


def test_mark_done_slack_text(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    slug, _ = _make_task(repo, status="active")
    posts: list[str] = []

    def _capture(url, json=None, timeout=None):
        posts.append(json["text"])
        class R:
            status_code = 200
            text = "ok"
        return R()

    monkeypatch.setattr("requests.post", _capture)

    runner = CliRunner()
    result = runner.invoke(app, ["mark", "done", slug])
    assert result.exit_code == 0, result.output
    assert any(f"🎉 marc finished *{slug}*" in m for m in posts)


def test_mark_canceled_slack_text_includes_reason(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slug, _ = _make_task(repo, status="active")
    posts: list[str] = []

    def _capture(url, json=None, timeout=None):
        posts.append(json["text"])

        class R:
            status_code = 200
            text = "ok"

        return R()

    monkeypatch.setattr("requests.post", _capture)

    result = CliRunner().invoke(
        app, ["mark", "canceled", slug, "--message", "Owner declined"]
    )

    assert result.exit_code == 0, result.output
    assert any(
        f"🚫 marc canceled *{slug}*" in message
        and "Owner declined" in message
        for message in posts
    )


def test_mark_canceled_on_feature_writes_only_local_evidence(
    git_repo,
) -> None:
    """Cancellation changes the local ticket and audit log."""
    cfg = load_config(git_repo.coga_os)
    ref = create_task(
        cfg=cfg,
        title="Decline this work",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    git_repo.git("add", "coga")
    git_repo.git("commit", "-m", "Seed cancel task")
    git_repo.git("push", "origin", "main")
    git_repo.checkout_branch("feature/cancel")

    # Simulate a peer audit append while cancellation runs locally.
    events = Path(ref["path"]) / "events.log"
    events_rel = events.relative_to(git_repo.root).as_posix()
    local_log = ticket_log_text(Path(ref["path"]))
    git_repo.push_competing_commit(
        events_rel, local_log + "2026-01-01 00:00 rival: unrelated event\n"
    )

    result = CliRunner().invoke(
        app,
        ["mark", "canceled", ref["slug"], "--message", "Owner declined"],
    )

    assert result.exit_code == 0, result.output
    task_rel = (Path(ref["path"]) / "ticket.md").relative_to(git_repo.root).as_posix()
    control_ticket = Ticket.parse(
        git_repo.git("show", f"main:{task_rel}", cwd=git_repo.origin)
    )
    control_log = git_repo.git("show", f"main:{events_rel}", cwd=git_repo.origin)
    assert control_ticket.status == "active"
    assert "Owner declined" not in control_log
    completed = Ticket.read(Path(ref["path"]) / "ticket.md")
    assert completed.status == "canceled" and completed.step is None
    assert "Owner declined" in ticket_log_text(Path(ref["path"]))
    assert "rival: unrelated event" in control_log
    assert git_repo.git("branch", "--show-current").strip() == "feature/cancel"
    # Coga never commits on the feature branch: the live ticket and log stay
    # dirty there by design, and nothing else is touched.
    dirty = {
        line[3:]
        for line in git_repo.git(
            "status", "--short", "--untracked-files=all"
        ).splitlines()
    }
    assert dirty == {task_rel, events_rel}


def _seed_pushed_task(git_repo, cfg, *, title: str, status: str = "active") -> dict:
    """Create a task and land it on the control branch, returning its ref."""
    ref = create_task(
        cfg=cfg,
        title=title,
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status=status,
    )
    rel = (Path(ref["path"]) / "ticket.md").relative_to(git_repo.root).as_posix()
    git_repo.git("add", rel)
    git_repo.git("commit", "-m", f"seed {ref['slug']}")
    git_repo.git("push", "origin", "main")
    return ref


@pytest.mark.parametrize("control_has_notes", [True, False])
def test_activation_synthesis_gate_reads_local_notes(git_repo, control_has_notes):
    """Activation uses the local blackboard even as the remote changes."""
    cfg = load_config(git_repo.coga_os)
    ref = _seed_pushed_task(git_repo, cfg, title="Draft gate", status="draft")
    ticket_path = Path(ref["path"]) / "ticket.md"
    rel = ticket_path.relative_to(git_repo.root).as_posix()
    clean = ticket_path.read_text(encoding="utf-8")
    noted = clean.rstrip("\n") + "\n\n## Ticket authoring notes\n\n- open question\n"
    if not control_has_notes:
        # This checkout's notes reached control, which then synthesized them.
        ticket_path.write_text(noted, encoding="utf-8", newline="\n")
        git_repo.git("commit", "-am", "authoring notes")
        git_repo.git("push", "origin", "main")
    git_repo.checkout_branch("feature/stale-draft")
    git_repo.push_competing_commit(rel, noted if control_has_notes else clean)

    result = CliRunner().invoke(app, ["mark", "active", ref["slug"]])

    control = Ticket.parse(git_repo.git("show", f"main:{rel}", cwd=git_repo.origin))
    assert control.status == "draft"
    if control_has_notes:
        assert result.exit_code == 0, result.output
        assert Ticket.read(ticket_path).status == "active"
    else:
        assert result.exit_code != 0, result.output
        assert "Ticket authoring notes" in result.output
        assert Ticket.read(ticket_path).status == "draft"


# --- main-agent selection timing (the approved activation-time contract) -------


def _add_codex(repo: Path, *, first: bool = False) -> None:
    """Declare a second agent, optionally ahead of claude in declaration order.

    `Config.default_agent()` is the first agent declared in the effective merged
    configuration, so `first=True` is how a test reorders the default.
    """
    toml = repo / "coga.toml"
    codex = '[agents.codex]\ncli = "codex"\nfile = "AGENTS.md"\n'
    text = toml.read_text(encoding="utf-8")
    if first:
        text = text.replace("[agents.claude]", codex + "[agents.claude]", 1)
    else:
        text = text + "\n" + codex
    toml.write_text(text, encoding="utf-8", newline="\n")


def test_activation_selects_and_freezes_the_default_main_agent(repo: Path) -> None:
    """A draft defers the choice; activation makes it and every later step keeps it."""
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Work",
        workflow_name="code",
        contexts=[],
        owner="marc",
        status="draft",
    )
    slug, path = created["slug"], created["path"] / "ticket.md"
    assert "agent" not in Ticket.read(path).frontmatter

    assert CliRunner().invoke(app, ["mark", "active", slug]).exit_code == 0
    assert Ticket.read(path).agent == "claude"

    # Reordering the defaults afterwards changes only *future* activations.
    _add_codex(repo, first=True)
    assert load_config(repo).default_agent().name == "codex"
    runner = CliRunner()
    paused = runner.invoke(app, ["mark", "paused", slug, "--message", "hold"])
    assert paused.exit_code == 0, paused.output
    assert Ticket.read(path).agent == "claude"
    assert runner.invoke(app, ["mark", "active", slug]).exit_code == 0
    assert Ticket.read(path).agent == "claude"


@pytest.mark.parametrize("source", ["coga.toml", "coga.local.toml"])
def test_activation_stamps_the_default_agent_key_over_declaration_order(
    repo: Path, source: str
) -> None:
    """`default_agent` in either file moves the default with no table reorder."""
    _add_codex(repo)
    config_file = repo / source
    config_file.write_text('default_agent = "codex"\n' + config_file.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    cfg = load_config(repo)
    assert list(cfg.agents) == ["claude", "codex"]
    created = create_task(
        cfg=cfg,
        title="Work",
        workflow_name="code",
        contexts=[],
        owner="marc",
        status="draft",
    )
    assert CliRunner().invoke(app, ["mark", "active", created["slug"]]).exit_code == 0
    assert Ticket.read(created["path"] / "ticket.md").agent == "codex"


def test_activation_keeps_an_explicit_choice(repo: Path) -> None:
    _add_codex(repo)
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Work",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="codex",
        status="draft",
    )
    assert CliRunner().invoke(app, ["mark", "active", created["slug"]]).exit_code == 0
    assert Ticket.read(created["path"] / "ticket.md").agent == "codex"


def test_activation_refuses_when_the_selected_agent_is_unconfigured(
    repo: Path,
) -> None:
    """Removing a selected agent is an error to fix, not a substitution."""
    _add_codex(repo)
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Work",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="codex",
        status="draft",
    )
    before = (Path(created["path"]) / "ticket.md").read_bytes()
    toml = repo / "coga.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        '\n[agents.codex]\ncli = "codex"\nfile = "AGENTS.md"\n', ""
    ), encoding="utf-8", newline="\n")

    result = CliRunner().invoke(app, ["mark", "active", created["slug"]])

    assert result.exit_code != 0
    assert "not a configured agent type" in result.output
    # A failed preparation writes nothing — not the status, not a new agent.
    assert (Path(created["path"]) / "ticket.md").read_bytes() == before


def test_a_failed_activation_does_not_write_a_newly_chosen_agent(
    repo: Path,
) -> None:
    """Selection commits only with the successful transition."""
    _write(
        repo / "coga.toml",
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[ticket.fields.tier]\ndescription = "Priority tier"\nrequired = true\n',
    )
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Work",
        workflow_name="code",
        contexts=[],
        owner="marc",
        status="draft",
    )
    before = (Path(created["path"]) / "ticket.md").read_bytes()

    result = CliRunner().invoke(app, ["mark", "active", created["slug"]])

    assert result.exit_code != 0
    assert "tier" in result.output
    assert (Path(created["path"]) / "ticket.md").read_bytes() == before
    assert "agent" not in Ticket.read(created["path"] / "ticket.md").frontmatter


def test_main_peer_main_rotation_is_stable(repo: Path) -> None:
    """With unchanged config, main A -> peer B -> main A."""
    _add_codex(repo)
    _write(
        repo / "workflows" / "peer.md",
        """
        ---
        name: peer
        steps:
          - name: build
            assignee: agent
          - name: review
            assignee: other-agent
          - name: finish
            assignee: agent
        ---

        ## build
        Build it.

        ## review
        Review it.

        ## finish
        Finish it.
        """,
    )
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Work",
        workflow_name="peer",
        contexts=[],
        owner="marc",
        status="active",
    )
    slug = created["slug"]
    runner = CliRunner()
    # Creating live makes the same choice activation would.
    assert Ticket.read(created["path"] / "ticket.md").agent == "claude"

    assert derived_operator(repo, slug) == "claude"
    assert runner.invoke(app, ["bump", slug]).exit_code == 0
    assert derived_operator(repo, slug) == "codex"
    assert runner.invoke(app, ["bump", slug]).exit_code == 0
    assert derived_operator(repo, slug) == "claude"


def test_a_peer_config_edit_reroutes_the_next_peer_step(repo: Path) -> None:
    """Peers stay live configuration, never frozen ticket metadata."""
    _add_codex(repo)
    toml = repo / "coga.toml"
    # Three agents, so the peer must be declared explicitly. Point claude at
    # codex before creating the ticket, so its `other-agent` step resolves.
    toml.write_text(
        toml.read_text(encoding="utf-8").replace(
            '[agents.claude]\ncli = "claude"',
            '[agents.claude]\npeer = "codex"\ncli = "claude"',
        )
        + '\n[agents.reviewer]\ncli = "reviewer"\nfile = "AGENTS.md"\n',
        encoding="utf-8", newline="\n",
    )
    _write(
        repo / "workflows" / "peer.md",
        """
        ---
        name: peer
        steps:
          - name: build
            assignee: agent
          - name: review
            assignee: other-agent
        ---

        ## build
        Build it.

        ## review
        Review it.
        """,
    )
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Work",
        workflow_name="peer",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    slug = created["slug"]
    assert CliRunner().invoke(app, ["bump", slug]).exit_code == 0
    assert derived_operator(repo, slug) == "codex"

    # Re-point the peer: the *same* frozen ticket now reviews with reviewer.
    toml.write_text(toml.read_text(encoding="utf-8").replace('peer = "codex"', 'peer = "reviewer"'), encoding="utf-8", newline="\n")
    assert derived_operator(repo, slug) == "reviewer"
    assert "assignee" not in Ticket.read(created["path"] / "ticket.md").frontmatter


def test_no_transition_restores_removed_metadata(repo: Path) -> None:
    """No writer reintroduces the removed keys across a ticket's whole life."""
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Work",
        workflow_name="code",
        contexts=[],
        owner="marc",
        status="draft",
    )
    slug, path = created["slug"], Path(created["path"]) / "ticket.md"
    removed = ("slug", "human", "assignee", "watchers", "script")

    def assert_clean(after: str) -> None:
        frontmatter = Ticket.read(path).frontmatter
        for key in removed:
            assert key not in frontmatter, f"{key!r} came back after {after}"

    runner = CliRunner()
    assert_clean("create")
    assert runner.invoke(app, ["mark", "active", slug]).exit_code == 0
    assert_clean("mark active")

    for label, command in (
        ("bump", ["bump", slug]),
        ("block", ["block", "--task", slug, "--reason", "which ceiling?"]),
    ):
        result = runner.invoke(app, command)
        assert result.exit_code == 0, f"{label}: {result.output}"
        assert_clean(label)

    answered = command_cli(["unblock", slug, "--answer", "the default one"])
    assert answered.returncode == 0, answered.stderr
    assert_clean("unblock")
    for label, command in (
        ("mark paused", ["mark", "paused", slug, "--message", "hold"]),
        ("mark active again", ["mark", "active", slug]),
        ("mark done", ["mark", "done", slug]),
    ):
        result = runner.invoke(app, command)
        assert result.exit_code == 0, f"{label}: {result.output}"
        assert_clean(label)
    assert Ticket.read(path).status == "done"
