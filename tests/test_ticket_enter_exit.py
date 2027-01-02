"""`git/ticket-enter` and `git/ticket-exit` against a real repo and a bare remote."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

import coga.launch as launch_module
from coga.blackboard import read_dev_fields
from coga.cli import app
from coga.config import load_config
from coga.create import create_task
from coga.launch import AgentSessionResult, launch
from coga.repl_supervisor import ReplOutcome
from coga.taskfile import read_blackboard
from coga.tasks import read_ticket, resolve_task
from coga.ticket import Ticket

_SCRIPTS = Path(__file__).resolve().parents[1] / "src/coga/resources/templates/coga/bootstrap/workflows/_scripts"

WORKFLOW = """---
name: te
description: Enter/exit test workflow.
enter: git/ticket-enter
exit: git/ticket-exit
steps:
  - name: implement
    assignee: agent
  - name: polish
    assignee: agent
  - name: review
    assignee: owner
---

## implement
Implement it.

## polish
Polish it.

## review
Review it.
"""


@pytest.fixture
def te(git_repo, monkeypatch):
    repo = git_repo
    with (repo.root / ".gitignore").open("a", encoding="utf-8") as stream:
        stream.write("coga/.coga/\n")
    with (repo.coga_os / "coga.local.toml").open("a", encoding="utf-8") as stream:
        stream.write("\n[notification.slack]\nenabled = false\n")
    (repo.coga_os / "workflows" / "te.md").write_text(WORKFLOW, encoding="utf-8")
    cfg = load_config(repo.coga_os)
    created = create_task(
        cfg=cfg, title="Branch work", workflow_name="te", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name, status="active", description="Do the work.",
    )
    other = create_task(
        cfg=cfg, title="Other work", workflow_name="te", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name, status="active", description="Do the work.",
    )
    ref = resolve_task(cfg, created["slug"])
    other_ref = resolve_task(cfg, other["slug"])
    repo.git("add", "-A")
    repo.git("commit", "-m", "Seed tickets")
    repo.git("push", "origin", "main")
    for key in [k for k in os.environ if k.startswith("COGA_") and k != "COGA_SYSTEM_TMPDIR"]:
        monkeypatch.delenv(key)
    monkeypatch.setattr(launch_module, "interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr(launch_module.shutil, "which", lambda name, **kwargs: f"/usr/bin/{name}")
    monkeypatch.setattr(launch_module.usage_tracking, "capture_session", lambda **kwargs: None)
    return repo, ref, other_ref


def _agent(monkeypatch, action):
    def fake(cmd, env, **kwargs):  # type: ignore[no-untyped-def]
        outcome = action(env)
        return outcome if isinstance(outcome, ReplOutcome) else ReplOutcome(0, "natural")

    monkeypatch.setattr(launch_module, "run_with_done_marker", fake)


def _invoke(*argv: str, env: dict | None = None):
    return CliRunner().invoke(app, list(argv), env=env)


def _branch(repo) -> str:
    return repo.git("branch", "--show-current").strip()


def _rel(repo, path: Path) -> str:
    return path.resolve().relative_to(repo.root.resolve()).as_posix()


def _show(repo, rev: str, path: Path) -> str:
    return repo.git("show", f"{rev}:{_rel(repo, path)}")


def _remote_ticket(repo, ref) -> Ticket:
    repo.git("fetch", "-q", "origin")
    return Ticket.parse(_show(repo, "origin/main", ref.ticket_path))


def _bump_from(env: dict, slug: str) -> None:
    result = _invoke("bump", slug, env=dict(env))
    assert result.exit_code == 0, result.output


def _implement_step(repo, ref, monkeypatch, *, extra=None) -> dict:
    """Run `implement` from main: write code, bump; return observations."""
    observed: dict = {}

    def action(env):  # type: ignore[no-untyped-def]
        observed["branch"] = _branch(repo)
        observed["dev"] = read_dev_fields(read_blackboard(ref.ticket_path))
        (repo.root / "feature.txt").write_text("feature\n", encoding="utf-8")
        if extra:
            extra()
        _bump_from(env, ref.id_slug)
        return ReplOutcome(0, "natural")

    _agent(monkeypatch, action)
    return observed


def test_first_step_branches_commits_code_and_publishes_only_the_ticket(te, monkeypatch):
    repo, ref, other_ref = te
    # Another ticket's uncommitted edit and an unpushed local main commit
    # must never be published.
    other_before = other_ref.ticket_path.read_text(encoding="utf-8")
    other_ref.ticket_path.write_text(other_before + "\nlocal note\n", encoding="utf-8")
    (repo.root / "local-only.txt").write_text("x\n", encoding="utf-8")
    repo.git("add", "local-only.txt")
    repo.git("commit", "-qm", "local only")
    local_main = repo.git("rev-parse", "main").strip()

    observed: dict = {}

    def action(env):  # type: ignore[no-untyped-def]
        observed.setdefault("branches", []).append(_branch(repo))
        step = read_ticket(ref).step
        if step == "1 (implement)":
            observed["dev"] = read_dev_fields(read_blackboard(ref.ticket_path))
            (repo.root / "feature.txt").write_text("feature\n", encoding="utf-8")
        _bump_from(env, ref.id_slug)
        return ReplOutcome(0, "natural")

    _agent(monkeypatch, action)
    assert launch(ref.id_slug).exit_code == 0

    branch = observed["dev"]["branch"]
    assert observed["dev"] == {"branch": branch, "base": "main", "remote": "origin"}
    # Each agent step ran on the branch; the checkout ends on the base.
    assert observed["branches"] == [branch, branch]
    assert _branch(repo) == "main"

    # The base on the remote has the live ticket (owner review step, Dev record).
    published = _remote_ticket(repo, ref)
    assert published.step == "3 (review)"
    assert read_dev_fields(read_blackboard(ref.ticket_path))["branch"] == branch
    assert f"[{ref.id_slug}]" in _show(repo, "origin/main", ref.path / "events.log")
    # Only the ticket and its log changed on the published base.
    changed = repo.git("diff", "--name-only", "origin/main~1", "origin/main").split()
    assert set(changed) <= {_rel(repo, ref.ticket_path), _rel(repo, ref.path / "events.log")}
    assert _show(repo, "origin/main", other_ref.ticket_path) == other_before
    assert "local-only.txt" not in repo.git("ls-tree", "-r", "--name-only", "origin/main")
    # Local main kept its unpushed commit (not an ancestor, so no fast-forward).
    assert repo.git("rev-parse", "main").strip() == local_main
    assert other_ref.ticket_path.read_text(encoding="utf-8").endswith("local note\n")

    # The code branch carries the code and no ticket state.
    assert _show(repo, f"origin/{branch}", repo.root / "feature.txt") == "feature\n"
    branch_paths = repo.git("diff", "--name-only", "main", f"origin/{branch}").split()
    assert not any(p.startswith("coga/tasks/") for p in branch_paths
                   if p != "local-only.txt")


def test_fast_forwards_local_base_when_it_has_no_local_commits(te, monkeypatch):
    repo, ref, _ = te
    _implement_step(repo, ref, monkeypatch)
    assert launch(ref.id_slug).exit_code == 0
    assert _branch(repo) == "main"
    assert repo.git("rev-parse", "main").strip() == repo.git("rev-parse", "origin/main").strip()
    assert _show(repo, "main", ref.ticket_path) == ref.ticket_path.read_text(encoding="utf-8")


def test_exit_preserves_another_tickets_staged_and_unstaged_changes(te, monkeypatch):
    repo, ref, other = te
    other_rel = _rel(repo, other.ticket_path)
    original = other.ticket_path.read_text(encoding="utf-8")
    staged = original + "\nstaged note\n"
    working = staged + "\nunstaged note\n"

    def action(env):
        if read_ticket(ref).step == "1 (implement)":
            other.ticket_path.write_text(staged, encoding="utf-8")
            repo.git("add", "--", other_rel)
            other.ticket_path.write_text(working, encoding="utf-8")
            (repo.root / "feature.txt").write_text("feature\n", encoding="utf-8")
        _bump_from(env, ref.id_slug)

    _agent(monkeypatch, action)
    assert launch(ref.id_slug).exit_code == 0
    branch = read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    assert repo.git("diff", "--name-only", f"origin/main...origin/{branch}").splitlines() == [
        "feature.txt",
    ]
    assert repo.git("show", f":{other_rel}") == staged
    assert other.ticket_path.read_text(encoding="utf-8") == working
    assert _show(repo, "origin/main", other.ticket_path) == original


def _sync_then_bump(repo, ref, monkeypatch, edit, after_sync=lambda: None) -> dict:
    """On the ticket branch: `edit`, `coga sync`, `after_sync`, `coga bump`."""
    seen: dict = {}

    def action(env):
        seen["branch"] = _branch(repo)
        edit()
        synced = _invoke("sync", env=dict(env))
        assert synced.exit_code == 0, synced.output
        after_sync()
        seen["bump"] = _invoke("bump", ref.id_slug, env=dict(env)).exit_code
        seen["after"] = _branch(repo)
        return ReplOutcome(0, "natural")

    _agent(monkeypatch, action)
    try:
        launch(ref.id_slug)
    except launch_module.LaunchBail:
        pass
    return seen


@pytest.mark.parametrize("change", ["edit", "new", "delete"])
def test_exit_drops_other_tickets_the_base_already_holds(te, monkeypatch, change):
    repo, ref, other = te
    attachment = other.path / "notes.md"
    attachment.write_text("notes\n", encoding="utf-8")
    repo.git("add", "--", _rel(repo, attachment))
    repo.git("commit", "-qm", "Attachment")
    repo.git("push", "-q", "origin", "main")
    target = {"edit": other.ticket_path, "delete": attachment,
              "new": other.path.parent / "new-work" / "ticket.md"}[change]
    text = other.ticket_path.read_text(encoding="utf-8") + "\npublished note\n"

    def edit():
        if read_ticket(ref).step != "1 (implement)":
            return
        if change == "delete":
            target.unlink()
            return
        target.parent.mkdir(exist_ok=True)
        target.write_text(text, encoding="utf-8")

    seen = _sync_then_bump(repo, ref, monkeypatch, edit)
    assert seen["bump"] == 0 and seen["after"] == "main"
    assert seen["branch"] != "main"
    if change == "delete":
        assert not target.exists()
    else:
        assert target.read_text(encoding="utf-8") == text
        assert _show(repo, "origin/main", target) == text
    assert repo.git("status", "--porcelain") == ""


def test_exit_preserves_unpublished_files_at_a_deleted_attachment_path(te, monkeypatch):
    repo, ref, other = te
    attachment = other.path / "notes"
    attachment.write_text("old notes\n", encoding="utf-8")
    repo.git("add", "--", _rel(repo, attachment))
    repo.git("commit", "-qm", "Attachment")
    repo.git("push", "-q", "origin", "main")
    draft = attachment / "draft.md"

    def after_sync():
        attachment.mkdir()
        draft.write_text("unpublished\n", encoding="utf-8")

    seen = _sync_then_bump(repo, ref, monkeypatch, attachment.unlink, after_sync)
    assert draft.read_text(encoding="utf-8") == "unpublished\n"
    assert seen["bump"] == 1 and seen["after"] == seen["branch"] != "main"


@pytest.mark.parametrize("new", [False, True])
def test_exit_keeps_an_unpublished_edit_and_restores_what_it_dropped(te, monkeypatch, capfd, new):
    """One file changed again after the sync: Git refuses, and nothing is lost."""
    repo, ref, other = te
    original = other.ticket_path.read_text(encoding="utf-8")
    dropped = other.path / "notes.md"
    replacement = other.path / "examples"
    replacement.mkdir()
    sample = replacement / "sample.md"
    sample.write_text("sample\n", encoding="utf-8")
    repo.git("add", "--", _rel(repo, sample))
    repo.git("commit", "-qm", "Example directory")
    repo.git("push", "-q", "origin", "main")
    later = other.path.parent / "new-work" / "ticket.md" if new else other.ticket_path

    def edit():
        dropped.write_text("published\n", encoding="utf-8")
        sample.unlink()
        replacement.rmdir()
        replacement.write_text("one file\n", encoding="utf-8")
        later.parent.mkdir(exist_ok=True)
        later.write_text(original + "\npublished note\n", encoding="utf-8")

    def after_sync():
        with later.open("a", encoding="utf-8") as stream:
            stream.write("unpublished note\n")

    seen = _sync_then_bump(repo, ref, monkeypatch, edit, after_sync)
    assert seen["bump"] == 1 and seen["after"] == seen["branch"] != "main"
    assert "would be overwritten by checkout" in capfd.readouterr().err
    assert later.read_text(encoding="utf-8").endswith("published note\nunpublished note\n")
    assert dropped.read_text(encoding="utf-8") == "published\n"
    assert replacement.read_text(encoding="utf-8") == "one file\n"


def test_exit_refuses_a_staged_carried_ticket_without_overwriting_it(te, monkeypatch, capfd):
    repo, ref, _ = te
    observed = {}

    def action(env):
        rel = _rel(repo, ref.ticket_path)
        repo.git("add", "--", rel)
        observed["staged"] = repo.git("show", f":{rel}")
        (repo.root / "feature.txt").write_text("feature\n", encoding="utf-8")
        result = _invoke("bump", ref.id_slug, env=dict(env))
        assert result.exit_code == 1

    _agent(monkeypatch, action)
    with pytest.raises(launch_module.LaunchBail, match="Stopping before the next step"):
        launch(ref.id_slug)
    assert "Unstage the carried ticket files" in capfd.readouterr().err
    assert _branch(repo) == read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    assert repo.git("show", f":{_rel(repo, ref.ticket_path)}") == observed["staged"]
    assert read_ticket(ref).step == "2 (polish)"
    assert "feature.txt" not in repo.git("ls-tree", "--name-only", "HEAD")


def test_directory_ticket_publishes_git_visible_attachments_and_deletions(te):
    repo, _, _ = te
    cfg = load_config(repo.coga_os)
    created = create_task(
        cfg=cfg, title="Directory ticket", workflow_name="te", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name, status="active", description="Do the work.",
    )
    ref = resolve_task(cfg, created["slug"])
    directory = ref.ticket_path.parent
    rel = _rel(repo, directory)
    notes = directory / "old.md"
    notes.write_text("old\n", encoding="utf-8")
    (directory / ".gitignore").write_text("private.txt\n", encoding="utf-8")
    repo.git("add", "--", rel)
    repo.git("commit", "-qm", "Seed directory ticket")
    repo.git("push", "-q", "origin", "main")

    notes.unlink()
    (directory / "public notes.txt").write_text("public\n", encoding="utf-8")
    ignored = directory / "private.txt"
    ignored.write_text("local-only\n", encoding="utf-8")
    nested = directory / "nested"
    nested.mkdir()
    (nested / "ticket.md").write_text("nested\n", encoding="utf-8")
    (nested / "notes.txt").write_text("nested work\n", encoding="utf-8")

    result = _invoke("mark", "done", ref.id_slug)
    assert result.exit_code == 0, result.output
    assert _remote_ticket(repo, ref).status == "done"
    assert repo.git("ls-tree", "-r", "--name-only", "origin/main", "--", rel).splitlines() == [
        f"{rel}/.gitignore", f"{rel}/events.log", f"{rel}/public notes.txt", f"{rel}/ticket.md",
    ]
    assert ignored.read_text(encoding="utf-8") == "local-only\n"
    assert (nested / "notes.txt").read_text(encoding="utf-8") == "nested work\n"


def test_enter_carries_published_attachments_and_deletions_into_the_next_step(te, monkeypatch):
    repo, _, _ = te
    cfg = load_config(repo.coga_os)
    created = create_task(
        cfg=cfg, title="Directory handoff", workflow_name="te", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name, status="active", description="Do the work.",
    )
    ref = resolve_task(cfg, created["slug"])
    directory = ref.ticket_path.parent
    removed = directory / "remove.txt"
    removed.write_text("old\n", encoding="utf-8")
    added = directory / "add.txt"
    repo.git("add", "--", _rel(repo, directory))
    repo.git("commit", "-qm", "Seed directory handoff")
    repo.git("push", "-q", "origin", "main")

    def action(env):
        if read_ticket(ref).step == "1 (implement)":
            added.write_text("new\n", encoding="utf-8")
            removed.unlink()
        else:
            assert added.read_text(encoding="utf-8") == "new\n"
            assert not removed.exists()
        _bump_from(env, ref.id_slug)

    _agent(monkeypatch, action)
    assert launch(ref.id_slug).exit_code == 0
    assert _branch(repo) == "main"
    assert _show(repo, "origin/main", added) == "new\n"
    assert not repo.origin_tracks(_rel(repo, removed))
    branch = read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    assert repo.git("diff", "--name-only", f"origin/main...origin/{branch}") == ""


def test_resume_switches_to_recorded_branch_with_the_live_ticket(te, monkeypatch):
    repo, ref, _ = te
    seen: list[tuple[str, str]] = []

    def action(env):  # type: ignore[no-untyped-def]
        seen.append((_branch(repo), read_ticket(ref).step))
        if read_ticket(ref).step == "1 (implement)":
            (repo.root / "feature.txt").write_text("feature\n", encoding="utf-8")
            _bump_from(env, ref.id_slug)
            return ReplOutcome(0, "natural")
        return ReplOutcome(0, "natural")  # polish: session ends without a bump

    _agent(monkeypatch, action)
    assert launch(ref.id_slug).exit_code == 0
    branch = read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    # The polish session ended without a step change: exit still ran.
    assert _branch(repo) == "main"
    assert seen == [(branch, "1 (implement)"), (branch, "2 (polish)")]
    seen.clear()

    def polish(env):  # type: ignore[no-untyped-def]
        seen.append((_branch(repo), read_ticket(ref).step))
        _bump_from(env, ref.id_slug)

    _agent(monkeypatch, polish)
    assert launch(ref.id_slug).exit_code == 0
    assert seen == [(branch, "2 (polish)")]
    assert _branch(repo) == "main"
    assert _remote_ticket(repo, ref).step == "3 (review)"


def test_enter_names_coga_sync_when_local_edits_block_the_switch(te, monkeypatch, capfd):
    repo, ref, _ = te
    topic = repo.root / "topic.md"
    topic.write_text("base\n", encoding="utf-8")
    repo.git("add", "topic.md")
    repo.git("commit", "-qm", "topic")
    repo.git("push", "-q", "origin", "main")

    def edit(env):  # type: ignore[no-untyped-def]
        topic.write_text("branch\n", encoding="utf-8")
        return ReplOutcome(0, "natural")

    _agent(monkeypatch, edit)
    assert launch(ref.id_slug).exit_code == 0
    assert _branch(repo) == "main"
    topic.write_text("local edit\n", encoding="utf-8")
    ref.ticket_path.write_text(ref.ticket_path.read_text(encoding="utf-8") + "\nlive note\n",
                               encoding="utf-8")
    live = ref.ticket_path.read_bytes()
    capfd.readouterr()
    _agent(monkeypatch, lambda env: pytest.fail("no agent may start"))
    with pytest.raises(launch_module.LaunchBail):
        launch(ref.id_slug)
    err = capfd.readouterr().err
    assert "would be overwritten by checkout" in err and "topic.md" in err
    assert "If local changes block the switch, run `coga sync`, then launch again." in err
    assert _branch(repo) == "main"
    assert topic.read_text(encoding="utf-8") == "local edit\n"
    assert ref.ticket_path.read_bytes() == live


def test_agent_exec_failure_does_not_publish_existing_work(te, monkeypatch):
    repo, ref, _ = te
    local = repo.root / "local.txt"
    local.write_text("before launch\n", encoding="utf-8")
    _agent(monkeypatch, lambda env: ReplOutcome(127, "natural", exec_failed=True))
    with pytest.raises(launch_module.LaunchBail) as stopped:
        launch(ref.id_slug)
    assert stopped.value.code == 127
    assert repo.git("ls-remote", "--heads", "origin", "coga/*") == ""
    assert local.read_text(encoding="utf-8") == "before launch\n"
    assert "?? local.txt" in repo.git("status", "--porcelain")


@pytest.mark.parametrize("ending", ["quit", "crash", "signal", "timeout"])
def test_a_session_ending_mid_step_pushes_the_branch_and_returns(te, monkeypatch, ending):
    """Ctrl-C looks like any other quit, so every ending without a bump counts."""
    repo, ref, _ = te
    seen: dict = {}

    def action(env):  # type: ignore[no-untyped-def]
        seen["branch"] = _branch(repo)
        (repo.root / "wip.txt").write_text("wip\n", encoding="utf-8")
        ref.ticket_path.write_text(ref.ticket_path.read_text(encoding="utf-8")
                                   + "\nhalf done\n", encoding="utf-8")
        if ending == "signal":
            raise SystemExit(130)
        if ending == "timeout":
            return ReplOutcome(124, "timeout")
        return ReplOutcome(0, "natural") if ending == "quit" else ReplOutcome(130, "crash")

    _agent(monkeypatch, action)
    if ending == "quit":
        assert launch(ref.id_slug).exit_code == 0
    else:
        with pytest.raises(launch_module.LaunchBail) as stopped:
            launch(ref.id_slug)
        assert stopped.value.code == (124 if ending == "timeout" else 130)
    assert _branch(repo) == "main" and not (repo.root / "wip.txt").exists()
    repo.git("fetch", "-q", "origin")
    assert repo.git("show", f"origin/{seen['branch']}:wip.txt") == "wip\n"
    remote = _remote_ticket(repo, ref)
    assert remote.step == "1 (implement)" and "half done" in remote.body

    # The next launch goes back to the work.
    def resume(env):  # type: ignore[no-untyped-def]
        assert _branch(repo) == seen["branch"] and (repo.root / "wip.txt").exists()
        _bump_from(env, ref.id_slug)

    _agent(monkeypatch, resume)
    assert launch(ref.id_slug).exit_code == 0


def test_owner_bump_outside_launch_publishes(te, monkeypatch):
    repo, ref, _ = te
    _implement_step(repo, ref, monkeypatch)
    ticket = read_ticket(ref)
    ticket.frontmatter["step"] = "3 (review)"
    ticket.frontmatter["status"] = "active"
    ticket.write(ref.ticket_path)
    result = _invoke("bump", ref.id_slug)
    assert result.exit_code == 0, result.output
    assert _remote_ticket(repo, ref).status == "done"
    assert _branch(repo) == "main"


def test_block_publishes_and_returns_to_base(te, monkeypatch):
    repo, ref, _ = te

    def action(env):  # type: ignore[no-untyped-def]
        (repo.root / "wip.txt").write_text("wip\n", encoding="utf-8")
        result = _invoke("block", "--task", ref.id_slug, "--reason", "Need a decision", env=dict(env))
        assert result.exit_code == 0, result.output

    _agent(monkeypatch, action)
    assert launch(ref.id_slug).exit_code == 0
    assert _branch(repo) == "main"
    assert _remote_ticket(repo, ref).status == "blocked"
    branch = read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    assert _show(repo, f"origin/{branch}", repo.root / "wip.txt") == "wip\n"


def test_rejected_publish_fails_loudly_without_retry(te, monkeypatch):
    repo, ref, _ = te
    hook = repo.origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nwhile read old new name; do\n"
                    "  [ \"$name\" = refs/heads/main ] && { echo rejected >&2; exit 1; }\n"
                    "done\nexit 0\n", encoding="utf-8")
    hook.chmod(0o755)
    codes: list[int] = []

    def action(env):  # type: ignore[no-untyped-def]
        result = _invoke("bump", ref.id_slug, env=dict(env))
        codes.append(result.exit_code)

    _agent(monkeypatch, action)
    with pytest.raises(launch_module.LaunchBail, match="Stopping before the next step"):
        launch(ref.id_slug)
    # The bump failed loudly and the supervisor did not start the next step.
    assert codes == [1]
    # The step change was written locally; the base on the remote is unchanged.
    assert read_ticket(ref).step == "2 (polish)"
    assert _remote_ticket(repo, ref).step != "2 (polish)"
    from coga.step_scripts import exit_failure

    cfg = load_config(repo.coga_os)
    assert "exit script 'git/ticket-exit' failed" in exit_failure(cfg, ref)

    # Once the remote accepts again, the next exit republishes and clears it.
    hook.unlink()
    result = _invoke("block", "--task", ref.id_slug, "--reason", "Retry later")
    assert result.exit_code == 0, result.output
    assert exit_failure(cfg, ref) is None
    published = _remote_ticket(repo, ref)
    assert published.status == "blocked"
    assert "## Step exit failure" not in published.body


def test_sync_republishes_after_a_rejected_publish_without_a_step_change(te, monkeypatch):
    from coga.step_scripts import exit_failure

    repo, ref, _ = te
    hook = repo.origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nwhile read old new name; do\n"
                    "  [ \"$name\" = refs/heads/main ] && { echo rejected >&2; exit 1; }\n"
                    "done\nexit 0\n", encoding="utf-8")
    hook.chmod(0o755)
    _agent(monkeypatch, lambda env: _invoke("bump", ref.id_slug, env=dict(env)))
    with pytest.raises(launch_module.LaunchBail):
        launch(ref.id_slug)
    cfg = load_config(repo.coga_os)
    assert exit_failure(cfg, ref) is not None
    assert _remote_ticket(repo, ref).step != "2 (polish)"

    hook.unlink()
    events = ref.path / "events.log"
    log_before = events.read_text(encoding="utf-8")
    result = _invoke("sync", ref.id_slug)
    assert result.exit_code == 0, result.output
    assert exit_failure(cfg, ref) is None
    assert _remote_ticket(repo, ref).step == "2 (polish)"
    # No lifecycle write: the local step and the audit log are untouched.
    assert read_ticket(ref).step == "2 (polish)"
    assert events.read_text(encoding="utf-8") == log_before
    assert _branch(repo) == "main"


def _failure_events(path: Path) -> list[str]:
    from coga.logfile import parse_events

    return [e.message for e in parse_events(path.read_bytes())
            if (e.message or "").startswith("checkout-failure: ")]


@pytest.mark.skipif(os.name == "nt", reason="needs a POSIX hook")
def test_refused_switch_keeps_gits_message_and_the_log_line_survives_sync(te, monkeypatch):
    """A `pre-push` hook rewriting a committed file stands in for a
    background writer: Git then refuses the switch back to the base."""
    from coga.step_scripts import exit_failure
    from packaged.megalaunch import run_megalaunch

    repo, ref, other = te
    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: True)
    (repo.root / "results.txt").write_text("base\n", encoding="utf-8")
    repo.git("add", "results.txt")
    repo.git("commit", "-qm", "Results")
    repo.git("push", "-q", "origin", "main")
    hook = repo.root / ".git" / "hooks" / "pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho more >> results.txt\n", encoding="utf-8")
    hook.chmod(0o755)
    started, codes = [], []

    def fake_spawn(cfg, task, ticket, agent, **kwargs):
        started.append(task.id_slug)
        with (repo.root / "results.txt").open("a", encoding="utf-8") as stream:
            stream.write("partial\n")
        codes.append(_invoke("bump", task.id_slug, env=dict(kwargs["env"])).exit_code)
        return AgentSessionResult(0, "natural")

    monkeypatch.setattr("coga.launch.spawn_agent_session", fake_spawn)
    cfg = load_config(repo.coga_os)
    run = run_megalaunch(cfg, selection=[ref.id_slug, other.id_slug])

    # A failure during the run stops the queue where it is.
    assert started == [ref.id_slug] and codes == [1]
    assert [r.outcome for r in run.results] == ["failed"] and run.results[0].stops_run
    assert _branch(repo) != "main"
    events = ref.path / "events.log"
    (logged,) = _failure_events(events)
    for text in (exit_failure(cfg, ref), read_blackboard(ref.ticket_path), logged):
        assert "would be overwritten by checkout" in text
        assert "results.txt" in text
        assert "Aborting" in text

    # The operator settles the file and retries: the section goes, the log stays.
    hook.unlink()
    result = _invoke("sync", ref.id_slug)
    assert result.exit_code == 0, result.output
    assert _branch(repo) == "main"
    assert exit_failure(cfg, ref) is None
    assert _failure_events(events) == [logged]
    repo.git("fetch", "-q", "origin")
    assert "checkout-failure: " in _show(repo, "origin/main", events)


def test_sweep_skips_an_old_exit_failure_and_launches_the_next_ticket(te, monkeypatch):
    from coga.step_scripts import record_exit_failure
    from coga.blackboard import update_blackboard
    from packaged.megalaunch import _drain_post_text, render_run_summary, run_megalaunch

    repo, ref, other = te
    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: True)
    update_blackboard(ref.ticket_path, lambda region: record_exit_failure(
        region, "old handoff failed", "Run sync.", "error: results.txt"))
    before = ref.ticket_path.read_bytes()
    started = []

    def fake_spawn(cfg, task, ticket, agent, **kwargs):
        started.append(task.id_slug)
        assert _invoke("block", "--task", task.id_slug, "--reason", "Pause",
                       env=dict(kwargs["env"])).exit_code == 0
        return AgentSessionResult(0, "natural")

    monkeypatch.setattr("coga.launch.spawn_agent_session", fake_spawn)
    run = run_megalaunch(load_config(repo.coga_os))

    assert started == [other.id_slug]
    assert [(r.slug, r.outcome) for r in run.results] == [
        (ref.id_slug, "skipped-exit-failure"), (other.id_slug, "blocked"),
    ]
    detail = run.results[0].detail
    assert "old handoff failed" in detail and "results.txt" in detail
    assert f"coga sync {ref.id_slug}" in detail
    assert run.counts["failed"] == 0
    assert "- skipped-exit-failure: 1" in render_run_summary(run)
    assert "1 not launchable" in _drain_post_text(run)
    assert ref.ticket_path.read_bytes() == before


def test_megalaunch_stops_when_an_entered_step_leaves_the_branch_checked_out(te, monkeypatch):
    from packaged.megalaunch import run_megalaunch

    repo, ref, other = te
    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: True)
    started = []

    def fake_spawn(cfg, task, ticket, agent, **kwargs):
        started.append(task.id_slug)
        (repo.root / "uncommitted-feature.txt").write_text("wip\n", encoding="utf-8")
        return AgentSessionResult(0, "natural")

    monkeypatch.setattr("coga.launch.spawn_agent_session", fake_spawn)
    run = run_megalaunch(load_config(repo.coga_os), selection=[ref.id_slug, other.id_slug])

    assert started == [ref.id_slug]
    (result,) = run.results
    assert result.outcome == "failed"
    assert result.stops_run
    assert _branch(repo) == read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    assert (repo.root / "uncommitted-feature.txt").is_file()
    assert read_ticket(other).status == "active"


def test_rebase_keeps_the_live_ticket(te, monkeypatch):
    repo, ref, _ = te
    _implement_step(repo, ref, monkeypatch)
    assert launch(ref.id_slug).exit_code == 0
    branch = read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    # Someone lands a change on main.
    other = repo.root / "upstream.txt"
    repo.git("pull", "-q", "--ff-only", "origin", "main")
    other.write_text("upstream\n", encoding="utf-8")
    repo.git("add", "upstream.txt")
    repo.git("commit", "-qm", "upstream")
    repo.git("push", "-q", "origin", "main")

    # Go to the branch as enter would, then rebase through the script.
    live = ref.ticket_path.read_bytes() + b"\nedited on branch\n"
    repo.git("checkout", "HEAD", "--", _rel(repo, ref.ticket_path))
    repo.git("switch", branch)
    ref.ticket_path.write_bytes(live)

    cfg = load_config(repo.coga_os)
    from coga.task_env import apply_task_env

    env = apply_task_env(os.environ.copy(), cfg, ref)
    env["TMPDIR"] = str(repo.root.parent / "rebase-tmp")
    Path(env["TMPDIR"]).mkdir()
    completed = subprocess.run(
        [sys.executable, str(_SCRIPTS / "git/ticket-enter/run.py"), "rebase"],
        cwd=repo.root, env=env, capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert (repo.root / "upstream.txt").is_file()
    assert ref.ticket_path.read_bytes() == live
    assert _branch(repo) == branch


def _published_then_next_step(repo, ref, monkeypatch, next_step) -> int:
    """Implement and publish the branch, then run `next_step(env)` before the polish bump."""
    codes: list[int] = []

    def action(env):  # type: ignore[no-untyped-def]
        if not codes:
            (repo.root / "feature.txt").write_text("feature\n", encoding="utf-8")
            repo.git("add", "feature.txt")
            repo.git("commit", "-qm", "Feature")
        else:
            next_step(env)
        result = _invoke("bump", ref.id_slug, env=dict(env))
        codes.append(result.exit_code)
        return ReplOutcome(result.exit_code, "natural")

    _agent(monkeypatch, action)
    try:
        launch(ref.id_slug)
    except launch_module.LaunchBail:
        if codes != [0, 1]:
            raise
    assert len(codes) == 2 and codes[0] == 0
    return codes[1]


def test_exit_replaces_the_published_tip_after_a_rebase(te, monkeypatch):
    repo, ref, _ = te

    def rebase_then_bump(env):  # type: ignore[no-untyped-def]
        repo.push_competing_commit("upstream.txt", "upstream\n")
        rebased = subprocess.run(
            [sys.executable, str(_SCRIPTS / "git/ticket-enter/run.py"), "rebase"],
            cwd=repo.root, env=dict(env), capture_output=True, text=True,
        )
        assert rebased.returncode == 0, rebased.stderr

    assert _published_then_next_step(repo, ref, monkeypatch, rebase_then_bump) == 0
    branch = read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    assert read_ticket(ref).step == "3 (review)"
    repo.git("fetch", "-q", "origin")
    # The rebased branch replaced its published tip; nothing was merged back in.
    assert repo.git("rev-parse", f"origin/{branch}") == repo.git("rev-parse", branch)
    assert repo.git("rev-list", "--merges", f"origin/main..origin/{branch}") == ""
    assert "upstream" in repo.git("show", f"origin/{branch}:upstream.txt")
    assert "feature" in repo.git("show", f"origin/{branch}:feature.txt")


@pytest.mark.parametrize("fetch_rival", [False, True])
def test_exit_lease_rejects_an_unincorporated_branch_push(te, monkeypatch, fetch_rival):
    repo, ref, _ = te
    rival = repo.origin.parent / "rival-branch"

    def rival_pushes_then_bump(env):  # type: ignore[no-untyped-def]
        branch = _branch(repo)
        repo.git("clone", "-q", "-b", branch, str(repo.origin), str(rival), cwd=repo.origin.parent)
        (rival / "rival.txt").write_text("rival\n", encoding="utf-8")
        for args in (("add", "rival.txt"), ("-c", "user.name=Rival", "-c", "user.email=r@example.com",
                     "commit", "-qm", "Rival"), ("push", "-q", "origin", branch)):
            repo.git(*args, cwd=rival)
        if fetch_rival:
            # Even without a local edit, exit used to rewind the fetched branch.
            repo.git("fetch", "-q", "origin")
        else:
            (repo.root / "polish.txt").write_text("polish\n", encoding="utf-8")

    assert _published_then_next_step(repo, ref, monkeypatch, rival_pushes_then_bump) == 1
    branch = read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    # The bump was written locally, but exit refused to overwrite the rival push.
    assert read_ticket(ref).step == "3 (review)"
    assert repo.git("rev-parse", f"origin/{branch}") != repo.git("rev-parse", branch)
    remote_tip = repo.git("ls-remote", "origin", f"refs/heads/{branch}").split()[0]
    assert remote_tip == repo.git("rev-parse", "HEAD", cwd=rival).strip()


def _rebase_script(repo, ref, *args: str):
    from coga.task_env import apply_task_env

    env = apply_task_env(os.environ.copy(), load_config(repo.coga_os), ref)
    return subprocess.run(
        [sys.executable, str(_SCRIPTS / "git/ticket-enter/run.py"), *args],
        cwd=repo.root, env=env, capture_output=True, text=True, check=False,
    )


@pytest.mark.parametrize("scenario", ["clean", "rebase-conflict", "nested-ticket"])
def test_rebase_git_snapshot_recovers_exact_ticket_state(te, scenario):
    from coga.blackboard import set_dev_fields
    from coga.taskfile import replace_blackboard

    repo, _, _ = te
    cfg = load_config(repo.coga_os)
    created = create_task(
        cfg=cfg, title="Snapshot task", workflow_name="te", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name,
        status="active", description="Do the work.",
    )
    ref = resolve_task(cfg, created["slug"])
    branch = "coga/snapshot"
    region = read_blackboard(ref.ticket_path)
    replace_blackboard(ref.ticket_path, set_dev_fields(
        region, branch=branch, base="main", remote="origin",
    ))
    stable = ref.path / "stable.txt"
    deleted = ref.path / "deleted.txt"
    untracked = ref.path / "new.bin"
    upstream = ref.path / "upstream.txt"
    attachment = ref.path / "notes"
    previous_directory = ref.path / "examples"
    feature = repo.root / "feature.txt"
    previous_directory.mkdir()
    for path in (stable, deleted, feature, attachment, previous_directory / "sample.txt"):
        path.write_bytes(b"original\n")
    repo.git("add", "-A")
    repo.git("commit", "-qm", "Seed snapshot paths")
    repo.git("switch", "-c", branch)
    if scenario == "rebase-conflict":
        feature.write_bytes(b"branch change\n")
        repo.git("commit", "-qam", "Feature change")
    repo.git("switch", "main")
    stable.write_bytes(b"upstream change\n")
    upstream.write_bytes(b"upstream attachment\n")
    attachment.unlink()
    (attachment / "nested").mkdir(parents=True)
    (attachment / "nested" / "upstream.txt").write_bytes(b"upstream attachment\n")
    (previous_directory / "sample.txt").unlink()
    previous_directory.rmdir()
    previous_directory.write_bytes(b"upstream file\n")
    if scenario == "nested-ticket":
        (attachment / "ticket.md").write_bytes(b"---\ntitle: Nested ticket\n---\n")
    if scenario == "rebase-conflict":
        feature.write_bytes(b"upstream feature change\n")
    repo.git("add", "-A")
    repo.git("commit", "-qm", "Update carried paths upstream")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", branch)

    # Existing stashes are shared across worktrees, and this rebase owns none.
    feature.write_bytes(b"user stash\n")
    repo.git("stash", "push", "-m", "user work")
    stash = repo.git("stash", "list")
    archive = repo.coga_os / "log/retired/gone.log"
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b"retired\r\n")
    ticket_bytes = ref.ticket_path.read_bytes()
    if scenario == "rebase-conflict":
        deleted.unlink()
        untracked.write_bytes(b"\x00\r\n\xff")

    result = _rebase_script(repo, ref, "rebase")

    if scenario != "clean":
        assert result.returncode == 1, result.stderr
        recovery = re.search(r"`(refs/coga/rebase/[0-9a-f]{32})`", result.stderr)
        assert recovery is not None, result.stderr
        ref_name = recovery.group(1)
    if scenario == "nested-ticket":
        assert "outside the carried files" in result.stderr
        assert (attachment / "ticket.md").read_bytes() == b"---\ntitle: Nested ticket\n---\n"
        assert (attachment / "nested" / "upstream.txt").is_file()
        assert previous_directory.read_bytes() == b"upstream file\n"
        assert upstream.is_file()
        assert _show(repo, ref_name, attachment) == "original\n"
        assert repo.git("stash", "list") == stash
        return
    if scenario == "rebase-conflict":
        saved = subprocess.run(
            ["git", "show", f"{ref_name}:{_rel(repo, untracked)}"],
            cwd=repo.root, check=True, capture_output=True,
        )
        assert saved.stdout == b"\x00\r\n\xff"
        repo.git("rebase", "--abort")
        restored = _rebase_script(repo, ref, "restore", ref_name)
        assert restored.returncode == 0, restored.stderr
        assert not deleted.exists()
        assert untracked.read_bytes() == saved.stdout
    else:
        assert result.returncode == 0, result.stderr
        assert deleted.read_bytes() == b"original\n"
    assert archive.read_bytes() == b"retired\r\n"
    assert attachment.read_bytes() == b"original\n"
    assert (previous_directory / "sample.txt").read_bytes() == b"original\n"
    assert stable.read_bytes() == b"original\n"
    assert not upstream.exists()
    assert ref.ticket_path.read_bytes() == ticket_bytes
    assert repo.git("stash", "list") == stash
    assert not repo.git("for-each-ref", "refs/coga/rebase/")


def test_rebase_carries_a_tracked_attachment_replaced_by_a_directory(te):
    from coga.blackboard import set_dev_fields
    from coga.taskfile import replace_blackboard

    repo, _, _ = te
    cfg = load_config(repo.coga_os)
    created = create_task(
        cfg=cfg, title="Restructured task", workflow_name="te", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name,
        status="active", description="Do the work.",
    )
    ref = resolve_task(cfg, created["slug"])
    branch = "coga/restructured"
    replace_blackboard(ref.ticket_path, set_dev_fields(
        read_blackboard(ref.ticket_path), branch=branch, base="main", remote="origin",
    ))
    attachment = ref.path / "notes"
    attachment.write_bytes(b"original\n")
    repo.git("add", "-A")
    repo.git("commit", "-qm", "Seed a file attachment")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-c", branch)
    repo.git("switch", "main")
    (repo.root / "upstream.txt").write_bytes(b"upstream\n")
    repo.git("add", "upstream.txt")
    repo.git("commit", "-qm", "Upstream change")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", branch)
    # The live ticket turns the tracked attachment file into a directory.
    attachment.unlink()
    attachment.mkdir()
    (attachment / "part.txt").write_bytes(b"split\n")

    result = _rebase_script(repo, ref, "rebase")

    assert result.returncode == 0, result.stderr
    assert (repo.root / "upstream.txt").is_file()
    assert (attachment / "part.txt").read_bytes() == b"split\n"
    assert sorted(path.name for path in attachment.iterdir()) == ["part.txt"]
    assert _branch(repo) == branch
    assert not repo.git("for-each-ref", "refs/coga/rebase/")


def test_shipped_branch_workflows_declare_enter_and_exit():
    from coga.workflow import Workflow

    root = _SCRIPTS.parent
    for name in ("code/with-review", "code/with-self-review", "code/design-then-implement",
                 "code/agent-merge", "docs/with-review"):
        wf = Workflow.load(root / f"{name}.md")
        assert (wf.enter, wf.exit) == ("git/ticket-enter", "git/ticket-exit"), name
        assert "open-branch" not in [step.name for step in wf.steps], name


def test_megalaunch_returns_to_the_start_branch_between_tickets(te, monkeypatch):
    from packaged.megalaunch import run_megalaunch

    repo, ref, other = te
    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: True)
    started: list[tuple[str, str]] = []

    def fake_spawn(cfg, task, ticket, agent, **kwargs):
        started.append((task.id_slug, _branch(repo)))
        _bump_from(kwargs["env"], task.id_slug)
        # A session that ends somewhere else, as older branch workflows do.
        repo.git("switch", "-q", "-c", f"coga/stray-{len(started)}")
        return AgentSessionResult(0, "natural")

    monkeypatch.setattr("coga.launch.spawn_agent_session", fake_spawn)
    run = run_megalaunch(load_config(repo.coga_os), selection=[ref.id_slug, other.id_slug])

    assert [result.stops_run for result in run.results] == [False, False]
    assert _branch(repo) == "main"
    for task in (ref, other):
        dev = read_dev_fields(read_blackboard(task.ticket_path))
        assert dev["base"] == "main"
        assert {branch for slug, branch in started if slug == task.id_slug} == {dev["branch"]}


def test_megalaunch_refuses_to_leave_a_ticket_branch_with_code_changes(te, monkeypatch):
    from packaged.megalaunch import MegalaunchError, run_megalaunch

    repo, ref, _ = te
    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: True)
    repo.git("switch", "-q", "-c", "coga/elsewhere")
    (repo.root / "wip.py").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(MegalaunchError, match=r"coga/elsewhere.*outside Coga state: wip\.py"):
        run_megalaunch(load_config(repo.coga_os), selection=[ref.id_slug])
    assert _branch(repo) == "coga/elsewhere"
    assert read_ticket(ref).status == "active"


def test_return_to_start_branch_syncs_and_keeps_live_ticket_state(te):
    from packaged.megalaunch import return_to_start_branch

    repo, ref, other = te
    repo.push_competing_commit("upstream.txt", "upstream\n")
    repo.git("switch", "-q", "-c", "coga/side")
    live = other.ticket_path.read_text(encoding="utf-8") + "\nlive edit\n"
    other.ticket_path.write_text(live, encoding="utf-8")

    note = return_to_start_branch(load_config(repo.coga_os), "main")

    assert _branch(repo) == "main"
    remote_main = repo.git("ls-remote", "origin", "refs/heads/main").split()[0]
    assert repo.git("rev-parse", "HEAD").strip() == remote_main
    assert "returned to `main`" in note and "fast-forwarded" in note
    assert other.ticket_path.read_text(encoding="utf-8") == live


def test_enter_refuses_to_base_a_new_ticket_on_another_ticket_branch(te, monkeypatch):
    repo, ref, _ = te
    repo.git("switch", "-q", "-c", "coga/elsewhere")
    _agent(monkeypatch, lambda env: ReplOutcome(0, "natural"))
    with pytest.raises(launch_module.LaunchBail, match="ticket-enter"):
        launch(ref.id_slug)
    assert _branch(repo) == "coga/elsewhere"
    assert "branch" not in read_dev_fields(read_blackboard(ref.ticket_path))


def test_return_to_start_branch_keeps_ticket_state_committed_on_the_branch(te):
    from packaged.megalaunch import return_to_start_branch

    repo, ref, other = te
    repo.git("switch", "-q", "-c", "coga/side")
    done = other.ticket_path.read_text(encoding="utf-8").replace(
        "status: active", "status: done", 1)
    other.ticket_path.write_text(done, encoding="utf-8")
    repo.git("add", "-A")
    repo.git("commit", "-qm", "ticket state committed on the branch")

    return_to_start_branch(load_config(repo.coga_os), "main")

    assert _branch(repo) == "main"
    assert other.ticket_path.read_text(encoding="utf-8") == done


def test_megalaunch_reports_a_failed_return_as_a_failure(te, monkeypatch):
    import packaged.megalaunch as megalaunch_module
    from packaged.megalaunch import StartBranchError, run_megalaunch

    repo, ref, other = te
    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: True)
    calls = []
    real = megalaunch_module.return_to_start_branch

    def flaky(cfg, branch):
        calls.append(branch)
        if len(calls) > 1:
            raise StartBranchError("switch refused")
        return real(cfg, branch)

    def fake_spawn(cfg, task, ticket, agent, **kwargs):
        _bump_from(kwargs["env"], task.id_slug)
        return AgentSessionResult(0, "natural")

    monkeypatch.setattr(megalaunch_module, "return_to_start_branch", flaky)
    monkeypatch.setattr("coga.launch.spawn_agent_session", fake_spawn)
    run = run_megalaunch(load_config(repo.coga_os), selection=[ref.id_slug, other.id_slug])

    (result,) = run.results
    assert result.outcome == "failed" and result.stops_run
    assert "switch refused" in result.detail
    assert run.counts["failed"] == 1
    assert read_ticket(other).status == "active"
    (logged,) = _failure_events(ref.path / "events.log")
    assert "could not return to `main`" in logged and "switch refused" in logged


def test_return_to_start_branch_refuses_unpushed_commits_on_it(te):
    from packaged.megalaunch import StartBranchError, return_to_start_branch

    repo, ref, other = te
    (repo.root / "local.txt").write_text("local\n", encoding="utf-8")
    repo.git("add", "local.txt")
    repo.git("commit", "-qm", "Local only")
    repo.git("switch", "-q", "-c", "coga/side")
    live = other.ticket_path.read_text(encoding="utf-8") + "\nlive edit\n"
    other.ticket_path.write_text(live, encoding="utf-8")

    with pytest.raises(StartBranchError, match=r"local `main` has 1 commit\(s\) not on "
                       r"`refs/remotes/origin/main`.*Local only"):
        return_to_start_branch(load_config(repo.coga_os), "main")

    assert _branch(repo) == "coga/side"
    assert other.ticket_path.read_text(encoding="utf-8") == live


def test_megalaunch_refuses_to_start_on_a_branch_with_unpushed_commits(te, monkeypatch):
    from packaged.megalaunch import MegalaunchError, run_megalaunch

    repo, ref, _ = te
    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("coga.launch.spawn_agent_session",
                        lambda *a, **k: pytest.fail("no launch may start"))
    (repo.root / "local.txt").write_text("local\n", encoding="utf-8")
    repo.git("add", "local.txt")
    repo.git("commit", "-qm", "Local only")

    with pytest.raises(MegalaunchError, match=r"not on `refs/remotes/origin/main`"):
        run_megalaunch(load_config(repo.coga_os), selection=[ref.id_slug])
    assert read_ticket(ref).status == "active"
    logged = [m for path in (repo.coga_os / "log").glob("*.log") for m in _failure_events(path)]
    assert len(logged) == 1
    assert "refused to start" in logged[0] and "Local only" in logged[0]


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
@pytest.mark.parametrize("switch", [False, True])
def test_return_to_start_branch_keeps_untracked_symlink_attachments(te, switch):
    from packaged.megalaunch import return_to_start_branch

    repo, ref, _ = te
    if switch:
        repo.git("switch", "-q", "-c", "coga/side")
    folder = ref.ticket_path.parent
    (repo.root / "shared-dir").mkdir()
    dangling = folder / "dangling-link"
    to_dir = folder / "dir-link"
    dangling.symlink_to("missing-target")
    to_dir.symlink_to(repo.root / "shared-dir", target_is_directory=True)

    return_to_start_branch(load_config(repo.coga_os), "main")

    assert _branch(repo) == "main"
    assert dangling.is_symlink() and os.readlink(dangling) == "missing-target"
    assert to_dir.is_symlink() and to_dir.resolve() == (repo.root / "shared-dir").resolve()


def test_megalaunch_reloads_config_after_enter_switches_checkouts(te, monkeypatch):
    from packaged.megalaunch import run_megalaunch

    repo, ref, _ = te
    monkeypatch.setattr("coga.launch.interactive_stdio_has_tty", lambda: True)
    real_enter = launch_module.run_enter_before_step
    toml = repo.coga_os / "coga.toml"

    def enter_onto_branch_config(cfg, task, workflow, scope):
        entered = real_enter(cfg, task, workflow, scope)
        if entered:
            # The resumed ticket branch carries a different agent command.
            toml.write_text(toml.read_text(encoding="utf-8").replace(
                'cli = "claude"', 'cli = "claude-branch"'), encoding="utf-8")
        return entered

    seen = []

    def fake_spawn(cfg, task, ticket, agent, **kwargs):
        seen.append((cfg.agent_type("claude").cli, agent.cli))
        _bump_from(kwargs["env"], task.id_slug)
        return AgentSessionResult(0, "natural")

    monkeypatch.setattr(launch_module, "run_enter_before_step", enter_onto_branch_config)
    monkeypatch.setattr("coga.launch.spawn_agent_session", fake_spawn)
    run_megalaunch(load_config(repo.coga_os), selection=[ref.id_slug])

    assert seen and seen[0] == ("claude-branch", "claude-branch")


def _stale_branch(repo, ref) -> str:
    """A ticket branch cut while a ticket was still file-form, then `main` converts.

    Records the branch under the live ticket's `## Dev` (uncommitted on main),
    as a ticket launched before the conversion would have.
    """
    from coga.blackboard import set_dev_fields
    from coga.taskfile import replace_blackboard

    tasks = repo.coga_os / "tasks"
    (tasks / "old-thing.md").write_text(
        "---\ntitle: Old\nstatus: draft\nowner: marc\n---\n\n## Description\n",
        encoding="utf-8",
    )
    repo.git("add", "-A")
    repo.git("commit", "-qm", "file-form ticket")
    repo.git("branch", "coga/stale")
    (tasks / "old-thing").mkdir()
    repo.git("mv", _rel(repo, tasks / "old-thing.md"), _rel(repo, tasks / "old-thing" / "ticket.md"))
    repo.git("commit", "-qm", "Convert every ticket to directory form")
    repo.git("push", "-q", "origin", "main", "coga/stale")
    replace_blackboard(
        ref.ticket_path,
        set_dev_fields(
            read_blackboard(ref.ticket_path), branch="coga/stale", base="main", remote="origin",
        ),
    )
    return "coga/stale"


def test_enter_refuses_a_stale_tree_branch_before_switching_and_recovers(te):
    repo, ref, _ = te
    branch = _stale_branch(repo, ref)
    live = ref.ticket_path.read_bytes()

    refused = _rebase_script(repo, ref)

    assert refused.returncode == 1
    assert "file-form ticket" in refused.stderr
    assert "old-thing.md" in refused.stderr
    assert f"git switch {branch} && git rebase origin/main" in refused.stderr
    assert _branch(repo) == "main"
    assert ref.ticket_path.read_bytes() == live

    # The recovery the refusal names: commit the live ticket state on the base,
    # bring the converted base into the branch, switch back and enter again.
    repo.git("add", "-A")
    repo.git("commit", "-qm", "ticket state")
    repo.git("switch", "-q", branch)
    repo.git("rebase", "-q", "main")
    repo.git("switch", "-q", "main")

    entered = _rebase_script(repo, ref)

    assert entered.returncode == 0, entered.stderr
    assert _branch(repo) == branch
    assert (repo.coga_os / "tasks" / "old-thing" / "ticket.md").is_file()
    assert not (repo.coga_os / "tasks" / "old-thing.md").exists()


def test_enter_refuses_when_already_on_a_stale_tree_branch(te):
    repo, ref, _ = te
    branch = _stale_branch(repo, ref)
    repo.git("stash", "-q")
    repo.git("switch", "-q", branch)
    repo.git("stash", "pop", "-q")

    refused = _rebase_script(repo, ref)

    assert refused.returncode == 1
    assert "file-form ticket" in refused.stderr
    assert _branch(repo) == branch


def test_enter_passes_a_converted_branch(te):
    repo, ref, _ = te
    from coga.blackboard import set_dev_fields
    from coga.taskfile import replace_blackboard

    repo.git("branch", "coga/converted")
    replace_blackboard(
        ref.ticket_path,
        set_dev_fields(
            read_blackboard(ref.ticket_path), branch="coga/converted", base="main",
            remote="origin",
        ),
    )

    entered = _rebase_script(repo, ref)

    assert entered.returncode == 0, entered.stderr
    assert _branch(repo) == "coga/converted"


def test_first_enter_waits_for_base_conversion_commit(te):
    repo, ref, _ = te
    loose = repo.coga_os / "tasks/old.md"
    loose.write_bytes(ref.ticket_path.read_bytes())
    repo.git("add", _rel(repo, loose))
    repo.git("commit", "-qm", "Legacy ticket")
    converted = loose.with_suffix("") / "ticket.md"
    converted.parent.mkdir()
    repo.git("mv", _rel(repo, loose), _rel(repo, converted))
    before = ref.ticket_path.read_bytes()

    refused = _rebase_script(repo, ref)

    assert refused.returncode == 1
    assert "old.md" in refused.stderr and "Commit the ticket conversions" in refused.stderr
    assert _branch(repo) == "main" and ref.ticket_path.read_bytes() == before
    assert not repo.git("branch", "--list", "coga/branch-work").strip()
    repo.git("commit", "-qm", "Convert ticket on main")
    entered = _rebase_script(repo, ref)
    assert entered.returncode == 0, entered.stderr
    assert _branch(repo) == "coga/branch-work"


# --- the ticket's own events.log -------------------------------------------------


def _ignore_logs(repo) -> None:
    with (repo.root / ".gitignore").open("a", encoding="utf-8") as stream:
        stream.write("*.log\n")
    repo.git("rm", "-r", "-q", "--cached", "--", "coga/tasks")
    repo.git("add", "-A")
    repo.git("commit", "-qm", "Ignore logs")
    repo.git("push", "-q", "origin", "main")


def test_exit_publishes_the_ticket_log_even_when_logs_are_ignored(te, monkeypatch):
    repo, ref, _ = te
    _ignore_logs(repo)
    events = ref.path / "events.log"
    assert events.is_file()
    observed = _implement_step(repo, ref, monkeypatch)
    assert launch(ref.id_slug).exit_code == 0

    published = _show(repo, "origin/main", events)
    assert "advanced to step 2 (polish)" in published
    assert events.read_text(encoding="utf-8").startswith(published)
    branch = read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    branch_paths = repo.git("diff", "--name-only", f"main...origin/{branch}").split()
    assert branch_paths == ["feature.txt"]
    assert observed["branch"] == branch


def test_round_trip_leaves_no_ticket_state_dirty(te, monkeypatch):
    repo, ref, _ = te
    _implement_step(repo, ref, monkeypatch)
    assert launch(ref.id_slug).exit_code == 0

    assert repo.git("status", "--porcelain", "--", f":(top){_rel(repo, ref.path)}") == ""
    assert _show(repo, "origin/main", ref.path / "events.log") == (
        (ref.path / "events.log").read_text(encoding="utf-8")
    )


def _diverge_remote_log(repo, ref, tmp_path) -> None:
    clone = tmp_path / "other-checkout"
    subprocess.run(["git", "clone", "-q", str(repo.origin), str(clone)], check=True)
    rel = _rel(repo, ref.path / "events.log")
    with (clone / rel).open("a", encoding="utf-8") as stream:
        stream.write("2026-01-01 00:00 v1 [x] [human:other] written elsewhere\n")
    for args in (("add", rel), ("-c", "user.name=o", "-c", "user.email=o@x", "commit", "-qm", "other"),
                 ("push", "-q", "origin", "main")):
        subprocess.run(["git", "-C", str(clone), *args], check=True)


def test_exit_refuses_a_diverged_ticket_log_before_pushing_code(te, monkeypatch, tmp_path, capfd):
    repo, ref, _ = te
    codes: list[int] = []

    def action(env):  # type: ignore[no-untyped-def]
        (repo.root / "feature.txt").write_text("feature\n", encoding="utf-8")
        _diverge_remote_log(repo, ref, tmp_path)
        codes.append(_invoke("bump", ref.id_slug, env=dict(env)).exit_code)

    _agent(monkeypatch, action)
    with pytest.raises(launch_module.LaunchBail):
        launch(ref.id_slug)
    assert codes == [1]
    assert "another checkout wrote this ticket's log" in capfd.readouterr().err
    branch = read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    assert repo.git("ls-remote", "origin", f"refs/heads/{branch}").strip() == ""
    assert "written elsewhere" not in (ref.path / "events.log").read_text(encoding="utf-8")


def test_return_to_start_branch_keeps_ignored_ticket_and_retired_logs(te):
    from packaged.megalaunch import return_to_start_branch

    repo, ref, other = te
    _ignore_logs(repo)
    repo.git("switch", "-q", "-c", "coga/side")
    events = other.path / "events.log"
    events.write_text(events.read_text(encoding="utf-8") + "2026-01-01 00:00 v1 [x] [s] late\n")
    retired = repo.coga_os / "log/retired/gone.log"
    retired.parent.mkdir(parents=True)
    retired.write_text("2026-01-01 00:00 v1 [gone] [s] archived\n", encoding="utf-8")
    before = {path: path.read_bytes() for path in (events, retired)}

    return_to_start_branch(load_config(repo.coga_os), "main")

    assert _branch(repo) == "main"
    assert {path: path.read_bytes() for path in (events, retired)} == before


@pytest.mark.parametrize("action", ["delete", "retire"])
def test_exit_fast_forwards_past_a_pending_retired_log(te, monkeypatch, action):
    repo, ref, other = te
    retired = repo.coga_os / "log/retired" / f"{other.id_slug}.log"
    if action == "retire":
        done = read_ticket(other)
        done.frontmatter["status"] = "done"
        done.write(other.ticket_path)
        prior = "earlier instance\n"
        retired.parent.mkdir(parents=True)
        retired.write_text(prior, encoding="utf-8", newline="\n")
        repo.git("add", "-f", _rel(repo, retired), _rel(repo, other.ticket_path))
        repo.git("commit", "-qm", "Seed earlier archive")
        repo.git("push", "-q", "origin", "main")
    result = subprocess.run([sys.executable, "-m", "coga.cli", action, other.id_slug],
                            cwd=repo.coga_os, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    archived = retired.read_bytes()
    # The command's session publish already put the removal and the retired
    # log on the base; the local base followed it.
    repo.git("fetch", "-q", "origin")
    assert _show(repo, "origin/main", retired) == archived.decode()
    assert repo.git("rev-parse", "main").strip() == repo.git("rev-parse", "origin/main").strip()

    _implement_step(repo, ref, monkeypatch)
    assert launch(ref.id_slug).exit_code == 0

    assert repo.git("rev-parse", "main").strip() == repo.git("rev-parse", "origin/main").strip()
    assert retired.read_bytes() == archived
    branch = read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    # The code branch never adds or changes log files itself.
    assert repo.git("diff", "--name-only", f"origin/main...origin/{branch}",
                    "--", "coga/log") == ""


def test_exit_checks_retired_prefix_before_committing_code(te, monkeypatch, capfd):
    repo, ref, _ = te
    archive = repo.coga_os / "log/retired" / f"{ref.id_slug}.log"
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b"first retired run\n")
    repo.git("add", "-f", _rel(repo, archive))
    repo.git("commit", "-qm", "Publish earlier archive")
    repo.git("push", "-q", "origin", "main")
    events = ref.path / "events.log"
    previous = events.read_bytes()
    codes = []

    def action(env):
        archive.write_bytes(previous)
        events.write_bytes(b"replacement run\n")
        (repo.root / "feature.txt").write_bytes(b"feature")
        codes.append(_invoke("bump", ref.id_slug, env=dict(env)).exit_code)

    _agent(monkeypatch, action)
    with pytest.raises(launch_module.LaunchBail):
        launch(ref.id_slug)
    assert codes == [1]
    assert "on the base is not a prefix" in capfd.readouterr().err
    branch = read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    assert not repo.git("ls-remote", "origin", f"refs/heads/{branch}").strip()
    assert not repo.git("ls-tree", "HEAD", "--", "feature.txt")


PR_WORKFLOW = """---
name: te-pr
description: Enter/exit test workflow with a PR step.
enter: git/ticket-enter
exit: git/ticket-exit
steps:
  - name: implement
    assignee: agent
  - name: push-and-open-pr
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    assignee: owner
---

