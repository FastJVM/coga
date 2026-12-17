"""`bootstrap/close-merged`: close owner-gate tickets whose PR merged."""

from __future__ import annotations

import importlib.util
import itertools
import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from typer.testing import CliRunner

from coga.config import load_config
from coga.create import create_task
from coga.taskfile import read_blackboard, replace_blackboard
from coga.tasks import read_ticket, resolve_task

from conftest import write_executable


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "src/coga/resources/templates/coga/bootstrap/close-merged/ticket.py"
)


def _load():
    spec = importlib.util.spec_from_file_location("coga_bootstrap_close_merged", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve annotations through it
    spec.loader.exec_module(module)
    return module


close_merged = _load()
_PR_NUMBERS = itertools.count(1)

WORKFLOW = """---
name: cm
description: Close-merged test workflow.
exit: test/exit
steps:
  - name: implement
    assignee: agent
  - name: approve
    assignee: owner
  - name: wrap-up
    assignee: agent
  - name: review
    assignee: owner
---

## implement
Implement it.

## approve
Approve it.

## wrap-up
Wrap up.

## review
Review it.
"""

_EXIT = """\
import os, sys
from pathlib import Path
Path(os.environ["CM_EXIT_LOG"]).open("a").write(os.environ["COGA_TASK_SLUG"] + "\\n")
sys.exit(int(os.environ.get("CM_EXIT_CODE", "0")))
"""

_GH = """\
import json, os, sys
from pathlib import Path
url = sys.argv[3]
assert Path.cwd() == Path(os.environ["CM_GIT_TOP"])
Path(os.environ["CM_GH_LOG"]).open("a").write(" ".join(sys.argv[1:]) + "\\n")
state = json.loads(os.environ["CM_GH_STATES"]).get(url, "OPEN")
if state == "FAIL":
    sys.stderr.write("gh: authentication required\\n")
    sys.exit(4)
if state == "INVALID":
    sys.stderr.write("incomplete response\\n")
    print("{")
    sys.exit(0)
print(json.dumps({"state": state}))
"""


@pytest.fixture
def cm(git_repo, monkeypatch, tmp_path):
    repo = git_repo
    with (repo.coga_os / "coga.local.toml").open("a", encoding="utf-8") as stream:
        stream.write("\n[notification.slack]\nenabled = false\n")
    (repo.coga_os / "workflows" / "cm.md").write_text(WORKFLOW, encoding="utf-8")
    script = repo.coga_os / "workflows" / "_scripts" / "test" / "exit"
    script.mkdir(parents=True)
    (script / "run.py").write_text(_EXIT, encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_executable(bin_dir / "gh", _GH)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("CM_GH_LOG", str(tmp_path / "gh.log"))
    monkeypatch.setenv("CM_GIT_TOP", str(repo.root))
    monkeypatch.setenv("CM_EXIT_LOG", str(tmp_path / "exit.log"))
    monkeypatch.setenv("CM_GH_STATES", "{}")
    for key in [k for k in os.environ if k.startswith("COGA_") and k != "COGA_SYSTEM_TMPDIR"]:
        monkeypatch.delenv(key)
    return repo


def _ticket(repo, title: str, *, state: str | None = None, step: str = "4 (review)",
            status: str = "active", owner: str | None = None,
            dev: str | None = None) -> str:
    cfg = load_config(repo.coga_os)
    created = create_task(
        cfg=cfg, title=title, workflow_name="cm", contexts=[],
        owner=owner or cfg.current_user, agent=cfg.default_agent().name,
        status="active", description="Exercise close-merged.",
    )
    ref = resolve_task(cfg, created["slug"])
    ticket = read_ticket(ref)
    ticket.frontmatter["step"] = step
    ticket.frontmatter["status"] = status
    ticket.write(ref.ticket_path)
    url = f"https://github.com/o/r/pull/{next(_PR_NUMBERS)}"
    if dev is None:
        dev = f"branch: coga/{created['slug']}\nbase: main\nremote: origin\npr: {url}\n"
    replace_blackboard(ref.ticket_path, read_blackboard(ref.ticket_path) + f"\n## Dev\n\n{dev}")
    if state is not None:
        states = json.loads(os.environ["CM_GH_STATES"])
        states[url] = state
        os.environ["CM_GH_STATES"] = json.dumps(states)
    return created["slug"]


@pytest.fixture
def marks(monkeypatch):
    calls: list[str] = []

    def fake(top, slug, url):
        calls.append(slug)
        return 0

    monkeypatch.setattr(close_merged, "mark_done", fake)
    return calls


def _run(*args: str):
    return CliRunner().invoke(close_merged.app, list(args))


def _status(repo, slug: str) -> str:
    return read_ticket(resolve_task(load_config(repo.coga_os), slug)).status


def test_closes_merged_ticket_at_final_owner_gate(cm, marks):
    slug = _ticket(cm, "Merged one", state="MERGED")
    result = _run()
    assert result.exit_code == 0, result.output
    assert marks == [slug]
    assert f"closed {slug}: PR merged:" in result.output
    assert "1 closed, 0 reported, 0 open" in result.output


def test_open_pr_only_counts(cm, marks):
    _ticket(cm, "Still open", state="OPEN")
    result = _run()
    assert result.exit_code == 0, result.output
    assert marks == []
    assert result.output.strip().splitlines() == ["close-merged: 0 closed, 0 reported, 1 open"]


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"state": "CLOSED"}, "PR closed without merge"),
        ({"state": "MERGED", "status": "blocked"}, "unblock it first"),
        ({"state": "MERGED", "owner": "someone-else"}, "owner is someone-else"),
        ({"state": "MERGED", "step": "1 (implement)"}, "at step 1 (implement), not its final owner gate"),
        ({"state": "MERGED", "step": "2 (approve)"}, "at step 2 (approve), not its final owner gate"),
        ({"state": "MERGED", "step": "3 (wrap-up)"}, "at step 3 (wrap-up), not its final owner gate"),
    ],
    ids=["closed", "blocked", "other-owner", "agent-step", "nonfinal-owner", "rewound-agent"],
)
def test_reports_without_closing(cm, marks, kwargs, expected):
    slug = _ticket(cm, "Reported", **kwargs)
    result = _run()
    assert result.exit_code == 0, result.output
    assert marks == []
    assert f"report {slug}: " in result.output
    assert expected in result.output
    assert "0 closed, 1 reported, 0 open" in result.output


