"""The bundled `recurring/blocker-checks` job and its single writer `resolve.py`.

Every repo here is disposable under pytest's `tmp_path` (inside `$TMPDIR`);
notifications go to a captured `requests.post`, never a live webhook. No test
touches this repository's own tickets.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from textwrap import dedent

import pytest

from coga.blackboard import parse_blockers_text
from coga.config import load_config
from coga.create import create_task
from coga.recurring import create_named
from coga.taskfile import read_blackboard, replace_blackboard
from coga.tasks import read_ticket
from packaged import blocker_checks as job
from packaged import blocker_checks_resolve as helper
from packaged import blocker_reminders
from packaged_code import packaged_path

HELPER = packaged_path("recurring", "blocker-checks", "resolve.py")
NOW = datetime(2026, 12, 14, 9, 0)
ASK = "- [ ] [2026-12-01 10:00] [agent:claude] id={id} {reason}\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


def _make_repo(root: Path, *, slack: bool) -> Path:
    notification = dedent(
        """
        [notification]
        channels = ["slack"]
        [notification.slack]
        webhook = "https://example.test/flow-webhook"
        important_webhook = "https://example.test/important-webhook"
        """
    ) if slack else ""
    _write(
        root / "coga.toml",
        f"""
        version = 1
        [git]
        enabled = false
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        [agents.codex]
        cli = "codex"
        file = "AGENTS.md"
        """ + notification,
    )
    _write(root / "coga.local.toml", 'user = "marc"\n')
    _write(root / "recurring" / "jobs.toml", "[jobs]\nblocker-checks = true\n")
    _write(
        root / "workflows" / "code.md",
        """
        ---
        name: code
        description: tiny.
        steps:
          - name: implement
            assignee: agent
          - name: review
            assignee: agent
        ---

        ## implement
        Write the code.

        ## review
        Review the code.
        """,
    )
    return root


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = _make_repo(tmp_path / "coga", slack=True)
    for key in ("COGA_TASK_BLACKBOARD", "COGA_TASK_SLUG", "COGA_SCRIPT_TASK",
                "COGA_SUPERVISED", "COGA_EXPECTED_TASK", "COGA_EXPECTED_AGENT"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("COGA_COGA_OS_ROOT", str(root))
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def posts(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    sent: list[tuple[str, str]] = []

    def fake(url, json=None, timeout=None):  # type: ignore[no-untyped-def]
        sent.append((url, json["text"]))

        class R:
            status_code = 200
            text = "ok"

        return R()

    monkeypatch.setattr("requests.post", fake)
    return sent


def _task(
    root: Path, slug: str, *, status: str = "blocked", owner: str = "marc",
    blackboard: str = "",
) -> Path:
    ref = create_task(
        cfg=load_config(root), title=f"Work {slug}", workflow_name="code",
        contexts=[], owner=owner, agent="claude", status=status, slug_override=slug,
    )
    path = ref["path"] / "ticket.md"
    replace_blackboard(path, blackboard)
    return path


def _blocked(root: Path, slug: str, *reasons: str, owner: str = "marc", extra: str = "") -> Path:
    asks = "".join(ASK.format(id=f"2026120110000{i}", reason=r) for i, r in enumerate(reasons))
    return _task(root, slug, owner=owner, blackboard="\n## Blockers\n\n" + asks + extra)


def _run(root: Path, monkeypatch: pytest.MonkeyPatch, *, role: str = "script", agent: str | None = None) -> Path:
    ref = create_named(load_config(root), "blocker-checks", now=NOW).ref
    monkeypatch.setenv("COGA_TASK_SLUG", ref.id_slug)
    monkeypatch.setenv("COGA_TASK_BLACKBOARD", str(ref.ticket_path))
    _as(monkeypatch, ref.path, role, agent)
    return ref.path


def _as(monkeypatch: pytest.MonkeyPatch, run: Path, role: str, agent: str | None = None) -> None:
    for key in ("COGA_SCRIPT_TASK", "COGA_SUPERVISED", "COGA_EXPECTED_TASK", "COGA_EXPECTED_AGENT"):
        monkeypatch.delenv(key, raising=False)
    if role == "script":
        monkeypatch.setenv("COGA_SCRIPT_TASK", str(run))
    elif role == "agent":
        monkeypatch.setenv("COGA_SUPERVISED", "1")
        monkeypatch.setenv("COGA_EXPECTED_TASK", str(run))
        if agent:
            monkeypatch.setenv("COGA_EXPECTED_AGENT", agent)


def _asks(path: Path) -> list:
    return helper.open_asks_in(read_blackboard(path))


def _key(path: Path, index: int = 0) -> tuple[str, str]:
    blocker, continuation = _asks(path)[index]
    return blocker.id, helper.ask_key(blocker, continuation)


def _in_process_helper(monkeypatch: pytest.MonkeyPatch, calls: list[list[str]]) -> None:
    """Run ticket.py's helper subprocess in-process so posts stay captured."""
    real = subprocess.run

    def run(argv, **kwargs):  # type: ignore[no-untyped-def]
        if len(argv) > 1 and str(argv[1]).endswith("resolve.py"):
            calls.append([str(a) for a in argv[1:]])
            return subprocess.CompletedProcess(argv, helper.main([str(a) for a in argv[2:]]))
        return real(argv, **kwargs)

    monkeypatch.setattr(job.subprocess, "run", run)


