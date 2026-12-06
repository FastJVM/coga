"""Task discovery and resolution, including tasks nested in sub-directories."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from coga.config import load_config
from coga.tasks import (
    MIGRATE_COMMAND,
    FileFormTaskError,
    TaskLayoutError,
    TaskNotFoundError,
    list_tasks,
    loose_ticket_paths,
    resolve_task,
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


TICKET = """
---
title: X
status: draft
owner: marc
agent: claude
workflow: null
---

## Description
"""


@pytest.fixture
def repo(tmp_path: Path):
    company = tmp_path / "coga"
    _write(
        company / "coga.toml",
        """
        version = 1
        default_status = "draft"
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(company / "coga.local.toml", 'user = "marc"\n')
    return company


def _task(company: Path, rel: str) -> Path:
    task_dir = company / "tasks" / rel
    task_dir.mkdir(parents=True)
    _write(task_dir / "ticket.md", TICKET)
    return task_dir


def test_list_tasks_finds_tasks_one_level_inside_sub_dirs(repo: Path) -> None:
    top = _task(repo, "fix-retry-logic")
    nested = _task(repo, "marketing/digest-sweep")

    refs = list_tasks(load_config(repo))

    # Sorted by id_slug: "fix-retry-logic" < "marketing/digest-sweep".
    assert [(r.id_slug, r.path) for r in refs] == [
        ("fix-retry-logic", top),
        ("marketing/digest-sweep", nested),
    ]