def test_reports_when_checkout_is_off_the_base(cm, marks):
    slug = _ticket(cm, "Off base", state="MERGED")
    subprocess.run(["git", "switch", "-c", "elsewhere"], cwd=cm.root, check=True, capture_output=True)
    result = _run()
    assert result.exit_code == 0, result.output
    assert marks == []
    assert f"{slug}: PR merged but the checkout is on `elsewhere`, not its base `main`" in result.output


def test_ignores_terminal_tickets_and_tickets_without_pr(cm, marks):
    _ticket(cm, "Done already", state="MERGED", status="done")
    _ticket(cm, "Canceled", state="MERGED", status="canceled")
    _ticket(cm, "Legacy", state="MERGED", status="paused")
    _ticket(cm, "No PR", dev="branch: coga/x\nbase: main\nremote: origin\n")
    result = _run()
    assert result.exit_code == 0, result.output
    assert not Path(os.environ["CM_GH_LOG"]).exists()
    assert "0 closed, 0 reported, 0 open" in result.output


def test_dry_run_marks_nothing(cm, marks):
    slug = _ticket(cm, "Preview", state="MERGED")
    result = _run("--dry-run")
    assert result.exit_code == 0, result.output
    assert marks == []
    assert f"would close {slug}" in result.output
    assert "1 would close, 0 reported, 0 open" in result.output


def test_read_only_launch_refuses_without_dry_run(cm, marks, monkeypatch):
    _ticket(cm, "Read only", state="MERGED")
    monkeypatch.setenv("COGA_SCRIPT_READ_ONLY", "1")
    result = _run()
    assert result.exit_code == 2
    assert "read-only launch needs --dry-run" in result.output
    assert not Path(os.environ["CM_GH_LOG"]).exists()
    assert _run("--dry-run").exit_code == 0


def test_detached_head_refuses_before_gh(cm, marks):
    _ticket(cm, "Detached", state="MERGED")
    subprocess.run(["git", "switch", "--detach"], cwd=cm.root, check=True, capture_output=True)
    result = _run()
    assert result.exit_code == 2
    assert "HEAD is detached" in result.output
    assert not Path(os.environ["CM_GH_LOG"]).exists()


@pytest.mark.parametrize("missing", ["base", "remote"])
def test_pr_without_base_or_remote_stops(cm, marks, missing):
    fields = {"branch": "coga/x", "base": "main", "remote": "origin",
              "pr": "https://github.com/o/r/pull/9"}
    del fields[missing]
    slug = _ticket(cm, "Malformed", dev="".join(f"{k}: {v}\n" for k, v in fields.items()))
    result = _run()
    assert result.exit_code == 1
    assert f"{slug}: `## Dev` records pr: without {missing}:" in result.output
    assert not Path(os.environ["CM_GH_LOG"]).exists()


