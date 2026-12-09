from __future__ import annotations

import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from coga.config import load_config
from coga.log_retention import RetentionError
from coga.paths import packaged_template_path
from packaged import trim_log

TODAY = date(2026, 10, 27)


def _line(ref="retired", stamp="2020-01-01 00:00", message="task done"):
    return f"{stamp} v1 [{ref}] [human:a] {message}\n".encode()



def _seed(git_repo, raw=None):
    path = git_repo.coga_os / "log.md"
    path.write_bytes(raw if raw is not None else _line() + _line("recent", "2026-10-26 12:00"))
    git_repo.git("add", "coga/log.md")
    git_repo.git("commit", "-m", "seed archived history")
    git_repo.git("push", "origin", "main")
    return load_config(git_repo.coga_os), path



def test_install_preserves_other_selections_and_refuses_disabled(git_repo):
    cfg = load_config(git_repo.coga_os)
    jobs = cfg.repo_root / "recurring" / "jobs.toml"
    jobs.parent.mkdir(parents=True, exist_ok=True)
    jobs.write_text("# mine\n[jobs]\ndream = false\n", encoding="utf-8", newline="\n")
    trim_log.install(cfg)
    text = jobs.read_text(encoding="utf-8")
    assert text.startswith("# mine\n") and "dream = false" in text and "trim-log = true" in text
    jobs.write_text("[jobs]\ntrim-log = false\n", encoding="utf-8", newline="\n")
    before = jobs.read_bytes()
    with pytest.raises(RetentionError, match="disabled"):
        trim_log.install(cfg)
    assert jobs.read_bytes() == before



def test_documented_install_command_runs_the_packaged_script(git_repo):
    """`operations.md`'s adoption command selects the job in a repo without it."""
    jobs = git_repo.coga_os / "recurring" / "jobs.toml"
    assert not jobs.exists() or "trim-log" not in jobs.read_text(encoding="utf-8")
    script = packaged_template_path("recurring", "trim-log", "ticket.py")
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
    for key in [k for k in env if k.startswith("COGA_TASK_") or k == "COGA_COGA_OS_ROOT"]:
        del env[key]
    result = subprocess.run([sys.executable, str(script), "--install"], cwd=git_repo.coga_os,
                            env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "trim-log adoption" in result.stdout
    assert "trim-log = true" in jobs.read_text(encoding="utf-8")
    ops = packaged_template_path("recurring", "trim-log", "operations.md").read_text(encoding="utf-8")
    assert 'p("recurring", "trim-log", "ticket.py"))\')" --install' in ops


def test_trim_refuses_an_unmigrated_ledger_before_any_delete(git_repo):
    from coga.recurring_state import write_serviced_period

    template = git_repo.coga_os / "recurring/report/ticket.md"
    template.parent.mkdir(parents=True)
    template.write_text(
        '---\nschedule: "0 9 * * 1"\ntitle: Report\n---\n\n## Description\n\n'
        "Report.\n\n<!-- coga:blackboard -->\n\ncursor: 1\n",
        encoding="utf-8", newline="\n",
    )
    ledger = _line("recurring/report", message="created recurring/report for 2020-W01")
    raw = ledger + _line()
    cfg, path = _seed(git_repo, raw)
    with pytest.raises(RetentionError, match="coga launch bootstrap/migrate-recurring-state"):
        trim_log.trim(cfg, clock=lambda: TODAY)
    assert path.read_bytes() == raw

    # Once migrated, the ledger line is ordinary history and expires.
    write_serviced_period(cfg, "report", "2020-W01")
    assert "Removed 2 events" in trim_log.trim(cfg, clock=lambda: TODAY)
    assert path.read_bytes() == b""
    assert "cursor: 1" in template.read_text(encoding="utf-8")


def test_trim_preserves_all_discovered_statuses(git_repo):
    from coga.lifecycle import VALID_STATUSES
    raw = b"".join(_line(status) for status in sorted(VALID_STATUSES)) + _line("removed")
    cfg, path = _seed(git_repo, raw)
    for status in VALID_STATUSES:
        ticket = cfg.repo_root / "tasks" / status / "ticket.md"
        ticket.parent.mkdir(parents=True, exist_ok=True)
        ticket.write_text(
            f"---\ntitle: Retained {status}\nstatus: {status}\nowner: marc\nworkflow: null\n---\n\n<!-- coga:blackboard -->\n"
        )
    git_repo.git("add", "coga/tasks")
    git_repo.git("commit", "-m", "seed every task status")
    git_repo.git("push", "origin", "main")
    assert "Removed 1 events" in trim_log.trim(cfg, clock=lambda: TODAY)
    assert path.read_bytes() == raw.removesuffix(_line("removed"))



def test_trim_preserves_an_append_after_planning(git_repo, monkeypatch):
    cfg, path = _seed(git_repo)
    recent = path.read_bytes().splitlines(keepends=True)[-1]
    appended = _line("concurrent", "2026-10-27 13:00")
    original_replace = trim_log.replace_log

    def append_before_replace(cfg, mutation):
        with path.open("ab") as stream:
            stream.write(appended)
        original_replace(cfg, mutation)

    monkeypatch.setattr(trim_log, "replace_log", append_before_replace)
    assert "Removed 1 events" in trim_log.trim(cfg, clock=lambda: TODAY)
    assert path.read_bytes() == recent + appended