def test_nested_task_gets_path_qualified_id_slug(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")

    ref = list_tasks(load_config(repo))[0]

    assert ref.slug == "digest-sweep"
    assert ref.directory == "marketing"
    assert ref.id_slug == "marketing/digest-sweep"


def test_list_tasks_finds_tasks_at_any_depth(repo: Path) -> None:
    top = _task(repo, "fix-retry-logic")
    one = _task(repo, "marketing/digest-sweep")
    deep = _task(repo, "marketing/social/relaunch")

    refs = list_tasks(load_config(repo))

    assert [(r.id_slug, r.directory, r.path) for r in refs] == [
        ("fix-retry-logic", None, top),
        ("marketing/digest-sweep", "marketing", one),
        ("marketing/social/relaunch", "marketing/social", deep),
    ]


def test_list_tasks_does_not_recurse_into_a_task_dir(repo: Path) -> None:
    # A `ticket.md` makes a directory a task; nothing inside it is discovered,
    # even if it happens to contain another `ticket.md`.
    outer = _task(repo, "outer")
    _write(outer / "inner" / "ticket.md", TICKET)

    refs = list_tasks(load_config(repo))

    assert [r.id_slug for r in refs] == ["outer"]


def test_underscore_dirs_skipped_at_both_levels(repo: Path) -> None:
    _task(repo, "_template")
    _task(repo, "auto/_draft")
    _task(repo, "_hidden/hidden")
    _task(repo, "auto/visible")

    refs = list_tasks(load_config(repo))

    assert [r.slug for r in refs] == ["visible"]


def test_readme_is_documentation_not_a_task(repo: Path) -> None:
    # A `README.md` documents the directory it sits in. Discovering it as a
    # task turned a directory index into a phantom ticket with no
    # owner or step, so the only ways to quiet `coga status` / `coga validate`
    # were to delete the docs or dress them up as a never-launchable draft.
    _task(repo, "cleanup/real-ticket")
    _write(repo / "tasks" / "cleanup" / "README.md", "# Cleanup\n\nIndex.\n")
    _write(repo / "tasks" / "README.md", "# Tasks\n\nTop-level index.\n")

    refs = list_tasks(load_config(repo))

    assert [r.id_slug for r in refs] == ["cleanup/real-ticket"]


def test_readme_skip_is_exact_and_does_not_hide_loose_tickets(repo: Path) -> None:
    # Only `README.md` itself is documentation — a loose `.md` whose name
    # merely starts with or contains "readme" is still a file-form ticket.
    _write(repo / "tasks" / "readme-rewrite.md", TICKET)
    _write(repo / "tasks" / "README-drafting.md", TICKET)

    with pytest.raises(FileFormTaskError) as exc:
        list_tasks(load_config(repo))

    assert exc.value.paths == ["README-drafting.md", "readme-rewrite.md"]


def test_task_dirs_are_not_recursed_into(repo: Path) -> None:
    parent = _task(repo, "parent-task")
    inner = parent / "inner-task"
    inner.mkdir()
    _write(inner / "ticket.md", TICKET)

    refs = list_tasks(load_config(repo))

    assert [r.slug for r in refs] == ["parent-task"]


def test_plain_dir_without_tasks_is_ignored(repo: Path) -> None:
    # A sub-directory holding only non-task files (no `ticket.md`, no loose
    # `.md`) is recursed into and contributes nothing.
    (repo / "tasks" / "notes").mkdir(parents=True)
    _write(repo / "tasks" / "notes" / "scratch.txt", "not a ticket\n")
    _task(repo, "real-task")

    refs = list_tasks(load_config(repo))

    assert [r.slug for r in refs] == ["real-task"]


def test_task_ref_is_always_a_directory(repo: Path) -> None:
    task = _task(repo, "real-task")

    (ref,) = list_tasks(load_config(repo))

    assert ref.path == task
    assert ref.task_dir == task
    assert ref.ticket_path == task / "ticket.md"
    assert not hasattr(ref, "file_form")


def test_loose_md_ticket_refuses_discovery_listing_every_path(repo: Path) -> None:
    _task(repo, "real-task")
    _write(repo / "tasks" / "quick-note.md", TICKET)
    _write(repo / "tasks" / "team" / "nested-note.md", TICKET)
    # Markdown attachments of a task and parked trees are not tickets.
    _write(repo / "tasks" / "real-task" / "notes.md", "# notes\n")
    _write(repo / "tasks" / "_v2" / "parked.md", TICKET)

    with pytest.raises(FileFormTaskError) as exc:
        list_tasks(load_config(repo))

    assert isinstance(exc.value, TaskLayoutError)
    assert exc.value.paths == ["quick-note.md", "team/nested-note.md"]
    message = str(exc.value)
    assert "quick-note.md" in message and "team/nested-note.md" in message
    assert MIGRATE_COMMAND in message


def test_resolve_task_refuses_a_tree_with_a_loose_ticket(repo: Path) -> None:
    _task(repo, "real-task")
    _write(repo / "tasks" / "quick-note.md", TICKET)

    with pytest.raises(FileFormTaskError):
        resolve_task(load_config(repo), "real-task")


def test_file_form_refusal_on_a_ticket_branch_names_the_branch_recovery() -> None:
    message = str(FileFormTaskError(["a.md"], branch="coga/fix-thing"))

    assert "coga/fix-thing" in message
    assert "git rebase" in message
    assert MIGRATE_COMMAND not in message


@pytest.mark.parametrize(
    ("paths", "include_parked", "expected"),
    [
        (["a.md", "b/ticket.md", "README.md", "g/README.md"], False, ["a.md"]),
        # Markdown attachments inside a task directory, at any depth.
        (["t/ticket.md", "t/notes.md", "t/sub/deep.md"], False, []),
        # `_`-prefixed components are skipped unless parked trees are included;
        # `_`-prefixed files are never tickets.
        (["_v2/x.md", "_v2/g/y.md", "_v2/t/ticket.md", "_v2/t/a.md"], False, []),
        (["_v2/x.md", "_v2/g/y.md", "_v2/t/ticket.md", "_v2/t/a.md"], True,
         ["_v2/g/y.md", "_v2/x.md"]),
        (["_draft.md", "g/_x.md"], True, []),
        (["notes.txt", "g/ticket.md"], False, []),
    ],
)
def test_loose_ticket_paths_classifies(
    paths: list[str], include_parked: bool, expected: list[str],
) -> None:
    assert loose_ticket_paths(paths, include_parked=include_parked) == expected


def test_same_leaf_name_in_different_directories_coexists(repo: Path) -> None:
    marketing = _task(repo, "marketing/digest")
    eng = _task(repo, "eng/digest")

    refs = list_tasks(load_config(repo))

    assert [(r.id_slug, r.path) for r in refs] == [
        ("eng/digest", eng),
        ("marketing/digest", marketing),
    ]


def test_top_level_and_nested_leaf_can_share_a_name(repo: Path) -> None:
    top = _task(repo, "digest")
    nested = _task(repo, "marketing/digest")

    refs = {r.id_slug: r.path for r in list_tasks(load_config(repo))}

    assert refs == {"digest": top, "marketing/digest": nested}


def test_resolve_task_finds_nested_task_by_qualified_slug_and_prefix(repo: Path) -> None:
    nested = _task(repo, "marketing/digest-sweep")
    _task(repo, "fix-retry-logic")
    cfg = load_config(repo)

    assert resolve_task(cfg, "marketing/digest-sweep").path == nested
    assert resolve_task(cfg, "marketing/dig").path == nested


def test_resolve_task_rejects_bare_leaf_of_nested_task(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")
    cfg = load_config(repo)

    with pytest.raises(TaskNotFoundError, match="No task matches"):
        resolve_task(cfg, "digest-sweep")


def test_resolve_task_prefix_ambiguity_spans_top_level_and_directory(repo: Path) -> None:
    # Both id_slugs start with "auto": a top-level task and a task directory.
    _task(repo, "auto-pilot")
    _task(repo, "auto/sweep")
    cfg = load_config(repo)

    with pytest.raises(TaskNotFoundError, match="Ambiguous"):
        resolve_task(cfg, "auto")
