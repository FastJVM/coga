"""The packaged `bootstrap/migrate` command ticket (tickets-to-directories)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest

from coga.config import load_config
from coga.tasks import MIGRATE_COMMAND, list_tasks
from conftest import windows_skip


TICKET = """
---
title: X
status: active
owner: marc
workflow: null
---

## Description
"""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    coga_os = tmp_path / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(
        coga_os / "coga.local.toml",
        """
        user = "marc"
        [notification.slack]
        enabled = false
        """,
    )
    return coga_os


def _cli(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    source = str(Path(__file__).resolve().parents[1] / "src")
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = source if not existing else source + os.pathsep + existing
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", *args],
        cwd=repo,
        env=env,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _migrate(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return _cli(repo, "launch", "bootstrap/migrate", "--", *args)


def _file_form_tree(repo: Path) -> None:
    tasks = repo / "tasks"
    _write(tasks / "loose.md", TICKET)
    _write(tasks / "team" / "nested.md", TICKET)
    _write(tasks / "_v2" / "parked.md", TICKET)
    _write(tasks / "README.md", "# Tasks\n")
    _write(tasks / "team" / "README.md", "# Team\n")
    # An already-converted task with a Markdown attachment stays untouched.
    _write(tasks / "done-already" / "ticket.md", TICKET)
    _write(tasks / "done-already" / "notes.md", "# Notes\n")


def test_report_mode_lists_moves_and_changes_nothing(repo: Path) -> None:
    _file_form_tree(repo)

    result = _migrate(repo)

    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "would move tasks/loose.md -> tasks/loose/ticket.md" in out
    assert "would move tasks/team/nested.md -> tasks/team/nested/ticket.md" in out
    assert "would move tasks/_v2/parked.md -> tasks/_v2/parked/ticket.md" in out
    assert "README.md" not in out and "notes.md" not in out
    assert "3 change(s) planned" in out
    assert (repo / "tasks" / "loose.md").is_file()
    assert not (repo / "tasks" / "loose").exists()


def test_apply_converts_and_a_second_apply_is_a_no_op(repo: Path) -> None:
    _file_form_tree(repo)
    loose_text = (repo / "tasks" / "loose.md").read_text(encoding="utf-8")

    first = _migrate(repo, "--apply")

    assert first.returncode == 0, first.stderr
    assert "3 change(s) applied" in first.stdout
    tasks = repo / "tasks"
    assert (tasks / "loose" / "ticket.md").read_text(encoding="utf-8") == loose_text
    assert (tasks / "team" / "nested" / "ticket.md").is_file()
    assert (tasks / "_v2" / "parked" / "ticket.md").is_file()
    assert not (tasks / "loose.md").exists()
    assert (tasks / "README.md").is_file() and (tasks / "team" / "README.md").is_file()
    assert (tasks / "done-already" / "notes.md").is_file()
    assert not (tasks / "done-already" / "notes").exists()
    assert [r.id_slug for r in list_tasks(load_config(repo))] == [
        "done-already", "loose", "team/nested",
    ]

    second = _migrate(repo, "--apply")

    assert second.returncode == 0, second.stderr
    assert second.stdout.strip() == "Nothing to do."


@pytest.mark.parametrize("kind", ["directory", "file"])
def test_a_colliding_target_refuses_and_writes_nothing(repo: Path, kind: str) -> None:
    tasks = repo / "tasks"
    _write(tasks / "loose.md", TICKET)
    _write(tasks / "other.md", TICKET)
    if kind == "directory":
        # A plain group directory of the same name would swallow its children.
        _write(tasks / "loose" / "child" / "ticket.md", TICKET)
    else:
        _write(tasks / "loose", "not a directory\n")

    for args in ((), ("--apply",)):
        result = _migrate(repo, *args)

        assert result.returncode == 1
        assert f"tasks/loose.md: tasks/loose already exists as a {kind}" in result.stderr
    assert (tasks / "loose.md").is_file()
    assert (tasks / "other.md").is_file()
    assert not (tasks / "other").exists()
    assert "Nothing was changed." in result.stderr


@windows_skip("Creating a file symlink requires privileges on Windows.")
@pytest.mark.parametrize("dangling", [False, True])
def test_a_symlinked_ticket_is_a_conflict(repo: Path, tmp_path: Path, dangling: bool) -> None:
    outside = tmp_path / "elsewhere.md"
    if not dangling:
        outside.write_text(dedent(TICKET).lstrip(), encoding="utf-8")
    (repo / "tasks").mkdir()
    (repo / "tasks" / "linked.md").symlink_to(outside)

    result = _migrate(repo, "--apply")

    refused = _cli(repo, "validate")
    assert refused.returncode == 1 and "linked.md" in refused.stderr
    assert result.returncode == 1
    assert "symlinked ticket" in result.stderr
    assert (repo / "tasks" / "linked.md").is_symlink()


def test_create_beside_a_group_named_with_md_suffix(repo: Path) -> None:
    _write(repo / "tasks/research.md/child/ticket.md", TICKET)
    created = _cli(repo, "create", "Research")
    assert created.returncode == 0, created.stderr
    assert (repo / "tasks/research/ticket.md").is_file()


def test_apply_uses_the_workspace_selected_by_launch(repo: Path) -> None:
    host = repo.parent
    for name in ("coga.toml", "coga.local.toml"):
        (host / name).write_bytes((repo / name).read_bytes())
    _write(host / "tasks" / "outer.md", TICKET)
    _write(repo / "tasks" / "inner.md", TICKET)

    result = _migrate(repo, "--apply")

    assert result.returncode == 0, result.stderr
    assert (repo / "tasks/inner/ticket.md").is_file()
    assert (host / "tasks/outer.md").is_file()


def test_read_only_launch_can_report_and_refuses_apply(repo: Path) -> None:
    _write(repo / "tasks/loose.md", TICKET)
    args = ("launch", "--read-only", "bootstrap/migrate", "--")
    report = _cli(repo, *args)
    refused = _cli(repo, *args, "--apply")

    assert report.returncode == 0 and "tasks/loose.md" in report.stdout
    assert refused.returncode == 2 and "--read-only" in refused.stderr
    assert (repo / "tasks/loose.md").is_file()
    assert not (repo / "tasks/loose").exists()


@windows_skip("Creating a directory symlink requires privileges on Windows.")
def test_migration_refuses_linked_root_and_identifies_skipped_groups(repo: Path) -> None:
    outside = repo.parent / "outside"
    _write(outside / "older.md", TICKET)
    tasks = repo / "tasks"
    tasks.symlink_to(outside, target_is_directory=True)
    refused = _migrate(repo, "--apply")

    assert refused.returncode == 1 and "symlink" in refused.stderr
    tasks.unlink()
    tasks.mkdir()
    (tasks / "group").symlink_to(outside, target_is_directory=True)
    _write(tasks / "local.md", TICKET)
    applied = _migrate(repo, "--apply")

    assert applied.returncode == 0, applied.stderr
    assert "Skipped linked directory group" in applied.stderr and "owning workspace" in applied.stderr
    assert (tasks / "local/ticket.md").is_file()
    assert (outside / "older.md").is_file()


def test_commands_refuse_a_file_form_tree_naming_the_migration(repo: Path) -> None:
    _file_form_tree(repo)
    for args in (("status",), ("validate",), ("bump", "loose"),
                 ("create", "New thing"), ("launch", "loose"), ("recurring", "list"),
                 ("show", "loose"), ("create", "_v2/New thing"), ("ticket", "loose")):
        result = _cli(repo, *args)

        assert result.returncode != 0, args
        assert "Traceback" not in result.stderr, (args, result.stderr)
        assert "loose.md" in result.stderr, args
        assert "team/nested.md" in result.stderr, args
        assert MIGRATE_COMMAND in result.stderr, args
    assert not (repo / "tasks/_v2/new-thing").exists()
    report = _cli(repo, "validate", "--json")
    assert report.returncode == 1 and MIGRATE_COMMAND in report.stderr
    issues = json.loads(report.stdout)["issues"]
    assert len([issue for issue in issues if issue["kind"] == "file-form-ticket"]) == 1


# --- the retired shared log: created-backfill, recurring-ledger, drop-shared-log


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


def _line(ref: str, message: str, stamp: str) -> str:
    return f"{stamp} v1 [{ref}] [system] {message}\n"


CLEAN_LOG = "".join([
    _line("loose", "created (mode=interactive)", "2026-03-02 10:00"),
    _line("loose", "bumped", "2026-03-03 10:00"),
    # Out of order: the earliest line wins, not the first one.
    _line("team/dir-task", "bumped", "2026-03-04 11:00"),
    _line("team/dir-task", "created", "2026-03-01 09:00"),
    _line("_v2/parked", "created", "2026-02-01 08:00"),
    _line("has-created", "created", "2025-01-01 00:00"),
    _line("recurring/local-job", "created recurring/local-job for 2026-W02", "2026-01-05 09:00"),
    _line("recurring/local-job", "reused recurring/local-job for 2026-W04", "2026-01-19 09:00"),
    _line("recurring/local-job", "created recurring/local-job for nonsense", "2026-01-20 09:00"),
    _line("recurring/blackboard-size", "created recurring/blackboard-size for 2026-W03", "2026-01-12 09:00"),
    _line("recurring/gone", "created recurring/gone for 2026-W03", "2026-01-12 09:00"),
])
JUNK = (
    b"2026-03-05 10:00 v1 [loose] [system] caf\xe9 is not UTF-8\n"
    b"not a log line at all\n"
    b"2026-13-45 99:99 v1 [loose] [system] impossible stamp\n"
)


def _legacy_repo(repo: Path) -> None:
    tasks = repo / "tasks"
    _write(tasks / "loose.md", TICKET)
    _write(tasks / "team" / "dir-task" / "ticket.md", TICKET)
    _write(tasks / "_v2" / "parked" / "ticket.md", TICKET)
    _write(tasks / "no-log" / "ticket.md", TICKET)
    _write(tasks / "has-created" / "ticket.md", TICKET.replace(
        "owner: marc\n", "owner: marc\ncreated: 2026-01-01 00:00\n"))
    _write(repo / "recurring" / "jobs.toml", "[jobs]\nblackboard-size = true\n")
    _write(repo / "recurring" / "local-job" / "ticket.md", LOCAL_JOB)
    (repo / "log.md").write_bytes(CLEAN_LOG.encode("utf-8") + JUNK)


def _snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*")) if path.is_file() and ".coga" not in path.parts
    }


def test_report_mode_plans_the_log_migration_and_changes_nothing(repo: Path) -> None:
    _legacy_repo(repo)
    before = _snapshot(repo)

    result = _migrate(repo)

    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "created-backfill: would set created: 2026-03-02 10:00 in tasks/loose/ticket.md" in out
    assert "created-backfill: would set created: 2026-03-01 09:00 in tasks/team/dir-task/ticket.md" in out
    assert "recurring-ledger: would write serviced_period: 2026-W04 in recurring/local-job/ticket.md" in out
    assert "drop-shared-log: would delete log.md" in out
    assert _snapshot(repo) == before


def test_apply_backfills_seeds_and_deletes_the_shared_log(repo: Path) -> None:
    from datetime import datetime

    from coga.recurring import unmigrated_templates
    from coga.recurring_state import read_serviced_period
    from coga.service_order import creation_times

    _legacy_repo(repo)
    cfg = load_config(repo)
    (repo / "log.md").write_text(CLEAN_LOG, encoding="utf-8")
    assert sorted(name for name, _ in unmigrated_templates(cfg)) == ["blackboard-size", "local-job"]
    (repo / "log.md").write_bytes(CLEAN_LOG.encode("utf-8") + JUNK)
    original = dedent(TICKET).lstrip()

    first = _migrate(repo, "--apply")

    assert first.returncode == 0, first.stderr
    tasks = repo / "tasks"
    assert "tickets-to-directories: moved tasks/loose.md -> tasks/loose/ticket.md" in first.stdout
    assert "drop-shared-log: deleted log.md" in first.stdout
    assert "`git add -A " in first.stdout
    err = first.stderr
    assert "not UTF-8" in err
    assert "2 malformed log line(s)" in err
    assert "tasks/no-log/ticket.md: no log line for no-log" in err
    assert "malformed ledger period 'nonsense'" in err
    assert "recurring/gone" in err
    assert not (repo / "log.md").exists()
    # One inserted line, right after owner:, every other byte unchanged.
    loose = (tasks / "loose" / "ticket.md").read_text(encoding="utf-8")
    assert loose == original.replace("owner: marc\n", "owner: marc\ncreated: 2026-03-02 10:00\n")
    parked = (tasks / "_v2" / "parked" / "ticket.md").read_text(encoding="utf-8")
    assert parked == original.replace("owner: marc\n", "owner: marc\ncreated: 2026-02-01 08:00\n")
    assert (tasks / "no-log" / "ticket.md").read_text(encoding="utf-8") == original
    assert "created: 2026-01-01 00:00" in (tasks / "has-created" / "ticket.md").read_text(encoding="utf-8")
    # Each ticket's earliest log line is now stored on the ticket.
    times = creation_times(cfg, list_tasks(cfg))
    assert times["loose"] == datetime(2026, 3, 2, 10, 0)
    assert times["team/dir-task"] == datetime(2026, 3, 1, 9, 0)
    assert read_serviced_period(cfg, "local-job").period == "2026-W04"
    assert read_serviced_period(cfg, "blackboard-size").period == "2026-W03"
    assert "cursor: 7" in (repo / "recurring" / "local-job" / "ticket.md").read_text(encoding="utf-8")
    assert unmigrated_templates(cfg) == []

    second = _migrate(repo, "--apply")

    assert second.returncode == 0, second.stderr
    assert second.stdout.strip() == "Nothing to do."
    assert "created-backfill" not in second.stderr and "recurring-ledger" not in second.stderr


def test_migration_only_seeds_enabled_jobs_from_their_own_records(repo: Path) -> None:
    recurring = repo / "recurring"
    _write(recurring / "jobs.toml", "[jobs]\ndisabled = false\n")
    jobs = {
        "disabled": LOCAL_JOB,
        "blank": LOCAL_JOB + "\n## Recurring\n\nserviced_period:\n",
        "enabled": LOCAL_JOB,
    }
    for name, ticket in jobs.items():
        _write(recurring / name / "ticket.md", ticket)
    before = _snapshot(recurring)
    unknown = "recurring/" + "x" * 300
    records = [
        ("recurring/disabled", "created recurring/disabled for 2026-W10"),
        ("recurring/blank", "created recurring/blank for 2026-W10"),
        ("recurring/enabled", "created recurring/enabled for 2026-W10"),
        ("recurring/enabled", "reused recurring/other for 2026-W11"),
        ("recurring/enabled", "created recurring/enabled without a period"),
        (unknown, f"created {unknown} for 2026-W12"),
    ]
    log = repo / "log.md"
    log.write_text("".join(_line(ref, msg, "2026-03-16 10:00") for ref, msg in records),
                   encoding="utf-8")

    result = _migrate(repo, "--apply")

    assert result.returncode == 0, result.stderr
    assert not log.exists()
    assert "recurring/disabled: template is disabled" in result.stderr
    assert "recurring/blank: missing serviced_period:" in result.stderr
    assert "ledger message names 'recurring/other'" in result.stderr
    assert "recurring/enabled: malformed ledger message" in result.stderr
    assert unknown in result.stderr
    after = _snapshot(recurring)
    enabled = "enabled/ticket.md"
    assert b"serviced_period: 2026-W10" in after.pop(enabled)
    before.pop(enabled)
    assert after == before


def test_backfill_inserts_after_status_or_before_the_closing_fence(repo: Path) -> None:
    _write(repo / "tasks" / "no-owner" / "ticket.md", "---\ntitle: X\nstatus: active\nworkflow: null\n---\n\nBody\n")
    _write(repo / "tasks" / "bare" / "ticket.md", "---\ntitle: X\n---\n\nBody\n")
    _write(repo / "tasks" / "broken" / "ticket.md", "---\ntitle: [unclosed\n---\n\nBody\n")
    _write(repo / "tasks" / "bad-created" / "ticket.md", "---\ntitle: X\ncreated: yesterday\n---\n")
    (repo / "log.md").write_text("".join(
        _line(ref, "created", "2026-04-01 12:00")
        for ref in ("no-owner", "bare", "broken", "bad-created")
    ), encoding="utf-8")

    result = _migrate(repo, "--apply")

    assert result.returncode == 0, result.stderr
    tasks = repo / "tasks"
    assert (tasks / "no-owner" / "ticket.md").read_text(encoding="utf-8") == (
        "---\ntitle: X\nstatus: active\ncreated: 2026-04-01 12:00\nworkflow: null\n---\n\nBody\n"
    )
    assert (tasks / "bare" / "ticket.md").read_text(encoding="utf-8") == (
        "---\ntitle: X\ncreated: 2026-04-01 12:00\n---\n\nBody\n"
    )
    assert "tasks/broken/ticket.md: frontmatter does not parse" in result.stderr
    assert "tasks/bad-created/ticket.md: invalid created: 'yesterday'" in result.stderr
    assert not (repo / "log.md").exists()


def test_an_unreadable_log_is_treated_as_empty_and_still_deleted(repo: Path) -> None:
    _write(repo / "tasks" / "task" / "ticket.md", TICKET)
    (repo / "log.md").write_bytes(b"\xff\xfe\x00 binary garbage \x80\x81\n")

    result = _migrate(repo, "--apply")

    assert result.returncode == 0, result.stderr
    assert "drop-shared-log: deleted log.md" in result.stdout
    assert not (repo / "log.md").exists()


@windows_skip("Creating a file symlink requires privileges on Windows.")
def test_a_symlinked_shared_log_is_a_conflict_and_nothing_is_written(repo: Path, tmp_path: Path) -> None:
    _legacy_repo(repo)
    real = tmp_path / "real-log.md"
    (repo / "log.md").rename(real)
    (repo / "log.md").symlink_to(real)
    before = _snapshot(repo)

    result = _migrate(repo, "--apply")

    assert result.returncode == 1
    assert "drop-shared-log: log.md is not a regular file" in result.stderr
    assert "Nothing was changed." in result.stderr
    assert _snapshot(repo) == before
    assert (repo / "log.md").is_symlink() and (repo / "tasks" / "loose.md").is_file()


def test_validate_warns_about_the_shared_log_until_the_migration_runs(repo: Path) -> None:
    _write(repo / "tasks" / "task" / "ticket.md", TICKET)
    _write(repo / "recurring" / "local-job" / "ticket.md", LOCAL_JOB)
    record = _line("recurring/local-job", "created recurring/local-job for 2026-W14", "2026-04-01 12:00")
    (repo / "log.md").write_bytes(b"junk\xff\n" + record.encode("utf-8"))

    def legacy_issues() -> list[dict]:
        report = _cli(repo, "validate", "--json")
        issues = json.loads(report.stdout)["issues"]
        if (repo / "log.md").exists():
            assert any(i["kind"] == "bad-recurring-state" and i["task"] == "recurring/local-job"
                       for i in issues)
        return [i for i in issues if i["kind"] == "legacy-shared-log"]

    [issue] = legacy_issues()
    assert issue["task"] == "(repo)" and issue["severity"] == "warn"
    assert "coga launch bootstrap/migrate -- --apply" in issue["message"]
    assert _migrate(repo, "--apply").returncode == 0
    assert legacy_issues() == []


def test_validate_warns_even_when_discovery_refuses_the_tree(repo: Path) -> None:
    _file_form_tree(repo)
    (repo / "log.md").write_text("", encoding="utf-8")

    report = _cli(repo, "validate", "--json")

    kinds = {issue["kind"] for issue in json.loads(report.stdout)["issues"]}
    assert {"legacy-shared-log", "file-form-ticket"} <= kinds


def test_the_seeded_old_layout_fixture_migrates_cleanly(tmp_path: Path) -> None:
    import shutil

    repo = tmp_path / "coga"
    shutil.copytree(Path(__file__).parent / "fixtures" / "seeded-repo" / "coga", repo)

    first = _migrate(repo, "--apply")

    assert first.returncode == 0, first.stderr
    assert not (repo / "log.md").exists()
    ticket = (repo / "tasks" / "declined-dream-finding" / "ticket.md").read_text(encoding="utf-8")
    assert "\ncreated: 2026-07-21 15:30\n" in ticket
    second = _migrate(repo, "--apply")
    assert second.returncode == 0, second.stderr
    assert second.stdout.strip() == "Nothing to do."
    report = _cli(repo, "validate", "--json")
    kinds = {issue["kind"] for issue in json.loads(report.stdout)["issues"]}
    assert "legacy-shared-log" not in kinds


# --- drop-deleted-step-contexts ------------------------------------------------

FROZEN_REVIEW = """
---
title: Frozen
status: {status}
owner: marc
workflow:
  name: code/with-review
  steps:
  - name: implement
    contexts:
    - coga/steps/code/implement
    assignee: agent
  - name: review
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
{step}---

