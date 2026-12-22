"""Recurring work runs in a temporary worktree (`coga.recurring_checkout.run_in_worktree`).

These are end-to-end: the sweep is a real child process inside the worktree,
so nothing in it is stubbed. The template is due every minute because the
child's clock cannot be frozen from here.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from coga.cli import app
from coga.config import load_config
from coga.create import create_task
from coga.taskfile import replace_blackboard
from coga.tasks import read_ticket, resolve_task

from conftest import init_git_repo, seed_recent_activity, write_executable
from test_recurring import _seed_period_task_context, _write_recurring, _write_recurring_script

SRC = Path(__file__).resolve().parents[1] / "src"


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
    # A stale shared log in this checkout must not block the migrated base.
    local_log = repo.coga_os / "log.md"
    local_log.write_text("unpublished history\n", encoding="utf-8")
    repo.other.ticket_path.write_text(
        repo.other.ticket_path.read_text(encoding="utf-8") + "\nowner's draft\n", encoding="utf-8",
    )
    before = _owner_state(repo)

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 0, capfd.readouterr()
    assert _owner_state(repo) == before
    assert local_log.read_text(encoding="utf-8") == "unpublished history\n"
    assert not repo.origin_tracks("coga/log.md")
    assert "last_reminded: 2026-12-15" in _origin_text(repo, other_rel)
    assert "owner's draft" not in _origin_text(repo, other_rel)
    assert not repo.origin_tracks("coga/tasks/recurring/watermark/ticket.md")
    template = _origin_text(repo, "coga/recurring/watermark/ticket.md")
    assert re.search(r"^serviced_period: \S+$", template, re.MULTILINE)
    assert re.search(r"\[recurring/watermark\] \[system:recurring\] run \S+ ok", _origin_session_logs(repo))
    assert repo.origin_tracks("coga/log/retired/recurring/watermark.log")
    assert _worktrees(repo) == [f"worktree {repo.root.resolve()}"]


def test_close_merged_publishes_matching_owner_gates_with_the_run(
    repo, capfd, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """Exercise real mark and ticket-exit in the detached recurring checkout."""
    write_executable(tmp_path / "gh", """\
import json, sys
assert sys.argv[1:3] == ["pr", "view"]
print(json.dumps({"state": "MERGED"}))
""")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    cfg = load_config(repo.coga_os)
    paths = []
    for number, (remote, base) in enumerate(
        [("origin", "main"), ("other", "main"), ("origin", "release")], 1,
    ):
        task = create_task(
            cfg=cfg, title=f"Review {number}", workflow_name="code/with-self-review",
            contexts=[], owner=cfg.current_user, status="active", description="Review.",
        )
        ref = resolve_task(cfg, task["slug"])
        ticket = read_ticket(ref)
        ticket.frontmatter["step"] = "4 (review)"
        ticket.write(ref.ticket_path)
        replace_blackboard(
            ref.ticket_path,
            f"\n\n## Dev\n\nbranch: coga/review-{number}\nbase: {base}\nremote: {remote}\n"
            f"pr: https://github.com/o/r/pull/{number}\n",
        )
        paths.append(_rel(repo, ref.ticket_path))
    _seed_job(repo, "subprocess.run([sys.executable, '-m', 'coga.cli', 'close-merged'], check=True)")
    before = _owner_state(repo)
    result = CliRunner().invoke(app, ["recurring", "launch", "watermark"])
    output = _output(result, capfd)
    assert result.exit_code == 0, output
    assert "status: done" in _origin_text(repo, paths[0]), output
    assert "task done" in _origin_text(repo, paths[0].replace("ticket.md", "events.log"))
    for path in paths[1:]:
        assert "status: active" in _origin_text(repo, path)
    assert repo.git("rev-list", "--count", "main..origin/main").strip() == "1"
    assert _owner_state(repo) == before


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


def test_an_interrupted_sweep_keeps_finished_results_in_a_commit(repo, capfd, monkeypatch):
    """Ctrl-C during the sweep: the child stops, nothing is pushed, and what
    its jobs changed survives the worktree's removal as an alerted commit."""
    import coga.recurring_checkout as checkout

    other_rel = _rel(repo, repo.other.ticket_path)
    _seed_job(repo, _WATERMARK.format(rel=other_rel.removeprefix("coga/")))
    tip = repo.git("rev-parse", "main", cwd=repo.origin)

    class InterruptedChild(subprocess.Popen):
        def wait(self, timeout=None):
            code = super().wait(timeout)
            if self.args[0] == sys.executable and not getattr(self, "interrupted", False):
                self.interrupted = True
                raise KeyboardInterrupt
            return code

    monkeypatch.setattr(checkout.subprocess, "Popen", InterruptedChild)

    result = CliRunner().invoke(app, ["recurring"])

    err = _output(result, capfd)
    assert result.exit_code != 0
    assert "recurring was interrupted" in err
    match = re.search(r"git cherry-pick [0-9a-f]{40}\.\.([0-9a-f]{40})", err)
    assert match, err
    assert "last_reminded: 2026-12-15" in repo.git("show", f"{match.group(1)}:{other_rel}")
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


