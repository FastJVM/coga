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

_SKILLS = Path(__file__).resolve().parents[1] / "src/coga/resources/templates/coga/bootstrap/skills"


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
    )
    other = create_task(
        cfg=cfg, title="Other work", workflow_name="recurring/body", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name, status="active",
    )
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
        [sys.executable, str(_SKILLS / "git" / name / "run.py")],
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
    published = _remote_ticket(repo, ref)
    assert published.status == "done"
    assert _remote_ticket(repo, other).title == "Other work"
    log = repo.git("show", f"origin/main:{_rel(repo, repo.coga_os / 'log.md')}")
    assert f"[{ref.id_slug}]" in log and "task done" in log
    changed = repo.git("diff", "--name-only", "HEAD~1", "origin/main").split()
    assert "scratch.txt" not in changed
    assert set(changed) == {_rel(repo, ref.ticket_path), _rel(repo, repo.coga_os / "log.md")}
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
    monkeypatch.setenv("COGA_AUTOFIX", "0")
    repo.git("config", "remote.origin.pushurl", str(repo.root.parent / "missing.git"))
    recurring = repo.coga_os / "recurring"
    recurring.mkdir(exist_ok=True)
    (recurring / "jobs.toml").write_text("[jobs]\nblackboard-size = true\n", encoding="utf-8")
    runner = CliRunner()
    named = ["recurring", "launch", "blackboard-size"]
    initial = runner.invoke(app, named)
    assert initial.exit_code == 1, initial.output

    cfg = load_config(repo.coga_os)
    ref = resolve_task(cfg, "recurring/blackboard-size")
    assert read_ticket(ref).status == "done"
    failure = exit_failure(cfg, ref)
    assert failure is not None and "## Step exit failure" in failure
    done_bytes = ref.ticket_path.read_bytes()
    ref.ticket_path.with_name("result.txt").write_text("keep this evidence\n", encoding="utf-8")
    for args in (named, [*named, "--rerun"], ["recurring"], ["recurring", "--force"]):
        result = runner.invoke(app, args)
        assert result.exit_code == 2, result.output
        assert "## Step exit failure" in result.output
        assert ref.ticket_path.read_bytes() == done_bytes
        assert ref.ticket_path.with_name("result.txt").is_file()

    assert run_exit_after_transition(cfg, ref, read_ticket(ref).workflow) != 0
    assert exit_failure(cfg, ref) is not None
    repo.git("config", "--unset", "remote.origin.pushurl")
    assert run_exit_after_transition(cfg, ref, read_ticket(ref).workflow) == 0
    assert exit_failure(cfg, ref) is None
    assert "## Step exit failure" not in _remote_ticket(repo, ref).body


def test_recurring_rerun_honors_primary_checkout_legacy_marker(rec, monkeypatch):
    repo, _, _ = rec
    monkeypatch.setenv("COGA_AUTOFIX", "0")
    recurring = repo.coga_os / "recurring"
    recurring.mkdir(exist_ok=True)
    (recurring / "jobs.toml").write_text("[jobs]\nblackboard-size = true\n", encoding="utf-8")
    runner = CliRunner()
    named = ["recurring", "launch", "blackboard-size"]
    initial = runner.invoke(app, named)
    assert initial.exit_code == 0, initial.output

    cfg = load_config(repo.coga_os)
    ref = resolve_task(cfg, "recurring/blackboard-size")
    marker = repo.coga_os / ".coga/data/tasks/recurring/blackboard-size/step-exit-failed"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("pending legacy handoff\n", encoding="utf-8")
    before = ref.ticket_path.read_bytes()
    result = runner.invoke(app, [*named, "--rerun"])
    assert result.exit_code == 2 and str(marker) in result.output
    assert ref.ticket_path.read_bytes() == before

    linked = repo.root.parent / "legacy-linked"
    # The sweep preflight needs the base checked out, so move the primary
    # checkout off `main` and give `main` to the linked worktree.
    assert repo.git("rev-parse", "main") == repo.git("rev-parse", "origin/main")
    repo.git("switch", "--detach")
    repo.git("worktree", "add", str(linked), "main")
    linked_root = linked / "coga"
    (linked_root / "coga.local.toml").write_bytes((repo.coga_os / "coga.local.toml").read_bytes())
    (linked_root / "recurring").mkdir(exist_ok=True)
    (linked_root / "recurring/jobs.toml").write_bytes((recurring / "jobs.toml").read_bytes())
    linked_ref = resolve_task(load_config(linked_root), ref.id_slug)
    linked_before = linked_ref.ticket_path.read_bytes()
    monkeypatch.chdir(linked)
    result = runner.invoke(app, [*named, "--rerun"])
    assert result.exit_code == 2 and str(marker) in result.output
    assert linked_ref.ticket_path.read_bytes() == linked_before
    assert marker.read_text(encoding="utf-8") == "pending legacy handoff\n"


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

    root = _SKILLS.parent / "workflows"
    for name in ("recurring/body", "blackboard-size/run", "blocker-reminders/run",
                 "phone-home/run", "trim-log/run"):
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
    monkeypatch.setenv("COGA_AUTOFIX", "0")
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
    `enter` finds a diverged base and is left `active`."""
    import coga.recurring_runner as runner_module

    repo, _, _ = rec
    monkeypatch.setenv("COGA_AUTOFIX", "0")
    monkeypatch.setattr(runner_module, "prepare_checkout", lambda cwd: PreparedCheckout())
    repo.git("commit", "--allow-empty", "-m", "unpushed")
    _enable_jobs(repo, "blackboard-size", "trim-log")
    result = CliRunner().invoke(app, ["recurring"])
    assert result.exit_code != 0
    assert "enter script 'git/recurring-enter' failed (exit 1)" in result.output
    cfg = load_config(repo.coga_os)
    statuses = {name: read_ticket(resolve_task(cfg, f"recurring/{name}")).status
                for name in ("blackboard-size", "trim-log")}
    assert sorted(statuses.values()) == ["active", "done"]


def test_sweep_on_a_base_behind_its_remote_runs(rec, monkeypatch):
    repo, _, _ = rec
    monkeypatch.setenv("COGA_AUTOFIX", "0")
    _push_from_other_clone(repo)
    _enable_jobs(repo, "blackboard-size")
    result = CliRunner().invoke(app, ["recurring"])
    assert result.exit_code == 0, result.output
    cfg = load_config(repo.coga_os)
    assert read_ticket(resolve_task(cfg, "recurring/blackboard-size")).status == "done"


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
    monkeypatch.setenv("COGA_AUTOFIX", "0")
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
    monkeypatch.setenv("COGA_AUTOFIX", "0")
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
    cfg = load_config(repo.coga_os)
    assert read_ticket(resolve_task(cfg, "recurring/blackboard-size")).status == "done"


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
    monkeypatch.setenv("COGA_AUTOFIX", "0")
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