## Description

Names coga/steps/code/address-pr-comments in prose, which stays.

<!-- coga:blackboard -->
"""


def test_apply_drops_the_deleted_review_context_from_every_snapshot(repo: Path) -> None:
    tasks = repo / "tasks"
    _write(tasks / "live" / "ticket.md", FROZEN_REVIEW.format(status="active", step="step: 1 (implement)\n"))
    _write(tasks / "_parked" / "finished" / "ticket.md", FROZEN_REVIEW.format(status="done", step=""))
    _write(tasks / "untouched" / "ticket.md", TICKET)
    live_before = (tasks / "live" / "ticket.md").read_text(encoding="utf-8")
    untouched_before = (tasks / "untouched" / "ticket.md").read_text(encoding="utf-8")

    report = _migrate(repo)

    assert report.returncode == 0, report.stderr
    assert "would drop deleted step context from tasks/live/ticket.md" in report.stdout
    assert "would drop deleted step context from tasks/_parked/finished/ticket.md" in report.stdout
    assert "2 change(s) planned" in report.stdout
    assert (tasks / "live" / "ticket.md").read_text(encoding="utf-8") == live_before

    first = _migrate(repo, "--apply")

    assert first.returncode == 0, first.stderr
    expected = live_before.replace(
        "  - name: review\n    contexts:\n    - coga/steps/code/address-pr-comments\n",
        "  - name: review\n",
    )
    assert expected != live_before
    assert (tasks / "live" / "ticket.md").read_text(encoding="utf-8") == expected
    finished = (tasks / "_parked" / "finished" / "ticket.md").read_text(encoding="utf-8")
    assert "    - coga/steps/code/address-pr-comments\n" not in finished
    assert "Names coga/steps/code/address-pr-comments in prose" in finished
    assert (tasks / "untouched" / "ticket.md").read_text(encoding="utf-8") == untouched_before

    second = _migrate(repo, "--apply")

    assert second.returncode == 0, second.stderr
    assert second.stdout.strip() == "Nothing to do."


@pytest.mark.parametrize("source", ["team/old/ticket.md", "team/old.md"])
def test_one_apply_keeps_created_and_drops_deleted_context(repo: Path, source: str) -> None:
    ticket = repo / "tasks" / source
    _write(ticket, FROZEN_REVIEW.format(status="active", step="step: 1 (implement)\n"))
    before = ticket.read_bytes()
    log = repo / "log.md"
    _write(log, _line("team/old", "created", "2026-01-02 12:34"))

    report = _migrate(repo)
    assert report.returncode == 0, report.stderr
    assert "would set created: 2026-01-02 12:34 in tasks/team/old/ticket.md" in report.stdout
    assert "would drop deleted step context from tasks/team/old/ticket.md" in report.stdout
    assert ticket.read_bytes() == before

    result = _migrate(repo, "--apply")
    assert result.returncode == 0, result.stderr
    assert not log.exists()
    expected = before.replace(
        b"owner: marc\n", b"owner: marc\ncreated: 2026-01-02 12:34\n"
    ).replace(b"    contexts:\n    - coga/steps/code/address-pr-comments\n", b"")
    assert (repo / "tasks/team/old/ticket.md").read_bytes() == expected

    second = _migrate(repo, "--apply")
    assert second.returncode == 0, second.stderr
    assert second.stdout.strip() == "Nothing to do."


def test_a_step_keeps_its_other_contexts(repo: Path) -> None:
    path = repo / "tasks" / "mixed" / "ticket.md"
    _write(path, FROZEN_REVIEW.format(status="active", step="").replace(
        "    - coga/steps/code/address-pr-comments\n",
        "    - coga/steps/code/address-pr-comments\n    - team/review-notes\n",
    ))

    result = _migrate(repo, "--apply")

    assert result.returncode == 0, result.stderr
    text = path.read_text(encoding="utf-8")
    assert "  - name: review\n    contexts:\n    - team/review-notes\n    assignee: owner\n" in text


def test_a_snapshot_the_line_edit_cannot_fix_is_a_note(repo: Path) -> None:
    path = repo / "tasks" / "flow" / "ticket.md"
    _write(path, FROZEN_REVIEW.format(status="active", step="").replace(
        "    contexts:\n    - coga/steps/code/address-pr-comments\n",
        "    contexts: [coga/steps/code/address-pr-comments]\n",
    ))
    before = path.read_text(encoding="utf-8")

    result = _migrate(repo, "--apply")

    assert result.returncode == 0, result.stderr
    assert "drop-deleted-step-contexts: tasks/flow/ticket.md: cannot drop" in result.stderr
    assert path.read_text(encoding="utf-8") == before
