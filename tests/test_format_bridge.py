"""The temporary format bridge (simplify/13; removed by simplify/9 after 2027-01-31).

Subprocess CLI runs against a real checkout and a bare remote, plus focused
in-process checks of the detection budget and the attended launch prompt.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from conftest import windows_skip

from coga import format_bridge
from coga.config import load_config
from coga.recurring import LegacyLedger, _last_firing, _period_key

SRC = Path(__file__).resolve().parents[1] / "src"
SCHEDULE = "0 9 * * 1"
NOW = datetime.now().strftime("%Y-%m-%d %H:%M")
STALE_WORKFLOW = """workflow:
  name: code
  steps:
  - name: open-branch
    assignee: agent
  - name: implement
    assignee: agent
"""
CURRENT_WORKFLOW = """workflow:
  name: code
  steps:
  - name: implement
    assignee: agent
  - name: review
    assignee: agent
"""


# --- fixture and helpers ---------------------------------------------------------


def _current_period() -> str:
    return _period_key(SCHEDULE, _last_firing(SCHEDULE, datetime.now()))


def _ticket_text(slug: str, status: str, workflow: str = CURRENT_WORKFLOW, step: int = 1) -> str:
    return (
        f"---\ntitle: {slug}\nstatus: {status}\nowner: marc\nagent: claude\n"
        f"{workflow}step: {step} (implement)\n---\n\n## Description\n\nDo it.\n\n"
        "<!-- coga:blackboard -->\n"
    )


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _commit(repo, message: str) -> None:
    repo.git("add", "-A")
    repo.git("commit", "-qm", message)
    repo.git("push", "-q", "origin", "main")


@pytest.fixture
def bx(git_repo):
    """A current-format repo with recent activity and one local recurring job."""
    repo = git_repo
    with (repo.root / ".gitignore").open("a", encoding="utf-8") as stream:
        stream.write("coga/.coga/\n__pycache__/\n")
    with (repo.coga_os / "coga.local.toml").open("a", encoding="utf-8") as stream:
        stream.write("\n[notification.slack]\nenabled = false\n")
    _write(repo.coga_os / "recurring" / "jobs.toml", "[jobs]\n")
    _write(
        repo.coga_os / "recurring" / "weekly" / "ticket.md",
        f'---\nschedule: "{SCHEDULE}"\ntitle: "Weekly"\n---\n\n## Description\n\n'
        "Check things.\n\n<!-- coga:blackboard -->\n",
    )
    _ticket(repo, "recent", "active")
    _commit(repo, "seed")
    return repo


def _ticket(repo, slug: str, status: str, workflow: str = CURRENT_WORKFLOW,
            stamp: str = NOW) -> Path:
    directory = repo.coga_os / "tasks" / slug
    _write(directory / "ticket.md", _ticket_text(slug, status, workflow))
    _write(directory / "events.log", f"{stamp} v1 [{slug}] [marc] created\n")
    return directory


def _legacy(repo, *, done_run: bool = True, in_progress: bool = True, ledger: bool = True) -> None:
    """Add both auto-convertible conditions and commit them to the remote.

    `ledger=False` records the serviced period in `## Recurring` instead of
    `coga/log.md`, whose presence refuses every sweep.
    """
    if ledger:
        with (repo.coga_os / "log.md").open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(f"2026-01-05 09:00 v1 [recurring/weekly] [system] "
                         f"created recurring/weekly for {_current_period()}\n")
    else:
        from coga.recurring_state import write_serviced_period

        write_serviced_period(load_config(repo.coga_os), "weekly", _current_period())
    if in_progress:
        _ticket(repo, "legacy", "in_progress")
    if done_run:
        run = repo.coga_os / "tasks" / "recurring" / "weekly"
        _write(run / "ticket.md", "---\ntitle: weekly\nstatus: done\nowner: marc\nworkflow: null\n"
                                  "---\n\n## Description\n\nRun.\n\n<!-- coga:blackboard -->\n")
        _write(run / "events.log", "2026-01-05 09:00 v1 [recurring/weekly] [system] created\n")
    _commit(repo, "legacy state")


def _env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("COGA_") or k == "COGA_SYSTEM_TMPDIR"}
    env["PYTHONPATH"] = str(SRC)
    env.pop("SLACK_WEBHOOK_URL", None)
    env.update(extra)
    return env


def _coga(
    repo, *args: str, cwd: Path | None = None, **env: str,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", *args], cwd=cwd or repo.coga_os,
        env=_env(**env), encoding="utf-8", capture_output=True, stdin=subprocess.DEVNULL,
    )


def _remote(repo, *args: str) -> str:
    return subprocess.run(["git", "--git-dir", str(repo.origin), *args], encoding="utf-8",
                          capture_output=True, check=True).stdout


def _remote_head(repo) -> str:
    return _remote(repo, "rev-parse", "main").strip()


def _remote_files(repo, rev: str = "main") -> set[str]:
    return set(_remote(repo, "ls-tree", "-r", "--name-only", rev, "--", "coga").split())


def _migration_commits(repo) -> list[str]:
    return [line for line in _remote(repo, "log", "--format=%H %s", "main").splitlines()
            if line.endswith(format_bridge_message())]


def format_bridge_message() -> str:
    return "coga: migrate legacy ticket and recurring state"


def _sweep_commits(repo) -> list[str]:
    """The recurring worktree's pushes, newest first."""
    return [line.split()[0] for line in _remote(repo, "log", "--format=%H %s", "main").splitlines()
            if line.endswith(" coga: recurring run")]


