from __future__ import annotations

import os
from pathlib import Path
from typing import IO, Any

import pytest
from conftest import windows_skip

from coga.config import load_config
from coga.inbound_refs import (
    InboundHit,
    InboundScan,
    classify_line,
    find_live_references,
    format_warning,
)
from coga.tasks import TaskRef


TASK = "coga/tasks/foo"


# --- classifier ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "referrer"),
    [
        ("See coga/tasks/foo/ticket.md.", "README.md"),
        ("Bare path coga/tasks/foo", "README.md"),
        ("[x](coga/tasks/foo/ticket.md#design)", "README.md"),
        ("[x](./coga/tasks/foo/ticket.md)", "README.md"),
        ("[x](tasks/foo/ticket.md)", "coga/context.md"),
        ("[x](../tasks/foo/ticket.md)", "coga/workflows/code.md"),
        ("[x](../../coga/tasks/foo/ticket.md#dev)", "docs/guide/x.md"),
        ("[spec](coga/tasks/foo/spec.md)", "README.md"),
        ("`coga/tasks/foo/`", "README.md"),
        ("https://github.com/o/r/blob/main/coga/tasks/foo/ticket.md", "README.md"),
        ("https://github.com/o/r/tree/main/coga/tasks/foo", "README.md"),
        ("https://github.com/o/r/blob/release/next/coga/tasks/foo/ticket.md", "README.md"),
        ("https://host/o/r/blob/main/coga/tasks/foo/ticket.md?plain=1#L3", "README.md"),
    ],
)
def test_live_references(line: str, referrer: str) -> None:
    assert classify_line(line, referrer, TASK)


@pytest.mark.parametrize(
    ("line", "referrer"),
    [
        # An existing commit permalink is already safe.
        ("https://github.com/o/r/blob/2120cf2/coga/tasks/foo/ticket.md", "README.md"),
        (
            "https://github.com/o/r/blob/2120cf207ba4b27557db10ed2370ec6ece4b8bdc/"
            "coga/tasks/foo/ticket.md",
            "README.md",
        ),
        # A longer slug that shares the prefix.
        ("coga/tasks/foo-v2/ticket.md", "README.md"),
        ("coga/tasks/foo.bak", "README.md"),
        ("https://github.com/o/r/blob/main/coga/tasks/foo-v2/ticket.md", "README.md"),
        # The same path inside a test fixture.
        ("tests/fixtures/seeded-repo/coga/tasks/foo/ticket.md", "tests/test_x.py"),
        # Short leaf collisions.
        ("the foo step", "README.md"),
        ("coga/recurring/foo/ticket.md", "README.md"),
        ("[x](../recurring/foo/ticket.md)", "coga/context.md"),
        ("/foo", "README.md"),
        # A URL with no blob/tree path.
        ("https://example.com/coga/tasks/foo", "README.md"),
    ],
)
def test_not_references(line: str, referrer: str) -> None:
    assert not classify_line(line, referrer, TASK)


def test_nested_task_matches_its_qualified_path() -> None:
    task = "coga/tasks/marketing/relaunch"
    assert classify_line("[x](coga/tasks/marketing/relaunch/ticket.md)", "README.md", task)
    assert not classify_line("coga/tasks/relaunch/ticket.md", "README.md", task)


# --- scan ---------------------------------------------------------------------


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    coga = tmp_path / "coga"
    (coga / "tasks" / "foo").mkdir(parents=True)
    (coga / "tasks" / "foo" / "ticket.md").write_text("---\n---\n", encoding="utf-8")
    (coga / "coga.toml").write_text("version = 1\n", encoding="utf-8")
    (coga / "coga.local.toml").write_text('user = "marc"\n', encoding="utf-8")
    return tmp_path