## implement
Implement it.

## push-and-open-pr
Open the PR.

## review
Review it.
"""


@pytest.mark.parametrize("committed", [False, True])
def test_pr_step_closes_only_when_ticket_state_survives_branch_deletion(te, monkeypatch, capfd, committed):
    """Session exit can publish a working edit, but never another ticket's branch commit."""
    repo, _, other_ref = te
    (repo.coga_os / "workflows" / "te-pr.md").write_text(PR_WORKFLOW, encoding="utf-8")
    cfg = load_config(repo.coga_os)
    created = create_task(
        cfg=cfg, title="Attach a context", workflow_name="te-pr", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name, status="active", description="Do the work.",
    )
    ref = resolve_task(cfg, created["slug"])
    repo.git("add", "-A")
    repo.git("commit", "-m", "Seed PR ticket")
    repo.git("push", "origin", "main")
    observed: dict = {}

    def action(env):  # type: ignore[no-untyped-def]
        observed["branch"] = _branch(repo)
        # The deliverable is another ticket's body: ticket state only.
        text = other_ref.ticket_path.read_text(encoding="utf-8")
        other_ref.ticket_path.write_text(text.replace("Do the work.", "Do the attached work."), encoding="utf-8")
        if committed:
            repo.git("commit", "-m", "Edit another ticket", "--", str(other_ref.ticket_path))
        _bump_from(env, ref.id_slug)
        return ReplOutcome(0, "natural")

    _agent(monkeypatch, action)
    if committed:
        with pytest.raises(launch_module.LaunchBail) as failure:
            launch(ref.id_slug)
        assert failure.value.code == 2
        assert "Committed ticket state differs from origin/main: coga/tasks/other-work/ticket.md" in capfd.readouterr().err
        branch = observed["branch"]
        assert _branch(repo) == branch
        assert _remote_ticket(repo, ref).status == read_ticket(ref).status == "active"
        assert "pr: none" not in read_blackboard(ref.ticket_path)
        assert "Do the attached work." in _show(repo, f"origin/{branch}", other_ref.ticket_path)
        assert "Do the attached work." not in _show(repo, "origin/main", other_ref.ticket_path)
        return

    assert launch(ref.id_slug).exit_code == 0
    branch = observed["branch"]
    assert _branch(repo) == "main"
    published = _remote_ticket(repo, ref)
    assert published.status == "done"
    assert "pr: none (no diff; deliverables on main)" in published.body
    log = _show(repo, "origin/main", ref.path / "events.log")
    assert "task done — no PR diff; deliverables already on main; see blackboard" in log
    assert "Do the attached work." in _show(repo, "origin/main", other_ref.ticket_path)
    # The empty branch is gone locally and on the remote.
    assert not repo.git("branch", "--list", branch).strip()
    assert not repo.git("ls-remote", "--heads", "origin", branch).strip()