def _changed(repo, oid: str) -> set[str]:
    return set(_remote(repo, "diff-tree", "-r", "--name-only", "--no-commit-id", oid).split())


def _status(repo) -> str:
    return repo.git("status", "--porcelain", "--untracked-files=all")


def _ticket_status(repo, slug: str) -> str:
    text = (repo.coga_os / "tasks" / slug / "ticket.md").read_text(encoding="utf-8")
    return next(line for line in text.splitlines() if line.startswith("status:"))


# --- refusal ------------------------------------------------------------------------


def test_a_stale_workflow_refuses_the_whole_sweep_before_any_conversion(bx):
    _legacy(bx, ledger=False)
    _ticket(bx, "old-branch", "active", STALE_WORKFLOW)
    _commit(bx, "stale workflow")
    head = _remote_head(bx)
    # Untracked, so the sweep's checkout preparation admits the fixture.
    _ticket(bx, "pending", "draft")
    before = _status(bx)

    result = _coga(bx, "recurring")

    assert result.returncode == 2, result.stdout + result.stderr
    assert "old-branch" in result.stderr
    assert "coga launch bootstrap/migrate-step-scripts" in result.stderr
    assert "session-exit:" not in result.stderr
    assert _remote_head(bx) == head
    assert _status(bx) == before
    assert _ticket_status(bx, "legacy") == "status: in_progress"
    assert (bx.coga_os / "tasks" / "recurring" / "weekly").is_dir()


def test_a_stale_workflow_refuses_an_ordinary_launch_with_pending_edits(bx):
    _legacy(bx)
    _ticket(bx, "old-branch", "active", STALE_WORKFLOW)
    _commit(bx, "stale workflow")
    head = _remote_head(bx)
    recent = bx.coga_os / "tasks" / "recent" / "ticket.md"
    recent.write_text(recent.read_text(encoding="utf-8") + "Pending edit.\n", encoding="utf-8")
    bx.git("add", str(recent))
    staged = bx.git("diff", "--cached")
    legacy_bytes = (bx.coga_os / "tasks" / "legacy" / "ticket.md").read_bytes()

    result = _coga(bx, "launch", "legacy")

    assert result.returncode == 2, result.stdout + result.stderr
    assert "coga launch bootstrap/migrate-step-scripts" in result.stderr
    assert _remote_head(bx) == head
    assert bx.git("diff", "--cached") == staged
    assert (bx.coga_os / "tasks" / "legacy" / "ticket.md").read_bytes() == legacy_bytes


def test_bootstrap_targets_and_terminal_tickets_are_exempt(bx):
    _ticket(bx, "finished", "done", STALE_WORKFLOW)
    _commit(bx, "terminal stale")
    cfg = load_config(bx.coga_os)
    assert format_bridge.detect(cfg, LegacyLedger(cfg)).stale == []
    _ticket(bx, "old-branch", "active", STALE_WORKFLOW)
    _commit(bx, "live stale")

    result = _coga(bx, "launch", "bootstrap/migrate-in-progress")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "migrate-step-scripts" not in result.stderr


# --- sweep conversion ---------------------------------------------------------------


