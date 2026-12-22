"""The recurring step scripts and recurring runs end to end in their worktree.

`git/recurring-enter` and `git/recurring-exit` do no Git work: the
recurring worktree's final push publishes the run (`coga/recurring`
"Checkout policy", `coga/git/step-scripts` "Recurring step scripts").
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from coga.cli import app
from coga.config import load_config
from coga.create import create_task
from coga.recurring import create_named
from coga.taskfile import read_blackboard, replace_blackboard
from coga.tasks import read_ticket, resolve_task
from coga.ticket import Ticket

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
    repo.git("add", "-A")
    repo.git("commit", "-m", "Seed tickets")
    repo.git("push", "origin", "main")
    for key in [k for k in os.environ if k.startswith("COGA_") and k != "COGA_SYSTEM_TMPDIR"]:
        monkeypatch.delenv(key)
    return repo, resolve_task(cfg, created["slug"])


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


def _output(result, capfd) -> str:
    captured = capfd.readouterr()
    return result.output + captured.out + captured.err


def test_enter_refuses_a_recorded_ticket_branch(rec):
    from coga.blackboard import set_dev_fields

    repo, ref = rec
    replace_blackboard(ref.ticket_path, set_dev_fields(read_blackboard(ref.ticket_path), branch="coga/x"))
    result = _script("recurring-enter", repo, ref)
    assert result.returncode == 1
    assert "never runs on a ticket branch" in result.stderr


def test_scripts_do_no_git_work(rec, tmp_path):
    """Neither script fetches, records, commits or pushes, in or out of Git."""
    repo, ref = rec
    outside = tmp_path / "plain"
    outside.mkdir()
    tip = repo.git("rev-parse", "main", cwd=repo.origin)
    before = ref.ticket_path.read_bytes()
    for cwd in (repo.root, outside):
        for name in ("recurring-enter", "recurring-exit"):
            result = _script(name, repo, ref, cwd=cwd)
            assert (result.returncode, result.stderr) == (0, ""), name
    assert ref.ticket_path.read_bytes() == before
    assert repo.git("rev-parse", "main", cwd=repo.origin) == tip


def test_exit_deletes_only_a_finished_recurring_run(rec):
    repo, ordinary = rec
    finished = read_ticket(ordinary)
    finished.frontmatter["status"] = "done"
    finished.write(ordinary.ticket_path)
    assert _script("recurring-exit", repo, ordinary).returncode == 0
    assert ordinary.path.exists()  # not a `recurring/<name>` run

    (repo.coga_os / "recurring").mkdir(exist_ok=True)
    (repo.coga_os / "recurring" / "jobs.toml").write_text("[jobs]\nblackboard-size = true\n", encoding="utf-8")
    run = create_named(load_config(repo.coga_os), "blackboard-size").ref
    assert _script("recurring-exit", repo, run).returncode == 0
    assert run.path.exists()  # still active
    ticket = read_ticket(run)
    ticket.frontmatter["status"] = "done"
    ticket.write(run.ticket_path)
    result = _script("recurring-exit", repo, run)
    assert result.returncode == 0, result.stderr
    assert not run.path.exists()
    assert (repo.coga_os / "log" / "retired" / "recurring" / "blackboard-size.log").is_file()


@pytest.mark.parametrize("args", [[], ["launch", "blackboard-size"]])
def test_recurring_refuses_bad_work_dir_and_changes_nothing(rec, args, capfd):
    repo, _ = rec
    with (repo.coga_os / "coga.local.toml").open("a", encoding="utf-8") as local:
        local.write(f"\n[launch]\nwork_dir = '{repo.root.parent / 'missing-work'}'\n")
    before = repo.git("status", "--porcelain", "--untracked-files=all")
    tip = repo.git("rev-parse", "main", cwd=repo.origin)
    result = CliRunner().invoke(app, ["recurring", *args])
    assert result.exit_code == 2
    assert "Launch work directory" in _output(result, capfd)
    assert repo.git("status", "--porcelain", "--untracked-files=all") == before
    assert repo.git("rev-parse", "main", cwd=repo.origin) == tip


def test_shipped_recurring_workflows_declare_the_recurring_pair():
    from coga.workflow import Workflow

    root = _SCRIPTS.parent
    for name in ("recurring/body", "blackboard-size/run", "blocker-reminders/run"):
        wf = Workflow.load(root / f"{name}.md")
        assert (wf.enter, wf.exit) == ("git/recurring-enter", "git/recurring-exit"), name
    direct = Workflow.load(root / "direct/body.md")
    assert (direct.enter, direct.exit) == (None, None)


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


def test_blocked_run_reaches_the_base_and_is_an_open_run_for_the_next_sweep(rec, capfd):
    """A run the runner blocks is pushed with its nested ticket and the job's
    cursor; the next sweep's fresh worktree sees it as an open run."""
    repo, _ = rec
    template = repo.coga_os / "recurring" / "cursor-job"
    template.mkdir(parents=True)
    (template / "ticket.md").write_text(_CURSOR_JOB, encoding="utf-8", newline="\n")
    (template / "ticket.py").write_text(_CURSOR_SCRIPT, encoding="utf-8", newline="\n")
    repo.git("add", "-A")
    repo.git("commit", "-qm", "add cursor-job")
    repo.git("push", "-q", "origin", "main")
    before = repo.git("status", "--porcelain", "--untracked-files=all")

    first = CliRunner().invoke(app, ["recurring"])

    output = _output(first, capfd)
    assert first.exit_code == 2, output
    assert "recurring/cursor-job: blocked — an agent run requires a TTY" in output
    assert repo.git("status", "--porcelain", "--untracked-files=all") == before
    assert not (repo.coga_os / "tasks" / "recurring").exists()
    clone = _second_clone(repo)
    run_dir = clone / "coga/tasks/recurring/cursor-job"
    assert Ticket.read(run_dir / "ticket.md").status == "blocked"
    assert (run_dir / "child" / "ticket.md").is_file()
    assert (run_dir / "events.log").is_file()
    published = (clone / "coga/recurring/cursor-job/ticket.md").read_text(encoding="utf-8")
    assert "cursor: 2" in published and "serviced_period: " in published

    skipped = CliRunner().invoke(app, ["recurring", "--force"])
    assert skipped.exit_code == 2
    assert "open run (blocked)" in _output(skipped, capfd)
    clone = _second_clone(repo)
    assert Ticket.read(run_dir / "ticket.md").status == "blocked"
    logs = "".join(p.read_text(encoding="utf-8") for p in (clone / "coga/log").glob("*.log"))
    assert logs.count("[recurring/cursor-job] [system:recurring] run ") == 2
    assert "skipped (open run (blocked): Open ask: an agent run requires a TTY" in logs


