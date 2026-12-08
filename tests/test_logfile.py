from __future__ import annotations

from datetime import datetime
from pathlib import Path
from textwrap import dedent

import pytest

from coga.config import load_config
from coga.logfile import (
    append_log,
    decode_log_message,
    first_activity,
    first_activity_map,
    iter_log_messages,
    last_activity_map,
    ref_tag_for_path,
    task_log_lines,
)
from coga.paths import log_path


def _messages(data: bytes) -> list[tuple[str | None, str | None]]:
    from coga.logfile import parse_events

    return [(event.ref, event.message) for event in parse_events(data)]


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
        default_status = "draft"
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(company / "coga.local.toml", 'user = "marc"\n')
    monkeypatch.chdir(company)
    return company


@pytest.mark.parametrize(
    ("relative", "expected"),
    [
        ("tasks/team/review", "team/review"),
        ("tasks/recurring/weekly-check", "recurring/weekly-check"),
        ("recurring/team/weekly-check", "recurring/team/weekly-check"),
    ],
)
def test_path_derived_tags_match_nested_task_history(
    repo: Path, relative: str, expected: str,
) -> None:
    cfg = load_config(repo)
    tag = ref_tag_for_path(cfg, repo / relative)

    assert tag == expected
    if relative.startswith("tasks/"):
        _ticket(repo, expected)
        append_log(cfg, tag, "git", "sync failed: offline")
        assert len(task_log_lines(cfg, expected)) == 1
    else:
        # A recurring template has no ticket directory: its events go to the
        # session log, which `coga show` does not read.
        line = append_log(cfg, tag, "git", "sync failed: offline")
        assert logfile.session_log_files(cfg)[0].read_bytes() == line


def test_first_activity_is_earliest_line_even_when_log_is_unsorted(
    repo: Path,
) -> None:
    """`merge=union` can leave the log unsorted; the minimum timestamp wins."""
    cfg = load_config(repo)
    log_path(cfg).write_text(
        "2026-06-05 09:00 [alpha] [human:marc] bumped\n"
        "2026-06-01 10:00 [alpha] [human:marc] created\n"
        "not a log line\n"
        "2026-06-03 11:00 [beta] [human:marc] created\n",
        encoding="utf-8", newline="\n",
    )

    created = first_activity_map(cfg)

    assert created["alpha"] == datetime(2026, 6, 1, 10, 0)
    assert created["beta"] == datetime(2026, 6, 3, 11, 0)
    assert first_activity(cfg, "alpha") == datetime(2026, 6, 1, 10, 0)


def test_first_activity_missing_log_returns_none(repo: Path) -> None:
    cfg = load_config(repo)

    assert first_activity_map(cfg) == {}
    assert first_activity(cfg, "alpha") is None


# A sync failure carrying complete Git stderr, as `mark.py` logs it.
_GIT_STDERR = (
    "sync failed: git push failed:\n"
    "To github.com:org/repo.git\r\n"
    " ! [rejected]        main -> main (fetch first)\r"
    "hint: see C:\\new\\repo and a literal \\n here"
)


def test_append_log_writes_one_physical_line_for_multiline_messages(
    repo: Path,
) -> None:
    """LF, CRLF, bare CR, and literal backslashes all stay on one line."""
    cfg = load_config(repo)
    directory = _ticket(repo, "alpha")

    written = append_log(cfg, "alpha", "git", _GIT_STDERR)

    data = (directory / "events.log").read_bytes()
    assert data == written
    assert data.count(b"\n") == 1 and data.endswith(b"\n")
    assert b"\r" not in data
    assert written.decode("utf-8").rstrip("\n").endswith(
        "sync failed: git push failed:\\nTo github.com:org/repo.git\\r\\n"
        " ! [rejected]        main -> main (fetch first)\\r"
        "hint: see C:\\\\new\\\\repo and a literal \\\\n here"
    )
    assert _messages(data) == [("alpha", _GIT_STDERR)]
    assert task_log_lines(cfg, "alpha") == [written.decode("utf-8").rstrip("\n")]


def test_decode_log_message_passes_other_backslash_sequences_through() -> None:
    assert decode_log_message(r'{"q":"say \"hi\"","t":"\t"}') == (
        r'{"q":"say \"hi\"","t":"\t"}'
    )


def test_append_log_keeps_other_line_breaking_characters_in_one_event(
    repo: Path,
) -> None:
    """Out-of-scope controls pass through, and readers split on LF only."""
    cfg = load_config(repo)
    message = "tab\tform\x0cfeed\x0bvt\u2028sep\x1b[31mred"
    directory = _ticket(repo, "alpha")

    append_log(cfg, "alpha", "system", message)

    assert _messages((directory / "events.log").read_bytes()) == [("alpha", message)]
    assert len(task_log_lines(cfg, "alpha")) == 1


