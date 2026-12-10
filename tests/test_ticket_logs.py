"""Ticket logs across recurring-promote: history is retired, never copied."""

from __future__ import annotations

from pathlib import Path

import pytest

from test_recurring import _run_promote, repo  # noqa: F401  (fixture)


def _ticket(path: Path, title: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "ticket.md").write_text(
        f"---\ntitle: {title}\nstatus: active\nowner: marc\n---\n\n## Description\n\nx\n\n"
        "<!-- coga:blackboard -->\n", encoding="utf-8", newline="\n",
    )


def test_promote_retires_ticket_logs_and_keeps_them_out_of_the_template(
    repo: Path, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    monkeypatch.chdir(repo)
    source = repo / "tasks" / "nightly"
    _ticket(source, "Nightly")
    _ticket(source / "child", "Child")
    (source / "events.log").write_text("2026-06-01 10:00 v1 [nightly] [human:marc] created\n")
    (source / "child" / "events.log").write_text(
        "2026-06-01 10:00 v1 [nightly/child] [human:marc] created\n")
    (source / "notes").mkdir()
    (source / "notes" / "events.log").write_text("an ordinary attachment\n")

    result = _run_promote(repo, ["nightly", "--schedule", "0 3 * * *"])

    assert result.returncode == 0, result.stdout + result.stderr
    dest = repo / "recurring" / "nightly"
    assert not (dest / "events.log").exists()
    assert not (dest / "child" / "events.log").exists()
    assert (dest / "child" / "ticket.md").is_file()
    assert (dest / "notes" / "events.log").read_text() == "an ordinary attachment\n"
    retired = (repo / "log" / "retired" / "nightly.log").read_text()
    assert retired.startswith("2026-06-01 10:00 v1 [nightly] [human:marc] created\n")
    assert "promoted to recurring template `recurring/nightly`" in retired
    assert (repo / "log" / "retired" / "nightly" / "child.log").is_file()
