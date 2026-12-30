from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path
from textwrap import dedent

import pytest


from conftest import append_test_usage, event_log_text, hold_by_agent, hold_by_owner, ticket_log_text, windows_skip
import typer
from coga.cli import app as cli_app
from packaged.megalaunch import megalaunch

# Exercise the policy parser directly; alias subprocess coverage lives in
# test_launch_script and test_cli.
app = typer.Typer()
app.command()(megalaunch)
@app.callback()
def _queue_group() -> None:
    pass

from coga.launch import AgentSessionResult, spawn_agent_session
from coga.compose import compose_prompt
from coga.config import load_config
from coga.create import create_task
from packaged.megalaunch import (
    render_run_summary,
    run_megalaunch,
    trim_megalaunch_blackboard_text,
)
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
        [git]
        enabled = false
        [notification.slack]
        webhook = "env:SLACK_WEBHOOK_URL"
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        [agents.codex]
        cli = "codex"
        file = "AGENTS.md"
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
        Review the code.
        """,
    )
    monkeypatch.chdir(company)
    # The engine refuses to run without a TTY (it spawns interactive REPLs);
    # pytest has none, so stub the check for the launch-path tests.
    monkeypatch.setattr(
        "coga.launch.interactive_stdio_has_tty", lambda: True
    )
    return company


def test_megalaunch_help_describes_drain_order() -> None:
    from typer.testing import CliRunner

    result = CliRunner().invoke(app, ["megalaunch", "--help"])
    help_text = " ".join(result.output.split())

    assert result.exit_code == 0, result.output
    assert "oldest-first" in help_text
    assert "naming convention" in help_text
    assert "until a pass launches nothing" in help_text
    assert "--max-tasks" not in help_text and "--stop-by" not in help_text
    assert all(prefix in help_text for prefix in ("1-", "2-", "3-"))


def test_drain_order_follows_created_without_a_log(repo: Path) -> None:
    """Queue order needs no `coga/log.md`: `created:` orders, blocks kept."""
    from packaged.megalaunch import _tasks_in_service_order
    from coga.paths import log_path

    def ticket(rel: str, created: str | None) -> None:
        stamp = f"created: {created}\n" if created else ""
        _write(
            repo / "tasks" / rel / "ticket.md",
            "---\ntitle: X\nstatus: active\nowner: marc\n"
            f"{stamp}agent: claude\nworkflow: null\n---\n\n## Description\n",
        )

    ticket("late", "2026-06-05 10:00")
    ticket("early", "2026-06-01 10:00")
    ticket("v2/2-migrate", "2026-06-02 10:00")
    ticket("v2/1-schema", "2026-06-04 10:00")
    ticket("undated", None)
    cfg = load_config(repo)
    if log_path(cfg).exists():
        log_path(cfg).unlink()

    assert [ref.id_slug for ref in _tasks_in_service_order(cfg)] == [
        "early",
        "v2/1-schema",
        "v2/2-migrate",
        "late",
        "undated",
    ]


def _no_spawn(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("megalaunch launched work control had already moved on")

    monkeypatch.setattr("coga.launch.spawn_agent_session", refuse)
    monkeypatch.setattr("coga.launch.shutil.which", lambda name, **kwargs: f"/usr/bin/{name}")
    monkeypatch.setattr("packaged.megalaunch.notification.post", lambda cfg, msg: None)
    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: True)


_UNSIGNALLED = "but the supervisor saw no done signal"


def test_megalaunch_unknown_directory_fails_loud(repo: Path) -> None:
    """A directory that doesn't exist under tasks/ raises, never sweeps nothing silently."""
    from coga.tasks import UnknownDirectoryError

    cfg = load_config(repo)

    with pytest.raises(UnknownDirectoryError):
        run_megalaunch(cfg, directory="nope")


def test_unknown_directory_in_a_dirty_checkout_reports_only_itself(
    git_repo, monkeypatch: pytest.MonkeyPatch, capsys,
) -> None:
    from coga.tasks import UnknownDirectoryError

    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: True)
    (git_repo.root / "notes.py").write_text("x = 1\n", encoding="utf-8")

    with pytest.raises(UnknownDirectoryError):
        run_megalaunch(load_config(git_repo.coga_os), directory="nope")

    assert "could not return" not in capsys.readouterr().err