def _events(path: Path) -> str:
    """The target's resolution events (creation and other lines left out)."""
    log = path.parent / "events.log"
    lines = log.read_text(encoding="utf-8").splitlines(keepends=True) if log.exists() else []
    return "".join(line for line in lines if "blocker answered" in line)


# --- the script's exact matcher --------------------------------------------------


def test_exact_done_dependencies_are_answered_across_owners(
    repo: Path, monkeypatch: pytest.MonkeyPatch, posts: list,
) -> None:
    _task(repo, "infra/dep-one", status="done")
    _task(repo, "dep-two", status="done")
    first = _blocked(repo, "first", "Depends on infra/dep-one:", owner="marc")
    second = _blocked(repo, "team/second", "Depends on dep-two: done", owner="ana")
    run = _run(repo, monkeypatch)
    calls: list[list[str]] = []
    _in_process_helper(monkeypatch, calls)

    assert job.build(load_config(repo)) is False

    assert [c[0] for c in calls] == [str(HELPER), str(HELPER)]
    for path, dep in ((first, "infra/dep-one"), (second, "dep-two")):
        assert read_ticket_at(path).status == "active"
        blocker, = parse_blockers_text(read_blackboard(path))
        assert blocker.resolved
        assert blocker.answer == f"{dep} has status: done (exact ref, checked by recurring/blocker-checks)"
        assert "[system]" in read_blackboard(path)
        assert f"by system, status active: {dep} has status: done" in _events(path)
    assert len(posts) == 2
    assert any("*first*" in text and "infra/dep-one" in text for _, text in posts)
    assert any("*team/second*" in text and "dep-two" in text for _, text in posts)
    assert "## Blocker check worklist" not in read_blackboard(run / "ticket.md")


def read_ticket_at(path: Path):  # type: ignore[no-untyped-def]
    from coga.ticket import Ticket

    return Ticket.read(path)


@pytest.mark.parametrize("reason", [
    "Depends on dep:",                      # unique prefix of `dependency`
    "Depends on dependency: finished",      # descriptive suffix
    "Depends on dependency: done and the owner grants SSH access",  # mixed
    "depends on dependency:",               # case sensitive
    "Depends on canceled-dep:",             # cancellation is not completion
    "Depends on retired-dep:",              # disappearance proves nothing
    "Depends on active-dep: done",          # unfinished
    "Depends on dependency and depends on active-dep:",
    "Owner must pick a retry budget",
    "migrated from paused",
])
def test_everything_else_goes_to_the_worklist(
    repo: Path, monkeypatch: pytest.MonkeyPatch, posts: list, reason: str,
) -> None:
    _task(repo, "dependency", status="done")
    _task(repo, "canceled-dep", status="canceled")
    _task(repo, "active-dep", status="active")
    target = _blocked(repo, "target", reason)
    before = target.read_bytes()
    run = _run(repo, monkeypatch)
    calls: list[list[str]] = []
    _in_process_helper(monkeypatch, calls)

    assert job.build(load_config(repo)) is True

    assert calls == [] and posts == []
    assert target.read_bytes() == before
    worklist = read_blackboard(run / "ticket.md")
    blocker_id, key = _key(target)
    assert "### `target` ask `" + blocker_id + "`" in worklist
    assert f"  {reason}\n" in worklist
    assert f"--key {key} --checked`" in worklist
    assert f"--key {key} --answer '<evidence>'`" in worklist


