"""`python -m coga_edge.migrate_in_progress` rewrites removed-status tickets."""

from __future__ import annotations

from conftest import ticket_log_text

from pathlib import Path
from textwrap import dedent

import pytest

from coga.config import load_config
from coga.create import create_task
from coga.ticket import Ticket
from coga.validate import run
from coga_edge import migrate_in_progress as migrate


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    company = tmp_path / "coga"
    _write(
        company / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(company / "coga.local.toml", 'user = "marc"\n')
    _write(
        company / "workflows" / "code.md",
        """
        ---
        name: code
        description: tiny.
        steps:
          - name: implement
            assignee: agent
          - name: review
            assignee: owner
        ---

        ## implement
        Write the code.

        ## review
        Review it.
        """,
    )
    monkeypatch.chdir(company)
    return company


def _legacy_task(repo: Path, title: str) -> Path:
    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title=title,
        workflow_name="code",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Do the work.",
    )
    path = Path(ref["path"]) / "ticket.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("status: active", "status: in_progress", 1)
        .replace("step: 1 (implement)", "step: 2 (review)", 1),
        encoding="utf-8",
        newline="\n",
    )
    return path


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("status: in_progress", "status: active"),
        ("status: 'in_progress'", "status: 'active'"),
        ('status: "in_progress"  # launched', 'status: "active"  # launched'),
    ],
)
def test_rewrite_status_changes_only_the_frontmatter_line(line: str, expected: str) -> None:
    text = f"---\ntitle: X\n{line}\nstep: 2 (review)\n---\n\nstatus: in_progress\n"
    assert migrate.rewrite_status(text) == (
        f"---\ntitle: X\n{expected}\nstep: 2 (review)\n---\n\nstatus: in_progress\n"
    )


def test_rewrite_status_ignores_other_statuses() -> None:
    assert migrate.rewrite_status("---\nstatus: active\n---\n") is None


def test_report_mode_lists_without_writing(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _legacy_task(repo, "Legacy")
    before = path.read_bytes()

    assert migrate.main([]) == 0

    out = capsys.readouterr().out
    assert "legacy: in_progress → active" in out
    assert "--apply" in out
    assert path.read_bytes() == before


def test_apply_rewrites_keeps_step_logs_and_validates(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _legacy_task(repo, "Legacy")
    cfg = load_config(repo)
    assert any(i.kind == "invalid-status" for i in run(cfg).issues)

    assert migrate.main(["--apply"]) == 0

    ticket = Ticket.read(path)
    assert (ticket.status, ticket.step) == ("active", "2 (review)")
    log = ticket_log_text(path.parent)
    assert "[legacy] [system] migrated (in_progress → active)" in log
    assert not any(i.kind == "invalid-status" for i in run(cfg).issues)

    assert migrate.main(["--apply"]) == 0
    assert "No `in_progress` tickets." in capsys.readouterr().out


def test_path_limits_the_run_to_one_ticket(repo: Path) -> None:
    first = _legacy_task(repo, "First")
    second = _legacy_task(repo, "Second")
    untouched = second.read_bytes()

    assert migrate.main(["--apply", "--path", str(first)]) == 0

    assert Ticket.read(first).status == "active"
    assert second.read_bytes() == untouched
    assert migrate.main(["--path", str(repo / "nope.md")]) == 2


def test_apply_preserves_crlf_and_the_rest_of_the_ticket(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _legacy_task(repo, "Legacy")
    before = path.read_bytes().replace(b"\n", b"\r\n")
    path.write_bytes(before)

    def _no_text_write(self: Path, *args: object, **kwargs: object) -> int:
        # A text-mode rewrite translates newlines on Windows (CRLF -> CRCRLF).
        raise AssertionError(f"text-mode write of {self}")

    monkeypatch.setattr(Path, "write_text", _no_text_write)

    assert migrate.main(["--apply"]) == 0

    assert path.read_bytes() == before.replace(b"status: in_progress", b"status: active", 1)
