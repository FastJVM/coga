"""`git/recurring-enter` and `git/recurring-exit` against a real repo and a bare remote."""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

import coga.launch as launch_module
from coga.blackboard import read_dev_fields
from coga.cli import app
from coga.config import load_config
from coga.create import create_task
from coga.launch import launch
from coga.recurring import create_named
from coga.recurring_checkout import PreparedCheckout, prepare_checkout
from coga.repl_supervisor import ReplOutcome
from coga.step_scripts import exit_failure, run_exit_after_transition
from coga.taskfile import read_blackboard, replace_blackboard
from coga.tasks import read_ticket, resolve_task
from coga.ticket import Ticket
from conftest import shared_log_text

_SCRIPTS = Path(__file__).resolve().parents[1] / "src/coga/resources/templates/coga/bootstrap/workflows/_scripts"


@pytest.fixture
def rec(git_repo, monkeypatch):
    repo = git_repo
    with (repo.root / ".gitignore").open("a", encoding="utf-8") as stream:
        stream.write("coga/.coga/\n")
    with (repo.coga_os / "coga.local.toml").open("a", encoding="utf-8") as stream:
        stream.write("\n[notification.slack]\nenabled = false\n")
    cfg = load_config(repo.coga_os)
    created = create_task(
        cfg=cfg, title="Nightly period", workflow_name="recurring/body", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name, status="active",
        description="Do the work.",
    )
    other = create_task(
        cfg=cfg, title="Other work", workflow_name="recurring/body", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name, status="active",
        description="Do the work.",
    )
    # A real repo keeps a shared log: legacy lines and the no-ticket fallback.
    (repo.coga_os / "log.md").write_text(
        "2026-01-01 00:00 v1 [system] [system] seeded\n", encoding="utf-8")
    repo.git("add", "-A")
    repo.git("commit", "-m", "Seed tickets")
    repo.git("push", "origin", "main")
    for key in [k for k in os.environ if k.startswith("COGA_") and k != "COGA_SYSTEM_TMPDIR"]:
        monkeypatch.delenv(key)
    monkeypatch.setattr(launch_module, "interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr(launch_module.shutil, "which", lambda name, **kwargs: f"/usr/bin/{name}")
    monkeypatch.setattr(launch_module.usage_tracking, "capture_session", lambda **kwargs: None)
    return repo, resolve_task(cfg, created["slug"]), resolve_task(cfg, other["slug"])


def _branch(repo) -> str:
    return repo.git("branch", "--show-current").strip()


def _rel(repo, path: Path) -> str:
    return path.resolve().relative_to(repo.root.resolve()).as_posix()


def _remote_ticket(repo, ref) -> Ticket:
    repo.git("fetch", "-q", "origin")
    return Ticket.parse(repo.git("show", f"origin/main:{_rel(repo, ref.ticket_path)}"))


def _script(name: str, repo, ref, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(
        os.environ,
        COGA_TASK_TICKET=str(ref.ticket_path),
        COGA_TASK_DIR=str(ref.path),
        COGA_COGA_OS_ROOT=str(repo.coga_os),
        COGA_TASK_SLUG=ref.id_slug,
    )
    return subprocess.run(
        [sys.executable, str(_SCRIPTS / "git" / name / "run.py")],
        cwd=cwd or repo.root, env=env, text=True, capture_output=True, check=False,
    )


def _write_dev(ref, **fields: str) -> None:
    from coga.blackboard import set_dev_fields

    region = read_blackboard(ref.ticket_path)
    replace_blackboard(ref.ticket_path, set_dev_fields(region, **fields))


def test_period_stays_on_base_and_publishes_only_its_state(rec, monkeypatch):
    repo, ref, other = rec
    other_ticket = read_ticket(other)
    other_ticket.frontmatter["title"] = "Local edit that must not publish"
    other_ticket.write(other.ticket_path)
    observed: dict = {}

    def fake(cmd, env, **kwargs):  # type: ignore[no-untyped-def]
        observed["branch"] = _branch(repo)
        observed["dev"] = read_dev_fields(read_blackboard(ref.ticket_path))
        (repo.root / "scratch.txt").write_text("job output\n", encoding="utf-8")
        result = CliRunner().invoke(app, ["mark", "done", ref.id_slug], env=dict(env))
        assert result.exit_code == 0, result.output
        return ReplOutcome(0, "natural")

    monkeypatch.setattr(launch_module, "run_with_done_marker", fake)
    launch(ref.id_slug)

    assert observed["branch"] == "main"
    assert observed["dev"] == {"base": "main", "remote": "origin"}
    assert _branch(repo) == "main"
    assert repo.git("branch", "--list", "coga/*").strip() == ""
    # An ordinary ticket that picked the same workflow still owns its history.
    ticket_rel = _rel(repo, ref.ticket_path)
    assert read_ticket(ref).status == "done"
    assert _remote_ticket(repo, ref).status == "done"
    assert _remote_ticket(repo, other).title == "Other work"
    log = repo.git("show", f"origin/main:{_rel(repo, ref.path / 'events.log')}")
    assert f"[{ref.id_slug}]" in log and "task done" in log
    changed = repo.git("diff", "--name-only", "HEAD~1", "origin/main").split()
    assert "scratch.txt" not in changed
    assert set(changed) == {ticket_rel, _rel(repo, ref.path / "events.log")}
    assert repo.git("status", "--porcelain", "--", ticket_rel) == ""
    # The local base fast-forwarded onto the publication.
    assert repo.git("rev-parse", "main") == repo.git("rev-parse", "origin/main")


def test_enter_refuses_a_head_off_the_recorded_base(rec):
    repo, ref, _ = rec
    _write_dev(ref, base="main", remote="origin")
    repo.git("switch", "-c", "job-branch")
    result = _script("recurring-enter", repo, ref)
    assert result.returncode == 1
    assert "not the period's base `main`" in result.stderr


def test_enter_refuses_a_diverged_base(rec):
    repo, ref, _ = rec
    _push_from_other_clone(repo)
    repo.git("commit", "--allow-empty", "-m", "local side")
    result = _script("recurring-enter", repo, ref)
    assert result.returncode == 1
    assert "have diverged" in result.stderr


def test_enter_and_exit_refuse_a_recorded_ticket_branch(rec):
    repo, ref, _ = rec
    _write_dev(ref, branch="coga/x", base="main", remote="origin")
    for name in ("recurring-enter", "recurring-exit"):
        result = _script(name, repo, ref)
        assert result.returncode == 1, name
        assert "never runs on a ticket branch" in result.stderr


def test_without_a_remote_nothing_is_published(rec):
    repo, ref, _ = rec
    repo.git("remote", "remove", "origin")
    entered = _script("recurring-enter", repo, ref)
    assert entered.returncode == 0, entered.stderr
    assert "has no remote" in entered.stderr
    assert read_dev_fields(read_blackboard(ref.ticket_path)) == {"base": "main"}
    exited = _script("recurring-exit", repo, ref)
    assert exited.returncode == 0, exited.stderr
    assert "nothing published" in exited.stderr


def test_outside_a_work_tree_both_scripts_only_report(rec, tmp_path):
    repo, ref, _ = rec
    outside = tmp_path / "plain"
    outside.mkdir()
    for name in ("recurring-enter", "recurring-exit"):
        result = _script(name, repo, ref, cwd=outside)
        assert result.returncode == 0, result.stderr
        assert "not a Git work tree" in result.stderr


def test_exit_publishes_from_a_job_branch_without_its_code(rec):
    repo, ref, _ = rec
    assert _script("recurring-enter", repo, ref).returncode == 0
    repo.git("switch", "-c", "job-branch")
    (repo.root / "code.txt").write_text("job change\n", encoding="utf-8")
    repo.git("add", "code.txt")
    repo.git("commit", "-m", "job change")
    result = _script("recurring-exit", repo, ref)
    assert result.returncode == 0, result.stderr
    assert _branch(repo) == "job-branch"
    repo.git("fetch", "-q", "origin")
    assert "code.txt" not in repo.git("ls-tree", "--name-only", "origin/main").split()
    assert "## Dev" in _remote_ticket(repo, ref).body


def test_exit_leaves_a_base_checked_out_in_another_worktree_alone(rec):
    repo, ref, _ = rec
    repo.git("switch", "-c", "operator")
    linked_path = repo.root.parent / "linked"
    repo.git("worktree", "add", str(linked_path), "main")
    linked = replace(repo, root=linked_path, coga_os=linked_path / "coga")
    linked_ref = resolve_task(load_config(linked.coga_os, require_user=False), ref.id_slug)
    entered = _script("recurring-enter", linked, linked_ref)
    assert entered.returncode == 0, entered.stderr
    linked.git("switch", "-c", "job")
    repo.git("switch", "main")
    base_before = repo.git("rev-parse", "HEAD")
    status_before = repo.git("status", "--porcelain")

    result = _script("recurring-exit", linked, linked_ref)

    assert result.returncode == 0, result.stderr
    assert "checked out in another worktree" in result.stderr
    assert repo.git("rev-parse", "HEAD") == base_before
    assert repo.git("status", "--porcelain") == status_before
    assert _branch(linked) == "job"
    assert "## Dev" in _remote_ticket(repo, ref).body


def test_recurring_relaunch_preserves_the_period_after_a_failed_push(rec, monkeypatch):
    repo, _, _ = rec
    repo.git("config", "remote.origin.pushurl", str(repo.root.parent / "missing.git"))
    _enable_jobs(repo, "blackboard-size")
    runner = CliRunner()
    named = ["recurring", "launch", "blackboard-size"]
    initial = runner.invoke(app, named)
    assert initial.exit_code == 2, initial.output
    assert "Recurring state was not published" in initial.output

    cfg = load_config(repo.coga_os)
    ref = resolve_task(cfg, "recurring/blackboard-size")
    assert read_ticket(ref).status == "done"
    failure = exit_failure(cfg, ref)
    assert failure is not None and "## Step exit failure" in failure
    done_bytes = ref.ticket_path.read_bytes()
    ref.ticket_path.with_name("result.txt").write_text("keep this evidence\n", encoding="utf-8")
    # A done run with a failed handoff is an open run: never deleted, never
    # replaced, even under --force.
    for args in (named, ["recurring"], ["recurring", "--force"]):
        result = runner.invoke(app, args)
        assert result.exit_code == 2, result.output
        assert "open run (done)" in result.output
        assert "## Step exit failure" in result.output
        assert ref.ticket_path.read_bytes() == done_bytes
        assert ref.ticket_path.with_name("result.txt").is_file()

    assert run_exit_after_transition(cfg, ref, read_ticket(ref).workflow) != 0
    assert exit_failure(cfg, ref) is not None
    repo.git("config", "--unset", "remote.origin.pushurl")
    # `coga sync` reruns the exit script: it publishes the removal and deletes.
    synced = runner.invoke(app, ["sync", ref.id_slug])
    assert synced.exit_code == 0, synced.output
    assert not ref.path.exists()
    repo.git("fetch", "-q", "origin")
    tree = repo.git("ls-tree", "-r", "--name-only", "origin/main").split()
    assert _rel(repo, ref.ticket_path) not in tree
    # Each rejected runner publication has its own retry receipt, and replay
    # reconciles repeated same-minute outcomes against the remote.
    for recovery in sorted((repo.coga_os / "tasks").glob("retry-recurring-publication*")):
        result = runner.invoke(app, ["sync", recovery.stem])
        assert result.exit_code == 0, result.output
        assert not recovery.exists()
    carrier = repo.git("show", "origin/main:coga/recurring/blackboard-size/ticket.md")
    assert "serviced_period: " in carrier
    # Outcome lines go to the session log, published at session end.
    log = shared_log_text(repo.coga_os)
    # Each of the three skips survives, even within the same log minute.
    lines = [line for line in log.splitlines()
             if "[recurring/blackboard-size] [system:recurring] run " in line]
    assert len(lines) == 4
    assert "failed (the exit script failed to publish; the run is kept for `coga sync`)" in lines[0]
    assert all(line.endswith("skipped (open run (done))") for line in lines[1:])


@pytest.mark.parametrize("args", [[], ["launch", "blackboard-size"]])
def test_recurring_refuses_bad_work_dir_before_materializing_period(rec, args):
    repo, _, _ = rec
    with (repo.coga_os / "coga.local.toml").open("a", encoding="utf-8") as local:
        local.write(f"\n[launch]\nwork_dir = '{repo.root.parent / 'missing-work'}'\n")
    before = repo.git("status", "--porcelain", "--untracked-files=all")
    log = repo.coga_os / "log.md"
    audit = log.read_bytes()
    result = CliRunner().invoke(app, ["recurring", *args])
    assert result.exit_code == 2 and "Launch work directory" in result.output
    assert log.read_bytes() == audit
    assert repo.git("status", "--porcelain", "--untracked-files=all") == before


def test_shipped_recurring_workflows_declare_the_recurring_pair():
    from coga.workflow import Workflow

    root = _SCRIPTS.parent
    for name in ("recurring/body", "blackboard-size/run", "blocker-reminders/run",
                 "trim-log/run"):
        wf = Workflow.load(root / f"{name}.md")
        assert (wf.enter, wf.exit) == ("git/recurring-enter", "git/recurring-exit"), name
    direct = Workflow.load(root / "direct/body.md")
    assert (direct.enter, direct.exit) == (None, None)


def _enable_jobs(repo, *names: str) -> None:
    recurring = repo.coga_os / "recurring"
    recurring.mkdir(exist_ok=True)
    jobs = "".join(f"{name} = true\n" for name in names)
    (recurring / "jobs.toml").write_text(f"[jobs]\n{jobs}", encoding="utf-8")


def _push_from_other_clone(repo) -> None:
    clone = repo.root.parent / "other-clone"
    subprocess.run(["git", "clone", "-q", "-b", "main", str(repo.root.parent / "origin.git"), str(clone)], check=True)
    for args in (("config", "user.email", "t@example.com"), ("config", "user.name", "T"),
                 ("commit", "--allow-empty", "-qm", "remote side"), ("push", "-q", "origin", "main")):
        subprocess.run(["git", "-C", str(clone), *args], check=True)


def _sweep_creates_nothing(repo, monkeypatch, *jobs: str):
    """Run a bare sweep; assert it refused before creating any period task."""
    _enable_jobs(repo, *jobs)
    log = repo.coga_os / "log.md"
    audit = log.read_bytes() if log.exists() else None
    remote_tip = repo.git("rev-parse", "refs/heads/main", cwd=repo.origin)
    result = CliRunner().invoke(app, ["recurring"])
    assert result.exit_code == 2, result.output
    assert "Recurring sweep refused" in result.output
    assert "No period task was created" in result.output
    assert not (repo.coga_os / "tasks" / "recurring").exists()
    assert (log.read_bytes() if log.exists() else None) == audit
    assert repo.git("rev-parse", "refs/heads/main", cwd=repo.origin) == remote_tip
    return result


def test_enter_refuses_a_first_step_on_a_ticket_branch(rec):
    repo, ref, _ = rec
    repo.git("switch", "-c", "coga/some-ticket")
    repo.git("push", "-u", "origin", "coga/some-ticket")
    result = _script("recurring-enter", repo, ref)
    assert result.returncode == 1
    assert "ticket branch `coga/some-ticket`" in result.stderr
    assert read_dev_fields(read_blackboard(ref.ticket_path)) == {}


def test_enter_refuses_a_first_step_off_the_remote_default_branch(rec):
    repo, ref, _ = rec
    repo.git("remote", "set-head", "origin", "main")
    repo.git("switch", "-c", "job-branch")
    repo.git("push", "-u", "origin", "job-branch")
    result = _script("recurring-enter", repo, ref)
    assert result.returncode == 1
    assert "not the base `main`" in result.stderr
    repo.git("switch", "main")
    entered = _script("recurring-enter", repo, ref)
    assert entered.returncode == 0, entered.stderr
    assert read_dev_fields(read_blackboard(ref.ticket_path)) == {"base": "main", "remote": "origin"}


def test_sweep_from_a_ticket_branch_creates_nothing(rec, monkeypatch):
    repo, _, _ = rec
    repo.git("switch", "-c", "coga/some-ticket")
    repo.git("push", "-u", "origin", "coga/some-ticket")
    result = _sweep_creates_nothing(repo, monkeypatch, "blackboard-size", "trim-log")
    assert "ticket branch `coga/some-ticket`" in result.output


def test_sweep_with_a_delegated_period_from_a_ticket_branch_creates_nothing(rec, monkeypatch):
    repo, _, _ = rec
    repo.git("switch", "-c", "coga/some-ticket")
    repo.git("push", "-u", "origin", "coga/some-ticket")
    _sweep_creates_nothing(repo, monkeypatch, "address-pr-comments", "blackboard-size")


def test_sweep_on_a_diverged_base_creates_nothing(rec, monkeypatch):
    repo, _, _ = rec
    _push_from_other_clone(repo)
    repo.git("commit", "--allow-empty", "-m", "local side")
    result = _sweep_creates_nothing(repo, monkeypatch, "blackboard-size", "trim-log")
    assert "has diverged from `origin/main` (1 ahead, 1 behind)" in result.output


def test_sweep_on_a_base_ahead_of_its_remote_creates_nothing(rec, monkeypatch):
    repo, _, _ = rec
    repo.git("commit", "--allow-empty", "-m", "unpushed")
    result = _sweep_creates_nothing(repo, monkeypatch, "blackboard-size", "trim-log")
    assert "is 1 commit(s) ahead of `origin/main`" in result.output
    assert "push or reconcile `main` first" in result.output


def test_without_the_preflight_a_base_ahead_breaks_the_second_period(rec, monkeypatch):
    """The failure the preflight prevents: the first period publishes onto the
    remote tip, local `main` can no longer fast-forward, and the next period's
    `enter` finds a diverged base. The finished run is deleted; the runner
    blocks the one it could not start."""
    import coga.recurring_runner as runner_module

    repo, _, _ = rec
    monkeypatch.setattr(runner_module, "prepare_checkout", lambda cwd: PreparedCheckout())
    repo.git("commit", "--allow-empty", "-m", "unpushed")
    _enable_jobs(repo, "blackboard-size", "trim-log")
    result = CliRunner().invoke(app, ["recurring"])
    assert result.exit_code == 2
    assert "enter script 'git/recurring-enter' failed (exit 1)" in result.output
    tasks = repo.coga_os / "tasks" / "recurring"
    assert not (tasks / "trim-log").exists()
    ticket = Ticket.read(tasks / "blackboard-size" / "ticket.md")
    assert ticket.status == "blocked"
    assert "recurring/blackboard-size: blocked" in result.output


def test_sweep_on_a_base_behind_its_remote_runs(rec, monkeypatch):
    repo, _, _ = rec
    _push_from_other_clone(repo)
    _enable_jobs(repo, "blackboard-size")
    result = CliRunner().invoke(app, ["recurring"])
    assert result.exit_code == 0, result.output
    # Finished: deleted locally, removal and serviced period published.
    assert not (repo.coga_os / "tasks" / "recurring" / "blackboard-size").exists()
    repo.git("fetch", "-q", "origin")
    tree = repo.git("ls-tree", "-r", "--name-only", "origin/main").split()
    assert not any(path.startswith("coga/tasks/recurring/") for path in tree)
    carrier = repo.git("show", "origin/main:coga/recurring/blackboard-size/ticket.md")
    assert "## Recurring\n\nserviced_period: " in carrier
    log = shared_log_text(repo.coga_os)  # the session log
    assert "[recurring/blackboard-size] [system:recurring] run " in log and " ok" in log


@pytest.mark.parametrize("args", [["recurring"], ["recurring", "launch", "trim-log"]])
def test_off_base_without_local_remote_head_preserves_prior_period(rec, args):
    repo, ref, _ = rec
    _enable_jobs(repo, "trim-log")
    cfg = load_config(repo.coga_os)
    previous = create_named(cfg, "trim-log", now=datetime(2025, 1, 1, 12)).ref
    done = read_ticket(previous)
    done.frontmatter["status"] = "done"
    done.frontmatter.pop("step", None)
    done.write(previous.ticket_path)
    before = previous.ticket_path.read_bytes()
    log = repo.coga_os / "log.md"
    audit = log.read_bytes()

    repo.git("switch", "-c", "release-candidate")
    repo.git("push", "-u", "origin", "release-candidate")
    # Use the advertised HEAD on Git versions that cache it during push.
    repo.git("remote", "set-head", "origin", "--delete")
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 2, result.output
    assert "not the base `main`" in result.output
    assert previous.ticket_path.read_bytes() == before
    assert log.read_bytes() == audit
    enter = _script("recurring-enter", repo, ref)
    assert enter.returncode == 1 and "not the base `main`" in enter.stderr


def test_sweep_fetches_the_base_outside_the_default_refspec(rec):
    repo, _, _ = rec
    repo.git("config", "remote.origin.fetch", "+refs/heads/other:refs/remotes/origin/other")
    _push_from_other_clone(repo)
    repo.git("commit", "--allow-empty", "-m", "local side")
    _enable_jobs(repo, "trim-log")
    result = CliRunner().invoke(app, ["recurring"])
    assert result.exit_code == 2, result.output
    assert "has diverged from `origin/main` (1 ahead, 1 behind)" in result.output
    assert not (repo.coga_os / "tasks" / "recurring").exists()


def test_sweep_on_detached_head_creates_nothing(rec, monkeypatch):
    repo, _, _ = rec
    repo.git("switch", "--detach")
    result = _sweep_creates_nothing(repo, monkeypatch, "trim-log")
    assert "HEAD is detached" in result.output


def test_enter_uses_the_advertised_non_main_base_or_refuses_an_unknown_base(rec):
    repo, ref, _ = rec
    repo.git("switch", "-c", "stable")
    repo.git("push", "-u", "origin", "stable")
    repo.git("remote", "set-head", "origin", "--delete")
    repo.git("symbolic-ref", "HEAD", "refs/heads/missing", cwd=repo.origin)
    refused = _script("recurring-enter", repo, ref)
    assert refused.returncode == 1 and "cannot determine the base" in refused.stderr
    assert read_dev_fields(read_blackboard(ref.ticket_path)) == {}

    repo.git("symbolic-ref", "HEAD", "refs/heads/stable", cwd=repo.origin)
    entered = _script("recurring-enter", repo, ref)
    assert entered.returncode == 0, entered.stderr
    assert read_dev_fields(read_blackboard(ref.ticket_path)) == {"base": "stable", "remote": "origin"}


def test_sweep_refuses_an_unreadable_git_checkout(tmp_path):
    (tmp_path / ".git").write_text("gitdir: missing\n", encoding="utf-8")
    refusal = prepare_checkout(tmp_path).refusal
    assert refusal is not None and "No period task was created" in refusal


# --- `prepare_checkout`: the sweep pulls the base in place ------------------------


def _other_clone(repo) -> Path:
    clone = repo.root.parent / "pusher"
    if not clone.exists():
        subprocess.run(["git", "clone", "-q", "-b", "main", str(repo.origin), str(clone)], check=True)
        for args in (("config", "user.email", "t@example.com"), ("config", "user.name", "T"),
                     ("config", "commit.gpgsign", "false")):
            subprocess.run(["git", "-C", str(clone), *args], check=True)
    else:
        subprocess.run(["git", "-C", str(clone), "pull", "-q", "--ff-only"], check=True)
    return clone


def _push_edit(repo, rel: str, append: str = "", *, prepend: str = "") -> str:
    """Edit `rel` in another clone and push it; return the new remote tip."""
    clone = _other_clone(repo)
    path = clone / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    path.write_text(prepend + text + append, encoding="utf-8", newline="\n")
    for args in (("add", "--", rel), ("commit", "-qm", f"remote edits {rel}"),
                 ("push", "-q", "origin", "main")):
        subprocess.run(["git", "-C", str(clone), *args], check=True)
    return repo.git("rev-parse", "refs/heads/main", cwd=repo.origin).strip()


def _head(repo) -> str:
    return repo.git("rev-parse", "HEAD").strip()


def test_sweep_refuses_a_modified_tracked_ticket(rec, monkeypatch):
    repo, ref, _ = rec
    _push_edit(repo, "README.md", "incoming\n")
    head = _head(repo)
    with ref.ticket_path.open("a", encoding="utf-8") as stream:
        stream.write("\nhalf-written edit\n")
    result = _sweep_creates_nothing(repo, monkeypatch, "trim-log")
    assert f"`{_rel(repo, ref.ticket_path)}`" in result.output
    assert _head(repo) == head
    assert "half-written edit" in ref.ticket_path.read_text(encoding="utf-8")


def test_sweep_refuses_a_failed_fast_forward_and_keeps_local_state(rec, monkeypatch):
    repo, _, _ = rec
    _push_edit(repo, ".gitignore", "remote-side\n")
    _push_edit(repo, "coga/log.md", "published elsewhere\n")
    head = _head(repo)
    gitignore = repo.root / ".gitignore"
    gitignore.write_text(gitignore.read_text(encoding="utf-8") + "local-side\n", encoding="utf-8")
    log = repo.coga_os / "log.md"
    log.write_text(log.read_text(encoding="utf-8") + "pending local line\n", encoding="utf-8")
    pending_log = log.read_bytes()
    _enable_jobs(repo, "trim-log")
    result = CliRunner().invoke(app, ["recurring"])
    assert result.exit_code == 2, result.output
    assert "could not fast-forward `main` to `origin/main`" in result.output
    assert not (repo.coga_os / "tasks" / "recurring").exists()
    assert _head(repo) == head
    assert gitignore.read_text(encoding="utf-8").endswith("local-side\n")
    assert log.read_bytes() == pending_log


def test_daily_sweep_runs_when_only_the_log_is_dirty_and_incoming_commits_touch_it(rec, monkeypatch):
    repo, _, _ = rec
    incoming = "2026-12-04T09:00:00Z remote v1 [other/1-remote] incoming line\n"
    local = "2026-12-04T09:05:00Z marc v1 [other/2-local] pending local line\n"
    remote_tip = _push_edit(repo, "coga/log.md", incoming)
    log = repo.coga_os / "log.md"
    log.write_text(log.read_text(encoding="utf-8") + local, encoding="utf-8")
    _enable_jobs(repo, "blackboard-size")
    result = CliRunner().invoke(app, ["recurring"])
    assert result.exit_code == 0, result.output
    assert repo.git("merge-base", "--is-ancestor", remote_tip, "HEAD") == ""
    text = log.read_text(encoding="utf-8")
    assert text.count(incoming) == 1 and text.count(local) == 1
    assert text.index(incoming) < text.index(local)
    assert local not in repo.git("show", "HEAD:coga/log.md")
    # The finished run was deleted and its removal published.
    assert not (repo.coga_os / "tasks" / "recurring" / "blackboard-size").exists()


def test_prepare_ignores_untracked_drafts_and_template_state(rec):
    repo, _, _ = rec
    state = repo.coga_os / "recurring" / "nightly" / "ticket.md"
    state.parent.mkdir(parents=True)
    state.write_text("---\ntitle: Nightly\n---\n\n<!-- coga:blackboard -->\n", encoding="utf-8")
    repo.git("add", "--", _rel(repo, state))
    repo.git("commit", "-qm", "template state")
    repo.git("push", "-q", "origin", "main")
    remote_tip = _push_edit(repo, "README.md", "incoming\n")
    state.write_text(state.read_text(encoding="utf-8") + "sweep cross-run note\n", encoding="utf-8")
    draft = repo.coga_os / "tasks" / "7-new-draft.md"
    draft.write_text("---\ntitle: Draft\n---\n", encoding="utf-8")

    prepared = prepare_checkout(repo.coga_os)

    assert prepared.refusal is None and prepared.moved
    assert _head(repo) == remote_tip
    assert draft.is_file()
    assert state.read_text(encoding="utf-8").endswith("sweep cross-run note\n")
    assert prepare_checkout(repo.coga_os) == PreparedCheckout()


def test_sweep_rereads_config_after_a_moving_fast_forward(rec, monkeypatch):
    """The pulled `coga.toml` names another owner: the sweep stops before scanning."""
    repo, _, _ = rec
    remote_tip = _push_edit(repo, "coga/coga.toml", prepend='owner = "nick"\n')
    _enable_jobs(repo, "trim-log")
    result = CliRunner().invoke(app, ["recurring", "launch", "trim-log"])
    assert result.exit_code == 2, result.output
    assert "belong to 'nick'" in result.output
    assert _head(repo) == remote_tip
    assert not (repo.coga_os / "tasks" / "recurring").exists()


def test_prepare_carries_blackboard_across_incoming_definition_and_rejects_local_body(rec):
    repo, _, _ = rec
    rel = "coga/recurring/nightly/ticket.md"
    state = repo.root / rel
    state.parent.mkdir(parents=True)
    original = "---\ntitle: Nightly\n---\n\n<!-- coga:blackboard -->\n"
    state.write_text(original, encoding="utf-8")
    repo.git("add", "--", rel)
    repo.git("commit", "-qm", "template")
    repo.git("push", "-q", "origin", "main")
    clone = _other_clone(repo)
    updated = original.replace("Nightly", "New definition")
    (clone / rel).write_text(updated, encoding="utf-8")
    repo.git("commit", "-qam", "change definition", cwd=clone)
    repo.git("push", "-q", "origin", "main", cwd=clone)
    tip = repo.git("rev-parse", "HEAD", cwd=clone).strip()
    state.write_text(original.replace("Nightly", "Local instructions"), encoding="utf-8")
    assert "above the blackboard fence" in prepare_checkout(repo.coga_os).refusal
    assert _head(repo) != tip
    state.write_text(original + "last successful run\n", encoding="utf-8")

    assert prepare_checkout(repo.coga_os) == PreparedCheckout(moved=True)
    assert state.read_text(encoding="utf-8") == updated + "last successful run\n"
    _push_edit(repo, rel, append="another host updated state\n")
    before = state.read_bytes()
    assert "both checkouts changed the blackboard" in prepare_checkout(repo.coga_os).refusal
    assert _head(repo) == tip and state.read_bytes() == before


def test_prepare_keeps_staged_and_unstaged_log_appends_separate(rec):
    repo, _, _ = rec
    log = repo.coga_os / "log.md"
    rel = _rel(repo, log)
    _push_edit(repo, rel, "remote append\n")
    with log.open("a", encoding="utf-8") as stream:
        stream.write("staged append\n")
    repo.git("add", "--", rel)
    with log.open("a", encoding="utf-8") as stream:
        stream.write("working append\n")

    assert prepare_checkout(repo.coga_os) == PreparedCheckout(moved=True)
    index = repo.git("show", f":{rel}")
    assert index.endswith("remote append\nstaged append\n")
    assert log.read_text(encoding="utf-8") == index + "working append\n"


def test_prepare_preserves_audit_appends_from_the_post_merge_hook(rec):
    repo, _, _ = rec
    log = repo.coga_os / "log.md"
    _push_edit(repo, "coga/log.md", "remote append\n")
    with log.open("a", encoding="utf-8") as stream:
        stream.write("pending append\n")
    hook = repo.root / ".git/hooks/post-merge"
    hook.write_text("#!/bin/sh\nprintf '%s\\n' 'hook append' >> coga/log.md\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)

    assert prepare_checkout(repo.coga_os) == PreparedCheckout(moved=True)
    assert log.read_text(encoding="utf-8").endswith("remote append\nhook append\npending append\n")


_CURSOR_JOB = """---
schedule: "0 9 * * *"
title: Cursor job
workflow: blackboard-size/run
state_keys:
  - cursor
---

## Description

Advance the cursor; leave the step open on the first launch.

<!-- coga:blackboard -->

cursor: 1
"""

_CURSOR_SCRIPT = '''
import os, subprocess, sys
from pathlib import Path

root = Path(os.environ["COGA_COGA_OS_ROOT"])
task = Path(os.environ["COGA_TASK_DIR"])
parent = root / "recurring" / "cursor-job" / "ticket.md"
text = parent.read_text(encoding="utf-8")
cursor = int(text.rsplit("cursor: ", 1)[1].split()[0])
parent.write_text(text.replace(f"cursor: {cursor}", f"cursor: {cursor + 1}"),
                  encoding="utf-8", newline="\\n")
child = task / "child" / "ticket.md"
if not child.exists():
    child.parent.mkdir()
    child.write_text(
        "---\\ntitle: Child\\nstatus: active\\nowner: marc\\nworkflow: null\\n---\\n\\n"
        "## Description\\n\\nNested.\\n\\n<!-- coga:blackboard -->\\n",
        encoding="utf-8", newline="\\n",
    )
    sys.exit(0)  # step left open: the runner blocks the run
raise SystemExit(subprocess.call(
    [sys.executable, "-m", "coga.cli", "bump", os.environ["COGA_TASK_SLUG"]]))
'''


def _second_clone(repo) -> Path:
    clone = repo.root.parent / "verify-clone"
    if clone.exists():
        subprocess.run(["git", "-C", str(clone), "pull", "-q"], check=True)
    else:
        subprocess.run(["git", "clone", "-q", "-b", "main",
                        str(repo.root.parent / "origin.git"), str(clone)], check=True)
    return clone


def test_blocked_run_publishes_nested_tree_then_unblock_and_launch_delete_it(rec, monkeypatch):
    """Runner-blocked → `coga unblock` → `coga launch` to completion and
    deletion, verified from a second clone of the bare remote: the job cursor
    and `## Recurring` travel together, nested tickets are published with the
    open run and removed with the finished one, outcome lines appear once."""
    repo, _, _ = rec
    template = repo.coga_os / "recurring" / "cursor-job"
    template.mkdir(parents=True)
    (template / "ticket.md").write_text(_CURSOR_JOB, encoding="utf-8", newline="\n")
    (template / "ticket.py").write_text(_CURSOR_SCRIPT, encoding="utf-8", newline="\n")
    repo.git("add", "-A")
    repo.git("commit", "-qm", "add cursor-job")
    repo.git("push", "-q", "origin", "main")
    runner = CliRunner()

    # A previous completion with no exit hook left a done run at this path.
    # The final publisher must preserve the blocked replacement.
    # That run was already published, with its own events.log, so the base
    # holds an earlier run at the path the replacement reuses.
    leftover = create_named(load_config(repo.coga_os), "cursor-job", now=datetime(2020, 1, 1)).ref
    finished = read_ticket(leftover)
    finished.frontmatter["status"] = "done"
    finished.write(leftover.ticket_path)
    # A finished run's log ends with its completion, as `coga mark done` writes.
    from coga.logfile import append_log

    append_log(load_config(repo.coga_os), leftover.id_slug, "system", "task done")
    leftover_log = (leftover.path / "events.log").read_bytes()
    assert leftover_log
    repo.git("add", "-A")
    repo.git("commit", "-qm", "publish the finished run")
    repo.git("push", "-q", "origin", "main")
    first = runner.invoke(app, ["recurring"])
    assert first.exit_code == 2, first.output
    # The script left the step open; with no TTY the agent phase is refused
    # and the runner blocks the run with that reason. The cursor it advanced
    # is kept: only `serviced_period:` is sweep-owned.
    assert "recurring/cursor-job: blocked — an agent run requires a TTY" in first.output
    assert "rewrote its `## Recurring` section" not in first.output
    cfg = load_config(repo.coga_os)
    ref = resolve_task(cfg, "recurring/cursor-job")
    assert read_ticket(ref).status == "blocked"

    clone = _second_clone(repo)
    run_dir = clone / "coga/tasks/recurring/cursor-job"
    assert Ticket.read(run_dir / "ticket.md").status == "blocked"
    # The base held the earlier run, so the replacement's whole tree replaced
    # it, nested ticket included; the earlier run's history is archived.
    assert (run_dir / "child" / "ticket.md").is_file()
    retired = clone / "coga/log/retired/recurring/cursor-job.log"
    assert retired.read_bytes() == leftover_log
    assert (run_dir / "events.log").read_bytes() == (ref.path / "events.log").read_bytes()
    assert not (run_dir / "events.log").read_bytes().startswith(leftover_log)
    published = (clone / "coga/recurring/cursor-job/ticket.md").read_text(encoding="utf-8")
    assert "cursor: 2" in published and "serviced_period: " in published
    log = shared_log_text(repo.coga_os)  # outcomes: the session log
    assert log.count("[recurring/cursor-job] [system:recurring] run ") == 1
    assert "failed (the runner blocked it: an agent run requires a TTY" in log

    skipped = runner.invoke(app, ["recurring", "--force"])
    assert skipped.exit_code == 2 and "open run (blocked)" in skipped.output
    clone = _second_clone(repo)
    skipped_log = shared_log_text(repo.coga_os)
    assert skipped_log.count("skipped (open run (blocked))") == 1
    assert Ticket.read(run_dir / "ticket.md").status == "blocked"

    unblocked = subprocess.run(
        [sys.executable, "-m", "coga.cli", "unblock", ref.id_slug, "--answer", "looked; relaunch"],
        cwd=repo.root, env=dict(os.environ), text=True, capture_output=True, check=False,
    )
    assert unblocked.returncode == 0, unblocked.stdout + unblocked.stderr
    assert read_ticket(ref).status == "active"
    launch(ref.id_slug)

    assert not ref.path.exists()
    clone = _second_clone(repo)
    # The removal is recursive: the nested ticket leaves the remote too.
    assert not (clone / "coga/tasks/recurring/cursor-job").exists()
    published = (clone / "coga/recurring/cursor-job/ticket.md").read_text(encoding="utf-8")
    # The exit script publishes only the run; the next sweep publishes the
    # cursor the relaunch advanced, and records nothing new.
    assert "cursor: 2" in published
    second = runner.invoke(app, ["recurring"])
    assert second.exit_code == 0, second.output
    clone = _second_clone(repo)
    published = (clone / "coga/recurring/cursor-job/ticket.md").read_text(encoding="utf-8")
    assert "cursor: 3" in published and "serviced_period: " in published
    log = shared_log_text(repo.coga_os)
    assert log.count("[recurring/cursor-job] [system:recurring] run ") == 2
    # Both runs' histories, in the order they were archived.
    retired = (clone / "coga/log/retired/recurring/cursor-job.log").read_bytes()
    assert retired.startswith(leftover_log)
    assert b"[recurring/cursor-job] [system] task done" in retired[len(leftover_log):]
    # Retired logs are published; the in-process session log waits for the
    # session end, which these in-process runs never reach.
    assert repo.git("status", "--porcelain", "--", "coga/log/retired") == ""


def test_sync_retries_only_the_rejected_runner_publication(rec, monkeypatch):
    repo, _, _ = rec
    _enable_jobs(repo, "blackboard-size")
    # Git for Windows also runs server-side hooks with its shell.
    hook = repo.origin / "hooks/update"
    hook.write_text(
        '#!/bin/sh\ncase "$(git log -1 --format=%s "$3")" in\n'
        '  "recurring: template state and outcomes") exit 1 ;;\nesac\n',
        encoding="utf-8", newline="\n",
    )
    hook.chmod(0o755)
    runner = CliRunner()
    result = runner.invoke(app, ["recurring", "launch", "blackboard-size"])
    assert result.exit_code == 2, result.output
    assert not (repo.coga_os / "tasks/recurring/blackboard-size").exists()
    cfg = load_config(repo.coga_os)
    recovery = resolve_task(cfg, "retry-recurring-publication")
    assert exit_failure(cfg, recovery)
    assert runner.invoke(app, ["sync", recovery.id_slug]).exit_code != 0
    assert exit_failure(cfg, recovery)
    hook.unlink()
    result = runner.invoke(app, ["sync", recovery.id_slug])
    assert result.exit_code == 0, result.output
    assert not recovery.path.exists()
    clone = _second_clone(repo) / "coga"
    assert not (clone / "tasks/recurring/blackboard-size").exists()
    assert not (clone / "tasks" / recovery.path.name).exists()
    assert "serviced_period:" in (clone / "recurring/blackboard-size/ticket.md").read_text()
    assert shared_log_text(repo.coga_os).count(
        "[recurring/blackboard-size] [system:recurring] run ") == 1


def test_load_error_without_a_state_file_publishes_its_outcome(rec, monkeypatch):
    repo, _, _ = rec
    _enable_jobs(repo, "missing-definition")
    result = CliRunner().invoke(app, ["recurring"])
    assert result.exit_code == 2, result.output
    # The outcome is in the session log, which the session end publishes.
    from packaged.session_publish import publish_session

    assert publish_session(repo.coga_os).commit
    log = shared_log_text(_second_clone(repo) / "coga")
    assert log.count("[recurring/missing-definition] [system:recurring] run - failed") == 1


# --- a finished run's logs on removal --------------------------------------------


def _finished_run(repo, *, child: bool = False):
    """A published `recurring/<name>` run, then marked done locally with its log."""
    from coga.logfile import append_log

    cfg = load_config(repo.coga_os)
    created = create_task(
        cfg=cfg, title="Job", workflow_name="recurring/body", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name, status="active",
        description="Do the work.",
        directory="recurring", slug_override="job",
    )
    ref = resolve_task(cfg, created["slug"])
    if child:
        nested = ref.path / "child"
        nested.mkdir()
        (nested / "ticket.md").write_text(
            "---\ntitle: Child\nstatus: active\nowner: marc\nworkflow: null\n---\n\n"
            "## Description\n\nNested.\n\n<!-- coga:blackboard -->\n", encoding="utf-8")
        append_log(cfg, "recurring/job/child", "system", "created (status=active)")
    repo.git("add", "-A")
    repo.git("commit", "-qm", "publish run")
    repo.git("push", "-q", "origin", "main")
    ticket = read_ticket(ref)
    ticket.frontmatter["status"] = "done"
    ticket.frontmatter.pop("step", None)
    ticket.write(ref.ticket_path)
    append_log(cfg, ref.id_slug, "system", "task done")
    return cfg, ref


def _reject_main(repo):
    hook = repo.origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nwhile read old new name; do\n"
                    "  [ \"$name\" = refs/heads/main ] && { echo rejected >&2; exit 1; }\n"
                    "done\nexit 0\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    return hook


def test_done_run_publishes_its_archive_and_a_rejected_push_retries_unchanged(rec, monkeypatch):
    repo, _, _ = rec
    cfg, ref = _finished_run(repo)
    live = (ref.path / "events.log").read_bytes()
    hook = _reject_main(repo)
    hook.write_text('#!/bin/sh\nread old new ref\necho "$new" > rejected-oid\nexit 1\n',
                    encoding="utf-8", newline="\n")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-12-01T12:00:00Z")
    failed = _script("recurring-exit", repo, ref)
    assert failed.returncode == 1, failed.stderr
    # Publication changed nothing locally: the run and its live log remain.
    assert (ref.path / "events.log").read_bytes() == live
    assert not (repo.coga_os / "log").exists()

    hook.unlink()
    rejected = (repo.origin / "rejected-oid").read_text().strip()
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-12-01T12:01:00Z")
    retried = CliRunner().invoke(app, ["sync", ref.id_slug])
    assert retried.exit_code == 0, retried.output
    assert repo.git("rev-parse", "main", cwd=repo.origin).strip() == rejected
    assert not ref.path.exists()
    archive = repo.coga_os / "log/retired/recurring/job.log"
    assert archive.read_bytes() == live
    clone = _second_clone(repo)
    assert not (clone / "coga/tasks/recurring/job").exists()
    assert (clone / "coga/log/retired/recurring/job.log").read_bytes() == live
    assert repo.git("status", "--porcelain", "--", "coga/log", "coga/tasks/recurring") == ""


def test_done_run_retry_after_a_failed_local_deletion(rec):
    repo, _, _ = rec
    cfg, ref = _finished_run(repo)
    live = (ref.path / "events.log").read_bytes()
    archive = repo.coga_os / "log/retired/recurring/job.log"
    ref.path.chmod(0o555)  # the push lands, the local deletion cannot unlink
    try:
        first = _script("recurring-exit", repo, ref)
    finally:
        ref.path.chmod(0o755)
    assert first.returncode == 1 and "published, but could not delete" in first.stderr
    assert (ref.path / "events.log").read_bytes() == live
    assert (_second_clone(repo) / "coga/log/retired/recurring/job.log").read_bytes() == live

    # Written but not unlinked: a retry neither duplicates nor republishes.
    assert archive.read_bytes() == live
    second = _script("recurring-exit", repo, ref)
    assert second.returncode == 0, second.stderr
    assert "already has this run's state" in second.stderr
    assert archive.read_bytes() == live and not ref.path.exists()
    assert _head(repo) == repo.git("rev-parse", "origin/main").strip()
    assert prepare_checkout(repo.coga_os) == PreparedCheckout()


def test_done_run_retry_with_the_local_archive_missing(rec):
    repo, _, _ = rec
    cfg, ref = _finished_run(repo)
    live = (ref.path / "events.log").read_bytes()
    archive = repo.coga_os / "log/retired/recurring/job.log"
    ref.path.chmod(0o555)
    try:
        assert _script("recurring-exit", repo, ref).returncode == 1
    finally:
        ref.path.chmod(0o755)
    archive.unlink()  # as if the archive write had been lost

    result = _script("recurring-exit", repo, ref)

    assert result.returncode == 0, result.stderr
    assert archive.read_bytes() == live and not ref.path.exists()
    assert (_second_clone(repo) / "coga/log/retired/recurring/job.log").read_bytes() == live


def test_done_run_refuses_a_nested_log_another_checkout_extended(rec):
    repo, _, _ = rec
    cfg, ref = _finished_run(repo, child=True)
    clone = _second_clone(repo)
    child_log = clone / "coga/tasks/recurring/job/child/events.log"
    with child_log.open("a", encoding="utf-8") as stream:
        stream.write("2026-01-01 00:00 v1 [recurring/job/child] [human:o] elsewhere\n")
    for args in (("add", "-A"), ("-c", "user.name=o", "-c", "user.email=o@x", "commit", "-qm", "o"),
                 ("push", "-q", "origin", "main")):
        subprocess.run(["git", "-C", str(clone), *args], check=True)
    before = repo.git("ls-remote", "origin", "refs/heads/main")

    result = _script("recurring-exit", repo, ref)

    assert result.returncode == 1
    assert "child/events.log on the base has events this checkout neither holds" in result.stderr
    assert repo.git("ls-remote", "origin", "refs/heads/main") == before
    assert (ref.path / "child" / "events.log").is_file()
    assert not (repo.coga_os / "log").exists()


def test_sweep_carries_a_late_ticket_log_line_across_an_incoming_commit(rec, monkeypatch):
    from coga.logfile import append_log

    repo, ref, other = rec
    remote_tip = _push_edit(repo, "README.md", "incoming\n")
    # A line written after the ticket's final exit (ticket 4 publishes it).
    late = append_log(load_config(repo.coga_os), other.id_slug, "human:marc", "owner 'a' → 'b'")
    events = other.path / "events.log"
    pending = events.read_bytes()
    _enable_jobs(repo, "blackboard-size")

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 0, result.output
    assert repo.git("merge-base", "--is-ancestor", remote_tip, "HEAD") == ""
    assert events.read_bytes() == pending and pending.endswith(late)


def test_prepare_refuses_two_checkouts_appending_to_one_ticket_log(rec):
    repo, ref, other = rec
    rel = _rel(repo, other.path / "events.log")
    _push_edit(repo, rel, "2026-01-01 00:00 v1 [x] [human:o] elsewhere\n")
    with (other.path / "events.log").open("a", encoding="utf-8") as stream:
        stream.write("2026-01-01 00:01 v1 [x] [human:marc] here\n")
    head = _head(repo)

    prepared = prepare_checkout(repo.coga_os)

    assert prepared.refusal and f"both checkouts appended to `{rel}`" in prepared.refusal
    assert _head(repo) == head


def test_prepare_carries_an_untracked_retired_log_the_base_also_gained(rec):
    repo, _, _ = rec
    rel = "coga/log/retired/gone.log"
    line = "2026-01-01 00:00 v1 [gone] [system] created\n"
    tip = _push_edit(repo, rel, line)
    local = repo.coga_os / "log/retired/gone.log"
    local.parent.mkdir(parents=True)
    local.write_text(line + "2026-01-01 00:02 v1 [gone] [system] task done\n", encoding="utf-8")
    pending = local.read_bytes()

    assert prepare_checkout(repo.coga_os) == PreparedCheckout(moved=True)
    assert _head(repo) == tip
    assert local.read_bytes() == pending


def test_replacement_retires_and_restages_child_with_identical_events(rec):
    from coga.delete_task import run_delete_task
    from coga.logfile import append_log

    repo, _, _ = rec
    cfg, previous = _finished_run(repo, child=True)
    child = previous.path / "child"
    child_ticket, child_log = (child / "ticket.md").read_bytes(), (child / "events.log").read_bytes()
    ticket = previous.ticket_path.read_bytes()
    run_delete_task(cfg, previous)
    previous.path.mkdir(parents=True)
    previous.ticket_path.write_bytes(ticket.replace(b"status: done", b"status: blocked"))
    append_log(cfg, previous.id_slug, "system", "replacement run")
    child.mkdir()
    (child / "ticket.md").write_bytes(child_ticket)
    (child / "events.log").write_bytes(child_log)

    result = _script("recurring-exit", repo, previous)
    assert result.returncode == 0, result.stderr
    clone = _second_clone(repo)
    assert (clone / "coga/log/retired/recurring/job/child.log").read_bytes() == child_log
    assert (clone / "coga/tasks/recurring/job/child/events.log").read_bytes() == child_log


def test_state_publishes_only_the_removed_leftovers_archives(rec):
    from recurring_publication import _publish

    repo, _, _ = rec
    archive = repo.coga_os / "log/retired/recurring"
    (archive / "job").mkdir(parents=True)
    for name in ("job.log", "job/child.log", "job-other.log"):
        (archive / name).write_bytes(name.encode())
    _publish(load_config(repo.coga_os), "main", "origin", ["--remove", "job"])
    clone = _second_clone(repo) / "coga/log/retired/recurring"
    assert (clone / "job.log").read_bytes() == b"job.log"
    assert (clone / "job/child.log").read_bytes() == b"job/child.log"
    assert not (clone / "job-other.log").exists()


@pytest.mark.parametrize("diverged", [False, True])
def test_prepare_compares_and_restores_exact_event_bytes(rec, diverged):
    repo, _, ref = rec
    path = ref.path / "events.log"
    rel = _rel(repo, path)
    original = path.read_bytes()
    tip = _push_edit(repo, rel, "incoming\n")
    staged = original + (b"incoming\r\n" if diverged else b"incoming\n") + b"staged\r\n"
    working = staged + b"pending \xff\r\n"
    path.write_bytes(staged)
    repo.git("add", "--", rel)
    path.write_bytes(working)
    before = _head(repo)
    result = prepare_checkout(repo.coga_os)
    if diverged:
        assert result.refusal and f"both checkouts appended to `{rel}`" in result.refusal
        assert _head(repo) == before
    else:
        assert result == PreparedCheckout(moved=True)
        assert _head(repo) == tip
    assert path.read_bytes() == working
    assert subprocess.check_output(["git", "cat-file", "blob", f":{rel}"], cwd=repo.root) == staged


def test_autofix_with_problem_lines_and_no_tty_is_blocked_with_its_worklist(rec, monkeypatch):
    """The bundled autofix job end to end without a TTY.

    Its script finds a traceback in a ticket log and leaves the step open for
    the agent half; with no TTY the agent phase is refused and the runner
    blocks the run, so the worklist stays on the published run blackboard.
    """
    repo, nightly, _ = rec
    (repo.coga_os / "recurring").mkdir(exist_ok=True)
    (repo.coga_os / "recurring" / "jobs.toml").write_text(
        "[jobs]\nautofix = true\n", encoding="utf-8", newline="\n",
    )
    from coga.logfile import append_log

    append_log(
        load_config(repo.coga_os), nightly.id_slug, "system",
        "script exited with code 1: Traceback (most recent call last):\n"
        "  File \"ticket.py\", line 1\nKeyError: 'X'",
    )
    repo.git("add", "-A")
    repo.git("commit", "-qm", "select autofix")
    repo.git("push", "-q", "origin", "main")

    import coga.recurring_runner as recurring_runner

    monkeypatch.setattr(recurring_runner, "interactive_stdio_has_tty", lambda: False)
    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 2, result.output
    assert "recurring/autofix: blocked — an agent run requires a TTY" in result.output
    cfg = load_config(repo.coga_os)
    ref = resolve_task(cfg, "recurring/autofix")
    assert read_ticket(ref).status == "blocked"
    board = read_blackboard(ref.ticket_path)
    assert "## Autofix worklist" in board
    assert f"`{nightly.id_slug}`" in board and "KeyError: 'X'" in board
    clone = _second_clone(repo)
    assert "## Autofix worklist" in (
        clone / "coga/tasks/recurring/autofix/ticket.md"
    ).read_text(encoding="utf-8")