@pytest.mark.parametrize("prefix", ["", "- [ ] ", "---\n", "***\n", "~~~~\n## Example\n~~~~\n"])
def test_continued_dependency_ask_gets_no_resolution_stamp_or_fyi(
    repo: Path, monkeypatch: pytest.MonkeyPatch, posts: list, prefix: str,
) -> None:
    _task(repo, "x", status="done")
    target = _blocked(repo, "target", "Depends on x: done", extra=prefix + "Owner must also grant SSH access.\n")
    before = target.read_bytes()
    run = _run(repo, monkeypatch)
    _in_process_helper(monkeypatch, [])

    assert job.build(load_config(repo)) is True

    assert target.read_bytes() == before
    assert posts == [] and _events(target) == ""
    worklist = read_blackboard(run / "ticket.md")
    assert "  Depends on x: done\n" in worklist
    assert "Owner must also grant SSH access.\n" in worklist
    if "~~~~" in prefix:
        assert "  ~~~~~text\n" in worklist
    blocker_id, key = _key(target)
    with pytest.raises(helper.ResolveError, match="not exactly"):
        helper.resolve(load_config(repo), "target", blocker_id, key, dependency="x")


def test_separator_and_next_heading_end_a_standalone_ask(repo: Path) -> None:
    region = (
        "\n## Blockers\n\n" + ASK.format(id="a", reason="Depends on x:")
        + "\n---\n\n## Blocker reminders\n\n- abc last_reminded: 2026-12-02 10:00\n"
    )
    (blocker, continuation), = helper.open_asks_in(region)
    assert continuation == ()
    assert helper.dependency_ref(blocker, continuation) == "x"


def test_parked_trees_and_other_statuses_are_not_scanned(repo: Path, monkeypatch) -> None:
    _blocked(repo, "_parked/old", "Owner decides")
    _task(repo, "active-one", status="active",
          blackboard="\n## Blockers\n\n" + ASK.format(id="a", reason="Owner decides"))
    resolved = _task(repo, "answered", blackboard=(
        "\n## Blockers\n\n" + ASK.format(id="a", reason="x").replace("[ ]", "[x]")
        + "  resolved: [2026-12-02 10:00] [human:marc] yes\n"))
    _task(repo, "no-ask")
    cfg = load_config(repo)

    assert helper.scan(cfg, helper.task_index(cfg)) == []
    assert read_ticket_at(resolved).status == "blocked"


