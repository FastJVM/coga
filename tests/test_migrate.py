"""The packaged `bootstrap/migrate` command ticket (tickets-to-directories)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest

from coga.config import load_config
from coga.tasks import MIGRATE_COMMAND, list_tasks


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


def _migrate(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the migration through the real CLI and `coga launch`."""
    env = os.environ.copy()
    source = str(Path(__file__).resolve().parents[1] / "src")
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = source if not existing else source + os.pathsep + existing
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", "launch", "bootstrap/migrate", "--", *args],
        cwd=repo,
        env=env,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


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


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_a_symlinked_ticket_is_a_conflict(repo: Path, tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere.md"
    outside.write_text(dedent(TICKET).lstrip(), encoding="utf-8")
    (repo / "tasks").mkdir()
    (repo / "tasks" / "linked.md").symlink_to(outside)

    result = _migrate(repo, "--apply")

    assert result.returncode == 1
    assert "symlinked ticket" in result.stderr
    assert (repo / "tasks" / "linked.md").is_symlink()


def test_status_refuses_a_file_form_tree_naming_the_migration(repo: Path) -> None:
    _file_form_tree(repo)
    env = os.environ.copy()
    source = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = source + os.pathsep + env.get("PYTHONPATH", "")

    for args in (("status",), ("validate",), ("bump", "loose"),
                 ("create", "New thing"), ("launch", "loose"), ("recurring", "list"),
                 ("show", "loose")):
        result = subprocess.run(
            [sys.executable, "-m", "coga.cli", *args],
            cwd=repo, env=env, check=False, capture_output=True, text=True,
            encoding="utf-8",
        )

        assert result.returncode != 0, args
        assert "Traceback" not in result.stderr, (args, result.stderr)
        combined = result.stdout + result.stderr
        assert "loose.md" in combined, (args, combined)
        assert MIGRATE_COMMAND in combined, (args, combined)