def test_readers_tolerate_legacy_continuation_lines(repo: Path) -> None:
    """Pre-encoding events left untagged continuation lines; skip, never crash."""
    cfg = load_config(repo)
    log_path(cfg).write_text(
        "2026-06-01 10:00 [alpha] [git] sync failed: git push failed:\n"
        "[alpha] To github.com:org/repo.git\n"
        " ! [rejected]        main -> main (fetch first)\n"
        "2026-06-02 10:00 [beta] [human:marc] created\n"
        "hint: stray continuation of beta\n"
        "2026-06-03 10:00 [alpha] [human:marc] bumped\n",
        encoding="utf-8", newline="\n",
    )

    assert list(iter_log_messages(cfg)) == [
        ("alpha", "sync failed: git push failed:"),
        ("beta", "created"),
        ("alpha", "bumped"),
    ]
    assert last_activity_map(cfg) == {
        "alpha": datetime(2026, 6, 3, 10, 0),
        "beta": datetime(2026, 6, 2, 10, 0),
    }
    assert first_activity(cfg, "alpha") == datetime(2026, 6, 1, 10, 0)
    # `coga show` keeps each legacy continuation with the event it follows.
    assert task_log_lines(cfg, "alpha") == [
        "2026-06-01 10:00 [alpha] [git] sync failed: git push failed:",
        "[alpha] To github.com:org/repo.git",
        " ! [rejected]        main -> main (fetch first)",
        "2026-06-03 10:00 [alpha] [human:marc] bumped",
    ]
    assert task_log_lines(cfg, "beta") == [
        "2026-06-02 10:00 [beta] [human:marc] created",
        "hint: stray continuation of beta",
    ]


def test_version_marker_preserves_legacy_text_and_distinguishes_new_events(repo: Path) -> None:
    cfg = load_config(repo)
    message = r'v1 C:\temp\file literal \n and \\ and \r'
    legacy = f"2026-06-01 10:00 [alpha] [system] {message}\n"
    log_path(cfg).write_text(legacy, encoding="utf-8", newline="\n")
    directory = _ticket(repo, "alpha")
    written = append_log(cfg, "alpha", "system", message)
    assert b" v1 [alpha] [system] " in written
    assert log_path(cfg).read_bytes() == legacy.encode()  # frozen
    assert list(iter_log_messages(cfg)) == [("alpha", message)]
    assert _messages((directory / "events.log").read_bytes()) == [("alpha", message)]
    assert first_activity(cfg, "alpha") == datetime(2026, 6, 1, 10, 0)
    assert last_activity_map(cfg)["alpha"] == datetime.strptime(
        written.decode()[:16], "%Y-%m-%d %H:%M"
    )
    assert task_log_lines(cfg, "alpha") == [legacy.rstrip("\n"), written.decode().rstrip("\n")]


# --- per-ticket logs ----------------------------------------------------------

from coga import logfile  # noqa: E402
from coga.delete_task import DeleteTaskError, run_delete_task  # noqa: E402
from coga.paths import retired_log_path, tasks_dir  # noqa: E402
from coga.tasks import resolve_task  # noqa: E402


def _ticket(repo: Path, slug: str) -> Path:
    directory = repo / "tasks" / slug
    _write(directory / "ticket.md", "---\ntitle: T\nstatus: draft\n---\n\nBody\n")
    return directory


def test_append_log_routes_a_live_ticket_to_its_own_log(repo: Path) -> None:
    cfg = load_config(repo)
    directory = _ticket(repo, "team/alpha")

    line = append_log(cfg, "team/alpha", "system", "created")
    shared = append_log(cfg, "system", "system", "no ticket")

    assert (directory / "events.log").read_bytes() == line
    assert logfile.session_log_files(cfg)[0].read_bytes() == shared
    assert not log_path(cfg).exists()


def test_append_log_falls_back_for_paths_outside_or_through_links(repo: Path) -> None:
    cfg = load_config(repo)
    real = _ticket(repo, "real")
    (repo / "tasks" / "linked").symlink_to(real, target_is_directory=True)

    for ref in ("linked", "../tasks/real", "", "missing"):
        append_log(cfg, ref, "system", "x")

    assert not (real / "events.log").exists()
    assert len(logfile.session_log_files(cfg)[0].read_text().splitlines()) == 4