def test_megalaunch_requires_tty(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Headless runs fail loud — the interactive REPLs need a real terminal."""
    from packaged.megalaunch import MegalaunchError

    monkeypatch.setattr(
        "coga.launch.interactive_stdio_has_tty", lambda: False
    )
    cfg = load_config(repo)

    with pytest.raises(MegalaunchError, match="TTY"):
        run_megalaunch(cfg)


def test_megalaunch_skips_open_blocker(repo: Path) -> None:
    from typer.testing import CliRunner

    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title="Blocked",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    result = CliRunner().invoke(
        cli_app,
        ["block", "--task", ref["slug"], "--reason", "need owner answer"],
    )
    assert result.exit_code == 0, result.output

    run = run_megalaunch(cfg)

    assert run.counts["launched"] == 0
    assert run.counts["skipped-unresolved-blocker"] == 1
    assert "need owner answer" in run.results[0].detail


@pytest.mark.parametrize("remaining", ["active", "done", "canceled", "human"])
def test_megalaunch_drain_resolves_only_satisfied_blockers(
    repo: Path, monkeypatch: pytest.MonkeyPatch, remaining: str
) -> None:
    """Each dependency gets its own answer; unfinished and human asks survive."""
    from coga.blackboard import append_blocker, open_blockers, read_blockers

    cfg = load_config(repo)
    dependencies = []
    for title, status in (("A dependency", "done"), ("C dependency", remaining)):
        dependency = create_task(
            cfg=cfg,
            title=title,
            workflow_name="code",
            contexts=[],
            owner="lea",
            agent="claude",
            status="active",
            description="Do the work.",
        )
        ticket = Ticket.read(dependency["path"] / "ticket.md")
        ticket.frontmatter["status"] = status if status != "human" else "active"
        if status in {"done", "canceled"}:
            ticket.frontmatter.pop("step", None)
        ticket.write(dependency["path"] / "ticket.md")
        dependencies.append(dependency)
    blocked = create_task(
        cfg=cfg,
        title="B dependent",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    reasons = [
        f"Depends on {dependencies[0]['slug']}: need its result",
        "Which region should we use?" if remaining == "human"
        else f"Depends on {dependencies[1]['slug']}: need its result",
    ]
    for reason in reasons:
        append_blocker(Path(blocked["path"]) / "ticket.md", actor="claude", reason=reason)
    ticket = Ticket.read(blocked["path"] / "ticket.md")
    ticket.frontmatter["status"] = "blocked"
    ticket.write(blocked["path"] / "ticket.md")
    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg)

    blockers = read_blockers(Path(blocked["path"]) / "ticket.md")
    assert [blocker.resolved for blocker in blockers] == [True, remaining == "done"]
    assert dependencies[0]["slug"] in (blockers[0].answer or "")
    if remaining == "done":
        assert dependencies[1]["slug"] in (blockers[1].answer or "")
        assert launched == [blocked["slug"]]
        assert Ticket.read(blocked["path"] / "ticket.md").status == "done"
        assert run.counts["drained"] == 1
    else:
        assert blockers[1].answer is None
        assert [blocker.reason for blocker in open_blockers(Path(blocked["path"]) / "ticket.md")] == reasons[1:]
        assert launched == []
        assert Ticket.read(blocked["path"] / "ticket.md").status == "blocked"
        assert run.results[0].outcome == "skipped-unresolved-blocker"


@pytest.mark.parametrize("partial", [False, True])
def test_megalaunch_drain_skips_an_old_exit_failure_before_answering_asks(
    repo: Path, monkeypatch: pytest.MonkeyPatch, partial: bool,
) -> None:
    from coga.blackboard import append_blocker, open_blockers, update_blackboard
    from coga.step_scripts import record_exit_failure

    cfg = load_config(repo)
    dependency, blocked = (
        create_task(
            cfg=cfg, title=title, workflow_name="code", contexts=[], owner="marc",
            agent="claude", status="active", description="Do the work.",
        )
        for title in ("A dependency", "B dependent")
    )
    path = Path(blocked["path"]) / "ticket.md"
    append_blocker(path, actor="claude", reason=f"Depends on {dependency['slug']}")
    if partial:
        append_blocker(path, actor="claude", reason="Which region should we use?")
    ticket = Ticket.read(path)
    ticket.frontmatter["status"] = "blocked"
    ticket.write(path)
    update_blackboard(path, lambda region: record_exit_failure(region, "old failure", "Sync."))
    before = path.read_bytes()
    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg)

    assert launched == [dependency["slug"]]
    row = next(r for r in run.results if r.slug == blocked["slug"])
    assert row.outcome == "skipped-exit-failure" and "old failure" in row.detail
    assert run.counts["failed"] == 0
    assert path.read_bytes() == before
    assert len(open_blockers(path)) == (2 if partial else 1)


def test_megalaunch_drain_keeps_ask_open_when_preparation_refuses(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A drained ticket that cannot be prepared keeps its ask and stays reportable."""
    from coga.blackboard import append_blocker, open_blockers
    from packaged.blocker_reminders import scan_blocker_reminders

    cfg = load_config(repo)
    blocked = create_task(
        cfg=cfg,
        title="Blocked first",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    dependency = create_task(
        cfg=cfg,
        title="Dependency",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    append_blocker(
        Path(blocked["path"]) / "ticket.md",
        actor="claude",
        reason=f"Waiting for {dependency['slug']} to land",
    )
    ticket = Ticket.read(blocked["path"] / "ticket.md")
    ticket.frontmatter["status"] = "blocked"
    # No `workflow:` — preparation refuses, so the drain must not resolve.
    ticket.frontmatter.pop("workflow", None)
    ticket.frontmatter.pop("step", None)
    ticket.write(blocked["path"] / "ticket.md")

    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg)

    assert launched == [dependency["slug"]]
    assert run.counts["drained"] == 1
    assert run.counts["skipped-unlaunchable"] == 1
    blocked_result = next(result for result in run.results if result.slug == blocked["slug"])
    assert blocked_result.outcome == "skipped-unlaunchable"
    assert blocked_result.drained is True
    assert "no workflow" in blocked_result.detail

    # The ask survives the failed drain: still blocked, still open, still the
    # actionable state `coga unblock` and the blocker reminders work from.
    after = Ticket.read(blocked["path"] / "ticket.md")
    assert after.status == "blocked"
    still_open = open_blockers(Path(blocked["path"]) / "ticket.md")
    assert [b.reason for b in still_open] == [
        f"Waiting for {dependency['slug']} to land"
    ]
    reminded = [r.slug for r in scan_blocker_reminders(cfg)]
    assert reminded == [blocked["slug"]]


def test_megalaunch_dependency_drain_reaches_fixed_point(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A drain launch can satisfy an earlier blocked ticket on the next pass."""
    from coga.blackboard import append_blocker

    cfg = load_config(repo)
    last = create_task(
        cfg=cfg,
        title="Last",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    middle = create_task(
        cfg=cfg,
        title="Middle",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    first = create_task(
        cfg=cfg,
        title="First",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    for ref, dependency in ((last, middle), (middle, first)):
        append_blocker(
            Path(ref["path"]) / "ticket.md",
            actor="claude",
            reason=f"Waiting for {dependency['slug']}",
        )
        ticket = Ticket.read(ref["path"] / "ticket.md")
        ticket.frontmatter["status"] = "blocked"
        ticket.write(ref["path"] / "ticket.md")

    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg)

    assert launched == [first["slug"], middle["slug"], last["slug"]]
    assert run.counts["drained"] == 2
    assert run.counts["completed"] == 3
    assert len({result.slug for result in run.results}) == 3


def test_megalaunch_drain_normalizes_trailing_slash_directory_scope(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The drain uses the same normalized directory scope as the main sweep."""
    from coga.blackboard import append_blocker

    cfg = load_config(repo)
    dependency = create_task(
        cfg=cfg,
        title="Dependency",
        directory="marketing",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    dependency_ticket = Ticket.read(dependency["path"] / "ticket.md")
    dependency_ticket.frontmatter["status"] = "done"
    dependency_ticket.frontmatter.pop("step", None)
    dependency_ticket.write(dependency["path"] / "ticket.md")
    blocked = create_task(
        cfg=cfg,
        title="Blocked",
        directory="marketing",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    append_blocker(
        Path(blocked["path"]) / "ticket.md",
        actor="claude",
        reason=f"Waiting for {dependency['slug']}",
    )
    ticket = Ticket.read(blocked["path"] / "ticket.md")
    ticket.frontmatter["status"] = "blocked"
    ticket.write(blocked["path"] / "ticket.md")
    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg, directory="marketing/")

    assert launched == [blocked["slug"]]
    assert run.counts["drained"] == 1
    assert Ticket.read(blocked["path"] / "ticket.md").status == "done"


def test_megalaunch_explicit_selection_does_not_expand_into_dependency_drain(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Completing a pick never launches an unpicked blocked ticket."""
    from coga.blackboard import append_blocker, open_blockers

    cfg = load_config(repo)
    blocked = create_task(
        cfg=cfg,
        title="Unpicked blocked",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    dependency = create_task(
        cfg=cfg,
        title="Picked dependency",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    append_blocker(
        Path(blocked["path"]) / "ticket.md",
        actor="claude",
        reason=f"Waiting for {dependency['slug']}",
    )
    ticket = Ticket.read(blocked["path"] / "ticket.md")
    ticket.frontmatter["status"] = "blocked"
    ticket.write(blocked["path"] / "ticket.md")
    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg, selection=[dependency["slug"]])

    assert launched == [dependency["slug"]]
    assert run.counts["drained"] == 0
    assert Ticket.read(blocked["path"] / "ticket.md").status == "blocked"
    assert len(open_blockers(Path(blocked["path"]) / "ticket.md")) == 1


def test_trim_megalaunch_blackboard_replaces_old_summaries() -> None:
    text = """## Blockers

- [ ] [2026-06-29 10:00] [agent:claude] id=b1 Need answer

## Megalaunch Run Summary

old

## Decisions

Keep this.

## Megalaunch Run Summary

older
"""

    trimmed = trim_megalaunch_blackboard_text(text, "new summary\n")

    assert trimmed.count("## Megalaunch Run Summary") == 1
    assert "new summary" in trimmed
    assert "old" not in trimmed
    assert "older" not in trimmed
    assert "Need answer" in trimmed
    assert "Keep this." in trimmed


# --- explicit selection (picker / slug list) --------------------


def _done_on_spawn(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Stub spawn that marks each launched ticket done; returns launch order."""
    monkeypatch.setattr("coga.launch.shutil.which", lambda name, **kwargs: f"/usr/bin/{name}")
    launched: list[str] = []

    def fake_spawn(cfg, ref_obj, ticket, agent, **kwargs):  # type: ignore[no-untyped-def]
        launched.append(ref_obj.id_slug)
        updated = Ticket.read(ref_obj.ticket_path)
        updated.frontmatter["status"] = "done"
        updated.frontmatter.pop("step", None)
        updated.write(ref_obj.ticket_path)
        return AgentSessionResult(0, "natural")

    monkeypatch.setattr("coga.launch.spawn_agent_session", fake_spawn)
    return launched


def test_megalaunch_selection_reports_unlaunchable_picks(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A named task that can't launch is reported, never silently dropped."""
    cfg = load_config(repo)
    done = create_task(
        cfg=cfg,
        title="Already finished",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    ticket = Ticket.read(done["path"] / "ticket.md")
    ticket.frontmatter["status"] = "done"
    ticket.frontmatter.pop("step", None)
    ticket.write(done["path"] / "ticket.md")
    canceled = create_task(
        cfg=cfg,
        title="Intentionally declined",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="canceled",
        description="Do the work.",
    )
    workflowless = create_task(
        cfg=cfg,
        title="Shapeless stub",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    ticket = Ticket.read(workflowless["path"] / "ticket.md")
    ticket.frontmatter["workflow"] = None
    ticket.frontmatter.pop("step", None)
    ticket.write(workflowless["path"] / "ticket.md")
    undescribed = _ticket(cfg, "Undescribed stub")
    _undescribed(Path(undescribed["path"]))

    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(
        cfg,
        selection=[
            done["slug"], canceled["slug"], workflowless["slug"],
            undescribed["slug"],
        ],
    )

    assert launched == []
    assert run.counts["skipped-unlaunchable"] == 4
    outcomes = {result.slug: result.detail for result in run.results}
    assert outcomes[done["slug"]] == "status is done"
    assert outcomes[canceled["slug"]] == "status is canceled"
    assert "no workflow" in outcomes[workflowless["slug"]]
    assert "its `## Description` is empty" in outcomes[undescribed["slug"]]


def test_megalaunch_selection_launches_other_owners_ticket(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Explicitly picking someone else's ticket is the deliberate act of
    starting it — the sweep-only owner filter does not apply."""
    cfg = load_config(repo)
    foreign = create_task(
        cfg=cfg,
        title="Someone else's",
        workflow_name="code",
        contexts=[],
        owner="lea",
        agent="claude",
        status="active",
        description="Do the work.",
    )

    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg, selection=[foreign["slug"]])

    assert launched == [foreign["slug"]]
    assert run.counts["completed"] == 1


def _ticket(cfg, title: str, **overrides) -> dict:
    """A launchable `code` ticket; `overrides` edit its frontmatter after create."""
    created = create_task(
        cfg=cfg,
        title=title,
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    if overrides:
        ticket = Ticket.read(created["path"] / "ticket.md")
        for key, value in overrides.items():
            if value is None:
                ticket.frontmatter.pop(key, None)
            else:
                ticket.frontmatter[key] = value
        ticket.write(created["path"] / "ticket.md")
    return created


def _undescribed(task_dir: Path) -> None:
    """Empty the ticket's `## Description`, leaving a stub launch refuses."""
    path = task_dir / "ticket.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace("Do the work.\n", "", 1),
        encoding="utf-8", newline="\n",
    )


def test_megalaunch_selection_prepares_bare_ref_pick(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A picked ticket with a bare `workflow:` ref is prepared inline, like
    `coga launch`: frozen, step 1 seeded, one log line, then it runs."""
    cfg = load_config(repo)
    pick = _ticket(cfg, "Bare pick", workflow="code", step=None)
    seen: list[tuple[str, object, object]] = []
    import packaged.megalaunch as megalaunch_module

    launched = _done_on_spawn(monkeypatch)
    real_spawn = megalaunch_module.launch.spawn_agent_session

    def spy(cfg_, ref_obj, ticket, agent, **kwargs):  # type: ignore[no-untyped-def]
        on_disk = Ticket.read(ref_obj.ticket_path)
        seen.append((on_disk.status, on_disk.step, on_disk.workflow))
        return real_spawn(cfg_, ref_obj, ticket, agent, **kwargs)

    monkeypatch.setattr("coga.launch.spawn_agent_session", spy)

    run = run_megalaunch(cfg, selection=[pick["slug"]])

    assert launched == [pick["slug"]]
    assert run.counts["completed"] == 1
    status, step, workflow = seen[0]
    assert status == "active" and step == "1 (implement)"
    assert isinstance(workflow, dict) and workflow["name"] == "code"
    lines = [
        line for line in ticket_log_text(pick["path"]).splitlines()
        if f"[{pick['slug']}]" in line
    ]
    assert sum(
        "prepared for launch (workflow code frozen, step 1 (implement), "
        "agent claude)" in line and "[megalaunch]" in line and "via coga megalaunch" not in line
        for line in lines
    ) == 1
    assert not any("started (" in line for line in lines)


@pytest.mark.parametrize("bare_workflow", [False, True])
def test_megalaunch_selection_blocked_pick_keeps_status_and_ask(
    repo: Path, monkeypatch: pytest.MonkeyPatch, bare_workflow: bool
) -> None:
    """An explicit blocked pick with a real ask resumes as `blocked`: the check
    phase's preparation never flips it, and the ask reaches the session open."""
    from coga.blackboard import append_blocker, open_blockers

    cfg = load_config(repo)
    pick = _ticket(cfg, "Blocked pick")
    if bare_workflow:
        _unprepare(pick["path"])
    append_blocker(
        Path(pick["path"]) / "ticket.md", actor="claude",
        reason="Which region should we use?",
    )
    ticket = Ticket.read(pick["path"] / "ticket.md")
    ticket.frontmatter["status"] = "blocked"
    ticket.write(pick["path"] / "ticket.md")
    seen: list[tuple[str, list[str]]] = []

    def fake_spawn(cfg_, ref_obj, ticket, agent, **kwargs):  # type: ignore[no-untyped-def]
        seen.append((
            Ticket.read(ref_obj.ticket_path).status,
            [b.reason for b in open_blockers(ref_obj.ticket_path)],
        ))

        return AgentSessionResult(0, "natural")

    monkeypatch.setattr("coga.launch.shutil.which", lambda name, **kwargs: f"/usr/bin/{name}")
    monkeypatch.setattr("coga.launch.spawn_agent_session", fake_spawn)

    run_megalaunch(cfg, selection=[pick["slug"]])

    assert seen == [("blocked", ["Which region should we use?"])]
    after = Ticket.read(pick["path"] / "ticket.md")
    assert after.status == "blocked"
    assert after.step == "1 (implement)"
    assert [b.reason for b in open_blockers(Path(pick["path"]) / "ticket.md")] == [
        "Which region should we use?"
    ]


def test_megalaunch_sweep_leaves_an_owner_first_bare_ref_untouched(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = load_config(repo)
    _write(repo / "workflows" / "approve.md", """
        ---
        name: approve
        steps:
          - name: approve
            assignee: owner
        ---
        ## approve
        Approve the work.
    """)
    handoff = _ticket(cfg, "Aaa handoff", workflow="approve", step=None)
    ready = _ticket(cfg, "Bbb ready")
    handoff_path = handoff["path"] / "ticket.md"
    before = handoff_path.read_bytes()
    spawned = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg, agent_override="codex")

    assert [(row.slug, row.outcome) for row in run.results] == [
        (handoff["slug"], "skipped-human-gate"), (ready["slug"], "completed"),
    ]
    assert spawned == [ready["slug"]]
    assert handoff_path.read_bytes() == before


def test_megalaunch_sweep_silently_skips_stubs(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bare sweep passes over stubs without a result row; ready work runs."""
    cfg = load_config(repo)
    workflowless = _ticket(cfg, "Aaa no workflow", workflow=None, step=None)
    undescribed = _ticket(cfg, "Bbb no description")
    _undescribed(Path(undescribed["path"]))
    ready = _ticket(cfg, "Ccc ready")
    before = {
        task["slug"]: (Path(task["path"]) / "ticket.md").read_bytes()
        for task in (workflowless, undescribed)
    }
    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg)

    assert launched == [ready["slug"]]
    assert [result.slug for result in run.results] == [ready["slug"]]
    assert run.counts["skipped-unlaunchable"] == 0
    for task in (workflowless, undescribed):
        assert (Path(task["path"]) / "ticket.md").read_bytes() == before[task["slug"]]


def test_megalaunch_selection_does_not_prepare_pick_refused_by_preflight(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pick the launch preflights refuse is never written as prepared.

    The refusal lands before the preparation write, so the ticket keeps its
    bytes and gets no `prepared for launch` line — and one bad pick does not
    end the sweep.
    """
    cfg = load_config(repo)
    # Mapping-form `secrets:` is malformed — `build_launch_env` refuses it.
    refused = _ticket(
        cfg, "Bad secrets pick", workflow="code", step=None,
        secrets={"stripe_key": "env:STRIPE_SECRET_KEY"},
    )
    healthy = _ticket(cfg, "Good pick", workflow="code", step=None)
    before = (Path(refused["path"]) / "ticket.md").read_bytes()

    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg, selection=[refused["slug"], healthy["slug"]])

    result = next(r for r in run.results if r.slug == refused["slug"])
    assert result.outcome == "failed"
    assert "secrets" in result.detail
    assert result.launched is False
    assert (Path(refused["path"]) / "ticket.md").read_bytes() == before
    assert _log_lines_for(cfg, refused["slug"], "prepared for launch") == []
    assert launched == [healthy["slug"]]
    assert len(_log_lines_for(cfg, healthy["slug"], "prepared for launch")) == 1


def test_megalaunch_selection_does_not_prepare_pick_without_agent_cli(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The missing-CLI refusal is upstream of the preparation write too."""
    cfg = load_config(repo)
    pick = _ticket(cfg, "No CLI pick", workflow="code", step=None)
    before = (Path(pick["path"]) / "ticket.md").read_bytes()
    monkeypatch.setattr("coga.launch.shutil.which", lambda name: None)

    run = run_megalaunch(cfg, selection=[pick["slug"]])

    result = next(r for r in run.results if r.slug == pick["slug"])
    assert result.outcome == "failed"
    assert "claude" in result.detail
    assert "Set `cli` in [agents.claude] in coga.toml" in result.detail
    assert "PATH" not in result.detail
    assert (Path(pick["path"]) / "ticket.md").read_bytes() == before
    assert _log_lines_for(cfg, pick["slug"], "prepared for launch") == []


def test_megalaunch_selection_leaves_picks_after_a_stop_unprepared(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run that stops never prepares the later picks: nothing on disk
    claims work began on a session that never started."""
    import packaged.megalaunch as command

    cfg = load_config(repo)
    first = _ticket(cfg, "Aaa reached pick", workflow="code", step=None)
    second = _ticket(cfg, "Bbb unreached pick", workflow="code", step=None)
    before = (Path(second["path"]) / "ticket.md").read_bytes()
    launched = _done_on_spawn(monkeypatch)
    monkeypatch.setattr(command, "_settle", lambda cfg, result: command.replace(
        result, outcome="failed", stops_run=True, stop_reason="checkout needs recovery: x"))

    run = run_megalaunch(cfg, selection=[first["slug"], second["slug"]])

    assert launched == [first["slug"]]
    assert run.stop_reason == "checkout needs recovery: x"
    assert (Path(second["path"]) / "ticket.md").read_bytes() == before
    assert _log_lines_for(cfg, second["slug"], "prepared for launch") == []


def test_megalaunch_selection_without_opt_in_skips_authoring(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A picked stub with `author_stubs=False` (the default) is never authored;
    it is reported unlaunchable with the fix, and ready picks still run."""
    cfg = load_config(repo)
    stub = _ticket(cfg, "Aaa stub")
    _undescribed(Path(stub["path"]))
    ready = _ticket(cfg, "Bbb ready")

    def boom(  # type: ignore[no-untyped-def]
        cfg_, ref, ticket, *, agent_override=None
    ):
        raise AssertionError("authoring must not run without opt-in")

    monkeypatch.setattr("packaged.megalaunch._author_stub", boom)
    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg, selection=[stub["slug"], ready["slug"]])

    assert launched == [ready["slug"]]
    row = next(r for r in run.results if r.slug == stub["slug"])
    assert row.outcome == "skipped-unlaunchable"
    assert "its `## Description` is empty" in row.detail
    assert f"coga ticket {stub['slug']}" in row.detail
    assert Ticket.read(stub["path"] / "ticket.md").status == "active"


def test_megalaunch_selection_stub_unready_after_authoring_is_reported(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If the authoring interview leaves a stub unlaunchable, the pick is
    reported as unlaunchable rather than silently dropped."""
    cfg = load_config(repo)
    stub = _ticket(cfg, "Never made ready", workflow=None, step=None)

    # The interview runs but the human leaves without adding a workflow.
    monkeypatch.setattr(
        "packaged.megalaunch._author_stub",
        lambda cfg_, ref, ticket, *, agent_override=None: None,
    )
    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg, selection=[stub["slug"]], author_stubs=True)

    assert launched == []
    assert run.counts["skipped-unlaunchable"] == 1
    assert "no workflow" in run.results[0].detail


def _log_lines_for(cfg, slug: str, needle: str) -> list[str]:
    """Event lines, in any log, tagged with `slug` that mention `needle`."""
    return [
        line
        for line in event_log_text(cfg.repo_root).splitlines()
        if f"[{slug}]" in line and needle in line
    ]


def test_megalaunch_selection_refuses_invalid_status_before_spawn(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Narrowing for prospective preparation must not admit malformed state."""
    cfg = load_config(repo)
    malformed = create_task(
        cfg=cfg,
        title="Malformed lifecycle",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    ticket = Ticket.read(malformed["path"] / "ticket.md")
    ticket.frontmatter["status"] = "unexpected"
    ticket.write(malformed["path"] / "ticket.md")
    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg, selection=[malformed["slug"]])

    result = next(r for r in run.results if r.slug == malformed["slug"])
    assert launched == []
    assert result.outcome == "failed"
    assert result.detail == "invalid status 'unexpected'"
    assert Ticket.read(malformed["path"] / "ticket.md").status == "unexpected"


def test_author_stub_reports_incomplete_bootstrap_override(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    from packaged.megalaunch import _author_stub
    from coga.tasks import resolve_task

    cfg = load_config(repo)
    stub = create_task(
        cfg=cfg,
        title="Lonely stub",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    ref = resolve_task(cfg, stub["slug"])
    before = Ticket.read(stub["path"] / "ticket.md").frontmatter
    local = repo / "bootstrap/ticket"
    local.mkdir(parents=True)
    (local / "ticket.md").write_text("---\ntitle: Authoring override\n---\n", encoding="utf-8")

    def unexpected_interview(*args, **kwargs):
        pytest.fail("incomplete override launched the authoring child")

    monkeypatch.setattr("packaged.megalaunch.invoke_ticket_authoring", unexpected_interview)
    _author_stub(cfg, ref, Ticket.read(stub["path"] / "ticket.md"))

    assert "Restore the packaged script entry" in capsys.readouterr().err
    assert Ticket.read(stub["path"] / "ticket.md").frontmatter == before


def test_author_stub_prefers_megalaunch_agent_override(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The megalaunch override also selects the picked stub's authoring
    assistant, without changing the ticket's persisted assignee."""
    from packaged.megalaunch import _author_stub
    from coga.tasks import resolve_task

    cfg = load_config(repo)
    stub = create_task(
        cfg=cfg,
        title="Author with Codex",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    ref = resolve_task(cfg, stub["slug"])
    captured: dict[str, object] = {}

    # Reusing the stub as the bootstrap ref gives the fallback path a Claude
    # main agent. The explicit Codex override must still win.
    monkeypatch.setattr(
        "packaged.megalaunch.resolve_bootstrap", lambda cfg_, name: ref
    )
    monkeypatch.setattr(
        "packaged.megalaunch.invoke_ticket_authoring",
        lambda cfg, ref, *, agent_name: captured.update(launch_agent=agent_name) or 0,
    )

    _author_stub(
        cfg,
        ref,
        Ticket.read(stub["path"] / "ticket.md"),
        agent_override="codex",
    )

    assert captured["launch_agent"] == "codex"
    # `--agent` selects the interviewer only; it never lands on the edited stub.
    assert Ticket.read(stub["path"] / "ticket.md").agent == "claude"


def _capture_author_stub(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """Stub the interview and fail on any prompt: the batched pass never asks."""
    captured: dict[str, object] = {}

    def no_prompt(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("megalaunch authoring must never prompt")

    monkeypatch.setattr("typer.prompt", no_prompt)
    monkeypatch.setattr(
        "packaged.megalaunch.invoke_ticket_authoring",
        lambda cfg, ref, *, agent_name: captured.update(launch_agent=agent_name) or 0,
    )
    return captured


def test_author_stub_prefers_stub_agent_over_bootstrap(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The picked stub's own `agent:` beats the packaged bootstrap/ticket's
    `agent: claude`."""
    from packaged.megalaunch import _author_stub
    from coga.tasks import resolve_task

    cfg = load_config(repo)
    stub = create_task(
        cfg=cfg,
        title="Author as stub agent",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="codex",
        status="active",
        description="Do the work.",
    )
    captured = _capture_author_stub(monkeypatch)

    _author_stub(cfg, resolve_task(cfg, stub["slug"]), Ticket.read(stub["path"] / "ticket.md"))

    assert captured["launch_agent"] == "codex"


def test_author_stub_honors_authoring_agent_env(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from packaged.megalaunch import _author_stub
    from coga.tasks import resolve_task

    cfg = load_config(repo)
    stub = create_task(
        cfg=cfg,
        title="Author during quota outage",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    monkeypatch.setenv("COGA_AUTHORING_AGENT", "codex")
    captured = _capture_author_stub(monkeypatch)

    _author_stub(cfg, resolve_task(cfg, stub["slug"]), Ticket.read(stub["path"] / "ticket.md"))

    assert captured["launch_agent"] == "codex"
    assert Ticket.read(stub["path"] / "ticket.md").agent == "claude"


def test_megalaunch_authoring_reports_unknown_agent_and_continues(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A bad authoring agent skips each picked stub's interview loudly —
    naming the task, the source, and the override — leaves the stub bytes
    untouched, and lets the rest of the batch run."""
    cfg = load_config(repo)
    stubs = []
    for title in ("First unready", "Second unready"):
        stub = create_task(
            cfg=cfg,
            title=title,
            workflow_name="code",
            contexts=[],
            owner="marc",
            agent="claude",
            status="active",
            description="Do the work.",
        )
        t = Ticket.read(stub["path"] / "ticket.md")
        t.frontmatter["workflow"] = None
        t.write(stub["path"] / "ticket.md")
        stubs.append(stub)
    before = {d["slug"]: (Path(d["path"]) / "ticket.md").read_bytes() for d in stubs}
    monkeypatch.setenv("COGA_AUTHORING_AGENT", "ghost")
    _capture_author_stub(monkeypatch)
    monkeypatch.setattr(
        "packaged.megalaunch.invoke_ticket_authoring",
        lambda *args, **kwargs: pytest.fail("no interview may spawn"),
    )
    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(
        cfg, selection=[d["slug"] for d in stubs], author_stubs=True
    )

    assert launched == []
    assert run.counts["skipped-unlaunchable"] == 2
    err = capsys.readouterr().err
    for stub in stubs:
        assert f"{stub['slug']}: skipping guided authoring" in err
        assert (Path(stub["path"]) / "ticket.md").read_bytes() == before[stub["slug"]]
    assert "from COGA_AUTHORING_AGENT" in err
    assert "pass --agent" in err


def test_megalaunch_selection_unknown_slug_fails_loud(repo: Path) -> None:
    from packaged.megalaunch import MegalaunchError

    cfg = load_config(repo)

    with pytest.raises(MegalaunchError, match="not found"):
        run_megalaunch(cfg, selection=["no-such-task"])


def test_launchable_candidates_all_owners_offers_any_non_terminal_status(
    repo: Path,
) -> None:
    """With --all-owners the picker offers every explicitly launchable task."""
    from packaged.megalaunch import launchable_candidates

    cfg = load_config(repo)
    active = create_task(
        cfg=cfg,
        title="Active one",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    running = create_task(
        cfg=cfg,
        title="Running one",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    ticket = Ticket.read(running["path"] / "ticket.md")
    ticket.frontmatter["status"] = "active"
    ticket.write(running["path"] / "ticket.md")
    bare = create_task(
        # bare workflow ref, no step — offered (prepared at launch)
        cfg=cfg,
        title="Unprepared one",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    foreign = create_task(  # someone else's — offered (explicit picks launch it)
        cfg=cfg,
        title="Lea's work",
        workflow_name="code",
        contexts=[],
        owner="lea",
        agent="claude",
        status="active",
    )
    _unprepare(Path(bare["path"]))
    held = create_task(
        cfg=cfg,
        title="Blocked one",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    ticket = Ticket.read(held["path"] / "ticket.md")
    ticket.frontmatter["status"] = "blocked"
    ticket.write(held["path"] / "ticket.md")
    # done — never offered
    done = create_task(
        cfg=cfg,
        title="Finished",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    ticket = Ticket.read(done["path"] / "ticket.md")
    ticket.frontmatter["status"] = "done"
    ticket.frontmatter.pop("step", None)
    ticket.write(done["path"] / "ticket.md")
    # canceled — never offered
    canceled = create_task(
        cfg=cfg,
        title="Declined",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="canceled",
        description="Do the work.",
    )
    # Owner-held — still offered; the picker no longer pre-filters
    # launchability, the run reports the gate. The handoff comes from the
    # workflow step's role, which is the only way a ticket is owner-held now.
    human = create_task(
        cfg=cfg,
        title="Human work",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    ticket = Ticket.read(human["path"] / "ticket.md")
    assert isinstance(ticket.workflow, dict)
    ticket.workflow["steps"][0]["assignee"] = "owner"
    ticket.write(human["path"] / "ticket.md")
    # Stub with no workflow — still offered: the prepare phase authors it into
    # shape.
    workflowless = create_task(
        cfg=cfg,
        title="Shapeless stub",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    ticket = Ticket.read(workflowless["path"] / "ticket.md")
    ticket.frontmatter["workflow"] = None
    ticket.write(workflowless["path"] / "ticket.md")

    offered = {
        ref.id_slug for ref, _ in launchable_candidates(cfg, all_owners=True)
    }

    # Everything non-terminal is offered — done/canceled are the only exclusions.
    assert offered == {
        active["slug"],
        running["slug"],
        bare["slug"],
        foreign["slug"],
        held["slug"],
        workflowless["slug"],
        human["slug"],
    }
    assert done["slug"] not in offered
    assert canceled["slug"] not in offered


def test_launchable_candidates_blocked_needs_open_asks(repo: Path) -> None:
    """Both blocked tickets are offered; the run reports the ask-less one.

    The picker no longer pre-filters launchability — a blocked ticket with no
    open ask shows up too, and the staged run classifies it as
    `skipped-unlaunchable` rather than hiding it from the operator.
    """
    from coga.blackboard import append_blocker
    from packaged.megalaunch import launchable_candidates

    cfg = load_config(repo)
    with_ask = create_task(
        cfg=cfg,
        title="Blocked with ask",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    append_blocker(Path(with_ask["path"]) / "ticket.md", actor="claude", reason="Which region?")
    ticket = Ticket.read(with_ask["path"] / "ticket.md")
    ticket.frontmatter["status"] = "blocked"
    ticket.write(with_ask["path"] / "ticket.md")
    askless = create_task(
        cfg=cfg,
        title="Blocked without ask",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    ticket = Ticket.read(askless["path"] / "ticket.md")
    ticket.frontmatter["status"] = "blocked"
    ticket.write(askless["path"] / "ticket.md")

    offered = {ref.id_slug for ref, _ in launchable_candidates(cfg)}

    assert offered == {with_ask["slug"], askless["slug"]}


def test_launchable_candidates_ordered_like_status_updated_first(
    repo: Path,
) -> None:
    """The picker lists tasks like the default `coga status` view.

    Last updated first (the last log line per ref), tasks with no recorded
    activity in a trailing bucket — not drain order. Display only: the engine
    re-derives the launch queue in drain order from the confirmed set.
    """
    from packaged.megalaunch import launchable_candidates

    cfg = load_config(repo)
    for title in ("Stale", "Fresh", "Silent"):
        create_task(
            cfg=cfg,
            title=title,
            workflow_name="code",
            contexts=[],
            owner="marc",
            agent="claude",
            status="active",
            description="Do the work.",
        )
    # Rewrite each ticket's own log: stale was created first but touched
    # earlier than fresh, and silent has no log line at all (and no git
    # fallback in a non-git tmp repo), so drain order would read
    # [stale, fresh, silent] while the status order under test reads newest
    # activity first with silent trailing.
    tasks = repo / "tasks"
    (tasks / "stale" / "events.log").write_text(
        "2026-06-01 10:00 [stale] [human:marc] created\n"
        "2026-06-03 10:00 [stale] [human:marc] bumped\n",
        encoding="utf-8", newline="\n",
    )
    (tasks / "fresh" / "events.log").write_text(
        "2026-06-02 10:00 [fresh] [human:marc] created\n"
        "2026-06-04 10:00 [fresh] [human:marc] bumped\n",
        encoding="utf-8", newline="\n",
    )
    (tasks / "silent" / "events.log").unlink()

    assert [ref.id_slug for ref, _ in launchable_candidates(cfg)] == [
        "fresh",
        "stale",
        "silent",
    ]


def test_decode_key() -> None:
    from packaged.megalaunch import _decode_key

    assert _decode_key(b"\x1b[A") == "up"
    assert _decode_key(b"k") == "up"
    assert _decode_key(b"\x1b[B") == "down"
    assert _decode_key(b"j") == "down"
    assert _decode_key(b" ") == "space"
    assert _decode_key(b"\r") == "enter"
    assert _decode_key(b"\n") == "enter"
    assert _decode_key(b"q") == "quit"
    assert _decode_key(b"\x1b") == "quit"  # bare Esc
    assert _decode_key(b"\x03") == "quit"  # Ctrl-C
    assert _decode_key(b"a") == "all"
    assert _decode_key(b"n") == "none"
    assert _decode_key(b"x") == ""  # unknown keys are ignored


def test_picker_window_keeps_cursor_visible() -> None:
    """Long lists window to a viewport that always contains the cursor."""
    from packaged.megalaunch import _picker_window

    # Short list: no windowing, everything is shown.
    assert _picker_window(total=5, cursor=0, rows=10) == (0, 5)
    assert _picker_window(total=10, cursor=9, rows=10) == (0, 10)

    # Long list: the window is exactly `rows` tall and never drops the cursor.
    for cursor in range(50):
        start, end = _picker_window(total=50, cursor=cursor, rows=10)
        assert end - start == 10
        assert start <= cursor < end
        assert 0 <= start and end <= 50

    # Top and bottom clamp so we never scroll past the ends.
    assert _picker_window(total=50, cursor=0, rows=10)[0] == 0
    assert _picker_window(total=50, cursor=49, rows=10) == (40, 50)

    # A degenerate terminal height still yields a usable window.
    assert _picker_window(total=50, cursor=20, rows=0) == (0, 50)


def test_picker_view_fits_the_terminal_at_every_size() -> None:
    """The rendered picker is exactly one line per candidate plus 5 of chrome.

    `_picker_window` budgets in candidates while the terminal budgets in lines,
    so anything that wraps — a row, the hint line, a scroll indicator — costs
    more than its one budgeted line. Live keeps only the *first* screenful of
    an overflowing render, so the cursor disappears on the way down the list.
    """
    from rich.console import Console

    from packaged.megalaunch import _picker_view
    from coga.tasks import TaskRef

    def candidate(
        index: int,
        title: str,
        owner: str = "zach",
        step: str = "1 (implement)",
    ) -> tuple:
        # Slugs are derived from titles, so real ones run this long. A short
        # stand-in leaves the table inside its width budget and the layout
        # never gets stressed.
        slug = f"a-command-that-reads-machine-local-config-gives-a-{index:02d}"
        return (
            TaskRef(
                slug=slug,
                path=Path(f"coga/tasks/{slug}"),
            ),
            Ticket(
                frontmatter={
                    "title": title,
                    "status": "active",
                    "owner": owner,
                    "step": step,
                },
                body="",
            ),
        )

    candidates = [
        candidate(
            index,
            f"candidate {index} with a deliberately long title that wraps on "
            "any terminal narrower than a billboard",
        )
        for index in range(39)
    ]
    # Long values in narrow columns push the table over budget, which is what
    # makes Rich shrink every column and wrap the "[x]" checkbox. This step is
    # an existing valid workflow label, not a synthetic extreme.
    candidates[7] = candidate(
        7,
        "short",
        owner="replace-with-human-name",
        step="2 (human-owns-and-finishes)",
    )
    # Mid-list cursors matter: only there are both scroll indicators drawn, so
    # only there does an under-reserved chrome budget overflow.
    cursors = [0, 1, len(candidates) // 2, len(candidates) - 2, len(candidates) - 1]

    for width, height in [(100, 50), (80, 24), (50, 30), (40, 30), (100, 5)]:
        # `max(1, ...)` is the floor for degenerate terminals: a 5-line
        # terminal still needs one row plus 5 lines of chrome.
        rows = max(1, height - 5)
        expected = min(len(candidates), rows) + 5
        for cursor in cursors:
            console = Console(width=width, height=height)
            # No explicit `height` render option: Rich would pad or crop to it
            # and the assertion would pass vacuously.
            lines = console.render_lines(
                _picker_view(candidates, {cursor}, cursor, console)
            )
            # Exact, not `<=`: a wrapped row can still happen to fit the
            # terminal while breaking the one-line-per-candidate invariant.
            # Both scroll-indicator slots are always rendered, blank when there
            # is nothing above or below, so chrome is an unconditional 5 lines
            # and the frame does not jitter by a row at either end of the list.
            assert len(lines) == expected, (
                f"{width}x{height} cursor={cursor} rendered {len(lines)} lines, "
                f"expected {expected}"
            )
            # Fitting is only half of it: the cursor's row has to be one of the
            # rows actually drawn. It carries the reverse style, which — unlike
            # the "❯" marker column — survives however narrow the terminal.
            highlighted = sum(
                any(segment.style and segment.style.reverse for segment in line)
                for line in lines
            )
            assert highlighted == 1, (
                f"cursor row not drawn at {width}x{height} cursor={cursor}"
            )
            # Truncation alone fits the terminal but can still gut the layout:
            # if Rich has to shrink every column it empties the one-cell marker
            # and three-cell checkbox first, and the picker stops showing where
            # the cursor is or what is selected. 50 cells is the narrowest
            # width these survive; below that all seven columns cannot fit.
            if width >= 50:
                rendered = [
                    "".join(segment.text for segment in line) for line in lines
                ]
                assert any("❯" in text for text in rendered), (
                    f"cursor marker collapsed at {width}x{height} cursor={cursor}"
                )
                assert any("[x]" in text for text in rendered), (
                    f"checkbox collapsed at {width}x{height} cursor={cursor}"
                )


@windows_skip(
    "POSIX raw-mode PTY and SIGWINCH self-pipe; the Windows resize poll is "
    "covered by test_windows_keys_resize_and_extended_keys"
)
def test_read_key_resize_beats_pending_keypress(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A byte on the resize pipe wins over a queued keypress and comes back as
    the synthetic "resize" action; the keypress survives for the next read."""
    import os
    import pty
    import tty
    import types

    from packaged.megalaunch import _read_key

    master, slave = pty.openpty()
    resize_read, resize_write = os.pipe()
    monkeypatch.setattr("sys.stdin", types.SimpleNamespace(fileno=lambda: slave))
    try:
        # Raw before writing: a byte queued while the slave is still canonical
        # sits in the line buffer and never becomes select()-readable.
        tty.setraw(slave)
        os.write(master, b"j")
        # What signal.set_wakeup_fd would deliver for SIGWINCH.
        os.write(resize_write, b"\x1c")
        assert _read_key(resize_read) == "resize"
        assert _read_key(resize_read) == "down"
    finally:
        for fd in (master, slave, resize_read, resize_write):
            os.close(fd)


def _feed_keys(monkeypatch: pytest.MonkeyPatch, keys: list[str]) -> None:
    """Drive the picker with decoded key actions instead of a raw terminal."""
    pending = iter(keys)
    for source in ("_PosixKeys", "_WindowsKeys"):
        monkeypatch.setattr(
            f"packaged.megalaunch.{source}.read", lambda self: next(pending)
        )


def test_megalaunch_cli_picker_launches_checked_tasks(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`coga megalaunch --pick` starts unchecked; Space opts a task in."""
    from typer.testing import CliRunner

    cfg = load_config(repo)
    first = create_task(
        cfg=cfg,
        title="Check me",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    second = create_task(
        cfg=cfg,
        title="Leave me unchecked",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )

    monkeypatch.setattr(
        "coga.launch.interactive_stdio_has_tty", lambda: True
    )
    monkeypatch.setattr(
        "packaged.megalaunch.notification.post", lambda cfg, msg: None
    )
    launched = _done_on_spawn(monkeypatch)

    # Check the first task with Space (unknown keys are ignored), Enter.
    _feed_keys(monkeypatch, ["space", "", "enter"])
    result = CliRunner().invoke(app, ["megalaunch", "--pick"])

    assert result.exit_code == 0, result.output
    assert launched == [first["slug"]]
    assert Ticket.read(first["path"] / "ticket.md").status == "done"
    assert Ticket.read(second["path"] / "ticket.md").status == "active"
    # The confirmed selection is not saved anywhere.
    assert not (repo / ".coga").exists()


def test_megalaunch_cli_pick_prompts_before_authoring_stubs(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Picking a stub raises the one-shot batch prompt; 'y' runs authoring
    (here, filling the description) and the pick launches, 'n' skips it and
    the stub is reported unlaunchable."""
    from typer.testing import CliRunner

    cfg = load_config(repo)

    monkeypatch.setattr(
        "coga.launch.interactive_stdio_has_tty", lambda: True
    )
    monkeypatch.setattr(
        "packaged.megalaunch.notification.post", lambda cfg, msg: None
    )

    def author(cfg_, ref, ticket, *, agent_override=None):  # type: ignore[no-untyped-def]
        authored.append(ref.id_slug)
        text = ref.ticket_path.read_text(encoding="utf-8")
        ref.ticket_path.write_text(
            text.replace("## Description\n", "## Description\n\nAuthored.\n", 1),
            encoding="utf-8", newline="\n",
        )

    for answer, expect_authored in (("y", True), ("n", False)):
        stub = _ticket(cfg, f"Stub answered {answer}")
        _undescribed(Path(stub["path"]))
        authored: list[str] = []
        monkeypatch.setattr("packaged.megalaunch._author_stub", author)
        _done_on_spawn(monkeypatch)
        # Only this stub is offered: the "y" iteration's ticket is done.
        _feed_keys(monkeypatch, ["space", "enter"])
        result = CliRunner().invoke(app, ["megalaunch", "--pick"], input=f"{answer}\n")

        assert result.exit_code == 0, result.output
        assert "run the guided authoring interview" in result.output
        assert (stub["slug"] in authored) is expect_authored
        expected = "done" if expect_authored else "active"
        assert Ticket.read(stub["path"] / "ticket.md").status == expected


def test_megalaunch_cli_pick_ready_work_is_not_prompted(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pick with no stubs never raises the authoring prompt."""
    from typer.testing import CliRunner

    cfg = load_config(repo)
    ready = create_task(
        cfg=cfg,
        title="Ready active",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    monkeypatch.setattr(
        "coga.launch.interactive_stdio_has_tty", lambda: True
    )
    monkeypatch.setattr(
        "packaged.megalaunch.notification.post", lambda cfg, msg: None
    )
    _done_on_spawn(monkeypatch)

    _feed_keys(monkeypatch, ["space", "enter"])
    result = CliRunner().invoke(app, ["megalaunch", "--pick"])

    assert result.exit_code == 0, result.output
    assert "authoring interview" not in result.output
    assert Ticket.read(ready["path"] / "ticket.md").status == "done"


def test_megalaunch_cli_picker_moves_and_toggles(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Arrows move the cursor; Space toggles the row under it."""
    from typer.testing import CliRunner

    cfg = load_config(repo)
    # Titles sort the same by creation time and slug, so the row order is
    # stable even when the create timestamps tie.
    first = create_task(
        cfg=cfg,
        title="Aaa skipped over",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    second = create_task(
        cfg=cfg,
        title="Bbb picked below",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    monkeypatch.setattr(
        "coga.launch.interactive_stdio_has_tty", lambda: True
    )
    monkeypatch.setattr(
        "packaged.megalaunch.notification.post", lambda cfg, msg: None
    )
    launched = _done_on_spawn(monkeypatch)

    # Down to the second row, check it, then toggle it off and on again.
    _feed_keys(monkeypatch, ["down", "space", "space", "space", "enter"])
    result = CliRunner().invoke(app, ["megalaunch", "--pick"])

    assert result.exit_code == 0, result.output
    assert launched == [second["slug"]]
    assert Ticket.read(first["path"] / "ticket.md").status == "active"


def test_megalaunch_cli_picker_resize_keeps_state(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The synthetic "resize" action re-renders without disturbing the
    selection, and the picker restores the handler it installed: SIGWINCH
    for the POSIX self-pipe, SIGINT for the Windows quit flag."""
    import signal

    picker_signal = signal.SIGWINCH if os.name == "posix" else signal.SIGINT

    from typer.testing import CliRunner

    cfg = load_config(repo)
    picked = create_task(
        cfg=cfg,
        title="Survives a resize",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    monkeypatch.setattr(
        "coga.launch.interactive_stdio_has_tty", lambda: True
    )
    monkeypatch.setattr(
        "packaged.megalaunch.notification.post", lambda cfg, msg: None
    )
    launched = _done_on_spawn(monkeypatch)
    handler_before = signal.getsignal(picker_signal)

    _feed_keys(monkeypatch, ["space", "resize", "enter"])
    result = CliRunner().invoke(app, ["megalaunch", "--pick"])

    assert result.exit_code == 0, result.output
    assert launched == [picked["slug"]]
    assert signal.getsignal(picker_signal) is handler_before


def test_megalaunch_cli_quit_launches_nothing(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title="Untouched",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    monkeypatch.setattr(
        "coga.launch.interactive_stdio_has_tty", lambda: True
    )
    launched = _done_on_spawn(monkeypatch)

    _feed_keys(monkeypatch, ["quit"])
    result = CliRunner().invoke(app, ["megalaunch", "--pick"])

    assert result.exit_code == 0, result.output
    assert launched == []
    assert "Nothing selected" in result.output
    assert "Passes: 1\nStopped: selection finished" in result.output
    assert Ticket.read(ref["path"] / "ticket.md").status == "active"


def test_megalaunch_cli_pick_scopes_to_directory(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--pick <dir>` only offers tasks under that tasks/ sub-tree."""
    from typer.testing import CliRunner

    cfg = load_config(repo)
    inside = create_task(
        cfg=cfg,
        title="In scope",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
        directory="marketing",
    )
    outside = create_task(
        cfg=cfg,
        title="Out of scope",
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    monkeypatch.setattr(
        "coga.launch.interactive_stdio_has_tty", lambda: True
    )
    monkeypatch.setattr(
        "packaged.megalaunch.notification.post", lambda cfg, msg: None
    )
    launched = _done_on_spawn(monkeypatch)

    # `a` checks the whole (dir-scoped) list, Enter launches it.
    _feed_keys(monkeypatch, ["all", "enter"])
    result = CliRunner().invoke(app, ["megalaunch", "marketing", "--pick"])

    assert result.exit_code == 0, result.output
    assert launched == [inside["slug"]]
    assert Ticket.read(outside["path"] / "ticket.md").status == "active"


def test_megalaunch_cli_flag_conflicts(repo: Path) -> None:
    from typer.testing import CliRunner

    retired = CliRunner().invoke(app, ["megalaunch", "--relaunch"])
    assert retired.exit_code == 2
    assert "No such option" in retired.output

    for argv, needle in (
        (["--owner", "zach", "--all-owners"], "cannot be combined"),
        (["--pick", "--owner", "zach", "--all-owners"], "cannot be combined"),
    ):
        refused = CliRunner().invoke(app, ["megalaunch", *argv])
        assert refused.exit_code == 2, argv
        assert needle in refused.output, argv


# --- owner filter (--owner / --all-owners) ----------------------------------


def _owner_tickets(cfg, *, ownerless: bool = False) -> dict[str, dict]:  # type: ignore[no-untyped-def]
    """One active ticket for marc (the operator) and one for zach, plus an
    owner-less one on request (listable, but it fails validation at launch)."""
    created = {
        owner: create_task(
            cfg=cfg,
            title=f"Work of {owner}",
            workflow_name="code",
            contexts=[],
            owner=owner,
            agent="claude",
            status="active",
            description="Do the work.",
        )
        for owner in ("marc", "zach", *(("nobody-yet",) if ownerless else ()))
    }
    if ownerless:
        ticket = Ticket.read(created["nobody-yet"]["path"] / "ticket.md")
        ticket.frontmatter.pop("owner", None)
        ticket.write(created["nobody-yet"]["path"] / "ticket.md")
    return created


def test_launchable_candidates_filters_by_ticket_owner(repo: Path) -> None:
    """The picker defaults to the operator's tickets; --owner retargets it,
    --all-owners lists everyone's (owner-less included)."""
    from packaged.megalaunch import MegalaunchError, launchable_candidates

    cfg = load_config(repo)
    created = _owner_tickets(cfg, ownerless=True)

    def offered(**kwargs) -> set[str]:  # type: ignore[no-untyped-def]
        return {ref.id_slug for ref, _ in launchable_candidates(cfg, **kwargs)}

    assert offered() == {created["marc"]["slug"]}
    assert offered(owner="zach") == {created["zach"]["slug"]}
    assert offered(all_owners=True) == {
        ticket["slug"] for ticket in created.values()
    }
    # Owners are free strings: an unknown one is an empty list, not an error.
    assert offered(owner="unknown-person") == set()
    with pytest.raises(MegalaunchError, match="cannot be combined"):
        launchable_candidates(cfg, owner="zach", all_owners=True)


def test_megalaunch_owner_sweeps_that_owners_tickets(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--owner zach` sweeps zach's work through the same gates; the default
    sweep is unchanged and `--all-owners` covers every owner."""
    cfg = load_config(repo)
    created = _owner_tickets(cfg)
    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg, owner="zach")

    assert launched == [created["zach"]["slug"]]
    assert [result.slug for result in run.results] == [created["zach"]["slug"]]
    assert run.owner_scope == "zach"
    assert "Owner: zach" in render_run_summary(run)
    assert Ticket.read(created["marc"]["path"] / "ticket.md").status == "active"

    launched.clear()
    run = run_megalaunch(cfg)
    assert launched == [created["marc"]["slug"]]
    assert run.owner_scope is None
    assert "Owner:" not in render_run_summary(run)

    fresh = {
        owner: create_task(
            cfg=cfg,
            title=f"More work of {owner}",
            workflow_name="code",
            contexts=[],
            owner=owner,
            agent="claude",
            status="active",
            description="Do the work.",
        )
        for owner in ("marc", "zach")
    }
    launched.clear()
    run = run_megalaunch(cfg, all_owners=True)
    assert set(launched) == {fresh["marc"]["slug"], fresh["zach"]["slug"]}
    assert run.owner_scope == "every owner"


def test_megalaunch_owner_sweep_unknown_owner_is_empty(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    cfg = load_config(repo)
    created = _owner_tickets(cfg)
    launched = _done_on_spawn(monkeypatch)
    monkeypatch.setattr(
        "packaged.megalaunch.notification.post", lambda cfg, msg: None
    )

    result = CliRunner().invoke(app, ["megalaunch", "--owner", "unknown-person"])

    assert result.exit_code == 0, result.output
    assert launched == []
    assert "No launchable tasks owned by unknown-person." in result.output
    assert Ticket.read(created["marc"]["path"] / "ticket.md").status == "active"


def test_megalaunch_owner_sweep_drains_that_owners_blockers(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dependency drain follows the chosen owner, not the operator."""
    from coga.blackboard import append_blocker, read_blockers

    cfg = load_config(repo)
    tickets = {}
    for owner, title in (("zach", "Zach blocked"), ("marc", "Marc blocked")):
        tickets[owner] = create_task(
            cfg=cfg,
            title=title,
            workflow_name="code",
            contexts=[],
            owner=owner,
            agent="claude",
            status="active",
            description="Do the work.",
        )
    dependency = create_task(
        cfg=cfg,
        title="Zach dependency",
        workflow_name="code",
        contexts=[],
        owner="zach",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    for blocked in tickets.values():
        append_blocker(
            Path(blocked["path"]) / "ticket.md",
            actor="claude",
            reason=f"Waiting for {dependency['slug']} to land",
        )
        ticket = Ticket.read(blocked["path"] / "ticket.md")
        ticket.frontmatter["status"] = "blocked"
        ticket.write(blocked["path"] / "ticket.md")
    launched = _done_on_spawn(monkeypatch)

    run = run_megalaunch(cfg, owner="zach")

    assert launched == [dependency["slug"], tickets["zach"]["slug"]]
    assert run.counts["drained"] == 1
    assert read_blockers(Path(tickets["zach"]["path"] / "ticket.md"))[0].resolved is True
    # Marc's blocker names the same finished dependency but is outside the
    # filter, so it stays open and blocked.
    assert read_blockers(Path(tickets["marc"]["path"] / "ticket.md"))[0].resolved is False
    assert Ticket.read(tickets["marc"]["path"] / "ticket.md").status == "blocked"


def test_megalaunch_owner_flags_refused_with_explicit_selection(repo: Path) -> None:
    from packaged.megalaunch import MegalaunchError

    cfg = load_config(repo)
    with pytest.raises(MegalaunchError, match="explicit selection"):
        run_megalaunch(cfg, selection=["anything"], owner="zach")
    with pytest.raises(MegalaunchError, match="explicit selection"):
        run_megalaunch(cfg, selection=["anything"], all_owners=True)


@pytest.mark.parametrize(
    ("flags", "expected_owners"),
    [
        ([], {"marc"}),
        (["--owner", "zach"], {"zach"}),
        (["--all-owners"], {"marc", "zach"}),
    ],
)
def test_megalaunch_cli_picker_offers_owner_filtered_list(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    flags: list[str],
    expected_owners: set[str],
) -> None:
    """`--pick` lists my tickets; `--owner`/`--all-owners` reshape the list,
    and the confirmed pick then runs as checked."""
    from typer.testing import CliRunner

    cfg = load_config(repo)
    created = _owner_tickets(cfg)
    monkeypatch.setattr(
        "coga.launch.interactive_stdio_has_tty", lambda: True
    )
    monkeypatch.setattr(
        "packaged.megalaunch.notification.post", lambda cfg, msg: None
    )
    offered: list[str] = []

    def pick_everything(candidates):  # type: ignore[no-untyped-def]
        offered.extend(ref.id_slug for ref, _ in candidates)
        return list(offered)

    monkeypatch.setattr("packaged.megalaunch._pick_selection", pick_everything)
    launched = _done_on_spawn(monkeypatch)

    result = CliRunner().invoke(app, ["megalaunch", "--pick", *flags])

    assert result.exit_code == 0, result.output
    expected = {created[owner]["slug"] for owner in expected_owners}
    assert set(offered) == expected
    assert set(launched) == expected


def test_megalaunch_cli_picker_requires_tty(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """--pick without a terminal fails loud instead of hanging on the prompt."""
    from typer.testing import CliRunner

    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: False)
    result = CliRunner().invoke(app, ["megalaunch", "--pick"])

    assert result.exit_code == 2
    assert "TTY" in result.output


# --- the Windows picker key source --------------------------------------------


class _FakeMsvcrt:
    """`kbhit`/`getwch` over a queue; ``on_read`` runs before each `getwch`."""

    def __init__(self, chars: list[str], on_read=None) -> None:
        self.chars = list(chars)
        self.on_read = on_read

    def kbhit(self) -> bool:
        return bool(self.chars)

    def getwch(self) -> str:
        if self.on_read is not None:
            self.on_read(self)
        return self.chars.pop(0)


def _windows_picker(monkeypatch: pytest.MonkeyPatch, msvcrt, sleep=None):
    """Select the Windows key source with fake console input and modes."""
    import sys
    import types

    import packaged.megalaunch as command

    modes: list[str] = []

    class Modes:
        @classmethod
        def save(cls):
            modes.append("saved")
            return cls()

        def restore(self) -> None:
            modes.append("restored")

    monkeypatch.setitem(sys.modules, "msvcrt", msvcrt)
    monkeypatch.setattr(command, "_windows_console", lambda: True)
    monkeypatch.setattr("coga.repl_supervisor_nt.ConsoleModes", Modes)
    monkeypatch.setattr(
        command, "time", types.SimpleNamespace(sleep=sleep or (lambda _s: None))
    )
    return modes


def test_windows_keys_resize_and_extended_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    import packaged.megalaunch as command

    msvcrt = _FakeMsvcrt(["\xe0", "H", "\xe0", "P", "\x00", "P", " ", "j", "k",
                          "a", "n", "\r", "\x1b", "q", "\x03", "\xe0", "M"])
    _windows_picker(monkeypatch, msvcrt)
    sizes = iter([(80, 24), (80, 24), (100, 30)])
    # shutil is shared with pytest, which queries terminal size while reporting.
    with monkeypatch.context() as terminal:
        terminal.setattr(command.shutil, "get_terminal_size", lambda: next(sizes))
        with command._WindowsKeys() as keys:
            actions = [keys.read() for _ in range(13)]
            assert actions == ["up", "down", "down", "space", "down", "up", "all",
                               "none", "enter", "quit", "quit", "quit", ""]
            # Idle polling notices a resize without SIGWINCH.
            assert keys.read() == "resize"


def _picker_candidates(repo: Path) -> list:
    from coga.tasks import list_tasks

    cfg = load_config(repo)
    for title in ("First", "Second"):
        create_task(cfg=cfg, title=title, workflow_name="code", contexts=[],
                    owner="marc", agent="claude", status="active")
    return [(ref, Ticket.read(ref.ticket_path)) for ref in list_tasks(cfg)]


@pytest.mark.parametrize(
    ("chars", "expected"),
    [([" ", "\r"], 1), (["q"], 0), (["\x03"], 0), (["\x1b"], 0)],
)
def test_windows_picker_restores_handler_and_modes(
    repo: Path, monkeypatch: pytest.MonkeyPatch, chars: list[str], expected: int
) -> None:
    import signal

    from packaged.megalaunch import _pick_selection

    modes = _windows_picker(monkeypatch, _FakeMsvcrt(chars))
    previous = signal.getsignal(signal.SIGINT)
    assert len(_pick_selection(_picker_candidates(repo))) == expected
    assert signal.getsignal(signal.SIGINT) is previous
    assert modes == ["saved", "restored"]


def test_windows_picker_restores_after_a_render_failure(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import signal

    import packaged.megalaunch as command

    modes = _windows_picker(monkeypatch, _FakeMsvcrt([]))
    previous = signal.getsignal(signal.SIGINT)

    def broken(*args, **kwargs):
        raise RuntimeError("render failed")

    monkeypatch.setattr(command, "_picker_view", broken)
    with pytest.raises(RuntimeError, match="render failed"):
        command._pick_selection(_picker_candidates(repo))
    assert signal.getsignal(signal.SIGINT) is previous
    assert modes == ["saved", "restored"]


def _interrupt_once():
    import signal

    fired: list[bool] = []

    def fire(*_args) -> None:
        if not fired:
            fired.append(True)
            signal.raise_signal(signal.SIGINT)

    return fire


@pytest.mark.parametrize("moment", ["idle-poll", "redraw", "before-enter"])
def test_windows_ctrl_c_signal_quits_the_picker_without_launching(
    repo: Path, monkeypatch: pytest.MonkeyPatch, moment: str
) -> None:
    """A processed Ctrl+C is a SIGINT, not a key: it cancels at any moment."""
    from typer.testing import CliRunner

    import packaged.megalaunch as command
    candidates = _picker_candidates(repo)
    fire = _interrupt_once()
    if moment == "idle-poll":
        msvcrt = _FakeMsvcrt([])
        _windows_picker(monkeypatch, msvcrt, sleep=fire)
    elif moment == "redraw":
        _windows_picker(monkeypatch, _FakeMsvcrt([" ", "j", "\r"]))
        real_view = command._picker_view
        calls: list[int] = []

        def view(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:  # the redraw after the first key
                fire()
            return real_view(*args, **kwargs)

        monkeypatch.setattr(command, "_picker_view", view)
    else:
        # Enter is already queued when the signal lands: cancellation wins.
        _windows_picker(monkeypatch, _FakeMsvcrt([" ", "\r"], on_read=lambda m: (
            fire() if m.chars == ["\r"] else None
        )))
    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: True)
    launched = _done_on_spawn(monkeypatch)

    result = CliRunner().invoke(app, ["megalaunch", "--pick"])

    assert result.exit_code == 0, result.output
    assert "Traceback" not in result.output
    assert "Nothing selected" in result.output
    assert launched == []
    assert all(Ticket.read(ref.ticket_path).status == "active" for ref, _ in candidates)


# --- an agent that fails to start -------------------------------------------


def _agent_exec_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> list[str]:
    """Model a PTY exec failure while exercising launch admission and audit.
    """
    from coga.repl_supervisor import ReplOutcome

    monkeypatch.setattr("coga.launch.shutil.which", lambda name, **kwargs: f"/usr/bin/{name}")
    spawned: list[str] = []

    def child(cmd, env, *, session_id=None, after_spawn=None, spawn_release_guard=None,  # type: ignore[no-untyped-def]
              after_spawn_release=None, **kwargs):
        if spawn_release_guard is not None:
            with spawn_release_guard():
                after_spawn()
                if after_spawn_release is not None:
                    after_spawn_release()
        elif after_spawn is not None:
            after_spawn()
        spawned.append(session_id)
        return ReplOutcome(127, "natural", exec_failed=True)

    monkeypatch.setattr("coga.launch.run_with_done_marker", child)
    return spawned


def _two_tasks(repo: Path) -> tuple[dict, dict]:
    """Two launchable tickets that still carry a bare `workflow:` ref, so each
    one's launch has to write its preparation (frozen workflow, step 1)."""
    cfg = load_config(repo)
    created = []
    for title in ("First broken", "Second untouched"):
        task = create_task(
            cfg=cfg, title=title, workflow_name="code", contexts=[],
            owner="marc", agent="claude", status="active",
            description="Do the work.",
        )
        _unprepare(Path(task["path"]))
        created.append(task)
    return tuple(created)  # type: ignore[return-value]


def _unprepare(task_dir: Path) -> None:
    """Turn a created ticket back into an unprepared one: bare ref, no step."""
    ticket = Ticket.read(task_dir / "ticket.md")
    ticket.frontmatter["workflow"] = ticket.workflow["name"]
    ticket.frontmatter.pop("step", None)
    ticket.write(task_dir / "ticket.md")


def test_megalaunch_reports_failed_starts_and_tries_later_picks(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coga.blackboard import open_blockers

    cfg = load_config(repo)
    first, second = _two_tasks(repo)
    spawned = _agent_exec_fails(monkeypatch)

    run = run_megalaunch(cfg, selection=[first["slug"], second["slug"]])

    assert len(spawned) == 2
    assert [result.slug for result in run.results] == [first["slug"], second["slug"]]
    for row in run.results:
        assert row.outcome == "failed" and row.launched and not row.stops_run
        assert row.detail == "agent could not start (exited with code 127)"
    assert Ticket.read(first["path"] / "ticket.md").status == "active"
    assert open_blockers(Path(first["path"]) / "ticket.md") == []


@windows_skip("Uses a real POSIX PTY and a script with a missing interpreter.")
@pytest.mark.parametrize("exit_code", [None, 1, 127])
def test_megalaunch_posix_pty_distinguishes_exec_failure_from_agent_exit(
    repo: Path, monkeypatch: pytest.MonkeyPatch, exit_code: int | None,
) -> None:
    import os
    import shlex
    import sys

    cfg = load_config(repo)
    first, second = _two_tasks(repo)
    artifact = repo / "work.txt"
    agent = repo / "claude"
    if exit_code is None:
        _write(agent, "#!/coga-test-missing-interpreter\n")
    else:
        _write(
            agent,
            f"#!/bin/sh\nprintf worked >> {shlex.quote(str(artifact))}\nexit {exit_code}\n",
        )
    agent.chmod(0o755)
    monkeypatch.setenv("PATH", str(repo))

    # Give the real supervisor terminal descriptors without forwarding input
    # from pytest or relying on the runner's console.
    master, slave = os.openpty()
    try:
        with (
            os.fdopen(os.dup(slave), "w", buffering=1) as terminal,
            monkeypatch.context() as patch,
        ):
            patch.setattr(sys, "stdin", terminal)
            patch.setattr(sys, "stdout", terminal)
            run = run_megalaunch(cfg, selection=[first["slug"], second["slug"]])
    finally:
        os.close(slave)
        os.close(master)

    if exit_code is None:
        assert [row.slug for row in run.results] == [first["slug"], second["slug"]]
        assert all("could not start (exited with code 127)" in row.detail for row in run.results)
        assert Ticket.read(first["path"] / "ticket.md").status == "active"
        assert not artifact.exists()
    else:
        assert artifact.read_text() == "workedworked"
        assert [row.slug for row in run.results] == [first["slug"], second["slug"]]
        assert all(not row.stops_run for row in run.results)
        assert [row.detail for row in run.results] == [f"agent exited with code {exit_code}"] * 2
        assert all(Ticket.read(task["path"] / "ticket.md").status == "active" for task in (first, second))


def test_megalaunch_stops_the_ticket_after_a_workflow_script_error(repo, monkeypatch):
    _write(
        repo / "workflows" / "compute.md",
        """
        ---
        name: compute
        steps:
          - name: compute
            assignee: agent
            run: fixture/compute
          - name: review
            assignee: owner
        ---

        ## review

        Review the result.
        """,
    )
    _write(repo / "workflows" / "_scripts" / "fixture" / "compute" / "run.py", "raise SystemExit(7)\n")
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg, title="Failed computation", workflow_name="compute",
        contexts=[], owner="marc", agent="claude", status="active", description="Do the work.",
    )
    monkeypatch.setattr(
        "coga.launch.spawn_agent_session",
        lambda *args, **kwargs: pytest.fail("agent spawned after script failure"),
    )

    run = run_megalaunch(cfg, selection=[created["slug"]])

    (row,) = run.results
    assert row.outcome == "failed"
    assert row.detail == "script exited with code 7"
    assert Ticket.read(created["path"] / "ticket.md").step == "1 (compute)"


def test_megalaunch_child_agent_gets_a_purged_tmp_scope(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coga import run_state

    retired = {"COGA_" + prefix + "DATA_DIR" for prefix in ("", "TASK_")}
    for key in retired:
        monkeypatch.setenv(key, "retired")
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg, title="Scoped child", workflow_name="code", contexts=[],
        owner="marc", agent="claude", status="active", description="Do the work.",
    )
    monkeypatch.setattr("coga.launch.shutil.which", lambda name, **kwargs: f"/usr/bin/{name}")
    seen: dict[str, object] = {}

    def fake_spawn(cfg, ref_obj, ticket, agent, *, env, **kwargs):  # type: ignore[no-untyped-def]
        tmpdir = Path(env["TMPDIR"])
        seen["tmpdir"] = tmpdir
        seen["tmp_exists"] = tmpdir.is_dir()
        assert retired.isdisjoint(env)
        assert env["TMP"] == env["TEMP"] == str(tmpdir)
        seen["system"] = env["COGA_SYSTEM_TMPDIR"]
        updated = Ticket.read(ref_obj.ticket_path)
        updated.frontmatter["status"] = "done"
        updated.frontmatter.pop("step", None)
        updated.write(ref_obj.ticket_path)
        return AgentSessionResult(0, "natural")

    monkeypatch.setattr("coga.launch.spawn_agent_session", fake_spawn)

    run = run_megalaunch(cfg, selection=[created["slug"]])

    assert run.counts["completed"] == 1
    tmp_root = run_state.tmp_root(cfg)
    assert seen["tmpdir"].parent == tmp_root and seen["tmp_exists"]
    assert {p.name for p in tmp_root.iterdir()} == {"checkout"}
    assert not (repo / ".coga" / "data").exists()


@windows_skip("POSIX signals to the parent")
def test_ctrl_c_on_a_stateful_script_stops_the_megalaunch_run(
    repo: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """The queue must not absorb the interrupt and start the next ticket."""
    import signal

    from coga.tasks import resolve_task

    cfg = load_config(repo)
    scripts = {
        # Ignores the interrupt it sends, so only the parent can end it.
        "First": f"""\
            import os, signal, time
            from pathlib import Path
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            Path({str(tmp_path / "pid")!r}).write_text(str(os.getpid()))
            os.kill(os.getppid(), signal.SIGINT)
            time.sleep(60)
            """,
        "Second": f"open({str(tmp_path / 'second')!r}, 'w').close()\n",
    }
    slugs = []
    for title, script in scripts.items():
        created = create_task(
            cfg=cfg, title=title, workflow_name="code", contexts=[],
            owner="marc", agent="claude", status="active", description="Do the work.",
        )
        slugs.append(created["slug"])
        _write(resolve_task(cfg, created["slug"]).task_dir / "ticket.py", script)
    _no_spawn(monkeypatch)

    # An earlier in-process launch can leave its own SIGINT handler behind.
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        with pytest.raises(KeyboardInterrupt):
            run_megalaunch(cfg, selection=slugs)
    finally:
        signal.signal(signal.SIGINT, previous)

    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "pid").read_text()), 0)
    assert not (tmp_path / "second").exists()


def test_megalaunch_script_phase_receives_the_child_scope(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coga.launch_script import ScriptPhaseResult

    cfg = load_config(repo)
    created = create_task(
        cfg=cfg, title="Scripted child", workflow_name="code", contexts=[],
        owner="marc", agent="claude", status="active", description="Do the work.",
    )
    from coga.tasks import resolve_task

    task_dir = resolve_task(cfg, created["slug"]).task_dir
    assert task_dir is not None
    (task_dir / "ticket.py").write_text("raise SystemExit(0)\n")
    _no_spawn(monkeypatch)
    scopes: list[object] = []

    def fake_phase(cfg, ref, ticket, **kwargs):  # type: ignore[no-untyped-def]
        scope = kwargs["tmp_scope"]
        scopes.append(scope)
        assert scope.path.is_dir()
        return ScriptPhaseResult(exit_code=3, ticket=ticket)

    monkeypatch.setattr("coga.launch.run_script_phase", fake_phase)

    run = run_megalaunch(cfg, selection=[created["slug"]])

    assert run.counts["failed"] == 1
    assert len(scopes) == 1
    assert not scopes[0].path.exists()


# --- starting on a ticket branch ----------------------------------------------------


def _ticket_branch_with_published_log(git_repo) -> Path:
    """A `coga/` branch whose new `events.log` lines a session published to `main`."""
    from packaged.session_publish import publish_session

    log = git_repo.coga_os / "tasks" / "t" / "events.log"
    log.parent.mkdir(parents=True)
    (log.parent / "ticket.md").write_text("---\ntitle: t\n---\n", encoding="utf-8")
    log.write_text("2026-01-01 00:00 v1 [t] [system] created\n", encoding="utf-8")
    git_repo.git("add", "-A")
    git_repo.git("commit", "-qm", "add t")
    git_repo.git("push", "-q", "origin", "main")
    git_repo.git("checkout", "-qb", "coga/t")
    with log.open("a", encoding="utf-8") as stream:
        stream.write("2026-01-01 00:01 v1 [t] [system] script exited with code 2\n")
    result = publish_session(git_repo.coga_os)
    assert result.commit and any("git switch main" in n for n in result.notes), result
    assert git_repo.git("status", "--porcelain").strip()  # still dirty on the branch
    return log


def test_megalaunch_leaves_a_ticket_branch_whose_state_is_on_the_base(git_repo, capsys) -> None:
    from packaged.megalaunch import capture_start_branch

    log = _ticket_branch_with_published_log(git_repo)
    text = log.read_text(encoding="utf-8")

    assert capture_start_branch(load_config(git_repo.coga_os)) == "main"

    assert git_repo.git("branch", "--show-current").strip() == "main"
    assert git_repo.git("status", "--porcelain").strip() == ""
    assert log.read_text(encoding="utf-8") == text
    assert "switched from the ticket branch `coga/t` to `main`" in capsys.readouterr().err


def test_megalaunch_refuses_an_unmigrated_shared_log_on_a_ticket_branch(git_repo) -> None:
    """The retired `coga/log.md` is not Coga state: nothing carries it."""
    from packaged.megalaunch import StartBranchError, capture_start_branch

    _ticket_branch_with_published_log(git_repo)
    shared = git_repo.coga_os / "log.md"
    shared.write_text("2026-01-01 00:02 v1 [t] [system] shared line\n", encoding="utf-8")

    with pytest.raises(StartBranchError, match=r"outside Coga state: coga/log\.md"):
        capture_start_branch(load_config(git_repo.coga_os))
    assert git_repo.git("branch", "--show-current").strip() == "coga/t"
    assert "shared line" in shared.read_text(encoding="utf-8")


def test_megalaunch_refuses_a_ticket_branch_with_code_changes(git_repo) -> None:
    from packaged.megalaunch import StartBranchError, capture_start_branch

    _ticket_branch_with_published_log(git_repo)
    (git_repo.root / "code.py").write_text("x = 1\n", encoding="utf-8")

    with pytest.raises(StartBranchError, match=r"outside Coga state: code\.py"):
        capture_start_branch(load_config(git_repo.coga_os))
    assert git_repo.git("branch", "--show-current").strip() == "coga/t"
    assert (git_repo.root / "code.py").exists()


def test_megalaunch_refuses_a_ticket_branch_with_unpublished_state(git_repo) -> None:
    from packaged.megalaunch import StartBranchError, capture_start_branch

    log = _ticket_branch_with_published_log(git_repo)
    with log.open("a", encoding="utf-8") as stream:
        stream.write("2026-01-01 00:03 v1 [t] [system] not yet published\n")
    text = log.read_text(encoding="utf-8")

    with pytest.raises(StartBranchError, match=r"lacks this Coga state: .*events\.log.*coga sync"):
        capture_start_branch(load_config(git_repo.coga_os))
    assert git_repo.git("branch", "--show-current").strip() == "coga/t"
    assert log.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("route", ["sweep", "directory", "pick", "dependency"])
def test_budget_shared_across_agent_steps_and_relaunches(
    repo: Path, monkeypatch: pytest.MonkeyPatch, route: str,
) -> None:
    from coga.blackboard import append_blocker

    cfg = load_config(repo)
    monkeypatch.setattr("coga.launch.shutil.which", lambda name, **kw: f"/usr/bin/{name}")
    monkeypatch.delenv("COGA_REPL_SESSION_LIMIT", raising=False)
    monkeypatch.delenv("COGA_MEGALAUNCH_TASK_BUDGET", raising=False)
    directory = "batch" if route == "directory" else None
    tasks = [create_task(
        cfg=cfg, title=title, directory=directory, workflow_name="code",
        contexts=[], owner="marc", agent="claude", status="active", description="Do the work.",
    ) for title in ("Alpha", "Beta")]
    for task in tasks:
        path = task["path"] / "ticket.md"
        ticket = Ticket.read(path)
        ticket.workflow["steps"][1]["assignee"] = "agent"
        ticket.write(path)
    first, second = [t["slug"] for t in tasks]
    seen = []

    def spawn(cfg, ref, ticket, agent, **kwargs):
        seen.append((ref.id_slug, kwargs["session_limit"], kwargs["wrap_delay"]))
        if route == "dependency" and len(seen) == 1:
            ticket.frontmatter["status"] = "blocked"
            ticket.write(ref.ticket_path)
            append_blocker(ref.ticket_path, actor="claude", reason=f"Depends on {second}")
        else:
            if ticket.step == "1 (implement)" and route != "dependency":
                ticket.frontmatter["step"] = "2 (review)"
            else:
                ticket.frontmatter["status"] = "done"
                ticket.frontmatter.pop("step", None)
            ticket.write(ref.ticket_path)
        return AgentSessionResult(0, "done", done_signalled=True, elapsed_seconds=2400)

    monkeypatch.setattr("coga.launch.spawn_agent_session", spawn)
    result = run_megalaunch(cfg, directory=directory, selection=[first, second] if route == "pick" else None)
    assert result.counts["completed"] == 2, result.results
    initial = (None, None) if os.name == "nt" else (3600, 3000)
    later = (None, None) if os.name == "nt" else (1200, 600)
    if route == "dependency":
        assert seen == [(first, *initial), (second, *initial), (first, *later)]
    else:
        assert seen == [(slug, *caps) for slug in (first, second) for caps in (initial, later)]


def test_queue_caps_and_disarms(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from packaged.megalaunch import QueueLimits
    from coga.session_limits import resolve_task_budget
    from coga.config import ConfigError

    with (repo / "coga.toml").open("a") as stream:
        stream.write("\n[launch]\nmegalaunch_task_budget = 3600\n")
    cfg = load_config(repo)
    monkeypatch.delenv("COGA_MEGALAUNCH_TASK_BUDGET", raising=False)
    assert resolve_task_budget(cfg, default=None) == 3600
    for value in ("inf", "NaN", "later", ""):
        monkeypatch.setenv("COGA_MEGALAUNCH_TASK_BUDGET", value)
        with pytest.raises(ConfigError, match="COGA_MEGALAUNCH_TASK_BUDGET"):
            resolve_task_budget(cfg, default=3600)
    monkeypatch.setenv("COGA_MEGALAUNCH_TASK_BUDGET", "0")
    assert resolve_task_budget(cfg, default=3600) is None
    limits = QueueLimits(900, 900, 3600)
    assert limits.for_ticket("a").caps()[0] == 900
    limits.debit("a", 2400)
    assert limits.for_ticket("a").caps() == (900, None if os.name == "nt" else 450)
    limits.debit("a", 700)
    assert limits.for_ticket("a").caps() == (500, None if os.name == "nt" else -100)
    limits.debit("a", 500)
    assert limits.for_ticket("a").caps()[0] == 0
    assert limits.for_ticket("b").caps()[0] == 900
    assert QueueLimits(None, 900, None).for_ticket("a").caps()[0] == 900


def test_budget_handoff_blocks_once_and_requires_human(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from coga.blackboard import scan_blockers, update_blackboard
    from coga.repl_supervisor import ReplOutcome
    from coga.taskfile import read_blackboard
    from typer.testing import CliRunner

    cfg = load_config(repo)
    task = create_task(
        cfg=cfg, title="Long build", workflow_name="code", contexts=[],
        owner="marc", agent="claude", status="active", description="Do the work.",
    )
    slug = task["slug"]
    monkeypatch.setattr("coga.launch.shutil.which", lambda name, **kw: f"/usr/bin/{name}")
    monkeypatch.setenv("COGA_MEGALAUNCH_TASK_BUDGET", "1200")
    reason = f"session limit: resume with coga launch {slug}"

    def spawn(cfg, ref, ticket, agent, **kwargs):
        assert kwargs["session_limit"] == 1200
        update_blackboard(ref.ticket_path, lambda text: text + f"\nRan build. Tests remain. PID unknown. coga launch {slug}\n")
        result = CliRunner().invoke(cli_app, ["block", "--task", slug, "--reason", reason])
        assert result.exit_code == 0, result.output
        return AgentSessionResult(0, "done", done_signalled=True, elapsed_seconds=1200)

    monkeypatch.setattr("coga.launch.spawn_agent_session", spawn)
    # Run the dependency drain, which an explicit pick would skip.
    run = run_megalaunch(cfg)
    assert not run.results[0].drained
    assert run.results[0].outcome == "blocked" and run.results[0].detail == reason
    board = read_blackboard(task["path"] / "ticket.md")
    assert "Tests remain. PID unknown" in board
    assert [b.reason for b, _ in scan_blockers(board) if not b.resolved] == [reason]
    monkeypatch.setattr("coga.launch.spawn_agent_session", lambda *a, **kw:
                        AgentSessionResult(124, "timeout", "session limit reached (1200s, reported denials 0)"))
    run = run_megalaunch(cfg, selection=[slug])
    assert run.results[0].outcome == "failed"
    assert "session limit reached" in render_run_summary(run)

    prompts = []

    def resume(cmd, env, **kwargs):
        assert kwargs["session_limit"] is None
        prompts.append(" ".join(cmd))
        return ReplOutcome(0, "natural")

    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("coga.launch.spawn_agent_session", spawn_agent_session)
    monkeypatch.setattr("coga.launch.run_with_done_marker", resume)
    result = CliRunner().invoke(cli_app, ["launch", slug])
    assert result.exit_code == 0, (result.output, result.exception)
    assert len(prompts) == 1
    assert "Resolve the open blocker first" in prompts[0] and reason in prompts[0]


def test_megalaunch_has_no_default_session_limit(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The recurring 2 h default stays out of megalaunch: with its task budget
    disarmed, a session runs without any wall-clock cap."""
    cfg = load_config(repo)
    task = create_task(
        cfg=cfg, title="Alpha", workflow_name="code", contexts=[],
        owner="marc", agent="claude", status="active", description="Do the work.",
    )
    monkeypatch.delenv("COGA_REPL_SESSION_LIMIT", raising=False)
    monkeypatch.setenv("COGA_MEGALAUNCH_TASK_BUDGET", "0")
    seen = []

    def spawn(cfg, ref, ticket, agent, **kwargs):
        seen.append(kwargs["session_limit"])
        ticket.frontmatter["status"] = "done"
        ticket.frontmatter.pop("step", None)
        ticket.write(ref.ticket_path)
        return AgentSessionResult(0, "done", done_signalled=True, elapsed_seconds=1)

    monkeypatch.setattr("coga.launch.spawn_agent_session", spawn)
    run_megalaunch(cfg, selection=[task["slug"]])
    assert seen == [None]


@pytest.mark.parametrize("spent", [2400, 3100, 3600])
def test_budget_across_script_and_late_prompt(
    repo: Path, monkeypatch: pytest.MonkeyPatch, spent: int,
) -> None:
    from coga.repl_supervisor import ReplOutcome

    cfg = load_config(repo)
    task = create_task(
        cfg=cfg, title="Late step", workflow_name="code", contexts=[],
        owner="marc", agent="claude", status="active", description="Do work.",
    )
    path = task["path"] / "ticket.md"
    ticket = Ticket.read(path)
    ticket.workflow["steps"][1].update(assignee="agent", run="fixture/compute")
    ticket.write(path)
    _write(repo / "workflows/_scripts/fixture/compute/run.py", "print('script phase')\n")
    monkeypatch.setenv("COGA_MEGALAUNCH_TASK_BUDGET", "3600")
    monkeypatch.setattr("coga.launch.shutil.which", lambda name, **kw: f"/usr/bin/{name}")
    calls = []

    def supervisor(cmd, env, **kwargs):
        calls.append(kwargs["session_limit"])
        if len(calls) == 1:
            current = Ticket.read(path)
            current.frontmatter["step"] = "2 (review)"
            current.write(path)
            return ReplOutcome(0, "done", done_signalled=True, elapsed_seconds=spent)
        assert "coga unblock late-step --answer" in kwargs["wrap_request"]
        assert ("Coga session limit approaching" in " ".join(cmd)) == (spent >= 3000 and os.name != "nt")
        return ReplOutcome(124, "timeout", "session limit reached")

    monkeypatch.setattr("coga.launch.run_with_done_marker", supervisor)
    run = run_megalaunch(cfg)
    assert calls == ([3600] if spent == 3600 else [3600, 3600-spent]), run.results
    assert run.results[0].outcome == "failed"
    assert ("session limit exhausted" if spent == 3600 else "session limit reached") in run.results[0].detail
    calls.clear()
    # Another invocation starts a new clock, even for a previously failed task.
    monkeypatch.setattr("coga.launch.run_with_done_marker", lambda *a, **kw:
                        calls.append(kw["session_limit"]) or ReplOutcome(124, "timeout"))
    run_megalaunch(cfg)
    assert calls == [3600]


@pytest.mark.parametrize(("child", "code", "row", "status"), [
    ("script", 17, "failed", 1), ("script", 0, "completed", 0),
    ("agent", 17, "completed", 0), ("agent", 0, "completed", 0),
])
def test_queue_ticket_removed_by_child(
    repo: Path, monkeypatch: pytest.MonkeyPatch, child: str, code: int, row: str, status: int,
) -> None:
    from typer.testing import CliRunner
    from coga import launch

    task = _ticket(load_config(repo), "Self deleting")
    if child == "script":
        _write(task["path"] / "ticket.py", f"""
            from pathlib import Path
            Path(__file__).with_name("ticket.md").unlink()
            raise SystemExit({code})
        """)
    observed = []
    real_run = launch.run_ticket

    def record(*args):
        result = real_run(*args)
        observed.append(result)
        return result

    def spawn(cfg, ref, *args, **kwargs):
        assert child == "agent"
        ref.ticket_path.unlink()
        return AgentSessionResult(code, "natural")

    monkeypatch.setattr(launch, "run_ticket", record)
    monkeypatch.setattr(launch, "spawn_agent_session", spawn)
    monkeypatch.setattr(launch, "run_enter_before_step", lambda *a: True)
    monkeypatch.setattr(launch.shutil, "which", lambda name: name)
    monkeypatch.setattr("packaged.megalaunch.notification.post", lambda *a, **kw: None)
    monkeypatch.setattr("coga.launch_script.post", lambda *a, **kw: None)
    result = CliRunner().invoke(app, ["megalaunch"])
    assert result.exit_code == status, result.output
    assert f"{task['slug']}: {row}" in result.output
    assert [(r.reason, r.exit_code, r.entered) for r in observed] == [("gone", code, True)]


def test_queue_consecutive_override_and_unchanged_after_unblock(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from coga.blackboard import append_blocker
    from coga.taskfile import replace_blackboard

    cfg = load_config(repo)
    task = _ticket(cfg, "Resume", status="blocked")
    path = task["path"] / "ticket.md"
    ticket = Ticket.read(path)
    ticket.workflow["steps"][1]["assignee"] = "agent"
    ticket.write(path)
    append_blocker(path, "agent:claude", "Need input")
    agents = []

    def spawn(cfg, ref, ticket, agent, **kwargs):
        agents.append(agent.name)
        if ticket.status == "blocked":
            ticket.frontmatter["status"] = "active"
            ticket.write(path)
            replace_blackboard(path, "")
        elif ticket.step == "1 (implement)":
            ticket.frontmatter["step"] = "2 (review)"
            ticket.write(path)
        return AgentSessionResult(0, "natural")

    monkeypatch.setattr("coga.launch.spawn_agent_session", spawn)
    monkeypatch.setattr("coga.launch.shutil.which", lambda name: name)
    first = run_megalaunch(cfg, selection=[task["slug"]], agent_override="codex")
    assert first.results[0].outcome == "failed" and agents == ["codex"]
    second = run_megalaunch(cfg, selection=[task["slug"]], agent_override="codex")
    assert second.results[0].outcome == "failed" and agents == ["codex"] * 3


# --- passes, failures and the morning summary -----------------------------------------


def _edit(task: dict, **fields) -> None:
    path = Path(task["path"]) / "ticket.md"
    ticket = Ticket.read(path)
    for key, value in fields.items():
        if value is None:
            ticket.frontmatter.pop(key, None)
        else:
            ticket.frontmatter[key] = value
    ticket.write(path)


def _block_on(task: dict, *reasons: str) -> None:
    from coga.blackboard import append_blocker

    for reason in reasons:
        append_blocker(Path(task["path"]) / "ticket.md", actor="claude", reason=reason)
    _edit(task, status="blocked")


def _fail_exit(task: dict) -> None:
    from coga.blackboard import update_blackboard
    from coga.step_scripts import record_exit_failure

    update_blackboard(
        Path(task["path"]) / "ticket.md",
        lambda region: record_exit_failure(region, "push rejected.", "Recover it."),
    )


def _spawns(monkeypatch: pytest.MonkeyPatch, *actions) -> list[str]:
    """Each launch consumes one action: a callable run on the ref (returning an
    exit code or None), or an int exit code. Afterwards tickets finish."""
    monkeypatch.setattr("coga.launch.shutil.which", lambda name, **kwargs: f"/usr/bin/{name}")
    launched: list[str] = []
    pending = list(actions)

    def spawn(cfg, ref, ticket, agent, **kwargs):  # type: ignore[no-untyped-def]
        launched.append(ref.id_slug)
        action = pending.pop(0) if pending else _finish
        code = action if isinstance(action, int) else action(ref)
        if code == 127:
            return AgentSessionResult(127, "natural", exec_failed=True)
        return AgentSessionResult(code or 0, "natural")

    monkeypatch.setattr("coga.launch.spawn_agent_session", spawn)
    return launched


def _finish(ref) -> None:
    ticket = Ticket.read(ref.ticket_path)
    ticket.frontmatter["status"] = "done"
    ticket.frontmatter.pop("step", None)
    ticket.write(ref.ticket_path)


def _rows(run) -> list[tuple[str, str, int]]:
    return [(row.slug, row.outcome, row.pass_number) for row in run.results]


@pytest.mark.parametrize("arrival", ["unblocked", "created", "later-in-pass"])
def test_megalaunch_picks_up_work_that_becomes_ready_during_the_run(
    repo: Path, monkeypatch: pytest.MonkeyPatch, arrival: str,
) -> None:
    cfg = load_config(repo)
    late = _ticket(cfg, "Late")
    first = _ticket(cfg, "Middle")
    _edit(first, created="2026-01-02 10:00")
    _edit(late, created="2026-01-03 10:00" if arrival == "later-in-pass" else "2026-01-01 10:00")
    if arrival == "created":
        import shutil

        shutil.rmtree(late["path"])
    else:
        _block_on(late, "Which region?")

    def ready(ref) -> None:
        if arrival == "created":
            _ticket(cfg, "Late")
        else:
            from coga.blackboard import resolve_blockers_text, open_blockers, update_blackboard

            path = Path(late["path"]) / "ticket.md"
            answers = {blocker: "eu" for blocker in open_blockers(path)}
            update_blackboard(path, lambda r: resolve_blockers_text(r, "marc", answers))
            _edit(late, status="active")
        _finish(ref)

    launched = _spawns(monkeypatch, ready)

    run = run_megalaunch(cfg)

    assert launched == [first["slug"], late["slug"]]
    assert run.counts["completed"] == 2 and len(run.results) == 2
    summary = render_run_summary(run)
    if arrival == "later-in-pass":
        assert run.passes == 2
    else:
        assert _rows(run)[-1] == (late["slug"], "completed", 2)
        assert run.passes == 3
        assert "Passes: 3\nStopped: no launchable work left" in summary
        assert f"- {late['slug']}: completed - {late['slug']}: task is done (pass 2)" in summary


def test_megalaunch_empty_sweep_is_one_pass(repo: Path, monkeypatch) -> None:
    from packaged.megalaunch import _drain_post_text

    _no_spawn(monkeypatch)
    run = run_megalaunch(load_config(repo))
    assert (run.passes, run.stop_reason, run.results) == (1, "no launchable work left", [])
    assert "Passes: 1\nStopped: no launchable work left" in render_run_summary(run)
    assert _drain_post_text(run) is None


def test_megalaunch_pick_runs_once_without_a_drain(repo: Path, monkeypatch) -> None:
    cfg = load_config(repo)
    pick = _ticket(cfg, "Pick")
    waiting = _ticket(cfg, "Waiting")
    _block_on(waiting, f"Depends on {pick['slug']}")
    launched = _spawns(monkeypatch)

    run = run_megalaunch(cfg, selection=[pick["slug"]])

    assert launched == [pick["slug"]]
    assert (run.passes, run.stop_reason) == (1, "selection finished")
    assert "(pass" not in render_run_summary(run)


def test_megalaunch_survives_its_directory_being_retired(repo: Path, monkeypatch) -> None:
    import shutil

    cfg = load_config(repo)
    task = create_task(
        cfg=cfg, title="Only", directory="batch", workflow_name="code", contexts=[],
        owner="marc", agent="claude", status="active", description="Do the work.",
    )
    launched = _spawns(monkeypatch, lambda ref: shutil.rmtree(repo / "tasks" / "batch"))

    run = run_megalaunch(cfg, directory="batch")

    assert launched == [task["slug"]]
    assert _rows(run) == [(task["slug"], "completed", 1)]
    assert (run.passes, run.stop_reason) == (2, "no launchable work left")


@pytest.mark.parametrize("mode", ["sweep", "pick"])
def test_megalaunch_reports_each_failure_once_and_moves_on(
    repo: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    cfg = load_config(repo)
    tasks = [_ticket(cfg, f"Task {n}") for n in range(1, 6)]
    slugs = [task["slug"] for task in tasks]
    for number, task in enumerate(tasks):
        _edit(task, created=f"2026-01-0{number + 1} 10:00")
    launched = _spawns(monkeypatch, 1, 127, 2, lambda ref: None)

    run = run_megalaunch(cfg, selection=slugs if mode == "pick" else None)

    assert launched == slugs
    assert [(row.slug, row.outcome) for row in run.results] == [
        *((slug, "failed") for slug in slugs[:4]), (slugs[4], "completed")]
    assert [row.detail for row in run.results[:4]] == [
        "agent exited with code 1", "agent could not start (exited with code 127)",
        "agent exited with code 2", "agent exited without changing task state",
    ]
    assert run.passes == (1 if mode == "pick" else 2)


@pytest.mark.parametrize("broken", [b"---\ntitle: [\n---\n", b"\xff"])
def test_megalaunch_reports_an_unreadable_ticket_and_runs_the_next(
    repo: Path, monkeypatch, broken: bytes,
) -> None:
    cfg = load_config(repo)
    bad, good = _ticket(cfg, "Aaa bad"), _ticket(cfg, "Bbb good")
    (Path(bad["path"]) / "ticket.md").write_bytes(broken)
    launched = _spawns(monkeypatch)

    run = run_megalaunch(cfg)

    assert launched == [good["slug"]]
    failed = [row for row in run.results if row.slug == bad["slug"]]
    assert len(failed) == 1 and failed[0].outcome == "failed" and not failed[0].launched
    assert "unreadable ticket" in failed[0].detail
    assert run.passes == 2


def test_megalaunch_does_not_drain_a_ticket_that_failed_in_this_run(repo: Path, monkeypatch) -> None:
    """A failed exit can leave a blocked ticket whose dependency is finished."""
    cfg = load_config(repo)
    done = _ticket(cfg, "Dependency")
    _edit(done, status="done", step=None)
    task = _ticket(cfg, "Worker")
    path = Path(task["path"]) / "ticket.md"

    def block_then_fail(ref) -> None:
        _block_on(task, f"Depends on {done['slug']}")
        _fail_exit(task)

    launched = _spawns(monkeypatch, block_then_fail)
    run = run_megalaunch(cfg)

    assert launched == [task["slug"]]
    assert _rows(run) == [(task["slug"], "failed", 1)]
    assert "push rejected" in run.results[0].detail
    assert Ticket.read(path).status == "blocked"
    assert "automatically resolved" not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize(("when", "scope"), [
    ("in-run", "same"), ("earlier", "same"), ("earlier", "other-owner"),
    ("earlier", "other-directory"),
])
def test_megalaunch_keeps_asks_on_a_failed_handoff_open(
    repo: Path, monkeypatch: pytest.MonkeyPatch, when: str, scope: str,
) -> None:
    from coga.blackboard import open_blockers, update_blackboard
    from coga.step_scripts import _clear_exit_failure

    cfg = load_config(repo)
    prerequisite = _ticket(cfg, "Aaa prerequisite")
    dependent = create_task(
        cfg=cfg, title="Dependent", directory="batch", workflow_name="code", contexts=[],
        owner="marc", agent="claude", status="active", description="Do the work.",
    )
    _block_on(dependent, f"Depends on {prerequisite['slug']}")
    if scope == "other-owner":
        _edit(prerequisite, owner="lea")

    def done_but_not_handed_off(ref=None) -> None:
        _edit(prerequisite, status="done", step=None)
        _fail_exit(prerequisite)

    if when == "in-run":
        launched = _spawns(monkeypatch, done_but_not_handed_off)
    else:
        done_but_not_handed_off()
        launched = _spawns(monkeypatch)
    directory = "batch" if scope == "other-directory" else None

    run = run_megalaunch(cfg, directory=directory)

    assert launched == ([prerequisite["slug"]] if when == "in-run" else [])
    assert len(open_blockers(Path(dependent["path"]) / "ticket.md")) == 1
    assert (dependent["slug"], "skipped-unresolved-blocker") in [r[:2] for r in _rows(run)]
    assert [r[1] for r in _rows(run) if r[0] == prerequisite["slug"]] == (
        ["failed"] if when == "in-run" else [])

    # A fresh run after recovery releases it.
    launched.clear()
    assert run_megalaunch(cfg, directory=directory).counts["launched"] == 0
    update_blackboard(Path(prerequisite["path"]) / "ticket.md", _clear_exit_failure)
    run = run_megalaunch(cfg, directory=directory)
    assert launched == [dependent["slug"]] and run.counts["drained"] == 1


@pytest.mark.parametrize("deleted", [False, True])
def test_megalaunch_failed_prerequisite_holds_every_ask_that_names_it(
    repo: Path, monkeypatch: pytest.MonkeyPatch, deleted: bool,
) -> None:
    """Deleting a failed ticket later in the run is not a retirement."""
    import shutil

    from coga.blackboard import read_blockers

    cfg = load_config(repo)
    failed, finished = _ticket(cfg, "Aaa failed"), _ticket(cfg, "Bbb finished")
    dependent = _ticket(cfg, "Dependent")
    _block_on(dependent, f"Needs {failed['slug']} and {finished['slug']}",
              f"Needs {finished['slug']}")

    def fail(ref) -> None:
        _edit(failed, status="done", step=None)
        _fail_exit(failed)

    def finish_and_retire(ref) -> None:
        if deleted:
            shutil.rmtree(failed["path"])
        shutil.rmtree(finished["path"])  # a normal retirement still counts

    launched = _spawns(monkeypatch, fail, finish_and_retire)
    run = run_megalaunch(cfg)

    assert launched == [failed["slug"], finished["slug"]]
    blockers = read_blockers(Path(dependent["path"]) / "ticket.md")
    assert [blocker.resolved for blocker in blockers] == [False, True]
    assert Ticket.read(dependent["path"] / "ticket.md").status == "blocked"
    assert run.counts["failed"] == 1


@pytest.mark.parametrize("partial", [False, True])
def test_megalaunch_leaves_a_dependent_with_a_failed_exit_alone(
    repo: Path, monkeypatch: pytest.MonkeyPatch, partial: bool,
) -> None:
    from coga.blackboard import update_blackboard
    from coga.step_scripts import _clear_exit_failure

    cfg = load_config(repo)
    done = _ticket(cfg, "Dependency")
    _edit(done, status="done", step=None)
    broken, ready = _ticket(cfg, "Broken"), _ticket(cfg, "Ready")
    _block_on(broken, f"Depends on {done['slug']}", *(["Which region?"] if partial else []))
    _fail_exit(broken)
    _block_on(ready, f"Depends on {done['slug']}")
    path = Path(broken["path"]) / "ticket.md"
    before = path.read_bytes()
    launched = _spawns(monkeypatch)

    run = run_megalaunch(cfg)

    assert launched == [ready["slug"]]
    assert path.read_bytes() == before
    (row,) = [row for row in run.results if row.slug == broken["slug"]]
    assert row.outcome == "skipped-exit-failure" and not row.launched
    assert "push rejected" in row.detail

    update_blackboard(path, _clear_exit_failure)
    launched.clear()
    run_megalaunch(cfg)
    assert launched == ([] if partial else [broken["slug"]])


def test_megalaunch_relaunches_after_an_owner_handoff_with_the_same_budget(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The second chain gets its own row and what is left of the time budget."""
    cfg = load_config(repo)
    monkeypatch.setattr("coga.launch.shutil.which", lambda name, **kw: f"/usr/bin/{name}")
    monkeypatch.setenv("COGA_MEGALAUNCH_TASK_BUDGET", "3600")
    _write(repo / "workflows" / "gated.md", """
        ---
        name: gated
        steps:
          - name: implement
            assignee: agent
          - name: review
            assignee: owner
          - name: finish
            assignee: agent
        ---
        ## implement
        Write it.
        ## review
        Review it.
        ## finish
        Finish it.
    """)
    gated = _ticket(cfg, "Aaa gated", workflow="gated", step=None)
    other = _ticket(cfg, "Bbb other")
    limits: list[tuple[str, float | None]] = []

    def spawn(cfg, ref, ticket, agent, **kwargs):  # type: ignore[no-untyped-def]
        limits.append((ref.id_slug, kwargs["session_limit"]))
        if ref.id_slug == other["slug"]:
            _edit(gated, step="3 (finish)")  # the owner passes the gate
            _finish(ref)
        elif ticket.step == "1 (implement)":
            _edit(gated, step="2 (review)")
        else:
            _finish(ref)
        return AgentSessionResult(0, "done", done_signalled=True, elapsed_seconds=1000)

    monkeypatch.setattr("coga.launch.spawn_agent_session", spawn)
    run = run_megalaunch(cfg)

    assert [row.detail for row in run.results if row.outcome == "failed"] == []
    assert _rows(run) == [
        (gated["slug"], "completed", 1), (other["slug"], "completed", 1),
        (gated["slug"], "completed", 2),
    ]
    assert run.counts["launched"] == 3
    if os.name != "nt":
        assert [cap for slug, cap in limits if slug == gated["slug"]] == [3600, 2600]


def test_megalaunch_drains_a_ticket_at_most_once_per_run(repo: Path, monkeypatch) -> None:
    cfg = load_config(repo)
    done, later = _ticket(cfg, "Done"), _ticket(cfg, "Later")
    _edit(done, status="done", step=None)
    _edit(later, status="done", step=None)
    waiting = _ticket(cfg, "Waiting")
    _block_on(waiting, f"Depends on {done['slug']}")
    launched = _spawns(monkeypatch, lambda ref: _block_on(waiting, f"Depends on {later['slug']}"))

    run = run_megalaunch(cfg)

    assert launched == [waiting["slug"]]
    assert _rows(run) == [(waiting["slug"], "blocked", 1)]
    assert run.passes == 2


def test_queue_run_keeps_launches_and_failures_and_only_the_latest_skip(repo: Path) -> None:
    from packaged.megalaunch import MegalaunchResult, QueueLimits, QueueRun

    run = QueueRun(load_config(repo), QueueLimits(None, None, None), None, 8)
    row = MegalaunchResult
    run.record(row("a", "skipped-human-gate", "old"))
    run.record(row("b", "completed", "done", launched=True))
    run.pass_number = 2
    run.record(row("a", "skipped-human-gate", "new"))
    assert [(r.slug, r.detail, r.pass_number) for r in run.results] == [("a", "new", 2), ("b", "done", 1)]
    run.record(row("a", "completed", "ran", launched=True))
    run.record(row("a", "skipped-human-gate", "later"))
    run.record(row("b", "failed", "enter script: no"))
    assert [(r.slug, r.detail) for r in run.results] == [
        ("b", "done"), ("a", "ran"), ("b", "enter script: no")]
    assert run.failed == {"b"}


def test_queue_run_shows_an_exit_failure_found_after_a_launch(repo: Path) -> None:
    from packaged.megalaunch import MegalaunchResult, QueueLimits, QueueRun

    run = QueueRun(load_config(repo), QueueLimits(None, None, None), None, 8)
    row = MegalaunchResult
    run.record(row("a", "completed", "handed off", launched=True))
    run.record(row("a", "skipped-exit-failure", "old"))
    run.record(row("a", "skipped-exit-failure", "new"))
    assert [(r.outcome, r.detail) for r in run.results] == [
        ("completed", "handed off"), ("skipped-exit-failure", "new")]
    run.record(row("a", "skipped-human-gate", "recovered"))
    assert [(r.outcome, r.detail) for r in run.results] == [("completed", "handed off")]


@pytest.mark.parametrize("where", ["sweep", "drain", "pick", "check"])
def test_megalaunch_isolates_an_unexpected_error_to_its_ticket(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys, where: str,
) -> None:
    import packaged.megalaunch as command

    cfg = load_config(repo)
    bad, good = _ticket(cfg, "Aaa bad"), _ticket(cfg, "Bbb good")
    if where == "drain":
        done = _ticket(cfg, "Dependency")
        _edit(done, status="done", step=None)
        _block_on(bad, f"Depends on {done['slug']}")
        _block_on(good, f"Depends on {done['slug']}")
    owner, target = {
        "drain": (command, "_release_for_launch"), "check": (command, "_prepare_for_launch"),
    }.get(where, (command.launch, "prepare_agent_launch"))
    real = getattr(owner, target)

    def explode(*args, **kwargs):  # type: ignore[no-untyped-def]
        if any(getattr(arg, "id_slug", None) == bad["slug"] for arg in args):
            raise RuntimeError("boom")
        return real(*args, **kwargs)

    monkeypatch.setattr(owner, target, explode)
    launched = _spawns(monkeypatch)
    selection = [bad["slug"], good["slug"]] if where in {"pick", "check"} else None

    run = run_megalaunch(cfg, selection=selection)

    assert launched == [good["slug"]]
    (row,) = [row for row in run.results if row.slug == bad["slug"]]
    assert (row.outcome, row.detail, row.launched) == ("failed", "RuntimeError: boom", False)
    assert "Traceback" in capsys.readouterr().err


@pytest.mark.parametrize("error", [KeyboardInterrupt, "layout"])
def test_megalaunch_propagates_interrupts_and_queue_errors(
    repo: Path, monkeypatch: pytest.MonkeyPatch, error,
) -> None:
    from coga.tasks import TaskLayoutError

    cfg = load_config(repo)
    _ticket(cfg, "Aaa"), _ticket(cfg, "Bbb")

    def action(ref):  # type: ignore[no-untyped-def]
        if error == "layout":
            (repo / "tasks" / "loose.md").write_text(
                "---\ntitle: Loose\nstatus: active\n---\n", encoding="utf-8")
            _finish(ref)
            return
        raise error

    launched = _spawns(monkeypatch, action)
    with pytest.raises(TaskLayoutError if error == "layout" else error):
        run_megalaunch(cfg)
    assert len(launched) == (2 if error == "layout" else 1)


@pytest.mark.parametrize("code", [0, 7])
def test_megalaunch_reports_a_script_that_breaks_its_ticket(
    repo: Path, monkeypatch: pytest.MonkeyPatch, code: int,
) -> None:
    cfg = load_config(repo)
    bad, good = _ticket(cfg, "Aaa bad"), _ticket(cfg, "Bbb good")
    broken = "---\ntitle: [\n---\n"
    (Path(bad["path"]) / "ticket.py").write_text(
        "import os, sys\nfrom pathlib import Path\n"
        f"Path(os.environ['COGA_TASK_TICKET']).write_text({broken!r})\n"
        f"print('the cause', file=sys.stderr)\nsys.exit({code})\n", encoding="utf-8")
    monkeypatch.setattr("coga.launch_script.post", lambda *args, **kwargs: None)
    launched = _spawns(monkeypatch)

    run = run_megalaunch(cfg)

    assert launched == [good["slug"]]
    (row,) = [row for row in run.results if row.slug == bad["slug"]]
    assert row.outcome == "failed" and row.launched
    assert ("unreadable ticket" in row.detail if code == 0
            else row.detail == "script exited with code 7: the cause")


@pytest.mark.parametrize("flag", ["--max-tasks", "--stop-by"])
def test_megalaunch_refuses_removed_limits_before_any_work(
    repo: Path, monkeypatch: pytest.MonkeyPatch, flag: str,
) -> None:
    from typer.testing import CliRunner

    _ticket(load_config(repo), "Ready")
    _no_spawn(monkeypatch)
    result = CliRunner().invoke(app, ["megalaunch", flag, "1"])
    assert result.exit_code == 2, result.output


def test_megalaunch_cli_exits_1_after_a_failure_and_posts_the_stop_reason(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from typer.testing import CliRunner

    cfg = load_config(repo)
    _ticket(cfg, "Aaa bad"), _ticket(cfg, "Bbb good")
    _spawns(monkeypatch, 3)
    posts: list[str] = []
    monkeypatch.setattr("packaged.megalaunch.notification.post", lambda cfg, msg: posts.append(msg))

    result = CliRunner().invoke(app, ["megalaunch"])

    assert result.exit_code == 1
    assert "Passes: 2\nStopped: no launchable work left" in result.output
    (post,) = posts
    assert post.endswith("; 1 failed; 2 passes; stopped: no launchable work left")


@pytest.mark.parametrize("pick", [True, False])
def test_failed_handoff_is_reported_before_an_owner_gate(repo: Path, monkeypatch, pick):
    cfg = load_config(repo)
    task = _ticket(cfg, "Waiting for review", step="2 (review)")
    _fail_exit(task)
    _no_spawn(monkeypatch)

    run = run_megalaunch(cfg, selection=[task["slug"]] if pick else None)

    (row,) = run.results
    assert row.outcome == "skipped-exit-failure" and not row.launched
    assert "push rejected" in row.detail


def test_drain_rechecks_a_skipped_stub_after_a_later_launch(repo: Path, monkeypatch):
    cfg = load_config(repo)
    done = _ticket(cfg, "Dependency", status="done", step=None)
    stub = _ticket(cfg, "Aaa missing workflow", workflow=None, step=None)
    ready = _ticket(cfg, "Bbb ready")
    for task in (stub, ready):
        _block_on(task, f"Depends on {done['slug']}")

    def supply_workflow(ref):
        _edit(stub, workflow="code")
        _finish(ref)

    launched = _spawns(monkeypatch, supply_workflow)
    run = run_megalaunch(cfg)

    assert launched == [ready["slug"], stub["slug"]]
    assert run.counts["drained"] == 2 and len(run.results) == 2


@pytest.mark.parametrize("partial", [False, True])
def test_drain_preserves_an_exit_failure_recorded_while_checking_dependencies(
    repo: Path, monkeypatch, partial: bool,
):
    import packaged.megalaunch as command
    from coga.blackboard import open_blockers

    cfg = load_config(repo)
    done = _ticket(cfg, "Done", status="done", step=None)
    waiting = _ticket(cfg, "Waiting")
    _block_on(waiting, f"Needs {done['slug']}", *(["Which region?"] if partial else []))
    path = waiting["path"] / "ticket.md"
    before = open_blockers(path)
    check = command._finished_blocker_dependencies
    checks = 0

    def finish_check(run, blockers):
        nonlocal checks
        answers = check(run, blockers)
        checks += 1
        if checks == 2:
            _fail_exit(waiting)
        return answers

    monkeypatch.setattr(command, "_finished_blocker_dependencies", finish_check)
    launched = _spawns(monkeypatch)
    run = run_megalaunch(cfg)

    assert not launched and Ticket.read(path).status == "blocked"
    assert open_blockers(path) == before
    (row,) = run.results
    assert row.outcome == "failed" and "push rejected" in row.detail


@pytest.mark.parametrize("fail_enter", [False, True])
def test_megalaunch_reports_a_third_pass_after_an_owner_gate(
    repo: Path, monkeypatch, fail_enter: bool,
) -> None:
    from typer.testing import CliRunner
    from coga.step_scripts import StepScriptError

    cfg = load_config(repo)
    gated = _ticket(cfg, "Aaa gated")
    middle = _ticket(cfg, "Bbb middle", status="paused")
    _ticket(cfg, "Ccc last")
    entries = 0

    def enter(cfg, ref, workflow, scope):
        nonlocal entries
        if ref.id_slug == gated["slug"]:
            entries += 1
            if entries == 2 and fail_enter:
                raise StepScriptError("cannot reenter")
        return False

    def handoff(ref):
        _edit(gated, step="2 (review)")

    def activate(ref):
        _edit(middle, status="active")
        return 7

    def resume(ref):
        _edit(gated, step="1 (implement)")
        return 127

    monkeypatch.setattr("coga.launch.run_enter_before_step", enter)
    monkeypatch.setattr("packaged.megalaunch.notification.post", lambda *a, **kw: None)
    launched = _spawns(monkeypatch, handoff, activate, resume)
    result = CliRunner().invoke(app, ["megalaunch"])

    assert result.exit_code == 1
    assert "aaa-gated: completed" in result.output and " (pass 1)" in result.output
    assert "ccc-last: failed - agent exited with code 7 (pass 1)" in result.output
    assert "bbb-middle: failed - agent could not start (exited with code 127) (pass 2)" in result.output
    if fail_enter:
        assert "cannot reenter; the step did not run. (pass 3)" in result.output
        assert "Passes: 3" in result.output and "- failed: 3" in result.output
    else:
        assert "aaa-gated: completed - aaa-gated: task is done (pass 3)" in result.output
        assert "Passes: 4" in result.output and "- failed: 2" in result.output
    assert len(launched) == (3 if fail_enter else 4)