@pytest.mark.parametrize("recover", [False, True])
def test_rebase_keeps_the_pre_rebase_publish_base(te, recover):
    from packaged.session_publish import PublishRefused, publish_session

    repo, ref, _ = te
    entered = _rebase_script(repo, ref)
    assert entered.returncode == 0, entered.stderr
    branch = _branch(repo)
    repo.git("switch", "main")
    repo.git("commit", "-qam", "Record ticket branch")
    repo.git("push", "-q", "origin", "main")
    entered = _rebase_script(repo, ref)
    assert entered.returncode == 0, entered.stderr
    # Another checkout changes the ticket after the carry.
    repo.push_competing_commit(_rel(repo, ref.ticket_path), "upstream edit\n")
    if recover:
        feature = repo.root / "feature.txt"
        feature.write_text("local\n", encoding="utf-8")
        repo.git("add", "feature.txt")
        repo.git("commit", "-qm", "Local feature")
        repo.push_competing_commit("feature.txt", "remote\n")
    result = _rebase_script(repo, ref, "rebase")
    if recover:
        assert result.returncode == 1, result.stderr
        recovery = re.search(r"`(refs/coga/rebase/[0-9a-f]{32})`", result.stderr)
        assert recovery, result.stderr
        repo.git("rebase", "--skip")
        result = _rebase_script(repo, ref, "restore", recovery.group(1))
    assert result.returncode == 0, result.stderr
    assert _branch(repo) == branch
    assert _show(repo, "HEAD", ref.ticket_path) == "upstream edit\n"
    assert "## Dev" in ref.ticket_path.read_text(encoding="utf-8")
    with pytest.raises(PublishRefused, match="ticket.md"):
        publish_session(repo.coga_os)


