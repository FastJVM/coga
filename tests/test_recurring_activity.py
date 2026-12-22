from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from coga.config import Config
from coga.recurring_activity import check_activity


def _cfg(repo: Path, **kwargs) -> Config:
    return Config(repo_root=repo, current_user="test",
                  agents={}, slack_webhook=None, slack_enabled=False, **kwargs)


def _session_log(repo: Path) -> Path:
    path = repo / "log" / "20260901T000000Z-000000000000.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@pytest.mark.parametrize("day,inactive", [(25, False), (26, True)])
def test_recent_activity_uses_the_local_audit_log(tmp_path: Path, day: int, inactive: bool) -> None:
    _session_log(tmp_path).write_text(
        "2026-09-12 12:00 [work] [human:test] created (status=active)\n"
        "2026-09-25 12:00 [recurring/job] [system] ran\n"
        "2026-09-25 12:00 [autofix/job] [system] reported findings\n",
        encoding="utf-8",
    )
    result = check_activity(_cfg(tmp_path), date(2026, 9, day))
    assert result.last_human == date(2026, 9, 12)
    assert result.inactive is inactive
    assert result.error is None


def test_no_recorded_activity_is_inactive(tmp_path: Path) -> None:
    _session_log(tmp_path).write_text(
        "2026-09-25 12:00 [recurring/job] [system] ran\n", encoding="utf-8",
    )
    result = check_activity(_cfg(tmp_path), date(2026, 9, 25))
    assert result.last_human is None
    assert result.inactive
    assert result.inactive_since == "never"


def test_zero_idle_days_disables_the_activity_gate(tmp_path: Path) -> None:
    _session_log(tmp_path).write_text(
        "2026-09-01 12:00 [work] [human:test] created (status=active)\n", encoding="utf-8",
    )
    result = check_activity(_cfg(tmp_path, recurring_idle_days=0), date(2026, 9, 25))
    assert not result.inactive


def test_activity_only_in_a_retired_log_counts(tmp_path: Path) -> None:
    retired = tmp_path / "log" / "retired" / "team" / "work.log"
    retired.parent.mkdir(parents=True)
    retired.write_text("2026-09-24 12:00 v1 [team/work] [human:test] task done\n", encoding="utf-8")

    result = check_activity(_cfg(tmp_path), date(2026, 9, 25))

    assert result.last_human == date(2026, 9, 24)
    assert not result.inactive


def test_activity_in_a_ticket_log_or_session_log_counts(tmp_path: Path) -> None:
    ticket = tmp_path / "tasks" / "work"
    ticket.mkdir(parents=True)
    (ticket / "ticket.md").write_text("---\ntitle: W\nstatus: active\n---\n", encoding="utf-8")
    (ticket / "events.log").write_text("2026-09-20 12:00 v1 [work] [human:test] bumped\n")
    (tmp_path / "log").mkdir()
    (tmp_path / "log" / "s.log").write_text("2026-09-22 12:00 v1 [elsewhere] [human:test] x\n")

    assert check_activity(_cfg(tmp_path), date(2026, 9, 25)).last_human == date(2026, 9, 22)