def _scan(checkout: Path, slug: str = "foo", directory: str | None = None) -> InboundScan:
    cfg = load_config(checkout / "coga")
    tasks = checkout / "coga" / "tasks"
    path = tasks / directory / slug if directory else tasks / slug
    return find_live_references(cfg, TaskRef(slug=slug, path=path, directory=directory))


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def test_scan_reports_each_live_line(checkout: Path) -> None:
    _write(checkout / "README.md", "intro\nSee [foo](coga/tasks/foo/ticket.md).\n")
    _write(checkout / "docs" / "a.md", "the foo step\n")

    scan = _scan(checkout)

    assert scan.target == TASK
    assert scan.skipped is None
    assert scan.hits == (InboundHit("README.md", 2, "See [foo](coga/tasks/foo/ticket.md)."),)


def test_scan_without_references_is_empty(checkout: Path) -> None:
    _write(checkout / "README.md", "nothing here\n")

    assert _scan(checkout) == InboundScan(target=TASK)


def test_scan_skips_tasks_root_log_dot_dirs_and_binaries(checkout: Path) -> None:
    line = "coga/tasks/foo/ticket.md\n"
    _write(checkout / "coga" / "tasks" / "other" / "ticket.md", line)
    _write(checkout / "coga" / "tasks" / "foo" / "ticket.md", line)
    _write(checkout / "coga" / "log.md", line)
    _write(checkout / "coga" / "log" / "s.log", line)
    _write(checkout / ".venv" / "x.md", line)
    (checkout / "blob.bin").write_bytes(b"\0" + line.encode())
    (checkout / "late-nul.bin").write_bytes(line.encode() + b"x\n" * 5000 + b"\0")

    assert _scan(checkout).hits == ()


@windows_skip("POSIX named pipes created by os.mkfifo")
def test_scan_never_opens_a_fifo(checkout: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pipe = checkout / "pipe"
    os.mkfifo(pipe)
    _write(checkout / "README.md", "coga/tasks/foo\n")
    original = Path.open

    def guarded_open(path: Path, *args: Any, **kwargs: Any) -> IO[Any]:
        if path == pipe:
            pytest.fail("opening the pipe would hang until a writer connects")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    assert _scan(checkout).hits == (InboundHit("README.md", 1, TASK),)


def test_scan_skips_a_recurring_period_task_without_walking(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(checkout / "README.md", "coga/tasks/recurring/dream/ticket.md\n")
    monkeypatch.setattr(
        "coga.inbound_refs.find_checkout_root", lambda *_a: pytest.fail("scanned")
    )

    assert _scan(checkout, "dream", "recurring") == InboundScan()


def test_scan_reports_a_nested_task(checkout: Path) -> None:
    _write(checkout / "README.md", "[x](coga/tasks/marketing/relaunch/ticket.md)\n")

    scan = _scan(checkout, "relaunch", "marketing")

    assert [hit.path for hit in scan.hits] == ["README.md"]


def test_scan_failure_becomes_a_skip_reason(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(checkout / "README.md", "coga/tasks/foo\n")

    def boom(self: Path, *args: Any, **kwargs: Any) -> IO[Any]:
        raise PermissionError(13, "Permission denied", str(self))

    cfg = load_config(checkout / "coga")
    ref = TaskRef(slug="foo", path=checkout / "coga" / "tasks" / "foo")
    monkeypatch.setattr(Path, "open", boom)

    scan = find_live_references(cfg, ref)

    assert scan.hits == ()
    assert scan.skipped is not None and "Permission denied" in scan.skipped


# --- format -------------------------------------------------------------------


def test_format_warning_lists_hits_and_remedy() -> None:
    scan = InboundScan(target=TASK, hits=(InboundHit("README.md", 2, "See it."),))

    text = format_warning("delete", scan)

    assert text is not None
    lines = text.splitlines()
    assert lines[0] == f"delete: 1 live link to {TASK} remains:"
    assert lines[1] == "  README.md:2: See it."
    assert "coga/tickets/discovery" in lines[2]


def test_format_warning_is_silent_without_hits() -> None:
    assert format_warning("delete", InboundScan(target=TASK)) is None


def test_format_warning_renders_a_skip_line() -> None:
    assert (
        format_warning("Retire", InboundScan(skipped="boom"))
        == "Retire: reference check skipped (boom)"
    )