# --- megalaunch: recovery between tickets ------------------------------------------


PLAIN = """---
name: plain
description: No step scripts.
steps:
  - name: implement
    assignee: agent
  - name: review
    assignee: owner
---

## implement
Implement it.

## review
Review it.
"""


@pytest.fixture
def mega(te, monkeypatch):
    """`te` with a queue whose sessions run a per-ticket action."""
    import packaged.megalaunch as megalaunch_module

    repo, ref, other = te
    monkeypatch.setattr(launch_module, "interactive_stdio_has_tty", lambda: True)
    actions: dict = {}
    started: list[tuple[str, str]] = []

    def fake_spawn(cfg, task, ticket, agent, **kwargs):
        started.append((task.id_slug, _branch(repo)))
        action = actions.get(task.id_slug)
        if action is None:
            _bump_from(kwargs["env"], task.id_slug)
            return AgentSessionResult(0, "natural")
        return AgentSessionResult(action() or 0, "natural")

    monkeypatch.setattr(launch_module, "spawn_agent_session", fake_spawn)

    def run(**kwargs):
        return megalaunch_module.run_megalaunch(load_config(repo.coga_os), **kwargs)

    return repo, ref, other, actions, started, run


def _plain(repo, *refs) -> None:
    """Move tickets to a workflow without step scripts, and publish them."""
    (repo.coga_os / "workflows" / "plain.md").write_text(PLAIN, encoding="utf-8")
    for ref in refs:
        ticket = read_ticket(ref)
        ticket.frontmatter["workflow"] = "plain"
        ticket.frontmatter.pop("step", None)
        ticket.write(ref.ticket_path)
    repo.git("add", "-A")
    repo.git("commit", "-qm", "Plain tickets")
    repo.git("push", "-q", "origin", "main")