@pytest.mark.parametrize("args", [(), ("--force",)])
def test_a_sweep_refuses_while_the_shared_log_exists(bx, args):
    """Its history is invisible to the inactivity gate; the migration is one command."""
    _legacy(bx)
    # A local deletion has not migrated the base the sweep will actually use.
    (bx.coga_os / "log.md").unlink()
    before = _status(bx)
    head = _remote_head(bx)

    result = _coga(bx, "recurring", *args)

    assert result.returncode == 2, result.stdout + result.stderr
    assert "coga/log.md is retired" in result.stderr
    assert "coga launch bootstrap/migrate -- --apply" in result.stderr
    assert "push the migration to the base branch" in result.stderr
    assert "Created recurring/weekly" not in result.stdout
    assert _remote_head(bx) == head
    assert _status(bx) == before
    assert _ticket_status(bx, "legacy") == "status: in_progress"


def test_an_active_sweep_migrates_publishes_one_commit_and_continues(bx):
    from coga.recurring_state import write_serviced_period

    write_serviced_period(load_config(bx.coga_os), "weekly", _current_period())
    _ticket(bx, "legacy", "in_progress")
    _commit(bx, "legacy ticket")
    head = _remote_head(bx)

    result = _coga(bx, "recurring")

    out = result.stdout + result.stderr
    assert result.returncode == 0, out
    # The sweep migrates in its worktree; the worktree's one push publishes it.
    assert not _migration_commits(bx)
    [oid] = _sweep_commits(bx)
    assert _remote(bx, "rev-parse", f"{oid}^").strip() == head
    changed = _changed(bx, oid)
    assert "legacy: active" in out
    assert "status: active" in _remote(bx, "show", f"{oid}:coga/tasks/legacy/ticket.md")
    assert "step: 1 (implement)" in _remote(bx, "show", f"{oid}:coga/tasks/legacy/ticket.md")
    events = _remote(bx, "show", f"{oid}:coga/tasks/legacy/events.log")
    assert events.count("migrated (in_progress → active)") == 1
    assert {"coga/tasks/legacy/ticket.md", "coga/tasks/legacy/events.log"} <= changed
    assert all(path.startswith("coga/") for path in changed)

    published = set(_sweep_commits(bx))
    again = _coga(bx, "recurring")

    assert again.returncode == 0, again.stdout + again.stderr
    assert "migrated" not in again.stdout + again.stderr
    for oid in set(_sweep_commits(bx)) - published:
        assert not any(path.startswith("coga/tasks/") for path in _changed(bx, oid))


def test_a_sweep_migrates_draft_and_paused_tickets_including_parked_ones(bx):
    from coga.recurring_state import write_serviced_period

    write_serviced_period(load_config(bx.coga_os), "weekly", _current_period())
    _ticket(bx, "drafted", "draft")
    _ticket(bx, "paused", "paused")
    _ticket(bx, "_v2/parked", "draft")
    _commit(bx, "removed statuses")

    result = _coga(bx, "recurring")

    out = result.stdout + result.stderr
    assert result.returncode == 0, out
    assert "drafted: active" in out and "paused: blocked" in out
    [oid] = _sweep_commits(bx)
    assert "status: active" in _remote(bx, "show", f"{oid}:coga/tasks/drafted/ticket.md")
    assert "status: active" in _remote(bx, "show", f"{oid}:coga/tasks/_v2/parked/ticket.md")
    paused = _remote(bx, "show", f"{oid}:coga/tasks/paused/ticket.md")
    assert "status: blocked" in paused
    assert "migrated from paused" in paused
    events = _remote(bx, "show", f"{oid}:coga/tasks/paused/events.log")
    assert events.count("migrated (paused → blocked)") == 1
    assert _status(bx) == ""

    again = _coga(bx, "recurring")
    assert again.returncode == 0, again.stdout + again.stderr
    assert "migrated" not in again.stdout + again.stderr


def test_an_unrelated_malformed_status_leaves_other_tickets_migratable(bx):
    from coga.recurring_state import write_serviced_period

    write_serviced_period(load_config(bx.coga_os), "weekly", _current_period())
    malformed = _ticket(bx, "malformed", "[draft]") / "ticket.md"
    before = malformed.read_bytes()
    draft = _ticket(bx, "drafted", "draft") / "ticket.md"
    _commit(bx, "legacy and malformed status")

    cfg = load_config(bx.coga_os)
    assert format_bridge.admit(cfg, sweep=True) is None
    assert malformed.read_bytes() == before
    assert "status: active" in draft.read_text(encoding="utf-8")