def test_blocker_checks_without_tty_keeps_worklist_and_blocked_recurring_target(rec, capfd):
    repo, _ = rec
    jobs = repo.coga_os / "recurring" / "jobs.toml"
    jobs.parent.mkdir(exist_ok=True)
    jobs.write_text("[jobs]\nblocker-checks = true\nblackboard-size = true\n", encoding="utf-8")
    target = create_named(load_config(repo.coga_os), "blackboard-size").ref
    ticket = read_ticket(target)
    ticket.frontmatter["status"] = "blocked"
    ticket.write(target.ticket_path)
    replace_blackboard(target.ticket_path, (
        "\n## Blockers\n\n- [ ] [2026-12-01 10:00] [agent:claude] id=grant Owner must grant access\n"
    ))
    before = target.ticket_path.read_bytes()
    repo.git("add", "-A")
    repo.git("commit", "-qm", "select blocker checks and seed a blocked run")
    repo.git("push", "-q", "origin", "main")

    result = CliRunner().invoke(app, ["recurring", "launch", "blocker-checks"])

    output = _output(result, capfd)
    assert result.exit_code == 2, output
    assert "agent phase requires a TTY" in output
    runs = _second_clone(repo) / "coga/tasks/recurring"
    run = runs / "blocker-checks/ticket.md"
    assert Ticket.read(run).status == "blocked"
    board = read_blackboard(run)
    assert "## Blocker check worklist" in board
    assert f"`{target.id_slug}` ask `grant`" in board
    assert "Owner must grant access" in board
    assert (runs / "blackboard-size/ticket.md").read_bytes() == before


def test_autofix_with_problem_lines_and_no_tty_is_blocked_with_its_worklist(rec, capfd):
    """The bundled autofix job end to end without a TTY: its script finds a
    traceback in a ticket log and leaves the step open for the agent half;
    the runner blocks the run, and the worklist reaches the base."""
    repo, nightly = rec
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

    result = CliRunner().invoke(app, ["recurring"])

    output = _output(result, capfd)
    assert result.exit_code == 2, output
    assert "recurring/autofix: blocked — an agent run requires a TTY" in output
    board = (_second_clone(repo) / "coga/tasks/recurring/autofix/ticket.md").read_text(encoding="utf-8")
    assert "status: blocked" in board
    assert "## Autofix worklist" in board
    assert f"`{nightly.id_slug}`" in board and "KeyError: 'X'" in board