def _set_status(ref, status: str) -> None:
    ticket = read_ticket(ref)
    ticket.frontmatter["status"] = status
    ticket.write(ref.ticket_path)


def _push_from_clone(repo, tmp_path, message: str, edit) -> None:
    """Commit `edit(clone root)` on `main` from another checkout."""
    clone = tmp_path / f"clone-{message}"
    subprocess.run(["git", "clone", "-q", str(repo.origin), str(clone)], check=True)
    edit(clone)
    for args in (("add", "-A"),
                 ("-c", "user.name=o", "-c", "user.email=o@x", "commit", "-qm", message),
                 ("push", "-q", "origin", "main")):
        subprocess.run(["git", "-C", str(clone), *args], check=True)


@pytest.mark.parametrize("fails", [True, False])
def test_megalaunch_return_keeps_a_newer_block_on_the_base(mega, monkeypatch, fails):
    """An old ticket branch holds an old copy of every other ticket."""
    repo, ref, other, actions, started, run = mega
    _implement_step(repo, ref, monkeypatch)
    assert launch(ref.id_slug).exit_code == 0  # cuts the branch while `other` is active
    ticket = read_ticket(ref)
    ticket.frontmatter["step"] = "1 (implement)"
    ticket.write(ref.ticket_path)
    from coga.blackboard import append_blocker

    append_blocker(other.ticket_path, actor="human", reason="Hold this back")
    _set_status(other, "blocked")
    assert _invoke("sync").exit_code == 0
    blocked = other.ticket_path.read_bytes()
    if fails:
        actions[ref.id_slug] = lambda: 7

    result = run()

    assert [slug for slug, _ in started if slug == other.id_slug] == []
    assert _branch(repo) == "main"
    assert other.ticket_path.read_bytes() == blocked
    assert _remote_ticket(repo, other).status == "blocked"
    rows = {row.slug: row for row in result.results}
    assert rows[ref.id_slug].outcome == ("failed" if fails else "completed")
    assert rows[other.id_slug].outcome == "skipped-unresolved-blocker"
    if fails:
        assert rows[ref.id_slug].detail == "agent exited with code 7; returned to `main`"