@pytest.mark.parametrize("args", [(), ("--force",)])
def test_an_inactive_repo_is_left_unchanged_and_not_swept(bx, args):
    old = "2025-01-01 00:00"
    for slug in ("recent",):
        (bx.coga_os / "tasks" / slug / "events.log").write_text(
            f"{old} v1 [{slug}] [marc] created\n", encoding="utf-8")
    _ticket(bx, "legacy", "in_progress", stamp=old)
    _commit(bx, "old activity")
    _legacy(bx, in_progress=False, ledger=False)
    head = _remote_head(bx)

    result = _coga(bx, "recurring", *args)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "inactive" in result.stdout
    assert "coga launch bootstrap/migrate-in-progress -- --apply" in result.stdout
    assert _remote_head(bx) == head
    assert _status(bx) == ""
    assert _ticket_status(bx, "legacy") == "status: in_progress"


def test_forced_sweep_reports_a_log_read_failure_when_checking_for_migration(bx):
    weekly = bx.coga_os / "recurring/weekly"
    weekly.rename(weekly.with_name("_weekly"))
    _ticket(bx, "legacy", "in_progress")
    (bx.coga_os / "tasks/recent/events.log").write_bytes(b"\xff")
    _commit(bx, "unreadable activity")

    result = _coga(bx, "recurring", "--force")

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr.count("Recurring activity unknown") == 1
    assert "events.log" in result.stderr
    assert "legacy: active" in result.stdout


def test_a_sweep_migrates_beside_a_dirty_owner_checkout_without_its_edits(bx):
    _legacy(bx, ledger=False)
    _ticket(bx, "pending", "draft")
    before = _status(bx)

    result = _coga(bx, "recurring")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "status: active" in _remote(bx, "show", "main:coga/tasks/legacy/ticket.md")
    assert "coga/tasks/pending/ticket.md" not in _remote_files(bx)
    assert _status(bx) == before
    assert _ticket_status(bx, "legacy") == "status: in_progress"


@pytest.mark.skipif(os.name != "posix", reason="shell hook")
def test_a_rejected_sweep_push_leaves_the_checkout_and_a_retry_lands_once(bx):
    _legacy(bx, ledger=False)
    head = _remote_head(bx)
    ticket = bx.coga_os / "tasks/legacy/ticket.md"
    original = ticket.read_bytes().replace(b"\n", b"\r\n")
    with (bx.root / ".gitattributes").open("a", encoding="utf-8") as stream:
        stream.write("*.md text eol=lf\n")
    ticket.write_bytes(original)
    _commit(bx, "clean working tree with CRLF ticket bytes")
    head = _remote_head(bx)
    hook = bx.origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho denied >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)

    for _ in range(2):  # an immediate retry sees the legacy state again
        result = _coga(bx, "recurring")
        assert result.returncode == 2
        assert "git cherry-pick" in result.stderr
        assert _remote_head(bx) == head
        assert _status(bx) == ""
        assert _ticket_status(bx, "legacy") == "status: in_progress"
        assert ticket.read_bytes() == original
        assert bx.git("rev-parse", "HEAD").strip() == head

    hook.unlink()
    result = _coga(bx, "recurring")

    assert result.returncode == 0, result.stdout + result.stderr
    events = _remote(bx, "show", "main:coga/tasks/legacy/events.log")
    assert events.count("migrated (in_progress → active)") == 1


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="directory permissions")
def test_a_worker_failing_after_a_write_restores_and_starts_nothing(bx):
    _legacy(bx, done_run=False, ledger=False)
    blocked = _ticket(bx, "z-blocked", "in_progress")
    _commit(bx, "second legacy ticket")
    head = _remote_head(bx)
    blocked.chmod(0o555)
    try:
        # In place, as the sweep's child runs inside its worktree.
        result = _coga(bx, "recurring", COGA_RECURRING_WORKTREE=str(bx.coga_os.resolve()))
    finally:
        blocked.chmod(0o755)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "`migrate-in-progress` failed" in result.stderr
    assert "the checkout was restored" in result.stderr
    assert _remote_head(bx) == head
    assert _status(bx) == ""
    assert _ticket_status(bx, "legacy") == "status: in_progress"


@pytest.mark.skipif(os.name != "posix", reason="symlinks")
def test_a_linked_target_refuses_before_any_write(bx, tmp_path):
    outside = tmp_path / "outside" / "linked"
    _write(outside / "ticket.md", _ticket_text("linked", "in_progress"))
    os.symlink(outside, bx.coga_os / "tasks" / "linked")
    _commit(bx, "linked ticket")
    head = _remote_head(bx)
    original = (outside / "ticket.md").read_bytes()

    result = _coga(bx, "recurring")

    assert result.returncode == 2, result.stdout + result.stderr
    assert "symlink" in result.stderr
    assert (outside / "ticket.md").read_bytes() == original
    assert _remote_head(bx) == head