def test_gh_failure_stops_naming_ticket_and_stderr(cm, marks):
    slug = _ticket(cm, "Gh fails", state="FAIL")
    result = _run()
    assert result.exit_code == 1
    assert f"{slug}: `gh pr view" in result.output
    assert "gh: authentication required" in result.output


def test_missing_gh_stops_with_ticket_and_summary(cm, marks, monkeypatch):
    slug = _ticket(cm, "Missing tool", state="MERGED")
    run = subprocess.run

    def without_gh(argv, **kwargs):
        if argv[0] == "gh":
            raise FileNotFoundError("gh executable missing")
        return run(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", without_gh)
    result = _run()
    assert result.exit_code == 1
    assert f"{slug}: `gh pr view" in result.output
    assert "gh executable missing" in result.output
    assert "0 closed, 0 reported, 0 open" in result.output
    assert marks == []


def test_invalid_gh_response_preserves_partial_results(cm, marks):
    first = _ticket(cm, "A merged", state="MERGED")
    failing = _ticket(cm, "B invalid", state="INVALID")
    _ticket(cm, "C skipped", state="MERGED")
    result = _run()
    assert result.exit_code == 1
    assert marks == [first]
    assert f"already closed: {first}" in result.output
    assert f"{failing}: `gh pr view" in result.output
    assert "incomplete response" in result.output
    assert "1 closed, 0 reported, 0 open" in result.output


def test_unknown_state_stops(cm, marks):
    _ticket(cm, "Weird", state="DRAFTY")
    result = _run()
    assert result.exit_code == 1
    assert "unknown state 'DRAFTY'" in result.output


def test_mark_failure_stops_with_its_code_and_lists_earlier_closes(cm, monkeypatch):
    first = _ticket(cm, "A first", state="MERGED")
    second = _ticket(cm, "B second", state="MERGED")
    codes = {first: 0, second: 5}
    monkeypatch.setattr(close_merged, "mark_done", lambda top, slug, url: codes[slug])
    result = _run()
    assert result.exit_code == 5
    assert f"already closed: {first}" in result.output
    assert f"{second}: `coga mark done` exited 5" in result.output
    assert "1 closed, 0 reported, 0 open" in result.output


def test_real_mark_runs_exit_and_a_failing_exit_stops_the_run(cm, monkeypatch):
    slug = _ticket(cm, "Real close", state="MERGED")
    result = _run()
    assert result.exit_code == 0, result.output
    assert _status(cm, slug) == "done"
    assert Path(os.environ["CM_EXIT_LOG"]).read_text().split() == [slug]

    failing = _ticket(cm, "Failing exit", state="MERGED")
    monkeypatch.setenv("CM_EXIT_CODE", "7")
    result = _run()
    assert result.exit_code == 7
    # The local write stands; the handoff is pending `coga sync`.
    assert _status(cm, failing) == "done"
    assert f"{failing}: `coga mark done` exited 7" in result.output


def test_alias_closes_only_in_selected_workspace(cm):
    nested = replace(cm, coga_os=cm.root / "tools" / "ops" / "coga")
    shutil.copytree(cm.coga_os, nested.coga_os)
    slug = _ticket(cm, "Same", state="OPEN")
    assert _ticket(nested, "Same", state="MERGED") == slug
    url = next(url for url, state in json.loads(os.environ["CM_GH_STATES"]).items()
               if state == "MERGED")

    result = subprocess.run(
        [sys.executable, "-m", "coga.cli", "close-merged"], cwd=nested.coga_os,
        capture_output=True, text=True, encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    assert _status(cm, slug) == "active"
    assert _status(nested, slug) == "done"
    assert Path(os.environ["CM_GH_LOG"]).read_text().splitlines() == [
        f"pr view {url} --json state"
    ]
    events = nested.coga_os / "tasks" / slug / "events.log"
    assert f"task done — PR merged: {url}" in events.read_text(encoding="utf-8")


@pytest.mark.parametrize("change", ["ticket changed", "checkout left"])
def test_stops_if_an_earlier_exit_changes_the_ticket_or_branch(cm, monkeypatch, change):
    first = _ticket(cm, "A first", state="MERGED")
    second = _ticket(cm, "B second", state="MERGED")
    ref = resolve_task(load_config(cm.coga_os), second)
    calls = []

    def change_checkout(root, slug, url):
        calls.append(slug)
        if change == "ticket changed":
            ticket = read_ticket(ref)
            ticket.frontmatter["owner"] = "someone-else"
            ticket.write(ref.ticket_path)
        else:
            cm.checkout_branch("elsewhere")
        return 0

    monkeypatch.setattr(close_merged, "mark_done", change_checkout)
    result = _run()
    assert result.exit_code == 1
    assert calls == [first]
    assert f"{second}: {change}" in result.output
    assert f"already closed: {first}" in result.output