@pytest.mark.parametrize("local_base", ["behind", "advanced"])
def test_return_to_start_branch_takes_a_newer_block(te, tmp_path, local_base):
    from packaged.megalaunch import return_to_start_branch

    repo, ref, other = te
    rel = _rel(repo, other.ticket_path)
    repo.git("switch", "-q", "-c", "coga/side")
    _push_from_clone(repo, tmp_path, "block", lambda top: (top / rel).write_text(
        (top / rel).read_text(encoding="utf-8").replace("status: active", "status: blocked", 1),
        encoding="utf-8"))
    if local_base == "advanced":
        repo.git("fetch", "-q", "origin", "main:main")

    return_to_start_branch(load_config(repo.coga_os), "main")

    assert read_ticket(other).status == "blocked"
    assert repo.git("status", "--porcelain") == ""


@pytest.mark.parametrize("switch", [False, True])
@pytest.mark.parametrize("theirs", ["edit", "delete"])
def test_return_to_start_branch_refuses_conflicting_ticket_edits(te, tmp_path, switch, theirs):
    from packaged.megalaunch import StartBranchError, return_to_start_branch

    repo, ref, other = te
    rel = _rel(repo, other.ticket_path)
    if switch:
        repo.git("switch", "-q", "-c", "coga/side")
    start, head = _branch(repo), repo.git("rev-parse", "main")

    def change(top):
        if theirs == "delete":
            (top / rel).unlink()
        else:
            (top / rel).write_text((top / rel).read_text(encoding="utf-8").replace(
                "Do the work.", "Do their work."), encoding="utf-8")

    _push_from_clone(repo, tmp_path, "conflict", change)
    mine = other.ticket_path.read_text(encoding="utf-8").replace("Do the work.", "Do my work.")
    other.ticket_path.write_text(mine, encoding="utf-8")

    with pytest.raises(StartBranchError, match=re.escape(rel)):
        return_to_start_branch(load_config(repo.coga_os), "main")

    assert _branch(repo) == start and repo.git("rev-parse", "main") == head
    assert other.ticket_path.read_text(encoding="utf-8") == mine