def test_rerun_replaces_the_worklist_and_empty_rerun_removes_it(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = _blocked(repo, "target", "Owner decides", "Depends on later:")
    run = _run(repo, monkeypatch)
    _in_process_helper(monkeypatch, [])
    assert job.build(load_config(repo)) is True
    first = read_blackboard(run / "ticket.md")
    assert first.count("## Blocker check worklist") == 1 and first.count("### `target`") == 2

    _task(repo, "later", status="done")
    assert job.build(load_config(repo)) is True
    second = read_blackboard(run / "ticket.md")
    assert second.count("## Blocker check worklist") == 1 and second.count("### `target`") == 1
    assert "Depends on later:" not in second

    replace_blackboard(target, read_blackboard(target).replace("- [ ]", "- [x]", 1)
                       .replace("Owner decides\n", "Owner decides\n  resolved: [2026-12-14 09:00] [human:marc] ok\n", 1))
    assert job.build(load_config(repo)) is False
    assert "## Blocker check worklist" not in read_blackboard(run / "ticket.md")
    assert "The blackboard is a notepad" in read_blackboard(run / "ticket.md")


# --- the agent's modes and identity ---------------------------------------------


def test_partial_then_final_answer_preserves_bytes_and_releases(
    repo: Path, monkeypatch: pytest.MonkeyPatch, posts: list,
) -> None:
    target = _blocked(repo, "target", "Needs PR 12 merged", "Needs docs/x.md")
    # Commented, quoted frontmatter and unrelated blackboard bytes survive.
    text = target.read_text(encoding="utf-8")
    text = text.replace("title: Work target\n", "# keep this comment\ntitle: 'Work target'  # quoted\n", 1)
    text = text.replace("status: blocked\n", "status: blocked  # parked on asks\n", 1)
    text += (
        "\n## Notes\n\n```markdown\n- [ ] [2026-12-01 10:00] [agent:claude] id=ex Fenced example\n```\n"
        "\n- [x] [2026-11-01 10:00] [agent:claude] id=old Prior ask\n"
        "  resolved: [2026-11-02 10:00] [human:marc] prior answer\n"
        "\n## Blocker checks\n\n- 0123456789abcdef last_checked: 2026-12-07 09:00\n"
    )
    target.write_text(text, encoding="utf-8", newline="\n")
    _run(repo, monkeypatch, role="agent", agent="codex")
    cfg = load_config(repo)
    step = read_ticket_at(target).frontmatter["step"]
    first_id, first_key = _key(target, 0)
    second_id, second_key = _key(target, 1)

    helper.resolve(cfg, "target", first_id, first_key, answer="PR https://example.test/pull/12 merged as abc123")
    partial = target.read_text(encoding="utf-8")
    assert read_ticket_at(target).status == "blocked"
    assert "[agent:codex] PR https://example.test/pull/12 merged as abc123" in partial
    assert len(posts) == 1 and "still" not in posts[0][1] and "now blocked" in posts[0][1]

    helper.resolve(cfg, "target", second_id, second_key, answer="docs/x.md exists and defines the cap")
    final = target.read_text(encoding="utf-8")

    # Undo only the expected changes, then compare every original byte.
    restored, count = re.subn(
        rb"  resolved: \[[^\n]+?\] \[agent:codex\] [^\n]+\n", b"", target.read_bytes(),
    )
    assert count == 2
    restored = restored.replace(b"- [x]", b"- [ ]", 2).replace(b"status: active", b"status: blocked", 1)
    assert restored == text.encode("utf-8")
    assert "[agent:codex] docs/x.md exists and defines the cap" in final
    assert read_ticket_at(target).status == "active"
    assert read_ticket_at(target).frontmatter["step"] == step
    events = _events(target)
    assert f"(id={first_id}, ask={first_key}) by agent:codex, status blocked" in events
    assert f"(id={second_id}, ask={second_key}) by agent:codex, status active" in events
    assert len(posts) == 2 and "*target*" in posts[1][1] and "now active" in posts[1][1]


def test_check_stamps_ignore_fenced_section_and_preserve_surrounding_bytes() -> None:
    example = "\n```md\n## Blocker checks\n- abc last_checked: yesterday\n```\n"
    notes = "\n## Notes\n\nkeep me  \n"
    first = helper.upsert_check(example + notes, "abc", NOW)
    assert first.startswith(example + notes)
    assert "## Blocker checks\n\n- abc last_checked: 2026-12-14 09:00\n" in first
    second = helper.upsert_check(first, "abc", datetime(2026, 12, 21, 9))
    assert second == first.replace("2026-12-14", "2026-12-21")
    third = helper.upsert_check(second + notes, "def", NOW)
    assert third.startswith(example + notes) and third.endswith(notes)
    assert third.count("- def last_checked:") == 1


def test_check_stamps_upsert_in_place_and_interleave_with_reminders(
    repo: Path, monkeypatch: pytest.MonkeyPatch, posts: list,
) -> None:
    target = _blocked(repo, "target", "Needs A", "Needs B")
    _run(repo, monkeypatch, role="agent")
    cfg = load_config(repo)
    a_id, a_key = _key(target, 0)
    b_id, b_key = _key(target, 1)

    monkeypatch.setattr(helper, "_now", lambda: datetime(2026, 12, 14, 9, 5))
    helper.resolve(cfg, "target", a_id, a_key, checked=True)
    blocker_reminders.remind_blocked_tasks(cfg, now=datetime(2026, 12, 14, 10, 0))
    helper.resolve(cfg, "target", b_id, b_key, checked=True)
    monkeypatch.setattr(helper, "_now", lambda: datetime(2026, 12, 21, 9, 5))
    helper.resolve(cfg, "target", a_id, a_key, checked=True)
    blocker_reminders.remind_blocked_tasks(cfg, now=datetime(2026, 12, 21, 10, 0))

    region = read_blackboard(target)
    assert region.count(f"- {a_key} last_checked:") == 1
    assert f"- {a_key} last_checked: 2026-12-21 09:05\n" in region
    assert f"- {b_key} last_checked: 2026-12-14 09:05\n" in region
    assert region.count("last_reminded:") == 2
    reminders = blocker_reminders.reminder_fingerprints(region)
    assert len(reminders) == 2
    assert read_ticket_at(target).status == "blocked"
    assert [b.resolved for b in parse_blockers_text(region)] == [False, False]
    assert _events(target) == ""
    assert len(posts) == 2  # the two reminders, no check FYI

    # A resolution keeps every stamp.
    helper.resolve(cfg, "target", a_id, a_key, answer="A merged as abc123")
    assert f"- {a_key} last_checked: 2026-12-21 09:05\n" in read_blackboard(target)
    assert f"- {b_key} last_checked: 2026-12-14 09:05\n" in read_blackboard(target)


def test_stale_ambiguous_and_replayed_calls_refuse_without_writing(
    repo: Path, monkeypatch: pytest.MonkeyPatch, posts: list,
) -> None:
    dup = ASK.format(id="20261201100000", reason="Same ask")
    target = _task(repo, "dup", blackboard="\n## Blockers\n\n" + dup + dup)
    other = _blocked(repo, "other", "Needs A", "Needs B")
    _run(repo, monkeypatch, role="agent")
    cfg = load_config(repo)
    dup_id, dup_key = _key(target)
    before = target.read_bytes()

    with pytest.raises(helper.ResolveError, match="2 open asks match"):
        helper.resolve(cfg, "dup", dup_id, dup_key, answer="x")
    with pytest.raises(helper.ResolveError, match="0 open asks match"):
        helper.resolve(cfg, "dup", dup_id, "0" * 16, checked=True)
    with pytest.raises(helper.ResolveError, match="exact ref"):
        helper.resolve(cfg, "du", dup_id, dup_key, checked=True)
    assert target.read_bytes() == before

    a_id, a_key = _key(other)
    helper.resolve(cfg, "other", a_id, a_key, answer="A merged as abc123")
    after = other.read_bytes()
    events = _events(other)
    with pytest.raises(helper.ResolveError, match="0 open asks match"):
        helper.resolve(cfg, "other", a_id, a_key, answer="A merged as abc123")
    assert other.read_bytes() == after and _events(other) == events
    assert len(posts) == 1

    for bad in ("", "  ", "two\nlines"):
        b_id, b_key = _key(other)
        with pytest.raises(helper.ResolveError, match="one nonblank line"):
            helper.resolve(cfg, "other", b_id, b_key, answer=bad)
    assert other.read_bytes() == after


def test_changed_ask_text_changes_its_key(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = _blocked(repo, "target", "Needs A")
    _run(repo, monkeypatch, role="agent")
    blocker_id, key = _key(target)
    replace_blackboard(target, read_blackboard(target).replace("Needs A", "Needs A and B"))

    with pytest.raises(helper.ResolveError, match="stale"):
        helper.resolve(load_config(repo), "target", blocker_id, key, checked=True)


@pytest.mark.parametrize("mode", ["answer", "checked"])
def test_grant_added_after_scan_invalidates_agent_command(
    repo: Path, monkeypatch: pytest.MonkeyPatch, posts: list, mode: str,
) -> None:
    target = _blocked(repo, "target", "Needs PR 12 merged")
    _run(repo, monkeypatch, role="agent")
    cfg = load_config(repo)
    ask, = helper.scan(cfg, helper.task_index(cfg))
    replace_blackboard(target, read_blackboard(target) + "Owner must also grant access.\n")
    before = target.read_bytes()
    with pytest.raises(helper.ResolveError, match="stale"):
        helper.resolve(cfg, "target", ask.blocker.id, ask.key,
                       **{mode: True if mode == "checked" else "PR 12 merged as abc123"})
    assert target.read_bytes() == before
    assert not posts and not _events(target)


def test_identical_first_lines_with_different_continuations_cannot_resolve_together(
    repo: Path, monkeypatch: pytest.MonkeyPatch, posts: list,
) -> None:
    line = ASK.format(id="dup", reason="Needs PR 12 merged")
    target = _task(repo, "target", blackboard="\n## Blockers\n" + line + line + "Grant access too.\n")
    _run(repo, monkeypatch, role="agent")
    before = target.read_bytes()
    with pytest.raises(helper.ResolveError, match="ambiguous"):
        helper.resolve(load_config(repo), "target", *_key(target), answer="PR 12 merged as abc123")
    assert target.read_bytes() == before
    assert not posts and not _events(target)


def test_unblocked_target_refuses(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = _blocked(repo, "target", "Needs A")
    _run(repo, monkeypatch, role="agent")
    blocker_id, key = _key(target)
    target.write_text(target.read_text(encoding="utf-8").replace("status: blocked", "status: active"),
                      encoding="utf-8")

    with pytest.raises(helper.ResolveError, match="not blocked"):
        helper.resolve(load_config(repo), "target", blocker_id, key, answer="x")


def test_validation_failure_leaves_the_target_untouched(
    repo: Path, monkeypatch: pytest.MonkeyPatch, posts: list,
) -> None:
    target = _blocked(repo, "target", "Needs A")
    target.write_text(target.read_text(encoding="utf-8").replace("agent: claude", "agent: ghost"),
                      encoding="utf-8")
    before = target.read_bytes()
    _run(repo, monkeypatch, role="agent")
    blocker_id, key = _key(target)

    with pytest.raises(helper.ResolveError, match="invalid ticket"):
        helper.resolve(load_config(repo), "target", blocker_id, key, answer="A merged as abc123")

    assert target.read_bytes() == before
    assert posts == [] and _events(target) == ""


def test_concurrent_change_before_release_refuses(
    repo: Path, monkeypatch: pytest.MonkeyPatch, posts: list,
) -> None:
    target = _blocked(repo, "target", "Needs A")
    _run(repo, monkeypatch, role="agent")
    blocker_id, key = _key(target)
    real = helper.assert_task_valid

    def validate_then_edit(*args, **kwargs):  # type: ignore[no-untyped-def]
        real(*args, **kwargs)
        target.write_text(target.read_text(encoding="utf-8") + "\nhuman note\n", encoding="utf-8")

    monkeypatch.setattr(helper, "assert_task_valid", validate_then_edit)
    with pytest.raises(helper.ResolveError, match="changed during the check"):
        helper.resolve(load_config(repo), "target", blocker_id, key, answer="A merged")

    assert read_ticket_at(target).status == "blocked"
    assert target.read_text(encoding="utf-8").endswith("\nhuman note\n")
    assert posts == []


@pytest.mark.parametrize("line", ["status: owner-review", "status:\n  blocked"])
def test_release_needs_one_plain_status_line(line: str) -> None:
    text = f"---\ntitle: t\n{line}\n---\n\n<!-- coga:blackboard -->\nold"
    with pytest.raises(helper.ResolveError, match="plain `status: blocked`"):
        helper.release(text, "old", "new")


def test_release_splices_crlf_and_quoted_status() -> None:
    text = "---\r\ntitle: \"t\" # c\r\nstatus: \"blocked\" # why\r\n---\r\n\r\n<!-- coga:blackboard -->\r\nold"
    assert helper.release(text, "old", "new") == (
        "---\r\ntitle: \"t\" # c\r\nstatus: active # why\r\n---\r\n\r\n<!-- coga:blackboard -->\r\nnew"
    )


def test_roles_are_derived_from_the_run_and_never_chosen(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _task(repo, "dep", status="done")
    target = _blocked(repo, "target", "Depends on dep:")
    run = _run(repo, monkeypatch, role="agent")
    cfg = load_config(repo)
    blocker_id, key = _key(target)

    with pytest.raises(helper.ResolveError, match="script's mode"):
        helper.resolve(cfg, "target", blocker_id, key, dependency="dep")
    _as(monkeypatch, run, "script")
    with pytest.raises(helper.ResolveError, match="agent's modes"):
        helper.resolve(cfg, "target", blocker_id, key, answer="x")
    _as(monkeypatch, run, "human")
    with pytest.raises(helper.ResolveError, match="refusing actor human:marc"):
        helper.resolve(cfg, "target", blocker_id, key, checked=True)
    monkeypatch.setenv("COGA_TASK_SLUG", "target")
    with pytest.raises(helper.ResolveError, match="runs only inside"):
        helper.resolve(cfg, "target", blocker_id, key, checked=True)
    monkeypatch.delenv("COGA_TASK_SLUG")
    with pytest.raises(helper.ResolveError, match="runs only inside"):
        helper.resolve(cfg, "target", blocker_id, key, checked=True)
    assert read_ticket_at(target).status == "blocked"


def test_supervised_agent_override_is_the_actor(
    repo: Path, monkeypatch: pytest.MonkeyPatch, posts: list,
) -> None:
    target = _blocked(repo, "target", "Needs A")
    _run(repo, monkeypatch, role="agent")
    blocker_id, key = _key(target)

    helper.resolve(load_config(repo), "target", blocker_id, key, answer="A merged")

    assert "[agent:claude] A merged" in read_blackboard(target)


def test_failed_fyi_keeps_the_answer_and_retry_does_not_duplicate(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys,
) -> None:
    target = _blocked(repo, "target", "Needs A")
    _run(repo, monkeypatch, role="agent")
    blocker_id, key = _key(target)

    def down(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise OSError("webhook unreachable")

    monkeypatch.setattr(helper, "post", down)
    assert helper.main(["target", blocker_id, "--key", key, "--answer", "A merged"]) == 0
    assert "FYI to the owner of target failed: webhook unreachable" in capsys.readouterr().err
    assert read_ticket_at(target).status == "active"
    written = target.read_bytes()

    assert helper.main(["target", blocker_id, "--key", key, "--answer", "A merged"]) == 1
    assert target.read_bytes() == written
    assert _events(target).count("blocker answered") == 1


def test_cli_modes_are_mutually_exclusive(capsys) -> None:
    with pytest.raises(SystemExit):
        helper.main(["t", "i", "--key", "k", "--checked", "--answer", "x"])
    with pytest.raises(SystemExit):
        helper.main(["t", "i", "--key", "k"])


# --- helper resolution and the copied period -----------------------------------


def test_local_fork_uses_its_own_helper_and_missing_helper_fails(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    local = repo / "recurring" / "blocker-checks"
    local.mkdir(parents=True)
    for name in ("ticket.md", "ticket.py"):
        shutil.copyfile(packaged_path("recurring", "blocker-checks", name), local / name)
    cfg = load_config(repo)
    with pytest.raises(RuntimeError, match="missing .*resolve.py"):
        job.helper_path(cfg)
    shutil.copyfile(HELPER, local / "resolve.py")
    assert job.helper_path(cfg) == local / "resolve.py"


def _period_env(root: Path, run: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("COGA_") or k == "COGA_TEST_ENV_GUARD"}
    env.update({
        "COGA_COGA_OS_ROOT": str(root), "COGA_TASK_SLUG": "recurring/blocker-checks",
        "COGA_TASK_BLACKBOARD": str(run / "ticket.md"), "COGA_SCRIPT_TASK": str(run),
    })
    return env


def test_copied_period_with_work_answers_and_leaves_the_step_open(tmp_path: Path) -> None:
    root = _make_repo(tmp_path / "coga", slack=False)
    _task(root, "dep", status="done")
    answered = _blocked(root, "answered", "Depends on dep:")
    review = _blocked(root, "review", "Owner picks the budget")
    run = create_named(load_config(root), "blocker-checks", now=NOW).ref.path
    assert (run / "ticket.py").read_bytes() == packaged_path(
        "recurring", "blocker-checks", "ticket.py").read_bytes()
    assert not (run / "resolve.py").exists()

    result = subprocess.run([sys.executable, str(run / "ticket.py")], cwd=root,
                            env=_period_env(root, run), capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    assert "1 dependency ask(s) answered; 1 open ask(s) for review" in result.stdout
    assert read_ticket_at(answered).status == "active"
    assert read_ticket_at(review).status == "blocked"
    assert read_ticket_at(run / "ticket.md").status == "active"
    assert "### `review` ask" in read_blackboard(run / "ticket.md")


def test_copied_period_without_work_completes_itself(tmp_path: Path) -> None:
    root = _make_repo(tmp_path / "coga", slack=False)
    _task(root, "dep", status="done")
    answered = _blocked(root, "answered", "Depends on dep: done")
    run = create_named(load_config(root), "blocker-checks", now=NOW).ref.path

    result = subprocess.run([sys.executable, str(run / "ticket.py")], cwd=root,
                            env=_period_env(root, run), capture_output=True, text=True)

    assert result.returncode == 0, result.stdout + result.stderr
    assert read_ticket_at(answered).status == "active"
    assert not run.exists()


def test_bundled_definition_is_selected_monday_nine() -> None:
    text = packaged_path("recurring", "blocker-checks", "ticket.md").read_text(encoding="utf-8")
    assert 'schedule: "0 9 * * 1"' in text
    assert "\nworkflow:" not in text
    selection = (Path(__file__).resolve().parents[1] / "coga" / "recurring" / "jobs.toml").read_text()
    assert "blocker-checks = true" in selection