def test_append_log_refuses_a_symlinked_ticket_log(repo: Path, tmp_path: Path) -> None:
    cfg = load_config(repo)
    directory = _ticket(repo, "alpha")
    outside = tmp_path / "outside.log"
    outside.write_text("")
    (directory / "events.log").symlink_to(outside)

    with pytest.raises(OSError, match="link"):
        append_log(cfg, "alpha", "system", "x")
    assert outside.read_text() == ""


def test_append_never_fuses_onto_an_unterminated_record(repo: Path) -> None:
    cfg = load_config(repo)
    directory = _ticket(repo, "alpha")
    (directory / "events.log").write_bytes(b"2026-06-01 10:00 v1 [alpha] [system] cut")

    line = append_log(cfg, "alpha", "system", "next")

    data = (directory / "events.log").read_bytes()
    assert data == b"2026-06-01 10:00 v1 [alpha] [system] cut\n" + line


def test_append_session_log_ignores_a_live_ticket_with_the_same_ref(repo: Path) -> None:
    cfg = load_config(repo)
    directory = _ticket(repo, "recurring/daily")

    line = logfile.append_session_log(cfg, "recurring/daily", "system:recurring", "run 2026-06-01 ok")

    assert not (directory / "events.log").exists()
    assert logfile.session_log_files(cfg)[0].read_bytes() == line


def test_delete_retires_every_ticket_log_in_the_tree(repo: Path) -> None:
    cfg = load_config(repo)
    parent = _ticket(repo, "recurring/daily")
    _ticket(repo, "recurring/daily/child")
    (parent / "notes").mkdir()
    (parent / "notes" / "events.log").write_text("attachment, not a log\n")
    first = append_log(cfg, "recurring/daily", "system", "one")
    child = append_log(cfg, "recurring/daily/child", "system", "two")
    retired = retired_log_path(cfg, "recurring/daily")
    retired.parent.mkdir(parents=True)
    retired.write_bytes(b"2026-01-01 00:00 v1 [recurring/daily] [system] earlier run")

    run_delete_task(cfg, resolve_task(cfg, "recurring/daily"))

    assert not parent.exists()
    assert retired.read_bytes() == (
        b"2026-01-01 00:00 v1 [recurring/daily] [system] earlier run\n" + first
    )
    assert retired_log_path(cfg, "recurring/daily/child").read_bytes() == child


def test_failed_retirement_is_resumable_without_duplicates(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_config(repo)
    _ticket(repo, "a")
    _ticket(repo, "a/b")
    a = append_log(cfg, "a", "system", "a1")
    b = append_log(cfg, "a/b", "system", "b1")
    archive = retired_log_path(cfg, "a")
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b"old\n")
    real_unlink = Path.unlink
    calls = {"n": 0}

    def flaky_unlink(self: Path, *args, **kwargs):  # first source: fail after append
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("injected")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", flaky_unlink)
    with pytest.raises(DeleteTaskError, match="injected"):
        run_delete_task(cfg, resolve_task(cfg, "a"))
    monkeypatch.setattr(Path, "unlink", real_unlink)

    assert (repo / "tasks" / "a" / "ticket.md").is_file()
    assert (repo / "tasks" / "a" / "events.log").read_bytes() == a
    run_delete_task(cfg, resolve_task(cfg, "a"))

    assert archive.read_bytes() == b"old\n" + a
    assert retired_log_path(cfg, "a/b").read_bytes() == b