@pytest.mark.skipif(os.name != "posix", reason="symlinks")
@pytest.mark.parametrize("status", ["done", "canceled"])
def test_migration_preflights_closed_run_attachments_before_prompting(
    bx, monkeypatch, capsys, status: str,
) -> None:
    run = _ticket(bx, "recurring/weekly", status)
    (run / "linked").symlink_to("events.log")
    _legacy(bx, done_run=False, in_progress=False)
    monkeypatch.setattr(format_bridge.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(format_bridge.typer, "confirm", lambda *a, **kw: pytest.fail("prompted"))

    assert format_bridge.admit(load_config(bx.coga_os), sweep=False) == 2
    assert "migration target traverses a symlink" in capsys.readouterr().err
    assert _status(bx) == ""


def test_a_local_only_repo_refuses_the_sweep_before_migrating(bx):
    _legacy(bx, ledger=False)
    head = bx.git("rev-parse", "HEAD").strip()
    bx.git("remote", "remove", "origin")

    result = _coga(bx, "recurring")

    assert result.returncode == 2, result.stdout + result.stderr
    assert "has no Git remote" in result.stderr
    assert bx.git("rev-parse", "HEAD").strip() == head
    assert _ticket_status(bx, "legacy") == "status: in_progress"


def test_a_same_root_all_sweep_child_stop_suppresses_the_parent_publish(bx):
    _legacy(bx, ledger=False)
    _ticket(bx, "old-branch", "active", STALE_WORKFLOW)
    _commit(bx, "stale workflow")
    head = _remote_head(bx)
    _ticket(bx, "pending", "draft")

    result = _coga(bx, "recurring", "--all", str(bx.root))

    assert "coga launch bootstrap/migrate-step-scripts" in result.stderr
    assert "session-exit:" not in result.stderr
    assert _remote_head(bx) == head


# --- launch -------------------------------------------------------------------------


def test_an_unattended_launch_asks_nothing_and_refuses_with_the_commands(bx):
    _legacy(bx)
    head = _remote_head(bx)

    result = _coga(bx, "launch", "legacy")

    assert result.returncode == 2, result.stdout + result.stderr
    assert "coga launch bootstrap/migrate-in-progress -- --apply" in result.stderr
    assert "coga launch bootstrap/migrate-recurring-state -- --apply" in result.stderr
    assert _remote_head(bx) == head
    assert _ticket_status(bx, "legacy") == "status: in_progress"


def test_an_attended_yes_migrates_and_admits(bx, monkeypatch):
    _legacy(bx)
    head = _remote_head(bx)
    monkeypatch.setattr(format_bridge.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(format_bridge.sys.stdout, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(format_bridge.typer, "confirm", lambda *a, **k: True)
    cfg = load_config(bx.coga_os)

    assert format_bridge.admit(cfg, sweep=False) is None

    assert _ticket_status(bx, "legacy") == "status: active"
    [commit] = _migration_commits(bx)
    assert _remote(bx, "rev-parse", f"{commit.split()[0]}^").strip() == head


def test_an_attended_no_refuses_and_suppresses_the_session_exit(bx, monkeypatch):
    from coga import session

    _legacy(bx)
    monkeypatch.setattr(format_bridge.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(format_bridge.sys.stdout, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(format_bridge.typer, "confirm", lambda *a, **k: False)

    assert format_bridge.admit(load_config(bx.coga_os), sweep=False) == 2

    assert session.session_exit_suppressed()
    assert _ticket_status(bx, "legacy") == "status: in_progress"


# --- detection budget ---------------------------------------------------------------


def test_detection_reads_each_ticket_and_definition_once_and_the_ledger_lazily(bx, monkeypatch):
    for index in range(3):
        _ticket(bx, f"same-workflow-{index}", "active")
    _commit(bx, "more tickets")
    cfg = load_config(bx.coga_os)
    reads: list[str] = []
    lookups: list[str] = []
    ledger_reads: list[int] = []
    real_read, real_load = format_bridge.read_ticket, format_bridge.load_workflow
    monkeypatch.setattr(format_bridge, "read_ticket",
                        lambda ref: reads.append(ref.id_slug) or real_read(ref))
    monkeypatch.setattr(format_bridge, "load_workflow",
                        lambda cfg, name: lookups.append(name) or real_load(cfg, name))
    import coga.recurring as recurring

    real_iter = recurring.iter_log_messages
    monkeypatch.setattr(recurring, "iter_log_messages",
                        lambda cfg: ledger_reads.append(1) or real_iter(cfg))
    monkeypatch.setattr(format_bridge, "_git_script",
                        lambda *a, **k: pytest.fail("no Git work on current format"))

    legacy = LegacyLedger(cfg)
    assert format_bridge.admit(cfg, sweep=True, legacy=legacy) is None

    assert sorted(reads) == sorted(set(reads))
    assert lookups == ["code"]
    # The template has no `## Recurring` section, so the ledger is read once.
    assert len(ledger_reads) == 1
    legacy.refs  # shared with the scan: no second read
    assert len(ledger_reads) == 1


def _launch_from_terminal(repo, target: str, reply: bytes) -> subprocess.CompletedProcess[str]:
    import pty

    master, slave = pty.openpty()
    try:
        os.write(master, reply)
        return subprocess.run(
            [sys.executable, "-m", "coga.cli", "launch", target], cwd=repo.coga_os,
            env=_env(), stdin=slave, capture_output=True, text=True, timeout=20,
        )
    finally:
        os.close(master)
        os.close(slave)


@windows_skip("POSIX terminal input; the platform-independent attended-yes test covers admission")
@pytest.mark.parametrize("status,ledger", [(True, True), (True, False), (False, True)])
def test_a_terminal_launch_publishes_before_its_script_with_redirected_output(bx, status, ledger):
    if ledger:
        _legacy(bx, in_progress=False)
    target = _ticket(bx, "script", "in_progress" if status else "active")
    # The new audit log for this ticket must be included even when ignored.
    (target / "events.log").unlink()
    with (bx.root / ".gitignore").open("a", encoding="utf-8") as stream:
        stream.write("events.log\n")
    _write(target / "ticket.py", """from pathlib import Path
import subprocess
path = Path(__file__).with_name("ticket.md")
text = path.read_text(encoding="utf-8")
assert "status: active" in text and "step: 1 (implement)" in text
oid = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
print(f"script observed migration {oid}")
path.write_text(text.replace("status: active", "status: done", 1), encoding="utf-8")
""")
    _commit(bx, "legacy state and script target")
    base = _remote_head(bx)
    result = _launch_from_terminal(bx, "script", b"y\n")
    assert result.returncode == 0, result.stdout + result.stderr
    [entry] = _migration_commits(bx)
    oid = entry.split()[0]
    assert _remote(bx, "rev-parse", f"{oid}^").strip() == base
    assert "migrate now?" in result.stderr
    assert f"script observed migration {oid}" in result.stdout
    assert ("script: active" in result.stdout) == status
    assert ("migrate-recurring-state:" in result.stdout) == ledger
    if status:
        assert "migrated (in_progress → active)" in _remote(bx, "show", f"{oid}:coga/tasks/script/events.log")
    assert "status: done" in _remote(bx, "show", "main:coga/tasks/script/ticket.md")


@windows_skip("POSIX terminal EOF; platform-independent prompt tests cover a declined migration")
def test_eof_at_the_migration_prompt_suppresses_session_publication(bx):
    _legacy(bx)
    _ticket(bx, "pending", "draft")
    base = _remote_head(bx)
    result = _launch_from_terminal(bx, "legacy", b"\x04")
    assert result.returncode == 2, result.stdout + result.stderr
    assert format_bridge.STATUS_COMMAND in result.stderr
    assert "session-exit: skipped" in result.stderr
    assert _remote_head(bx) == base
    assert _ticket_status(bx, "legacy") == "status: in_progress"


@pytest.mark.parametrize("failure", [False, True])
def test_worker_receipts_preserve_concurrent_files_and_staging(bx, monkeypatch, failure):
    _legacy(bx)
    base = _remote_head(bx)
    worker = format_bridge._run_worker
    notes = bx.coga_os / "notes.txt"
    staged = bx.root / "code.txt"

    def concurrent_edit(cfg, name, journal):
        result = worker(cfg, name, journal)
        if name == "migrate-in-progress":
            _write(notes, "separate local work\n")
            _write(staged, "staged work\n")
            bx.git("add", "--", "code.txt")
            if failure:
                return 1
        return result

    monkeypatch.setattr(format_bridge, "_run_worker", concurrent_edit)
    result = format_bridge.admit(load_config(bx.coga_os), sweep=True)
    assert result == (1 if failure else None)
    assert notes.read_text() == "separate local work\n"
    assert bx.git("diff", "--cached", "--name-only").splitlines() == ["code.txt"]
    assert not bx.origin_tracks("code.txt")
    assert not bx.origin_tracks("coga/notes.txt")
    assert (_remote_head(bx) == base) == failure


@pytest.mark.parametrize("all_repos", [False, True])
def test_a_sweep_never_publishes_the_owners_pending_edits(bx, all_repos):
    _legacy(bx, ledger=False)
    pending = bx.coga_os / "tasks/recent/ticket.md"
    with pending.open("a", encoding="utf-8") as stream:
        stream.write("\npending edit\n")
    args = ("--all", str(bx.root)) if all_repos else ()
    result = _coga(bx, "recurring", *args)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "pending edit" not in _remote(bx, "show", "main:coga/tasks/recent/ticket.md")
    assert "status: active" in _remote(bx, "show", "main:coga/tasks/legacy/ticket.md")
    assert "pending edit" in pending.read_text(encoding="utf-8")
    assert _ticket_status(bx, "legacy") == "status: in_progress"


def test_failure_outside_git_restores_the_first_workers_changes(bx):
    _legacy(bx)
    saved = {p.relative_to(bx.coga_os): p.read_bytes() for p in bx.coga_os.rglob("*") if p.is_file()}
    ledger = bx.coga_os / "log.md"
    ledger.write_text(ledger.read_text().replace(_current_period(), "malformed"))
    saved[Path("log.md")] = ledger.read_bytes()
    (bx.root / ".git").rename(bx.root.parent / "saved.git")
    # A sweep refuses while coga/log.md exists, so admit the bridge directly.
    result = subprocess.run(
        [sys.executable, "-c",
         "import sys; from pathlib import Path; from coga import format_bridge; "
         "from coga.config import load_config; "
         "sys.exit(format_bridge.admit(load_config(Path(sys.argv[1])), sweep=True) or 0)",
         str(bx.coga_os)],
        cwd=bx.coga_os, env=_env(), encoding="utf-8", capture_output=True, stdin=subprocess.DEVNULL,
    )
    assert result.returncode != 0
    assert "the checkout was restored" in result.stderr
    for path, data in saved.items():
        assert (bx.coga_os / path).read_bytes() == data
    assert not (bx.coga_os / "log/retired/recurring/weekly.log").exists()


@pytest.mark.parametrize("entry", ["nested", "period", "delegated", "report"])
def test_other_launch_entry_points_skip_format_admission(bx, monkeypatch, entry):
    from coga import launch, session

    _ticket(bx, "old-branch", "active", STALE_WORKFLOW)
    monkeypatch.setattr(session, "_owns", entry != "nested")
    monkeypatch.setattr(format_bridge, "detect", lambda *args: pytest.fail("repeated format detection"))
    # Run real target resolution and admission and stop before script/agent dispatch.
    monkeypatch.setattr(launch._LaunchInvocation, "_classify_target", lambda self: launch.LaunchResult())
    options = dict(agent_override=None, liveness_interval=None, session_limit=None, launch_context="recurring")
    if entry == "period":
        launch.launch_recurring_period("recent", **options)
    elif entry == "delegated":
        launch.launch_with_before_spawn("recent", **options, return_timeout=True, before_spawn=lambda: None, delegated_run_owner="marc")
    else:
        launch.launch("recent", prompt_report=entry == "report")


def test_stale_definition_refuses_but_an_existing_script_key_exempts_the_snapshot(bx):
    definition = bx.coga_os / "workflows/code.md"
    definition.write_text(definition.read_text().replace("name: code", "name: code\nenter: git/ticket-enter"))
    cfg = load_config(bx.coga_os)
    assert [ref for ref, _ in format_bridge.detect(cfg, LegacyLedger(cfg)).stale] == ["recent"]
    _ticket(bx, "recent", "active", CURRENT_WORKFLOW.replace("  name: code", "  name: code\n  exit: null"))
    assert not format_bridge.detect(cfg, LegacyLedger(cfg)).stale


@pytest.mark.parametrize("existing_state", [False, True])
def test_bridge_and_scan_share_a_lazy_ledger(bx, monkeypatch, existing_state):
    from coga import recurring
    from coga.recurring_state import write_serviced_period

    cfg = load_config(bx.coga_os)
    if existing_state:
        write_serviced_period(cfg, "weekly", _current_period())
    read = recurring.iter_log_messages
    reads = []
    monkeypatch.setattr(recurring, "iter_log_messages", lambda cfg: reads.append(cfg) or read(cfg))
    ledger = LegacyLedger(cfg)
    assert format_bridge.admit(cfg, sweep=True, legacy=ledger) is None
    recurring.scan_due(cfg, legacy=ledger, allow_interactive=False)
    assert len(reads) == (0 if existing_state else 1)


def test_package_carrier_and_retired_log_are_in_the_migration_commit(bx):
    from coga.recurring_state import is_carrier_file

    _legacy(bx)
    _write(bx.coga_os / "recurring/jobs.toml", "[jobs]\nblackboard-size = true\n")
    with (bx.coga_os / "log.md").open("a", encoding="utf-8") as stream:
        stream.write(f"{NOW} v1 [recurring/blackboard-size] [system] "
                     f"created recurring/blackboard-size for {_current_period()}\n")
    _commit(bx, "enable packaged job with a ledger")
    old_run_log = (bx.coga_os / "tasks/recurring/weekly/events.log").read_bytes()
    cfg = load_config(bx.coga_os)
    assert format_bridge.admit(cfg, sweep=True) is None
    [entry] = _migration_commits(bx)
    commit = entry.split()[0]
    carrier = bx.coga_os / "recurring/blackboard-size/ticket.md"
    assert is_carrier_file(carrier)
    assert carrier.read_bytes() == _remote(bx, "show", f"{commit}:coga/recurring/blackboard-size/ticket.md").encode()
    assert _remote(bx, "show", f"{commit}:coga/log/retired/recurring/weekly.log").encode() == old_run_log


@pytest.mark.parametrize("detached", [False, True])
def test_launch_refuses_to_convert_off_the_base(bx, monkeypatch, capfd, detached):
    _legacy(bx)
    if detached:
        bx.git("checkout", "--detach")
    else:
        bx.checkout_branch("feature")
    head = _remote_head(bx)
    monkeypatch.setattr(format_bridge.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(format_bridge.typer, "confirm", lambda *a, **kw: True)
    assert format_bridge.admit(load_config(bx.coga_os), sweep=False) == 2
    assert "base" in capfd.readouterr().err
    assert _ticket_status(bx, "legacy") == "status: in_progress"
    assert _remote_head(bx) == head


def test_second_invocation_cannot_admit_converted_files_before_publication(bx, monkeypatch):
    _legacy(bx)
    publish = format_bridge._publish
    calls = []

    def publish_while_another_launch_checks(cfg, state):
        calls.append(format_bridge.admit(cfg, sweep=False))
        return publish(cfg, state)

    monkeypatch.setattr(format_bridge, "_publish", publish_while_another_launch_checks)
    assert format_bridge.admit(load_config(bx.coga_os), sweep=True) is None
    assert calls == [2]
    assert len(_migration_commits(bx)) == 1


def test_catchup_failure_reports_the_published_commit_and_preserves_staging(bx, monkeypatch, capfd):
    _legacy(bx)
    publish = format_bridge._publish
    ticket = bx.coga_os / "tasks/legacy/ticket.md"
    staged = "concurrent staged change\n"

    def stage_before_push(cfg, state):
        converted = ticket.read_bytes()
        ticket.write_text(staged, encoding="utf-8")
        bx.git("add", str(ticket))
        ticket.write_bytes(converted)
        return publish(cfg, state)

    monkeypatch.setattr(format_bridge, "_publish", stage_before_push)
    cfg = load_config(bx.coga_os)
    assert format_bridge.admit(cfg, sweep=True) == 1
    [entry] = _migration_commits(bx)
    assert entry.split()[0] in capfd.readouterr().err
    assert bx.git("show", ":coga/tasks/legacy/ticket.md") == staged
    assert _ticket_status(bx, "legacy") == "status: active"
    assert format_bridge.admit(cfg, sweep=True) == 2


def test_stale_workflow_stops_launch_before_a_targets_exit_handoff(bx):
    _ticket(bx, "old-branch", "active", STALE_WORKFLOW)
    target = bx.coga_os / "tasks/recent/ticket.md"
    with target.open("a", encoding="utf-8") as stream:
        stream.write("\n## Step exit failure\n\n2026-11-01\n\nretry publication\n")
    _commit(bx, "stale workflow and pending exit")
    base = _remote_head(bx)
    _ticket(bx, "pending", "draft")
    result = _coga(bx, "launch", "recent")
    assert result.returncode != 0
    assert format_bridge.STEP_SCRIPTS_COMMAND in result.stderr
    assert _remote_head(bx) == base
