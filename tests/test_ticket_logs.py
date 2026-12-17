"""Ticket logs across `coga delete`: history is retired, never left behind."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from coga.cli import app
from test_logfile import repo  # noqa: F401  (fixture)


def _ticket(path: Path, title: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "ticket.md").write_text(
        f"---\ntitle: {title}\nstatus: done\nowner: marc\n---\n\n## Description\n\nx\n\n"
        "<!-- coga:blackboard -->\n", encoding="utf-8", newline="\n",
    )


def test_delete_retires_ticket_logs_to_the_retired_log_tree(
    repo: Path,  # noqa: F811
) -> None:
    source = repo / "tasks" / "nightly"
    _ticket(source, "Nightly")
    _ticket(source / "child", "Child")
    (source / "events.log").write_text("2026-06-01 10:00 v1 [nightly] [human:marc] created\n")
    (source / "child" / "events.log").write_text(
        "2026-06-01 10:00 v1 [nightly/child] [human:marc] created\n")
    (source / "notes").mkdir()
    (source / "notes" / "events.log").write_text("an ordinary attachment\n")

    result = CliRunner().invoke(app, ["delete", "nightly"])

    assert result.exit_code == 0, result.output
    assert not source.exists()
    retired = (repo / "log" / "retired" / "nightly.log").read_text()
    assert retired.startswith("2026-06-01 10:00 v1 [nightly] [human:marc] created\n")
    assert "an ordinary attachment" not in retired
    assert (repo / "log" / "retired" / "nightly" / "child.log").read_text() == (
        "2026-06-01 10:00 v1 [nightly/child] [human:marc] created\n"
    )
    assert not (repo / "log" / "retired" / "nightly" / "notes.log").exists()
