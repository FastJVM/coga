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
status: draft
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
        default_status = "draft"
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