def test_return_to_start_branch_merges_separate_edits_to_one_ticket(te, tmp_path):
    from packaged.megalaunch import return_to_start_branch

    repo, ref, other = te
    rel = _rel(repo, other.ticket_path)
    repo.git("switch", "-q", "-c", "coga/side")
    _push_from_clone(repo, tmp_path, "status", lambda top: (top / rel).write_text(
        (top / rel).read_text(encoding="utf-8").replace("status: active", "status: blocked", 1),
        encoding="utf-8"))
    with other.ticket_path.open("a", encoding="utf-8") as stream:
        stream.write("\nlive note\n")

    return_to_start_branch(load_config(repo.coga_os), "main")

    assert read_ticket(other).status == "blocked"
    assert other.ticket_path.read_text(encoding="utf-8").endswith("live note\n")


def test_return_to_start_branch_keeps_deletions(te):
    """A deleted attachment stays deleted, committed on the branch or not."""
    from packaged.megalaunch import return_to_start_branch

    repo, ref, other = te
    live, committed = ref.path / "live.txt", ref.path / "committed.txt"
    for path in (live, committed):
        path.write_text("x\n", encoding="utf-8")
    repo.git("add", "-A")
    repo.git("commit", "-qm", "Attachments")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "-c", "coga/side")
    committed.unlink()
    repo.git("commit", "-qam", "Drop one")
    live.unlink()

    return_to_start_branch(load_config(repo.coga_os), "main")

    assert _branch(repo) == "main"
    assert not live.exists() and not committed.exists()


def test_return_to_start_branch_keeps_live_state_on_a_branch_that_is_not_the_base(te):
    """Sessions publish to `main`; a stacked start branch lags behind its files."""
    from packaged.megalaunch import return_to_start_branch
    from packaged.session_publish import publish_session

    repo, ref, other = te
    repo.git("switch", "-q", "-c", "work")
    repo.git("push", "-q", "-u", "origin", "work")
    repo.git("switch", "-q", "-c", "coga/side")
    with other.ticket_path.open("a", encoding="utf-8") as stream:
        stream.write("\nlive note\n")
    text = other.ticket_path.read_text(encoding="utf-8")
    assert publish_session(repo.coga_os).commit  # and records its publish base

    return_to_start_branch(load_config(repo.coga_os), "work")

    assert _branch(repo) == "work"
    assert other.ticket_path.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("dirty", [True, False])
@pytest.mark.parametrize("kind", ["agent", "script"])
def test_megalaunch_checks_for_code_after_a_failure_without_an_enter_hook(
    mega, monkeypatch, dirty, kind,
):
    repo, ref, other, actions, started, run = mega
    _plain(repo, ref, other)
    wip = repo.root / "wip.py"
    if kind == "agent":
        def fail():
            if dirty:
                wip.write_text("x = 1\n", encoding="utf-8")
            return 7
        actions[ref.id_slug] = fail
    else:
        monkeypatch.setattr("coga.launch_script.post", lambda *args, **kwargs: None)
        body = f"open({str(wip)!r}, 'w').write('x = 1')\n" if dirty else ""
        (ref.path / "ticket.py").write_text(f"{body}raise SystemExit(7)\n", encoding="utf-8")

    result = run(selection=[ref.id_slug, other.id_slug])

    first = result.results[0]
    assert first.outcome == "failed" and first.launched
    assert f"{kind} exited with code 7" in first.detail
    if dirty:
        assert [row.slug for row in result.results] == [ref.id_slug]
        assert first.stops_run and "wip.py" in first.detail
        assert result.stop_reason == f"checkout needs recovery: {ref.id_slug}"
        assert wip.is_file()
    else:
        assert "returned to" not in first.detail
        assert started[-1] == (other.id_slug, "main")
        assert result.stop_reason == "selection finished"


@pytest.mark.parametrize("problem", ["staged-code", "staged-state", "tracked", "untracked", "detached"])
def test_megalaunch_leaves_an_unsafe_checkout_in_place(mega, problem):
    repo, ref, other, actions, started, run = mega

    def fail():
        if problem == "detached":
            repo.git("switch", "-q", "--detach")
        elif problem == "staged-state":
            repo.git("add", _rel(repo, ref.ticket_path))
        elif problem == "tracked":
            (repo.root / ".gitignore").write_text("changed\n", encoding="utf-8")
        else:
            (repo.root / "wip.py").write_text("x = 1\n", encoding="utf-8")
            if problem == "staged-code":
                repo.git("add", "wip.py")
        return 1

    actions[ref.id_slug] = fail
    published = repo.git("ls-remote", "origin", "refs/heads/main")
    result = run()

    (row,) = result.results
    assert row.outcome == "failed" and row.stops_run
    named = {"detached": "HEAD is detached", "tracked": ".gitignore",
             "staged-state": _rel(repo, ref.ticket_path)}.get(problem, "wip.py")
    assert "agent exited with code 1; checkout needs recovery: " in row.detail and named in row.detail
    assert result.stop_reason == f"checkout needs recovery: {ref.id_slug}"
    assert _branch(repo) == ("" if problem == "detached" else started[0][1])
    assert repo.git("ls-remote", "origin", "refs/heads/main") == published
    assert len(started) == 1


