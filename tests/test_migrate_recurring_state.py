"""`coga launch bootstrap/migrate-recurring-state`: the ledger-to-template move."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from coga.config import load_config
from coga.recurring import RecurringError, serviced_period, unmigrated_templates
from coga.recurring_state import read_serviced_period, write_serviced_period
from coga.validate import _check_recurring_templates
from packaged import migrate_recurring_state as migrate


LOCAL_JOB = """
---
schedule: "0 9 * * 1"
title: "Local job"
---

## Description

Do the local thing.

<!-- coga:blackboard -->

cursor: 7
"""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


def _line(ref: str, message: str, stamp: str = "2026-01-05 09:00") -> str:
    return f"{stamp} v1 [{ref}] [system] {message}\n"


def _run(name: str, status: str, *, failure: bool = False) -> str:
    body = "\n## Step exit failure\n\n2026-01-05\n\npush rejected\n" if failure else ""
    return (
        f"---\ntitle: {name}\nstatus: {status}\nowner: marc\nworkflow: null\n---\n\n"
        f"## Description\n\nRun.\n\n<!-- coga:blackboard -->\n{body}"
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    company = tmp_path / "coga"
    _write(company / "coga.toml", 'version = 1\n[agents.claude]\ncli = "claude"\nfile = "CLAUDE.md"\n')
    _write(company / "coga.local.toml", 'user = "marc"\n')
    _write(company / "recurring" / "jobs.toml", "[jobs]\nblackboard-size = true\nresolve-conflicts = false\n")
    _write(company / "recurring" / "local-job" / "ticket.md", LOCAL_JOB)
    _write(company / "recurring" / "other-job" / "ticket.md", LOCAL_JOB)
    _write(company / "recurring" / "bad-only" / "ticket.md", LOCAL_JOB)
    log = "".join([
        _line("recurring/local-job", "created recurring/local-job for 2026-W02"),
        _line("recurring/local-job", "reused recurring/local-job for 2026-W04"),
        # Physical order is not calendar order: the greatest period wins.
        _line("recurring/local-job", "created recurring/local-job for 2026-W03"),
        _line("recurring/local-job", "created recurring/local-job for nonsense"),
        _line("recurring/other-job", "created recurring/other-job for 2026-W01"),
        _line("recurring/blackboard-size", "created recurring/blackboard-size for 2026-W03"),
        _line("recurring/resolve-conflicts", "created recurring/resolve-conflicts for 2026-01-05"),
        _line("recurring/gone", "created recurring/gone for 2026-W03"),
        _line("recurring/bad-only", "created recurring/bad-only for 2026-13"),
    ])
    (company / "log.md").write_text(log, encoding="utf-8", newline="\n")
    _write(company / "tasks" / "recurring" / "local-job" / "ticket.md", _run("local-job", "done"))
    _write(company / "tasks" / "recurring" / "blackboard-size" / "ticket.md",
           _run("blackboard-size", "done", failure=True))
    _write(company / "tasks" / "recurring" / "other-job" / "ticket.md", _run("other-job", "paused"))
    return company


def test_guard_refuses_unmigrated_templates_until_the_migration_applies(repo: Path) -> None:
    cfg = load_config(repo)
    assert sorted(name for name, _ in unmigrated_templates(cfg)) == [
        "bad-only", "blackboard-size", "local-job", "other-job",
    ]
    with pytest.raises(RecurringError, match="coga launch bootstrap/migrate -- --apply"):
        serviced_period(cfg, "local-job")
    issues = [i for i in _check_recurring_templates(cfg) if i.kind == "bad-recurring-state"]
    assert {i.task for i in issues} == {
        "recurring/bad-only", "recurring/local-job", "recurring/other-job",
        "recurring/blackboard-size",
    }


def test_report_only_changes_nothing(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    assert migrate._run_one(repo, apply=False) == 1  # bad-only has no valid period
    out = capsys.readouterr().out
    assert "recurring/local-job: would write serviced_period: 2026-W04" in out
    assert "recurring/local-job: would delete done run" in out
    assert "report only" in out
    assert {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()} == before


def test_apply_moves_the_greatest_period_and_settles_runs(
    repo: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    assert migrate._run_one(repo, apply=True) == 1
    out = capsys.readouterr().out
    cfg = load_config(repo)

    # Greatest valid period, cursor untouched; the malformed line is reported.
    local = read_serviced_period(cfg, "local-job")
    assert local.period == "2026-W04"
    assert "cursor: 7" in local.path.read_text(encoding="utf-8")
    assert "recurring/local-job: malformed ledger period 'nonsense' ignored" in out
    assert read_serviced_period(cfg, "other-job").period == "2026-W01"
    # A package job with ledger records but no carrier gets one.
    carrier = repo / "recurring" / "blackboard-size" / "ticket.md"
    assert carrier.is_file()
    assert read_serviced_period(cfg, "blackboard-size").period == "2026-W03"
    # Parked, absent and malformed-only refs are reported, not written.
    assert "recurring/resolve-conflicts: template is disabled; skipped" in out
    assert not (repo / "recurring" / "resolve-conflicts").exists()
    assert "recurring/gone: " in out and "skipped" in out.split("recurring/gone: ", 1)[1].splitlines()[0]
    assert "recurring/bad-only: no valid ledger period" in out

    # Finished runs are deleted; a pending handoff and an open run stay.
    assert not (repo / "tasks" / "recurring" / "local-job").exists()
    assert (repo / "tasks" / "recurring" / "blackboard-size" / "ticket.md").is_file()
    assert "recurring/blackboard-size: done run with a pending exit handoff kept" in out
    assert (repo / "tasks" / "recurring" / "other-job" / "ticket.md").is_file()
    assert "recurring/other-job: open run (paused)" in out

    # Only the malformed-only template still needs a hand-written value.
    assert [name for name, _ in unmigrated_templates(cfg)] == ["bad-only"]
    assert serviced_period(cfg, "local-job") == "2026-W04"

    # Idempotent: a second run writes and deletes nothing.
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    migrate._run_one(repo, apply=True)
    out = capsys.readouterr().out
    assert "recurring/local-job: already at 2026-W04" in out
    assert "wrote" not in out and "deleted" not in out
    assert {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()} == before


def test_apply_deletes_a_canceled_run(repo: Path, capsys) -> None:
    run = repo / "tasks" / "recurring" / "other-job"
    _write(run / "ticket.md", _run("other-job", "canceled"))
    migrate._run_one(repo, apply=True)
    assert "recurring/other-job: deleted canceled run" in capsys.readouterr().out
    assert not run.exists()


def test_apply_never_lowers_an_existing_value(repo: Path, capsys) -> None:
    cfg = load_config(repo)
    write_serviced_period(cfg, "local-job", "2026-W09")
    migrate._run_one(repo, apply=True)
    assert "recurring/local-job: already at 2026-W09" in capsys.readouterr().out
    assert read_serviced_period(cfg, "local-job").period == "2026-W09"


def test_all_migrates_every_discovered_repo(repo: Path, tmp_path: Path, capsys) -> None:
    import shutil

    (repo / "recurring" / "bad-only" / "ticket.md").unlink()
    root = tmp_path / "workspace"
    first = root / "a" / "coga"
    shutil.copytree(repo, first)
    second = root / "b" / "coga"
    _write(second / "coga.toml", "version = 1\n")
    _write(second / "recurring" / "local-job" / "ticket.md", LOCAL_JOB)
    (second / "log.md").write_text(
        _line("recurring/local-job", "created recurring/local-job for 2026-W05"), encoding="utf-8",
    )
    assert migrate.main(["--all", str(root), "--apply"]) == 0
    out = capsys.readouterr().out
    assert f"== {first}" in out and f"== {second}" in out
    assert read_serviced_period(load_config(first), "local-job").period == "2026-W04"
    assert read_serviced_period(load_config(second, require_user=False), "local-job").period == "2026-W05"


def test_disabled_local_definition_keeps_its_ledger(repo: Path) -> None:
    cfg = load_config(repo)
    with (repo / "recurring/jobs.toml").open("a", encoding="utf-8") as jobs:
        jobs.write("local-job = false\n")
    assert "local-job" in dict(unmigrated_templates(cfg))
    assert any(
        issue.kind == "bad-recurring-state" and issue.task == "recurring/local-job"
        for issue in _check_recurring_templates(cfg)
    )
    migrate.migrate_repo(cfg, apply=True)
    assert read_serviced_period(cfg, "local-job").period == "2026-W04"


def test_parked_template_keeps_its_ledger_until_migrated(repo: Path) -> None:
    (repo / "recurring" / "local-job").rename(repo / "recurring" / "_local-job")
    cfg = load_config(repo)
    assert "local-job" in dict(unmigrated_templates(cfg))
    migrate.migrate_repo(cfg, apply=True)
    state = read_serviced_period(cfg, "local-job")
    assert state.path == repo / "recurring" / "_local-job" / "ticket.md"
    assert state.period == "2026-W04"
    assert "local-job" not in dict(unmigrated_templates(cfg))
