"""`coga status` directory filtering.

Tasks are directories with `ticket.md` anywhere under `tasks/`, and the filter
narrows the listing to a directory sub-tree
(nested tasks included), to a single directory level (`--no-recurse`), and
fails loud on an unknown directory.
"""

from __future__ import annotations

from report_helpers import report_cli

from pathlib import Path
from textwrap import dedent

import pytest
from typer.testing import CliRunner

from coga.cli import app
from coga.config import load_config
from coga.tasks import (
    UnknownDirectoryError,
    filter_tasks_under,
    list_task_dirs,
    list_tasks,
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
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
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
    monkeypatch.chdir(company)
    return company


def _task(company: Path, rel: str) -> Path:
    task_dir = company / "tasks" / rel
    task_dir.mkdir(parents=True)
    _write(task_dir / "ticket.md", TICKET)
    return task_dir


# --- list_task_dirs --------------------------------------------------------


def test_list_task_dirs_returns_non_task_dirs_at_any_depth(repo: Path) -> None:
    _task(repo, "fix-retry-logic")  # top-level task, not a directory to filter
    _task(repo, "marketing/digest-sweep")
    _task(repo, "marketing/social/relaunch")
    _task(repo, "ops/rotate-keys")

    assert list_task_dirs(load_config(repo)) == [
        "marketing",
        "marketing/social",
        "ops",
    ]


def test_list_task_dirs_includes_empty_dir(repo: Path) -> None:
    # A directory exists because `mkdir` made it, even before it holds a task.
    (repo / "tasks" / "marketing").mkdir(parents=True)

    assert list_task_dirs(load_config(repo)) == ["marketing"]


# --- filter_tasks_under ----------------------------------------------------


def test_filter_keeps_whole_subtree(repo: Path) -> None:
    _task(repo, "fix-retry-logic")
    _task(repo, "marketing/digest-sweep")
    _task(repo, "marketing/social/relaunch")
    _task(repo, "ops/rotate-keys")
    cfg = load_config(repo)

    refs = filter_tasks_under(list_tasks(cfg), "marketing", cfg)

    # The nested task under marketing/social is included.
    assert [r.id_slug for r in refs] == [
        "marketing/digest-sweep",
        "marketing/social/relaunch",
    ]


def test_filter_by_nested_directory(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")
    _task(repo, "marketing/social/relaunch")
    cfg = load_config(repo)

    refs = filter_tasks_under(list_tasks(cfg), "marketing/social", cfg)

    assert [r.id_slug for r in refs] == ["marketing/social/relaunch"]


def test_filter_no_recurse_top_level_keeps_only_top_level(repo: Path) -> None:
    _task(repo, "fix-retry-logic")
    _task(repo, "ship-it")
    _task(repo, "marketing/digest-sweep")
    cfg = load_config(repo)

    refs = filter_tasks_under(list_tasks(cfg), None, cfg, recurse=False)

    assert [r.id_slug for r in refs] == ["fix-retry-logic", "ship-it"]


def test_filter_no_recurse_directory_keeps_only_direct_children(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")
    _task(repo, "marketing/social/relaunch")
    cfg = load_config(repo)

    refs = filter_tasks_under(list_tasks(cfg), "marketing", cfg, recurse=False)

    # The nested task under marketing/social is excluded.
    assert [r.id_slug for r in refs] == ["marketing/digest-sweep"]


def test_filter_by_empty_known_dir_is_not_an_error(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")
    (repo / "tasks" / "ops").mkdir(parents=True)  # known but empty directory
    cfg = load_config(repo)

    assert filter_tasks_under(list_tasks(cfg), "ops", cfg) == []


def test_filter_unknown_directory_raises_with_available(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")
    _task(repo, "ops/rotate-keys")
    cfg = load_config(repo)

    with pytest.raises(UnknownDirectoryError) as exc:
        filter_tasks_under(list_tasks(cfg), "sales", cfg)

    assert exc.value.available == ["marketing", "ops"]
    assert "marketing" in str(exc.value)
    assert "ops" in str(exc.value)


def test_filter_none_returns_everything_unchanged(repo: Path) -> None:
    _task(repo, "fix-retry-logic")
    _task(repo, "marketing/digest-sweep")
    cfg = load_config(repo)

    refs = list_tasks(cfg)
    assert filter_tasks_under(refs, None, cfg) == refs


# --- end-to-end via the CLI ------------------------------------------------


def test_status_directory_filter_lists_subtree(repo: Path) -> None:
    _task(repo, "fix-retry-logic")
    _task(repo, "marketing/digest-sweep")
    _task(repo, "marketing/social/relaunch")

    result = report_cli(["status", "marketing"])

    assert result.exit_code == 0
    assert "digest-sweep" in result.stdout
    assert "marketing/social/relaunch" in result.stdout
    assert "fix-retry-logic" not in result.stdout


def test_status_no_recurse_lists_only_top_level(repo: Path) -> None:
    _task(repo, "fix-retry-logic")
    _task(repo, "marketing/digest-sweep")

    result = report_cli(["status", "--no-recurse"])

    assert result.exit_code == 0
    assert "fix-retry-logic" in result.stdout
    assert "digest-sweep" not in result.stdout


def test_status_directory_no_recurse_excludes_nested(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")
    _task(repo, "marketing/social/relaunch")

    result = report_cli(["status", "marketing", "--no-recurse"])

    assert result.exit_code == 0
    assert "digest-sweep" in result.stdout
    assert "marketing/social/relaunch" not in result.stdout


def test_status_unknown_directory_fails_loud(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")

    result = report_cli(["status", "sales"])

    assert result.exit_code == 2
    assert "Unknown directory 'sales'" in result.output
    assert "marketing" in result.output


# --- status --dirs ---------------------------------------------------------


def test_status_dirs_lists_all_directories_not_tasks(repo: Path) -> None:
    _task(repo, "fix-retry-logic")  # a task, not a directory — must not appear
    _task(repo, "marketing/digest-sweep")
    _task(repo, "marketing/social/relaunch")
    _task(repo, "ops/rotate-keys")

    result = report_cli(["status", "--dirs"])

    assert result.exit_code == 0
    lines = result.stdout.split()
    assert lines == ["marketing", "marketing/social", "ops"]
    assert "fix-retry-logic" not in result.stdout


def test_status_dirs_no_recurse_keeps_only_top_level(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")
    _task(repo, "marketing/social/relaunch")
    _task(repo, "ops/rotate-keys")

    result = report_cli(["status", "--dirs", "--no-recurse"])

    assert result.exit_code == 0
    lines = result.stdout.split()
    assert lines == ["marketing", "ops"]


def test_status_dirs_under_directory_excludes_the_query_itself(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")
    _task(repo, "marketing/social/relaunch")
    _task(repo, "marketing/social/paid/promo")

    result = report_cli(["status", "marketing", "--dirs"])

    assert result.exit_code == 0
    lines = result.stdout.split()
    assert lines == ["marketing/social", "marketing/social/paid"]
    assert "marketing\n" not in result.stdout


def test_status_dirs_under_directory_no_recurse_is_immediate_level(repo: Path) -> None:
    _task(repo, "marketing/social/relaunch")
    _task(repo, "marketing/social/paid/promo")

    result = report_cli(["status", "marketing", "--dirs", "--no-recurse"])

    assert result.exit_code == 0
    lines = result.stdout.split()
    assert lines == ["marketing/social"]


def test_status_dirs_unknown_directory_fails_loud(repo: Path) -> None:
    _task(repo, "marketing/digest-sweep")

    result = report_cli(["status", "sales", "--dirs"])

    assert result.exit_code == 2
    assert "Unknown directory 'sales'" in result.output


def test_status_dirs_empty_prints_note(repo: Path) -> None:
    _task(repo, "fix-retry-logic")  # only top-level tasks, no plain directories

    result = report_cli(["status", "--dirs"])

    assert result.exit_code == 0
    assert "no directories" in result.stdout


# --- --order-by created ----------------------------------------------------


def test_status_order_by_created_lists_oldest_first(repo: Path) -> None:
    """`created` shows the exact order the megalaunch drain services tickets."""
    from coga.paths import log_path

    _task(repo, "alpha")
    _task(repo, "beta")
    # beta's create line is older, so it sorts first despite slug order.
    log_path(load_config(repo)).write_text(
        "2026-06-02 10:00 [alpha] [human:marc] created\n"
        "2026-06-01 10:00 [beta] [human:marc] created\n",
        encoding="utf-8", newline="\n",
    )

    result = report_cli(["status", "--order-by", "created"])

    assert result.exit_code == 0, result.output
    assert result.output.index("beta") < result.output.index("alpha")


def test_status_order_by_created_reverse_lists_newest_first(repo: Path) -> None:
    from coga.paths import log_path

    _task(repo, "alpha")
    _task(repo, "beta")
    log_path(load_config(repo)).write_text(
        "2026-06-02 10:00 [alpha] [human:marc] created\n"
        "2026-06-01 10:00 [beta] [human:marc] created\n",
        encoding="utf-8", newline="\n",
    )

    result = report_cli(["status", "--order-by", "created", "--reverse"])

    assert result.exit_code == 0, result.output
    assert result.output.index("alpha") < result.output.index("beta")


def _dated_task(company: Path, rel: str, created: str) -> None:
    task_dir = company / "tasks" / rel
    task_dir.mkdir(parents=True)
    _write(
        task_dir / "ticket.md",
        TICKET.replace("owner: marc\n", f"owner: marc\ncreated: {created}\n"),
    )


def test_status_order_by_created_follows_the_field_without_a_log(
    repo: Path,
) -> None:
    """With `coga/log.md` gone, `created:` alone orders, numbered blocks kept."""
    from coga.paths import log_path

    _dated_task(repo, "alpha", "2026-06-03 10:00")
    _dated_task(repo, "beta", "2026-06-01 10:00")
    # Numbered block anchored at its oldest member (06-02), run by number.
    _dated_task(repo, "v2/1-schema", "2026-06-04 10:00")
    _dated_task(repo, "v2/2-migrate", "2026-06-02 10:00")
    _task(repo, "undated")
    assert not log_path(load_config(repo)).exists()

    result = report_cli(["status", "--order-by", "created"])

    assert result.exit_code == 0, result.output
    out = result.output
    positions = [
        out.index(name)
        for name in ("beta", "1-schema", "2-migrate", "alpha", "undated")
    ]
    assert positions == sorted(positions)


def test_status_order_by_created_field_beats_log_lines(repo: Path) -> None:
    from coga.paths import log_path

    _dated_task(repo, "alpha", "2026-06-01 10:00")
    _task(repo, "beta")
    # The log says alpha is newer, but alpha's field wins; beta falls back.
    log_path(load_config(repo)).write_text(
        "2026-06-05 10:00 [alpha] [human:marc] created\n"
        "2026-06-02 10:00 [beta] [human:marc] created\n",
        encoding="utf-8", newline="\n",
    )

    result = report_cli(["status", "--order-by", "created"])

    assert result.exit_code == 0, result.output
    assert result.output.index("alpha") < result.output.index("beta")


# --- updated column: git fallback ------------------------------------------


def test_git_updated_by_slug_folds_paths_onto_owning_tasks() -> None:
    """Commits land on files; the `Updated` column is per task."""
    from datetime import datetime

    from coga.tasks import TaskRef
    from coga.views import _git_updated_by_slug

    refs = [
        TaskRef(slug="dir", path=Path("/x/dir"), directory=None),
        TaskRef(slug="solo", path=Path("/x/solo"), directory=None),
    ]
    old, new = datetime(2026, 6, 1), datetime(2026, 6, 9)
    fold = _git_updated_by_slug(refs, {
        "dir/ticket.md": old,
        "dir/notes.txt": new,     # a sibling attachment touches the task
        "solo/ticket.md": new,
        "gone/ticket.md": new,    # belongs to no live task — dropped
    })

    # Newest wins across a task directory's files.
    assert fold == {"dir": new, "solo": new}


def test_git_updated_ignores_a_lookalike_sibling_directory() -> None:
    """`foo-bar/` must not be folded onto the task `foo`."""
    from datetime import datetime

    from coga.tasks import TaskRef
    from coga.views import _git_updated_by_slug

    refs = [TaskRef(slug="foo", path=Path("/x/foo"), directory=None)]
    stamp = datetime(2026, 6, 9)

    fold = _git_updated_by_slug(refs, {"foo-bar/ticket.md": stamp})

    assert fold == {}


def test_status_updated_uses_only_activity_under_the_current_ref(git_repo) -> None:
    """The bug: `mv` orphans every append-only log line under the old ref.

    Log refs are path-qualified and lines are never rewritten, so a moved task
    reads as though nothing ever happened to it. Git saw the rename, so the
    column stays populated.
    """
    import subprocess

    from coga.paths import log_path

    coga_os = git_repo.coga_os
    _write(coga_os / "tasks" / "old-name" / "ticket.md", TICKET)
    log_path(load_config(coga_os)).write_text(
        "2026-06-01 10:00 [old-name] [human:marc] created\n",
        encoding="utf-8", newline="\n",
    )

    def _g(*args: str) -> None:
        subprocess.run(["git", "-C", str(git_repo.root), *args], check=True,
                       capture_output=True)

    _g("add", "-A")
    _g("commit", "-m", "add task")
    _g("mv", "coga/tasks/old-name", "coga/tasks/new-name")
    _g("commit", "-m", "rename task")

    result = report_cli(["status"])

    assert result.exit_code == 0, result.output
    line = next(l for l in result.output.splitlines() if "new-name" in l)
    # The audit log has no entry tagged `new-name`.
    assert line.rstrip().endswith("-"), line


def test_status_updated_is_blank_without_git_rather_than_crashing(repo: Path) -> None:
    """No git checkout (the `repo` fixture) degrades to the log-only column."""
    _task(repo, "alpha")

    result = report_cli(["status"])

    assert result.exit_code == 0, result.output
    assert "alpha" in result.output