@pytest.mark.parametrize("dirty", [True, False])
def test_megalaunch_checks_the_checkout_when_an_entered_ticket_is_removed(mega, dirty):
    import shutil

    repo, ref, other, actions, started, run = mega

    def remove():
        shutil.rmtree(ref.path)
        if dirty:
            (repo.root / "wip.py").write_text("x = 1\n", encoding="utf-8")

    actions[ref.id_slug] = remove
    result = run(selection=[ref.id_slug, other.id_slug])

    row = result.results[0]
    if dirty:
        assert row.outcome == "failed" and "completed: task removed by agent" in row.detail
        assert len(result.results) == 1
    else:
        assert row.outcome == "completed" and row.detail.startswith("task removed by agent")
        assert not ref.path.exists() or not ref.ticket_path.exists()
        assert started[-1][0] == other.id_slug


@pytest.mark.parametrize("dirty", [True, False])
@pytest.mark.parametrize("kind", ["agent", "script"])
def test_megalaunch_reports_a_ticket_left_unreadable(mega, dirty, kind):
    repo, ref, other, actions, started, run = mega
    broken = b"---\ntitle: [\n---\n"

    def corrupt():
        ref.ticket_path.write_bytes(broken)
        if dirty:
            (repo.root / "wip.py").write_text("x = 1\n", encoding="utf-8")

    if kind == "agent":
        actions[ref.id_slug] = corrupt
    else:
        (ref.path / "ticket.py").write_text(
            "import os\nfrom pathlib import Path\n"
            f"Path(os.environ['COGA_TASK_TICKET']).write_bytes({broken!r})\n"
            + ("Path('wip.py').write_text('x = 1')\n" if dirty else ""),
            encoding="utf-8",
        )
    result = run()

    failures = [row for row in result.results if row.slug == ref.id_slug]
    assert len(failures) == 1 and failures[0].launched
    assert "unreadable ticket" in failures[0].detail
    assert ref.ticket_path.read_bytes() == broken
    assert [slug for slug, _ in started if slug == ref.id_slug] == (
        [ref.id_slug] if kind == "agent" else [])
    if dirty:
        assert "wip.py" in failures[0].detail and failures[0].stops_run
        assert _branch(repo).startswith("coga/") and len(result.results) == 1
        assert (repo.root / "wip.py").exists()
    else:
        assert _branch(repo) == "main"
        assert started[-1][0] == other.id_slug


@pytest.mark.parametrize("dirty", [True, False])
def test_megalaunch_recovers_after_an_enter_failure(mega, monkeypatch, dirty):
    """The hook can fail after switching, before the chain knows it entered."""
    from coga.step_scripts import StepScriptError

    repo, ref, other, actions, started, run = mega
    real = launch_module.run_enter_before_step

    def enter(cfg, task, workflow, scope):
        entered = real(cfg, task, workflow, scope)
        if task.id_slug == ref.id_slug:
            if dirty:
                (repo.root / "wip.py").write_text("x = 1\n", encoding="utf-8")
                raise RuntimeError("boom")
            raise StepScriptError("late failure")
        return entered

    monkeypatch.setattr(launch_module, "run_enter_before_step", enter)
    result = run()

    row = result.results[0]
    assert row.outcome == "failed" and not row.launched
    if dirty:
        assert "RuntimeError: boom" in row.detail and "wip.py" in row.detail
        assert started == [] and _branch(repo).startswith("coga/")
    else:
        assert "late failure; the step did not run." in row.detail
        assert row.detail.endswith("; returned to `main`")
        assert {slug for slug, _ in started} == {other.id_slug}


def test_megalaunch_recovers_after_an_exit_failure_and_keeps_the_record(mega, monkeypatch):
    from coga.step_scripts import exit_failure

    repo, ref, other, actions, started, run = mega
    actions[ref.id_slug] = lambda: _record_exit(ref) or 9

    def _record_exit(task):
        from coga.blackboard import update_blackboard
        from coga.step_scripts import record_exit_failure

        update_blackboard(task.ticket_path, lambda region: record_exit_failure(
            region, "push rejected.", "Recover it."))

    result = run()

    row = result.results[0]
    assert "push rejected." in row.detail and "code 9" not in row.detail
    assert row.detail.endswith("; returned to `main`")
    assert exit_failure(load_config(repo.coga_os), ref) is not None
    assert started[-1][0] == other.id_slug

    started.clear()
    again = run()  # seen before any work: reported, not recovered
    row = next(row for row in again.results if row.slug == ref.id_slug)
    assert row.outcome == "skipped-exit-failure" and not row.launched
    assert "returned to" not in row.detail


def test_megalaunch_interrupt_leaves_a_dirty_checkout_in_place(mega, capsys):
    repo, ref, other, actions, started, run = mega

    def interrupt():
        (repo.root / "wip.py").write_text("x = 1\n", encoding="utf-8")
        raise KeyboardInterrupt

    actions[ref.id_slug] = interrupt
    with pytest.raises(KeyboardInterrupt):
        run()
    assert _branch(repo) == started[0][1] and len(started) == 1
    assert (repo.root / "wip.py").is_file()
    assert "wip.py. The checkout was left in place" in capsys.readouterr().err


def test_megalaunch_stops_on_a_conflicting_return_with_the_original_failure(mega, tmp_path):
    repo, ref, other, actions, started, run = mega
    rel = _rel(repo, ref.ticket_path)

    def conflict():
        _push_from_clone(repo, tmp_path, "conflict", lambda top: (top / rel).write_text(
            (top / rel).read_text(encoding="utf-8").replace("Do the work.", "Do their work."),
            encoding="utf-8"))
        ref.ticket_path.write_text(ref.ticket_path.read_text(encoding="utf-8").replace(
            "Do the work.", "Do my work."), encoding="utf-8")
        return 5

    actions[ref.id_slug] = conflict
    result = run()

    (row,) = result.results
    assert row.detail.startswith("agent exited with code 5; could not return to `main`: ")
    assert rel in row.detail and row.stops_run
    assert result.stop_reason == "could not return to `main`"
    assert "Do my work." in ref.ticket_path.read_text(encoding="utf-8")
    assert _remote_ticket(repo, ref).body.count("Do their work.") == 1
    assert len(started) == 1


@pytest.mark.parametrize("failure", ["blocked-exit", "spawn-error"])
def test_megalaunch_failed_pick_cannot_pass_dirty_code_to_next_pick(mega, failure):
    from coga.blackboard import append_blocker

    repo, ref, other, actions, started, run = mega
    _plain(repo, ref, other)
    if failure == "blocked-exit":
        append_blocker(ref.ticket_path, actor="human", reason="Which region?")
        _set_status(ref, "blocked")

    def fail():
        (repo.root / "wip.py").write_text("pending\n", encoding="utf-8")
        if failure == "spawn-error":
            raise OSError("lost the PTY")
        return 7

    actions[ref.id_slug] = fail
    result = run(selection=[ref.id_slug, other.id_slug])

    assert started == [(ref.id_slug, "main")]
    (row,) = result.results
    assert row.outcome == "failed" and row.stops_run and "wip.py" in row.detail
    assert ("lost the PTY" if failure == "spawn-error" else "code 7") in row.detail


def test_return_to_start_branch_refuses_deletion_over_a_new_event(te, tmp_path):
    import shutil
    from packaged.megalaunch import StartBranchError, return_to_start_branch

    repo, ref, other = te
    log = _rel(repo, other.path / "events.log")
    repo.git("switch", "-q", "-c", "coga/side")
    shutil.rmtree(other.path)

    def add_event(top):
        with (top / log).open("a", encoding="utf-8") as stream:
            stream.write("new event on main\n")

    _push_from_clone(repo, tmp_path, "event", add_event)
    with pytest.raises(StartBranchError, match=re.escape(log)):
        return_to_start_branch(load_config(repo.coga_os), "main")
    assert _branch(repo) == "coga/side"
    assert not other.path.exists()
    assert repo.git("show", f"origin/main:{log}").endswith("new event on main\n")


@pytest.mark.skipif(os.name == "nt", reason="POSIX executable bit")
def test_return_to_start_branch_keeps_mode_when_merging_an_attachment(te, tmp_path):
    from packaged.megalaunch import return_to_start_branch

    repo, ref, other = te
    attachment = ref.path / "check.sh"
    attachment.write_text("echo original\n", encoding="utf-8")
    rel = _rel(repo, attachment)
    repo.git("add", rel)
    repo.git("commit", "-qm", "Add attachment")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "-c", "coga/side")
    attachment.chmod(0o755)
    _push_from_clone(repo, tmp_path, "edit", lambda top: (top / rel).write_text(
        "echo updated\n", encoding="utf-8"))

    return_to_start_branch(load_config(repo.coga_os), "main")

    assert attachment.read_text(encoding="utf-8") == "echo updated\n"
    assert os.access(attachment, os.X_OK)


def test_return_to_start_branch_leaves_a_replaced_attachment_in_place(te):
    from packaged.megalaunch import StartBranchError, return_to_start_branch

    repo, ref, other = te
    attachment = ref.path / "notes"
    attachment.write_text("original\n", encoding="utf-8")
    repo.git("add", "-A")
    repo.git("commit", "-qm", "Add notes")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "-c", "coga/side")
    attachment.unlink()
    attachment.mkdir()
    live = attachment / "draft.txt"
    live.write_text("unique draft\n", encoding="utf-8")

    with pytest.raises(StartBranchError, match="notes"):
        return_to_start_branch(load_config(repo.coga_os), "main")

    assert live.read_text(encoding="utf-8") == "unique draft\n"
    assert _branch(repo) == "coga/side"


def test_megalaunch_refused_blocked_script_does_not_stop_the_queue(mega):
    """Nothing ran, so code already in the checkout is not this ticket's."""
    from coga.blackboard import append_blocker

    repo, ref, other, actions, started, run = mega
    _plain(repo, ref, other)
    append_blocker(ref.ticket_path, actor="human", reason="Which region?")
    _set_status(ref, "blocked")
    (ref.path / "ticket.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    (repo.root / "wip.py").write_text("mine\n", encoding="utf-8")

    result = run(selection=[ref.id_slug, other.id_slug])

    row = next(row for row in result.results if row.slug == ref.id_slug)
    assert row.outcome == "blocked" and not row.launched
    assert "exited with code" not in row.detail
    assert started and started[0][0] == other.id_slug


@pytest.mark.parametrize("child", ["agent", "script"])
def test_megalaunch_reports_a_failed_child_on_a_blocked_ticket_as_failed(mega, child):
    from coga.blackboard import append_blocker

    repo, ref, other, actions, started, run = mega
    _plain(repo, ref, other)
    if child == "agent":
        append_blocker(ref.ticket_path, actor="human", reason="Which region?")
        _set_status(ref, "blocked")
        actions[ref.id_slug] = lambda: 7
    else:
        (ref.path / "ticket.py").write_text(
            "import os, subprocess, sys\n"
            "subprocess.run([sys.executable, '-m', 'coga.cli', 'block', '--task',\n"
            "    os.environ['COGA_TASK_SLUG'], '--reason', 'Which region?'], check=True)\n"
            "raise SystemExit(7)\n", encoding="utf-8")

    result = run(selection=[ref.id_slug, other.id_slug])

    row = next(row for row in result.results if row.slug == ref.id_slug)
    assert row.outcome == "failed" and row.launched and "code 7" in row.detail
    assert started[-1][0] == other.id_slug
