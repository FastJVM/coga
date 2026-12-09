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
from conftest import derived_operator, event_log_text, hold_by_agent, ticket_log_text
from coga.cli import app
from coga.config import load_config
from coga.create import create_task
from coga.mark import (
    CancellationError,
    mark_canceled,
)
from coga.taskfile import read_blackboard
from coga.tasks import read_ticket, resolve_task
from coga.ticket import Ticket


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


def _make_task(repo: Path, *, workflow: str | None = "code", status: str = "active") -> tuple[str, Path]:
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


def test_mark_active_and_paused_are_gone(repo: Path) -> None:
    """There is no activation command and no `paused` status to set."""
    slug, task_path = _make_task(repo)
    before = task_path.read_bytes()
    for verb in ("active", "paused"):
        result = CliRunner().invoke(app, ["mark", verb, slug])
        assert result.exit_code != 0
    assert task_path.read_bytes() == before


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
    "status", ["active", "blocked"]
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


def test_mark_canceled_accepts_workflow_less_stub(repo: Path) -> None:
    slug, task_path = _make_task(repo, workflow=None, status="active")

    result = CliRunner().invoke(
        app, ["mark", "canceled", slug, "--message", "Dream finding declined"]
    )

    assert result.exit_code == 0, result.output
    ticket = Ticket.read(task_path)
    assert ticket.status == "canceled"
    assert ticket.workflow is None
    assert ticket.step is None


def test_mark_canceled_requires_non_empty_reason(repo: Path) -> None:
    slug, task_path = _make_task(repo, status="active")
    runner = CliRunner()

    missing = runner.invoke(app, ["mark", "canceled", slug])
    blank = runner.invoke(
        app, ["mark", "canceled", slug, "--message", "   "]
    )

    assert missing.exit_code == 2
    assert blank.exit_code == 2
    assert "--message cannot be empty" in blank.output
    assert Ticket.read(task_path).status == "active"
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


# --- --message ----------------------------------------------------------------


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
    slug, _ = _make_task(repo, status="active")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "done", slug, "--message", ""])
    assert result.exit_code == 2


# --- prefix resolution --------------------------------------------------------


def test_mark_resolves_prefix(repo: Path) -> None:
    slug, _ = _make_task(repo, status="active")
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "done", slug[:4]])
    assert result.exit_code == 0, result.output


def test_mark_unknown_task_errors(repo: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["mark", "active", "no-such-task-xyz"])
    assert result.exit_code == 2


# --- slack text ---------------------------------------------------------------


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


# --- main-agent stability across a ticket's steps -----------------------------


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
    # Creating with a workflow seeds a step, so it selects the main agent.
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
        status="active",
    )
    slug, path = created["slug"], Path(created["path"]) / "ticket.md"
    removed = ("slug", "human", "assignee", "watchers", "script")

    def assert_clean(after: str) -> None:
        frontmatter = Ticket.read(path).frontmatter
        for key in removed:
            assert key not in frontmatter, f"{key!r} came back after {after}"

    runner = CliRunner()
    assert_clean("create")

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
        ("mark done", ["mark", "done", slug]),
    ):
        result = runner.invoke(app, command)
        assert result.exit_code == 0, f"{label}: {result.output}"
        assert_clean(label)
    assert Ticket.read(path).status == "done"