# --- the invoker is never touched -------------------------------------------


def _coga(repo, *args: str, cwd: Path | None = None, **extra: str) -> subprocess.CompletedProcess[str]:
    """A real outermost `coga` process, session exit included."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("COGA_") or k == "COGA_SYSTEM_TMPDIR"}
    env["PYTHONPATH"] = str(SRC)
    env.update(extra)
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", *args], cwd=cwd or repo.coga_os, env=env,
        encoding="utf-8", capture_output=True, stdin=subprocess.DEVNULL,
    )


def _pending_edit(repo) -> str:
    rel = _rel(repo, repo.other.ticket_path)
    repo.other.ticket_path.write_text(
        repo.other.ticket_path.read_text(encoding="utf-8") + "\npending owner edit\n",
        encoding="utf-8",
    )
    return rel


@pytest.mark.parametrize("args", [
    ("recurring", "--agent", "no-such-agent"),
    ("recurring", "--all", "EMPTY"),
    ("recurring", "--force", "launch", "watermark"),
    ("dream", "--force"),
    ("--", "recurring", "--bad"),
    ("run", "recurring-scan", "--bad"),
])
def test_an_early_refusal_never_publishes_the_owners_pending_state(repo, tmp_path, args):
    rel = _pending_edit(repo)
    empty = tmp_path / "empty"
    empty.mkdir()
    args = tuple(str(empty) if a == "EMPTY" else a for a in args)

    result = _coga(repo, *args)

    assert result.returncode != 0, result.stdout + result.stderr
    assert "pending owner edit" not in _origin_text(repo, rel)


@pytest.mark.parametrize("args", [("recurring",), ("run", "recurring-scan", "--bad")])
def test_a_failed_sweep_never_reports_onto_the_invoking_ticket(repo, args):
    """Started from inside a ticket's session, a failing sweep leaves that
    ticket alone: recurring work is not part of it."""
    _seed_job(repo, "sys.exit(3)", name="broken")
    ticket = repo.other.ticket_path
    before = ticket.read_bytes()

    result = _coga(
        repo, *args,
        COGA_TASK_SLUG=repo.other.id_slug, COGA_TASK_TICKET=str(ticket),
        COGA_TASK_BLACKBOARD=str(ticket), COGA_TASK_DIR=str(ticket.parent),
        COGA_COGA_OS_ROOT=str(repo.coga_os),
    )

    assert result.returncode == 2, result.stdout + result.stderr
    assert ticket.read_bytes() == before
    assert "Recipe Failure" not in _origin_text(repo, _rel(repo, ticket))


def test_scan_recipe_missing_user_does_not_publish_pending_state(repo):
    rel = _pending_edit(repo)
    (repo.coga_os / "coga.local.toml").unlink()

    result = _coga(repo, "run", "recurring-scan")

    assert result.returncode == 2
    assert "No `user` set" in result.stderr
    assert "pending owner edit" not in _origin_text(repo, rel)


def test_nested_all_uses_the_second_repos_worktree_and_local_settings(repo, tmp_path):
    second = init_git_repo(tmp_path / "second")
    _seed_period_task_context(second.coga_os)
    seed_recent_activity(second.coga_os)
    with (second.coga_os / "coga.local.toml").open("a", encoding="utf-8") as local:
        local.write("\n[notification.slack]\nenabled = false\n")
    _seed_job(second, "Path('settings').write_text(os.environ['COGA_LOCAL_CONFIG'], encoding='utf-8')")
    second.checkout_branch("coga/owner")
    _seed_job(repo, f"subprocess.run([sys.executable, '-m', 'coga.cli', 'recurring', '--all',"
                    f" {str(second.root)!r}], check=True)")

    result = _coga(repo, "recurring")

    assert result.returncode == 0, result.stdout + result.stderr
    assert second.git("status", "--porcelain") == ""
    assert _origin_text(second, "settings") == str(second.coga_os.resolve() / "coga.local.toml")
    assert len(_worktrees(second)) == 1


def test_unreadable_git_link_refuses_without_writing_a_crash_log(repo, tmp_path):
    linked = tmp_path / "linked"
    repo.git("worktree", "add", "--detach", str(linked))
    (linked / ".git").write_text("gitdir: missing\n", encoding="utf-8")

    result = _coga(repo, "recurring", cwd=linked,
                   COGA_LOCAL_CONFIG=str(repo.coga_os / "coga.local.toml"))

    assert result.returncode == 2, result.stderr
    assert "recurring did not run" in result.stderr
    assert not (linked / "coga/log").exists()


def test_sweep_preserves_the_owners_fetch_head(repo):
    _seed_job(repo, "")
    repo.git("fetch", "origin", "main")
    fetch_head = repo.root / ".git/FETCH_HEAD"
    before = fetch_head.read_bytes()
    repo.push_competing_commit("incoming", "new base")

    result = _coga(repo, "recurring")

    assert result.returncode == 0, result.stdout + result.stderr
    assert fetch_head.read_bytes() == before
    assert _origin_text(repo, "incoming") == "new base"


def test_a_relative_remote_url_fetches_and_pushes_from_the_original_checkout(repo, capfd):
    repo.git("remote", "set-url", "origin", "../origin.git")
    other_rel = _rel(repo, repo.other.ticket_path)
    _seed_job(repo, _WATERMARK.format(rel=other_rel.removeprefix("coga/")))

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 0, _output(result, capfd)
    assert "last_reminded: 2026-12-15" in _origin_text(repo, other_rel)


def test_a_base_without_the_coga_root_alerts_without_a_traceback(repo, capfd):
    clone = repo.root.parent / "remover"
    repo.git("clone", "-q", "-b", "main", str(repo.origin), str(clone), cwd=repo.root.parent)
    repo.git("rm", "-rq", "coga", cwd=clone)
    repo.git("-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", "drop coga", cwd=clone)
    repo.git("push", "-q", "origin", "main", cwd=clone)
    before = _owner_state(repo)

    result = _coga(repo, "recurring")

    assert result.returncode == 2
    assert "has no Coga root at `coga`" in result.stderr
    assert "Traceback" not in result.stderr
    assert _owner_state(repo) == before
    assert _worktrees(repo) == [f"worktree {repo.root.resolve()}"]


def test_the_next_run_clears_a_crashed_runs_worktree(repo):
    """A parent killed while its worktree exists leaves it in locked launch
    scratch; the next run's orphan sweep removes it before pruning."""
    crash = (
        "import os, sys\n"
        "from coga import recurring_checkout as rc\n"
        "from coga.config import load_config\n"
        "real = rc.subprocess.Popen\n"
        "rc.subprocess.Popen = lambda argv, **k: os._exit(9) if argv[0] == sys.executable else real(argv, **k)\n"
        "rc.run_in_worktree(load_config(), ['recurring'])\n"
    )
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("COGA_") or k == "COGA_SYSTEM_TMPDIR"}
    env["PYTHONPATH"] = str(SRC)
    crashed = subprocess.run([sys.executable, "-c", crash], cwd=repo.coga_os, env=env)
    assert crashed.returncode == 9
    [_, leftover] = _worktrees(repo)
    assert Path(leftover.removeprefix("worktree ")).is_dir()

    result = _coga(repo, "recurring")

    assert result.returncode == 0, result.stdout + result.stderr
    assert _worktrees(repo) == [f"worktree {repo.root.resolve()}"]
    assert not Path(leftover.removeprefix("worktree ")).exists()


def test_the_worktree_is_named_after_the_host_repository(repo, capfd):
    _seed_job(repo, "print('PROJECT=' + __import__('coga.config').config.load_config(root).project_name)")

    result = CliRunner().invoke(app, ["recurring"])

    out = _output(result, capfd)
    assert result.exit_code == 0, out
    assert f"PROJECT={repo.root.name}" in out
