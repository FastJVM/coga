"""Recurring work runs in a temporary worktree (`coga.recurring_checkout.run_in_worktree`).

These are end-to-end: the sweep is a real child process inside the worktree,
so nothing in it is stubbed. The template is due every minute because the
child's clock cannot be frozen from here.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from coga.cli import app
from coga.config import load_config
from coga.create import create_task
from coga.tasks import resolve_task
from test_recurring import _seed_period_task_context, _write_recurring, _write_recurring_script


@pytest.fixture
def repo(git_repo, monkeypatch):
    """A pushed repo with an ordinary ticket a job can write to."""
    for key in [k for k in os.environ if k.startswith("COGA_") and k != "COGA_SYSTEM_TMPDIR"]:
        monkeypatch.delenv(key)
    with (git_repo.coga_os / "coga.local.toml").open("a", encoding="utf-8") as local:
        local.write("\n[notification.slack]\nenabled = false\n")
    cfg = load_config(git_repo.coga_os)
    other = create_task(
        cfg=cfg, title="Blocked work", workflow_name="direct/body", contexts=[],
        owner=cfg.current_user, status="active", description="Wait for an answer.",
    )
    _seed_period_task_context(git_repo.coga_os)
    git_repo.git("add", "-A")
    git_repo.git("commit", "-m", "seed ticket")
    git_repo.git("push", "origin", "main")
    git_repo.other = resolve_task(cfg, other["slug"])  # type: ignore[attr-defined]
    return git_repo


def _seed_job(repo, body: str, name: str = "watermark") -> None:
    """Commit and push a due recipe template whose `ticket.py` runs `body`, then bumps."""
    _write_recurring(
        repo.coga_os, name,
        f"""
        ---
        schedule: "* * * * *"
        title: "{name}"
        owner: marc
        ---

        ## Description

        Run {name}.
        """,
    )
    _write_recurring_script(
        repo.coga_os, name,
        "import os, subprocess, sys\n"
        "from pathlib import Path\n"
        "root = Path(os.environ['COGA_COGA_OS_ROOT'])\n"
        f"{body}\n"
        "sys.exit(subprocess.run([sys.executable, '-m', 'coga.cli', 'bump',"
        " os.environ['COGA_TASK_SLUG']]).returncode)\n",
    )
    repo.git("add", "-A")
    repo.git("commit", "-m", f"seed {name}")
    repo.git("push", "origin", "main")


_WATERMARK = (
    "other = root / {rel!r}\n"
    "other.write_text(other.read_text() + '\\nlast_reminded: 2026-12-15\\n')\n"
)


def _owner_state(repo) -> tuple[str, str, str, str]:
    return (
        repo.git("rev-parse", "HEAD"),
        repo.git("branch", "--show-current"),
        repo.git("status", "--porcelain", "--untracked-files=all"),
        (repo.other.ticket_path).read_text(encoding="utf-8"),
    )


def _worktrees(repo) -> list[str]:
    listed = repo.git("worktree", "list", "--porcelain")
    return [line for line in listed.splitlines() if line.startswith("worktree ")]


def _origin_text(repo, rel: str) -> str:
    return repo.git("show", f"main:{rel}", cwd=repo.origin)


def _origin_session_logs(repo) -> str:
    names = repo.git("ls-tree", "--name-only", "main", "coga/log/", cwd=repo.origin).split()
    return "".join(_origin_text(repo, name) for name in names if name.endswith(".log"))


def _output(result, capfd) -> str:
    """This process's output (the worktree parent) and the child's."""
    captured = capfd.readouterr()
    return result.output + captured.out + captured.err


def _rel(repo, path: Path) -> str:
    return path.resolve().relative_to(repo.root.resolve()).as_posix()


def test_sweep_runs_beside_a_dirty_ticket_branch_and_publishes_every_write(repo, capfd):
    """The owner's checkout is on a ticket branch with an uncommitted ticket
    edit; the sweep runs anyway, leaves it untouched, and publishes the job's
    write to another ticket's blackboard with the run's own state."""
    other_rel = _rel(repo, repo.other.ticket_path)
    # A user ignore rule must not hide the run's logs from the publication.
    with (repo.root / ".gitignore").open("a", encoding="utf-8") as ignore:
        ignore.write("*.log\n")
    _seed_job(repo, _WATERMARK.format(rel=other_rel.removeprefix("coga/")))
    repo.git("switch", "-q", "-c", "coga/some-ticket")
    repo.other.ticket_path.write_text(
        repo.other.ticket_path.read_text(encoding="utf-8") + "\nowner's draft\n", encoding="utf-8",
    )
    before = _owner_state(repo)

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 0, capfd.readouterr()
    assert _owner_state(repo) == before
    assert "last_reminded: 2026-12-15" in _origin_text(repo, other_rel)
    assert "owner's draft" not in _origin_text(repo, other_rel)
    assert not repo.origin_tracks("coga/tasks/recurring/watermark/ticket.md")
    template = _origin_text(repo, "coga/recurring/watermark/ticket.md")
    assert re.search(r"^serviced_period: \S+$", template, re.MULTILINE)
    assert re.search(r"\[recurring/watermark\] \[system:recurring\] run \S+ ok", _origin_session_logs(repo))
    assert repo.origin_tracks("coga/log/retired/recurring/watermark.log")
    assert _worktrees(repo) == [f"worktree {repo.root.resolve()}"]


def test_named_launch_runs_in_a_worktree_too(repo, capfd):
    other_rel = _rel(repo, repo.other.ticket_path)
    _seed_job(repo, _WATERMARK.format(rel=other_rel.removeprefix("coga/")))
    before = _owner_state(repo)

    result = CliRunner().invoke(app, ["recurring", "launch", "watermark"])

    assert result.exit_code == 0, capfd.readouterr()
    assert _owner_state(repo) == before
    assert "last_reminded: 2026-12-15" in _origin_text(repo, other_rel)
    assert _worktrees(repo) == [f"worktree {repo.root.resolve()}"]


def test_a_rejected_push_alerts_and_still_removes_the_worktree(repo, capfd):
    _seed_job(repo, _WATERMARK.format(rel=_rel(repo, repo.other.ticket_path).removeprefix("coga/")))
    tip = repo.git("rev-parse", "main", cwd=repo.origin)
    hook = repo.origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho 'rejected by test' >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)

    result = CliRunner().invoke(app, ["recurring"])

    err = _output(result, capfd)
    assert result.exit_code == 2
    assert "rejected by test" in err
    match = re.search(r"git cherry-pick [0-9a-f]{40}\.\.([0-9a-f]{40})", err)
    assert match, err
    # The unpushed commit is still in the shared repository for a human.
    assert repo.git("cat-file", "-t", match.group(1)).strip() == "commit"
    assert repo.git("rev-parse", "main", cwd=repo.origin) == tip
    assert _worktrees(repo) == [f"worktree {repo.root.resolve()}"]


def test_a_job_that_leaves_head_on_a_branch_publishes_nothing(repo, capfd):
    _seed_job(repo, "subprocess.run(['git', 'switch', '-q', '-c', 'job-branch'], check=True)")
    tip = repo.git("rev-parse", "main", cwd=repo.origin)

    result = CliRunner().invoke(app, ["recurring"])

    err = _output(result, capfd)
    assert result.exit_code == 2
    assert "left the worktree on branch `job-branch`" in err
    assert repo.git("rev-parse", "main", cwd=repo.origin) == tip
    assert _worktrees(repo) == [f"worktree {repo.root.resolve()}"]


def test_a_repository_without_a_remote_refuses(repo, capfd):
    _seed_job(repo, "")
    repo.git("remote", "remove", "origin")
    before = _owner_state(repo)

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 2
    assert "has no Git remote" in _output(result, capfd)
    assert _owner_state(repo) == before
    assert not (repo.coga_os / "tasks" / "recurring").exists()


def _concurrent_push(repo, rel: str, text: str) -> str:
    """Job code that lands a commit on `origin/main` from another clone mid-run."""
    clone = repo.root.parent / "concurrent-clone"
    return (
        f"clone = Path({str(clone)!r})\n"
        f"subprocess.run(['git', 'clone', '-q', '-b', 'main', {str(repo.origin)!r}, str(clone)], check=True)\n"
        f"(clone / {rel!r}).parent.mkdir(parents=True, exist_ok=True)\n"
        f"(clone / {rel!r}).write_text({text!r})\n"
        "for args in (['add', '-A'], ['-c', 'user.name=T', '-c', 'user.email=t@example.com',"
        " 'commit', '-qm', 'concurrent'], ['push', '-q', 'origin', 'main']):\n"
        "    subprocess.run(['git', '-C', str(clone), *args], check=True)\n"
    )


def test_the_run_lands_on_a_base_that_moved_while_it_ran(repo, capfd):
    other_rel = _rel(repo, repo.other.ticket_path)
    body = _concurrent_push(repo, "owner-work.txt", "pushed meanwhile\n")
    _seed_job(repo, body + _WATERMARK.format(rel=other_rel.removeprefix("coga/")))

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 0, _output(result, capfd)
    assert _origin_text(repo, "owner-work.txt") == "pushed meanwhile\n"
    assert "last_reminded: 2026-12-15" in _origin_text(repo, other_rel)
    assert repo.origin_subjects()[:2] == ["coga: recurring run", "concurrent"]


def test_a_conflict_with_the_moved_base_alerts_and_publishes_nothing(repo, capfd):
    other_rel = _rel(repo, repo.other.ticket_path)
    original = repo.other.ticket_path.read_text(encoding="utf-8")
    body = _concurrent_push(repo, other_rel, original + "\nowner's answer\n")
    _seed_job(repo, body + _WATERMARK.format(rel=other_rel.removeprefix("coga/")))

    result = CliRunner().invoke(app, ["recurring"])

    err = _output(result, capfd)
    assert result.exit_code == 2, err
    assert "conflict with `origin/main`; nothing was pushed" in err
    assert repo.origin_subjects()[0] == "concurrent"
    assert "last_reminded: 2026-12-15" not in _origin_text(repo, other_rel)
    assert _worktrees(repo) == [f"worktree {repo.root.resolve()}"]