def test_failed_second_retirement_keeps_the_first_moved(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_config(repo)
    _ticket(repo, "a")
    _ticket(repo, "a/b")
    a = append_log(cfg, "a", "system", "a1")
    b = append_log(cfg, "a/b", "system", "b1")
    blocked = retired_log_path(cfg, "a/b")
    blocked.mkdir(parents=True)  # a directory where the archive must go

    with pytest.raises(DeleteTaskError):
        run_delete_task(cfg, resolve_task(cfg, "a"))

    assert retired_log_path(cfg, "a").read_bytes() == a
    assert not (repo / "tasks" / "a" / "events.log").exists()
    assert (repo / "tasks" / "a" / "b" / "events.log").read_bytes() == b
    blocked.rmdir()
    run_delete_task(cfg, resolve_task(cfg, "a"))
    assert retired_log_path(cfg, "a").read_bytes() == a
    assert blocked.read_bytes() == b


def test_retirement_refuses_a_linked_destination(repo: Path, tmp_path: Path) -> None:
    cfg = load_config(repo)
    _ticket(repo, "a")
    append_log(cfg, "a", "system", "a1")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (repo / "log").mkdir()
    (repo / "log" / "retired").symlink_to(elsewhere, target_is_directory=True)

    with pytest.raises(DeleteTaskError, match="link"):
        run_delete_task(cfg, resolve_task(cfg, "a"))
    assert (repo / "tasks" / "a" / "events.log").is_file()
    assert list(elsewhere.iterdir()) == []


def test_collation_never_fuses_files_and_keeps_the_latest_time(repo: Path) -> None:
    cfg = load_config(repo)
    directory = _ticket(repo, "alpha")
    log_path(cfg).write_text("2026-06-09 10:00 v1 [alpha] [system] shared newest")
    (directory / "events.log").write_text(
        "2026-06-01 10:00 v1 [alpha] [system] live old\n", encoding="utf-8",
    )
    retired = retired_log_path(cfg, "gone")
    retired.parent.mkdir(parents=True)
    retired.write_text("2026-06-05 10:00 v1 [gone] [system] retired only")
    session = repo / "log" / "s1.log"
    session.write_text("2026-06-06 10:00 v1 [alpha] [system] from a session\n")

    activity = last_activity_map(cfg)

    assert activity["alpha"] == datetime(2026, 6, 9, 10, 0)
    assert activity["gone"] == datetime(2026, 6, 5, 10, 0)
    assert logfile.log_files(cfg) == [log_path(cfg), session, retired, directory / "events.log"]


def test_a_stray_events_log_without_a_ticket_contributes_nothing(repo: Path) -> None:
    cfg = load_config(repo)
    directory = _ticket(repo, "alpha")
    (directory / "fixtures").mkdir()
    (directory / "fixtures" / "events.log").write_text(
        "2026-06-01 10:00 v1 [stray] [system] not mine\n")

    assert "stray" not in last_activity_map(cfg)
    assert logfile.ticket_log_files(cfg) == []


def test_task_log_lines_merges_shared_and_live_by_time(repo: Path) -> None:
    cfg = load_config(repo)
    directory = _ticket(repo, "recurring/daily")
    log_path(cfg).write_text(
        "2026-06-01 09:00 [recurring/daily] [human] legacy\n"
        "  legacy continuation\n"
        "2026-06-03 09:00 v1 [recurring/daily] [system:recurring] run 2026-06-03 ok\n"
        "2026-06-02 09:00 v1 [other] [system] unrelated\n",
    )
    (directory / "events.log").write_text(
        "2026-06-02 09:00 v1 [recurring/daily] [system] created\n"
        "2026-06-04 09:00 v1 [recurring/daily] [system] done\n"
    )
    retired = retired_log_path(cfg, "recurring/daily")
    retired.parent.mkdir(parents=True)
    retired.write_text("2026-05-01 09:00 v1 [recurring/daily] [system] earlier run\n")

    assert task_log_lines(cfg, "recurring/daily") == [
        "2026-06-01 09:00 [recurring/daily] [human] legacy",
        "  legacy continuation",
        "2026-06-02 09:00 v1 [recurring/daily] [system] created",
        "2026-06-03 09:00 v1 [recurring/daily] [system:recurring] run 2026-06-03 ok",
        "2026-06-04 09:00 v1 [recurring/daily] [system] done",
    ]


def test_iter_log_messages_reads_only_the_shared_log(repo: Path) -> None:
    cfg = load_config(repo)
    directory = _ticket(repo, "alpha")
    append_log(cfg, "alpha", "system", "live")
    append_log(cfg, "system", "system", "session")
    log_path(cfg).write_text("2026-06-01 10:00 v1 [system] [system] shared\n", encoding="utf-8")

    assert list(iter_log_messages(cfg)) == [("system", "shared")]
    assert (directory / "events.log").is_file()


def test_retirement_inventory_failure_preserves_the_whole_tree(repo, monkeypatch):
    cfg = load_config(repo)
    task = _ticket(repo, "parent")
    child = _ticket(repo, "parent/child")
    ref = resolve_task(cfg, "parent")
    for directory in (task, child):
        (directory / "events.log").write_bytes(b"original")
    scandir = logfile.os.scandir

    def unreadable(path):
        if path == str(child):
            raise PermissionError(f"cannot read {child}")
        return scandir(path)

    monkeypatch.setattr(logfile.os, "scandir", unreadable)
    with pytest.raises(DeleteTaskError, match="cannot read"):
        run_delete_task(cfg, ref)
    for directory in (task, child):
        assert (directory / "events.log").read_bytes() == b"original"
        assert (directory / "ticket.md").is_file()
