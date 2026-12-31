from __future__ import annotations

from report_helpers import report_cli

import dataclasses
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from textwrap import dedent

import pytest

from conftest import session_log
from typer.testing import CliRunner

from coga.cli import app
from coga import usage
from coga.config import load_config
from coga.repl_supervisor import OutputTail, run_with_done_marker
from coga.usage import (
    ParsedUsage,
    UsageRecord,
    append_record,
    capture_session,
    load_records,
    parse_session,
    rollup,
    snapshot_session_files,
)


@pytest.fixture(autouse=True)
def _clear_codex_home(monkeypatch) -> None:
    # Codex tests write rollouts under HOME; a developer's CODEX_HOME would
    # redirect the lookup away from them.
    monkeypatch.delenv("CODEX_HOME", raising=False)


@pytest.mark.parametrize(
    ("cwd", "name"),
    [
        ("/home/a/.x/repo", "-home-a--x-repo"),
        ("C:\\Users\\Administrator\\tt", "C--Users-Administrator-tt"),
        ("D:\\work\\my.repo", "D--work-my-repo"),
        ("/home/a/my_repo", "-home-a-my-repo"),
        ("/Users/a/My Projects/app (v2)", "-Users-a-My-Projects-app--v2-"),
        ("/home/zoë/repo", "-home-zo--repo"),
    ],
)
def test_claude_project_name_matches_claude_codes_dir_naming(cwd: str, name: str) -> None:
    assert usage._claude_project_name(cwd) == name


def _repo_dir(tmp_path: Path) -> Path:
    """The session cwd. On Windows it sits directly under the system temp
    root: Claude's project-dir name embeds the whole cwd, so nesting pytest's
    deep `tmp_path` under HOME and inside that name too can pass MAX_PATH."""
    if os.name != "nt":
        cwd = tmp_path / "repo"
        cwd.mkdir()
        return cwd
    return Path(tempfile.mkdtemp(prefix="cu"))


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


def _window() -> tuple[datetime, datetime]:
    return (
        datetime(2026, 6, 23, 12, 0, tzinfo=timezone.utc),
        datetime(2026, 6, 23, 13, 0, tzinfo=timezone.utc),
    )


def test_parse_claude_transcript_sums_assistant_usage(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    session_id = "session-123"
    cwd_hash = usage._claude_project_name(str(cwd.resolve()))
    transcript = tmp_path / ".claude" / "projects" / cwd_hash / f"{session_id}.jsonl"
    _write(
        transcript,
        """
        {"type":"assistant","timestamp":"2026-06-23T11:59:00Z","message":{"model":"claude-old","usage":{"input_tokens":999,"cache_creation_input_tokens":999,"cache_read_input_tokens":999,"output_tokens":999}}}
        {"type":"user","timestamp":"2026-06-23T12:01:00Z","message":{}}
        {"type":"assistant","timestamp":"2026-06-23T12:02:00Z","message":{"model":"claude-sonnet-4","usage":{"input_tokens":10,"cache_creation_input_tokens":2,"cache_read_input_tokens":3,"output_tokens":4}}}
        {"type":"assistant","timestamp":"2026-06-23T12:03:00Z","message":{"model":"claude-sonnet-4","usage":{"input_tokens":5,"cache_creation_input_tokens":1,"cache_read_input_tokens":7,"output_tokens":8}}}
        """,
    )
    start, end = _window()

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id=session_id,
        pre_existing=None,
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "ok"
    assert parsed.provider == "anthropic"
    assert parsed.model == "claude-sonnet-4"
    assert parsed.session_id == session_id
    assert parsed.input_tokens == 15
    assert parsed.cache_creation_input_tokens == 3
    assert parsed.cache_read_input_tokens == 10
    assert parsed.output_tokens == 12


@pytest.mark.parametrize("final_output", [4, 9], ids=["identical", "streaming"])
def test_parse_claude_transcript_counts_last_usage_per_message(
    tmp_path: Path, monkeypatch, final_output: int
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    session_id = "session-duplicates"
    transcript = _claude_transcript(cwd, tmp_path, session_id)
    _write(
        transcript,
        f"""
        {{"type":"user","timestamp":"2026-06-23T12:01:00Z","message":{{"content":"Please check"}}}}
        {{"type":"assistant","timestamp":"2026-06-23T12:02:00Z","message":{{"id":"msg-1","model":"claude-sonnet-4","content":[{{"type":"thinking","thinking":"Thinking"}}],"usage":{{"input_tokens":10,"cache_creation_input_tokens":2,"cache_read_input_tokens":3,"output_tokens":4}}}}}}
        {{"type":"assistant","timestamp":"2026-06-23T12:03:00Z","message":{{"id":"msg-1","model":"claude-sonnet-4","content":[{{"type":"text","text":"Working"}}],"usage":{{"input_tokens":10,"cache_creation_input_tokens":2,"cache_read_input_tokens":3,"output_tokens":4}}}}}}
        {{"type":"assistant","timestamp":"2026-06-23T12:04:00Z","message":{{"id":"msg-1","model":"claude-sonnet-4","content":[{{"type":"tool_use","name":"Read"}}],"usage":{{"input_tokens":10,"cache_creation_input_tokens":2,"cache_read_input_tokens":3,"output_tokens":{final_output}}}}}}}
        {{"type":"assistant","timestamp":"2026-06-23T12:05:00Z","message":{{"id":"msg-2","model":"claude-opus-4","content":[{{"type":"text","text":"Finished"}}],"usage":{{"input_tokens":5,"cache_creation_input_tokens":1,"cache_read_input_tokens":7,"output_tokens":8}}}}}}
        {{"type":"assistant","timestamp":"2026-06-23T12:06:00Z","message":{{"model":"<synthetic>","usage":{{"input_tokens":1,"cache_creation_input_tokens":2,"cache_read_input_tokens":3,"output_tokens":4}}}}}}
        {{"type":"assistant","timestamp":"2026-06-23T12:07:00Z","message":{{"model":"<synthetic>","usage":{{"input_tokens":1,"cache_creation_input_tokens":2,"cache_read_input_tokens":3,"output_tokens":4}}}}}}
        """,
    )
    start, end = _window()

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id=session_id,
        pre_existing=None,
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "ok"
    assert parsed.model == "claude-opus-4"
    assert parsed.input_tokens == 17
    assert parsed.cache_creation_input_tokens == 7
    assert parsed.cache_read_input_tokens == 16
    assert parsed.output_tokens == final_output + 16
    assert parsed.content_status == "ok"
    assert parsed.human_turns == 1
    assert parsed.agent_turns == 2
    assert parsed.request == "Please check"
    assert parsed.outcome == "Finished"


def test_parse_claude_transcript_deduplicates_after_window_filter(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    session_id = "session-window-duplicates"
    transcript = _claude_transcript(cwd, tmp_path, session_id)
    _write(
        transcript,
        """
        {"type":"assistant","timestamp":"2026-06-23T11:59:00Z","message":{"id":"msg-1","model":"claude-old","usage":{"input_tokens":999,"output_tokens":999}}}
        {"type":"assistant","timestamp":"2026-06-23T12:02:00Z","message":{"id":"msg-1","model":"claude-sonnet-4","usage":{"input_tokens":10,"output_tokens":4}}}
        {"type":"assistant","timestamp":"2026-06-23T12:03:00Z","message":{"id":"msg-1","model":"claude-sonnet-4","usage":{"input_tokens":10,"output_tokens":9}}}
        {"type":"assistant","timestamp":"2026-06-23T13:01:00Z","message":{"id":"msg-1","model":"claude-later","usage":{"input_tokens":999,"output_tokens":999}}}
        """,
    )
    start, end = _window()

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id=session_id,
        pre_existing=None,
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "ok"
    assert parsed.model == "claude-sonnet-4"
    assert parsed.input_tokens == 10
    assert parsed.output_tokens == 9


def test_parse_claude_transcript_keeps_usage_when_later_line_lacks_it(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    session_id = "session-missing-usage"
    transcript = _claude_transcript(cwd, tmp_path, session_id)
    _write(
        transcript,
        """
        {"type":"assistant","timestamp":"2026-06-23T12:02:00Z","message":{"id":"msg-1","model":"claude-sonnet-4","usage":{"input_tokens":10,"output_tokens":9}}}
        {"type":"assistant","timestamp":"2026-06-23T12:03:00Z","message":{"id":"msg-1","model":"claude-sonnet-4"}}
        """,
    )
    start, end = _window()

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id=session_id,
        pre_existing=None,
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "ok"
    assert parsed.input_tokens == 10
    assert parsed.output_tokens == 9


@pytest.mark.parametrize(
    ("models", "expected_model"),
    [
        (("claude-sonnet-4", "<synthetic>"), "claude-sonnet-4"),
        (("<synthetic>", "<synthetic>"), "<synthetic>"),
        (("<synthetic>", "claude-sonnet-4"), "claude-sonnet-4"),
        (
            ("claude-sonnet-4", "<synthetic>", "claude-opus-4", "<synthetic>"),
            "claude-opus-4",
        ),
    ],
    ids=["trailing-synthetic", "synthetic-only", "leading-synthetic", "real-model-switch"],
)
def test_parse_claude_transcript_prefers_real_model(
    tmp_path: Path, monkeypatch, models: tuple[str, ...], expected_model: str
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    session_id = "session-synthetic"
    transcript = _claude_transcript(cwd, tmp_path, session_id)
    _write(
        transcript,
        "\n".join(
            json.dumps(
                {
                    "type": "assistant",
                    "timestamp": "2026-06-23T12:02:00Z",
                    "message": {
                        "model": model,
                        "usage": {
                            "input_tokens": 10,
                            "cache_creation_input_tokens": 2,
                            "cache_read_input_tokens": 3,
                            "output_tokens": 4,
                        },
                    },
                }
            )
            for model in models
        ),
    )
    start, end = _window()

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id=session_id,
        pre_existing=None,
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "ok"
    assert parsed.model == expected_model
    assert parsed.input_tokens == 10 * len(models)
    assert parsed.cache_creation_input_tokens == 2 * len(models)
    assert parsed.cache_read_input_tokens == 3 * len(models)
    assert parsed.output_tokens == 4 * len(models)


def test_parse_claude_activity_excludes_injected_text_and_redacts(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    from coga.repl_checks import challenge

    check = challenge("BJVWRATD", False)
    session_id = "session-activity"
    cwd_hash = usage._claude_project_name(str(cwd.resolve()))
    transcript = tmp_path / ".claude" / "projects" / cwd_hash / f"{session_id}.jsonl"
    long_outcome = "Finished " + "x" * 510 + " secret-value"
    _write(
        transcript,
        f"""
        {{"type":"user","timestamp":"2026-06-23T12:00:03Z","message":{{"role":"user","content":{json.dumps(check)}}}}}
        {{"type":"user","timestamp":"2026-06-23T12:00:01Z","message":{{"role":"user","content":"# composed prompt"}}}}
        {{"type":"user","timestamp":"2026-06-23T12:00:02Z","message":{{"role":"user","content":"Begin"}}}}
        {{"type":"user","timestamp":"2026-06-23T12:01:00Z","message":{{"role":"user","content":"Please use secret-value\\ncarefully"}}}}
        {{"type":"user","timestamp":"2026-06-23T12:01:30Z","message":{{"role":"user","content":[{{"type":"tool_result","content":"not human"}}]}}}}
        {{"type":"user","timestamp":"2026-06-23T12:02:00Z","message":{{"role":"user","content":[{{"type":"text","text":"Then summarize it"}}]}}}}
        {{"type":"assistant","timestamp":"2026-06-23T12:03:00Z","message":{{"role":"assistant","model":"claude-sonnet-4","content":[{{"type":"text","text":"Working"}},{{"type":"tool_use","name":"Read"}}],"usage":{{"input_tokens":2,"output_tokens":3}}}}}}
        {{"type":"assistant","timestamp":"2026-06-23T12:04:00Z","message":{{"role":"assistant","model":"claude-sonnet-4","content":[{{"type":"text","text":{json.dumps(long_outcome)}}}],"usage":{{"input_tokens":1,"output_tokens":2}}}}}}
        """,
    )
    start, end = _window()

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id=session_id,
        pre_existing=None,
        window_start=start,
        window_end=end,
        excluded_user_texts=("# composed prompt", "Begin", check),
        secret_values=("secret-value",),
    )

    assert parsed.content_status == "ok"
    assert parsed.human_turns == 2
    assert parsed.agent_turns == 2
    assert parsed.request == "Please use [REDACTED] carefully Then summarize it"
    assert parsed.outcome is not None
    assert len(parsed.outcome) == 500
    assert parsed.outcome.endswith("…")
    assert "secret-value" not in parsed.outcome

    unsafe = parse_session(
        "claude",
        cwd=cwd,
        session_id=session_id,
        pre_existing=None,
        window_start=start,
        window_end=end,
        excluded_user_texts=("# composed prompt", "Begin", check),
        secret_values=None,
    )
    assert unsafe.human_turns == 2
    assert unsafe.agent_turns == 2
    assert unsafe.request is None
    assert unsafe.outcome is None
    assert unsafe.content_status == "unknown"


def test_parse_codex_rollout_takes_last_cumulative_usage(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    old = tmp_path / ".codex" / "sessions" / "2026" / "06" / "22" / "rollout-old.jsonl"
    _write(old, '{"type":"session_meta","payload":{"cwd":"/elsewhere"}}\n')
    new = tmp_path / ".codex" / "sessions" / "2026" / "06" / "23" / "rollout-new.jsonl"
    _write(
        new,
        f"""
        {{"type":"session_meta","payload":{{"id":"codex-session","timestamp":"2026-06-23T12:01:00Z","cwd":{json.dumps(str(cwd.resolve()))},"model_provider":"openai"}}}}
        {{"type":"turn_context","payload":{{"model":"gpt-5.4"}}}}
        {{"type":"event_msg","payload":{{"type":"token_count","info":{{"total_token_usage":{{"input_tokens":10,"cached_input_tokens":2,"output_tokens":3,"reasoning_output_tokens":1,"total_tokens":13}}}}}}}}
        {{"type":"event_msg","payload":{{"type":"token_count","info":{{"total_token_usage":{{"input_tokens":50,"cached_input_tokens":12,"output_tokens":13,"reasoning_output_tokens":5,"total_tokens":63}}}}}}}}
        """,
    )
    start, end = _window()

    parsed = parse_session(
        "codex",
        cwd=cwd,
        session_id=None,
        pre_existing={old},
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "ok"
    assert parsed.provider == "openai"
    assert parsed.model == "gpt-5.4"
    assert parsed.session_id == "codex-session"
    assert parsed.input_tokens == 38
    assert parsed.cache_creation_input_tokens is None
    assert parsed.cache_read_input_tokens == 12
    assert parsed.output_tokens == 13
    assert (
        parsed.input_tokens
        + parsed.cache_read_input_tokens
        + parsed.output_tokens
        == 63
    )


def test_parse_codex_rollout_honors_codex_home_outside_home(
    tmp_path: Path, monkeypatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    codex_home = tmp_path / "codex-home"
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    cwd = tmp_path / "repo"
    cwd.mkdir()
    sessions = codex_home / "sessions" / "2026" / "06" / "23"
    old = sessions / "rollout-old.jsonl"
    _write(old, '{"type":"session_meta","payload":{"cwd":"/elsewhere"}}\n')
    # A rollout under the default root must be ignored once CODEX_HOME is set.
    _write_codex_rollout(
        home / ".codex" / "sessions" / "2026" / "06" / "23" / "rollout-default.jsonl",
        cwd=cwd,
        session_id="default-root",
        extra_meta="",
        total=99,
    )

    pre_existing = snapshot_session_files("codex")
    assert pre_existing == {old}

    _write_codex_rollout(
        sessions / "rollout-new.jsonl",
        cwd=cwd,
        session_id="codex-home-session",
        extra_meta="",
        total=21,
    )
    start, end = _window()

    parsed = parse_session(
        "codex",
        cwd=cwd,
        session_id=None,
        pre_existing=pre_existing,
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "ok"
    assert parsed.session_id == "codex-home-session"


def test_parse_codex_activity_uses_messages_after_turn_context_only(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    rollout = (
        tmp_path
        / ".codex"
        / "sessions"
        / "2026"
        / "06"
        / "23"
        / "rollout-activity.jsonl"
    )
    _write(
        rollout,
        f"""
        {{"type":"session_meta","timestamp":"2026-06-23T12:00:00Z","payload":{{"id":"codex-activity","timestamp":"2026-06-23T12:00:00Z","cwd":{json.dumps(str(cwd.resolve()))},"model_provider":"openai"}}}}
        {{"type":"response_item","timestamp":"2026-06-23T12:00:01Z","payload":{{"type":"message","role":"user","content":[{{"type":"input_text","text":"injected environment"}}]}}}}
        {{"type":"turn_context","timestamp":"2026-06-23T12:00:02Z","payload":{{"model":"gpt-5.4"}}}}
        {{"type":"response_item","timestamp":"2026-06-23T12:00:03Z","payload":{{"type":"message","role":"user","content":[{{"type":"input_text","text":"# composed prompt"}}]}}}}
        {{"type":"response_item","timestamp":"2026-06-23T12:01:00Z","payload":{{"type":"message","role":"user","content":[{{"type":"input_text","text":"Inspect secret-value"}}]}}}}
        {{"type":"response_item","timestamp":"2026-06-23T12:02:00Z","payload":{{"type":"custom_tool_call_output","output":"not agent text"}}}}
        {{"type":"response_item","timestamp":"2026-06-23T12:03:00Z","payload":{{"type":"message","role":"assistant","content":[{{"type":"output_text","text":"First answer"}}]}}}}
        {{"type":"turn_context","timestamp":"2026-06-23T12:04:00Z","payload":{{"model":"gpt-5.4"}}}}
        {{"type":"response_item","timestamp":"2026-06-23T12:04:01Z","payload":{{"type":"message","role":"user","content":[{{"type":"input_text","text":"Finish"}}]}}}}
        {{"type":"response_item","timestamp":"2026-06-23T12:05:00Z","payload":{{"type":"message","role":"assistant","content":[{{"type":"output_text","text":"Final secret-value outcome"}}]}}}}
        {{"type":"event_msg","timestamp":"2026-06-23T12:05:01Z","payload":{{"type":"token_count","info":{{"total_token_usage":{{"input_tokens":10,"cached_input_tokens":2,"output_tokens":3}}}}}}}}
        """,
    )
    start, end = _window()

    parsed = parse_session(
        "codex",
        cwd=cwd,
        session_id=None,
        pre_existing=set(),
        window_start=start,
        window_end=end,
        excluded_user_texts=("# composed prompt",),
        secret_values=("secret-value",),
    )

    assert parsed.content_status == "ok"
    assert parsed.human_turns == 2
    assert parsed.agent_turns == 2
    assert parsed.request == "Inspect [REDACTED] Finish"
    assert parsed.outcome == "Final [REDACTED] outcome"


def test_parse_codex_rollout_ambiguous_cwd_matches_are_unknown(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    sessions = tmp_path / ".codex" / "sessions" / "2026" / "06" / "23"
    old = sessions / "rollout-old.jsonl"
    first = sessions / "rollout-first.jsonl"
    second = sessions / "rollout-second.jsonl"
    _write(old, '{"type":"session_meta","payload":{"cwd":"/elsewhere"}}\n')
    for path, session_id in ((first, "first"), (second, "second")):
        _write(
            path,
            f"""
            {{"type":"session_meta","payload":{{"id":"{session_id}","cwd":{json.dumps(str(cwd.resolve()))},"model_provider":"openai"}}}}
            {{"type":"event_msg","payload":{{"type":"token_count","info":{{"total_token_usage":{{"input_tokens":1,"cached_input_tokens":0,"output_tokens":1,"reasoning_output_tokens":0,"total_tokens":2}}}}}}}}
            """,
        )
    start, end = _window()

    parsed = parse_session(
        "codex",
        cwd=cwd,
        session_id=None,
        pre_existing={old},
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "unknown"
    assert parsed.provider == "openai"
    assert parsed.session_id is None


_SUBAGENT_MARKERS = (
    '"thread_source":"subagent"',
    '"parent_thread_id":"parent"',
    '"thread_source":"subagent","parent_thread_id":"parent"',
)


def _write_codex_rollout(
    path: Path, *, session_id: str, cwd: Path, extra_meta: str, total: int
) -> None:
    meta = f'"id":"{session_id}","cwd":{json.dumps(str(cwd.resolve()))},"model_provider":"openai"'
    if extra_meta:
        meta += "," + extra_meta
    _write(
        path,
        f"""
        {{"type":"session_meta","payload":{{{meta}}}}}
        {{"type":"event_msg","payload":{{"type":"token_count","info":{{"total_token_usage":{{"input_tokens":{total},"cached_input_tokens":0,"output_tokens":0,"reasoning_output_tokens":0,"total_tokens":{total}}}}}}}}}
        """,
    )


@pytest.mark.parametrize("child_marker", _SUBAGENT_MARKERS)
def test_parse_codex_rollout_ignores_subagent_rollouts_on_same_cwd(
    tmp_path: Path, monkeypatch, child_marker: str
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    sessions = tmp_path / ".codex" / "sessions" / "2026" / "06" / "23"
    _write_codex_rollout(
        sessions / "rollout-parent.jsonl",
        session_id="parent",
        cwd=cwd,
        extra_meta='"thread_source":"user"',
        total=100,
    )
    for index in range(3):
        _write_codex_rollout(
            sessions / f"rollout-child-{index}.jsonl",
            session_id=f"child-{index}",
            cwd=cwd,
            extra_meta=child_marker,
            total=7,
        )
    start, end = _window()

    parsed = parse_session(
        "codex",
        cwd=cwd,
        session_id=None,
        pre_existing=set(),
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "ok"
    assert parsed.session_id == "parent"
    assert parsed.input_tokens == 100


def test_parse_codex_rollout_with_only_subagent_rollouts_is_unknown(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    sessions = tmp_path / ".codex" / "sessions" / "2026" / "06" / "23"
    for index, marker in enumerate(_SUBAGENT_MARKERS):
        _write_codex_rollout(
            sessions / f"rollout-child-{index}.jsonl",
            session_id=f"child-{index}",
            cwd=cwd,
            extra_meta=marker,
            total=7,
        )
    start, end = _window()

    parsed = parse_session(
        "codex",
        cwd=cwd,
        session_id=None,
        pre_existing=set(),
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "unknown"
    assert parsed.reason == f"codex rollout not found for cwd: {cwd.resolve()}"


def test_parse_codex_rollout_ignores_matches_outside_launch_window(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    rollout = (
        tmp_path
        / ".codex"
        / "sessions"
        / "2026"
        / "06"
        / "23"
        / "rollout-stale.jsonl"
    )
    _write(
        rollout,
        f"""
        {{"type":"session_meta","payload":{{"id":"stale","timestamp":"2026-06-23T11:00:00Z","cwd":{json.dumps(str(cwd.resolve()))},"model_provider":"openai"}}}}
        {{"type":"event_msg","payload":{{"type":"token_count","info":{{"total_token_usage":{{"input_tokens":1,"cached_input_tokens":0,"output_tokens":1,"reasoning_output_tokens":0,"total_tokens":2}}}}}}}}
        """,
    )
    start, end = _window()

    parsed = parse_session(
        "codex",
        cwd=cwd,
        session_id=None,
        pre_existing=set(),
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "unknown"
    assert parsed.provider == "openai"
    assert parsed.reason == f"codex rollout not found for cwd: {cwd.resolve()}"


def test_append_and_load_records_from_log(tmp_path: Path) -> None:
    coga_os = tmp_path / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    cfg = load_config(coga_os)
    record = UsageRecord(
        ts="2026-06-23T12:00:00Z",
        title="Work",
        slug="work",
        step="implement",
        agent="claude",
        cli="claude",
        provider="anthropic",
        model="claude-sonnet-4",
        session_id="abc",
        input_tokens=1,
        cache_creation_input_tokens=2,
        cache_read_input_tokens=3,
        output_tokens=4,
        usage_status="ok",
    )

    append_record(cfg, record)
    log = session_log(coga_os)
    with log.open("a") as f:
        f.write("2026-06-23 12:01 [work] [human:marc] bumped to step 2\n")

    # The record rides one standard tagged log line, JSON as the message.
    first = log.read_text(encoding="utf-8").splitlines()[0]
    assert "[work] [system] " in first
    assert first.endswith(record.to_json())
    # Non-record log lines are skipped, not errors.
    assert load_records(cfg) == [record]


def test_load_records_reads_encoded_and_legacy_backslash_records(
    tmp_path: Path,
) -> None:
    """`append_log` doubles JSON backslashes; pre-encoding lines read raw."""
    coga_os = tmp_path / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    cfg = load_config(coga_os)
    record = UsageRecord(
        ts="2026-06-23T12:00:00Z",
        title="Work",
        slug="work",
        step="implement",
        agent="claude",
        cli="claude",
        provider="anthropic",
        model="claude-sonnet-4",
        session_id="abc",
        input_tokens=1,
        cache_creation_input_tokens=2,
        cache_read_input_tokens=3,
        output_tokens=4,
        usage_status="ok",
        outcome='Said "done"\nsee C:\\repo\\n',
    )
    legacy = dataclasses.replace(
        record, session_id="legacy", outcome=r"C:\temp\file literal \n and \\"
    )
    log = _legacy_log(coga_os)
    log.write_text(
        f"2026-06-23 11:00 [work] [system] {legacy.to_json()}\n", encoding="utf-8"
    , newline="\n")

    append_record(cfg, record)

    assert len(log.read_text(encoding="utf-8").splitlines()) == 1  # untouched by the append
    assert len(session_log(coga_os).read_text(encoding="utf-8").splitlines()) == 1
    assert load_records(cfg) == [record, legacy]  # session logs before retired


def _usage_cfg(tmp_path: Path):
    coga_os = tmp_path / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    return load_config(coga_os)


def _usage_record(**changes: object) -> UsageRecord:
    record = UsageRecord(
        ts="2026-06-23T12:00:00.123456Z",
        title="Work",
        slug="work",
        step="implement",
        agent="claude",
        cli="claude",
        provider="anthropic",
        model="claude-sonnet-4",
        session_id="abc",
        input_tokens=1,
        cache_creation_input_tokens=2,
        cache_read_input_tokens=3,
        output_tokens=4,
        usage_status="ok",
    )
    return dataclasses.replace(record, **changes)


def _legacy_log(coga_os: Path) -> Path:
    """A retired log holding seeded records."""
    path = coga_os / "log" / "retired" / "legacy.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _record_line(record: UsageRecord, minute: str = "12:00") -> str:
    return f"2026-06-23 {minute} [work] [system] {record.to_json()}\n"


@pytest.mark.parametrize("copies", [2, 3, 4])
def test_load_records_collapses_non_adjacent_copies(
    tmp_path: Path, copies: int
) -> None:
    cfg = _usage_cfg(tmp_path)
    x = _usage_record(session_id="x")
    other = _usage_record(session_id="other", ts="2026-06-23T12:30:00.5Z")
    lines = []
    for i in range(copies):
        lines.append(_record_line(x, f"12:0{i}"))
        lines.append(f"2026-06-23 12:0{i} [work] [human:marc] note {i}\n")
    lines.insert(1, _record_line(other, "12:30"))
    _legacy_log(tmp_path / "coga").write_text(
        "".join(lines), encoding="utf-8", newline="\n"
    )

    records = load_records(cfg)

    # First-occurrence order; identical messages under differing prefixes collapse.
    assert records == [x, other]
    assert rollup(records).overall.total_tokens == 20


def test_repeated_capture_of_one_resumed_session_counts_each_launch(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = _usage_cfg(tmp_path)
    monkeypatch.setattr(
        "coga.usage.parse_session",
        lambda *args, **kwargs: ParsedUsage(
            provider="anthropic",
            model="claude-sonnet-4",
            session_id="resumed",
            input_tokens=1,
            cache_creation_input_tokens=2,
            cache_read_input_tokens=3,
            output_tokens=4,
            usage_status="ok",
        ),
    )
    start, end = _window()
    for window_start, window_end in ((start, end), (end, end.replace(hour=14))):
        capture_session(
            cfg=cfg,
            title="Work",
            slug="work",
            step="implement",
            agent="claude",
            cli="claude",
            cwd=tmp_path,
            session_id="resumed",
            pre_existing=None,
            window_start=window_start,
            window_end=window_end,
        )

    records = load_records(cfg)

    assert len(records) == 2
    assert {record.session_id for record in records} == {"resumed"}
    assert rollup(records).overall.total_tokens == 20


def test_appending_one_identical_record_twice_loads_once(tmp_path: Path) -> None:
    cfg = _usage_cfg(tmp_path)
    record = _usage_record()

    append_record(cfg, record)
    append_record(cfg, record)

    assert len(session_log(tmp_path / "coga").read_text().splitlines()) == 2
    assert load_records(cfg) == [record]


def test_distinct_records_with_equal_tokens_or_no_session_id_all_count(
    tmp_path: Path,
) -> None:
    cfg = _usage_cfg(tmp_path)
    a = _usage_record(session_id="a", ts="2026-06-23T12:00:00.1Z")
    b = _usage_record(session_id="b", ts="2026-06-23T12:00:00.2Z")
    none_1 = _usage_record(session_id=None, ts="2026-06-23T12:00:00.3Z")
    none_2 = _usage_record(session_id=None, ts="2026-06-23T12:00:00.4Z")
    unknown = _usage_record(
        session_id=None,
        ts="2026-06-23T12:00:00.5Z",
        input_tokens=None,
        cache_creation_input_tokens=None,
        cache_read_input_tokens=None,
        output_tokens=None,
        usage_status="unknown",
    )
    for record in (a, b, none_1, none_2, none_1, unknown, unknown):
        append_record(cfg, record)

    records = load_records(cfg)

    assert records == [a, b, none_1, none_2, unknown]
    overall = rollup(records).overall
    assert overall.sessions == 5
    assert overall.unknown_sessions == 1
    assert overall.total_tokens == 40


def test_record_identity_is_message_text_not_parsed_value(tmp_path: Path) -> None:
    """Text equality never merges lines that differ in any byte."""
    cfg = _usage_cfg(tmp_path)
    record = _usage_record()
    payload = json.loads(record.to_json())
    reordered = json.dumps(dict(reversed(list(payload.items()))))
    spaced = json.dumps(payload, indent=None, separators=(", ", ": "))
    assert len({record.to_json(), reordered, spaced}) == 3
    log = _legacy_log(tmp_path / "coga")
    log.write_text(
        "".join(
            f"2026-06-23 12:00 [work] [system] {text}\n"
            for text in (record.to_json(), reordered, spaced)
        ),
        encoding="utf-8",
        newline="\n",
    )

    records = load_records(cfg)

    assert records == [record, record, record]
    assert rollup(records).overall.sessions == 3


def test_duplicate_legacy_schema_lines_collapse_per_schema(tmp_path: Path) -> None:
    cfg = _usage_cfg(tmp_path)
    shared = {
        "ts": "2026-06-23T12:00:00.123456Z",
        "title": "Old work",
        "slug": "old-work",
        "step": "implement",
        "agent": "claude",
        "cli": "claude",
        "provider": "anthropic",
        "model": "claude-sonnet-4",
        "session_id": "old-session",
        "input_tokens": 1,
        "cache_creation_input_tokens": 2,
        "cache_read_input_tokens": 3,
        "output_tokens": 4,
        "usage_status": "ok",
    }
    schema_one = json.dumps({"schema": 1, **shared}, separators=(",", ":"))
    schema_two = json.dumps({"schema": 2, **shared}, separators=(",", ":"))
    _legacy_log(tmp_path / "coga").write_text(
        "".join(
            f"2026-06-23 12:0{i} [old-work] [system] {text}\n"
            for i, text in enumerate((schema_one, schema_two, schema_one, schema_two))
        ),
        encoding="utf-8",
        newline="\n",
    )

    records = load_records(cfg)

    assert [record.schema for record in records] == [1, 2]
    assert rollup(records).overall.total_tokens == 20


def test_capture_appends_schema_two_activity_record(
    tmp_path: Path, monkeypatch
) -> None:
    coga_os = tmp_path / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    monkeypatch.setattr(
        "coga.usage.parse_session",
        lambda *args, **kwargs: ParsedUsage(
            provider="anthropic",
            model="claude-sonnet-4",
            session_id="session-2",
            input_tokens=1,
            cache_creation_input_tokens=2,
            cache_read_input_tokens=3,
            output_tokens=4,
            usage_status="ok",
            human_turns=2,
            agent_turns=3,
            request="Do the work",
            outcome="Work completed",
            content_status="ok",
        ),
    )
    start, end = _window()

    capture_session(
        cfg=load_config(coga_os),
        title="Work",
        slug="work",
        step="implement",
        agent="claude",
        cli="claude",
        cwd=tmp_path,
        session_id="session-2",
        pre_existing=None,
        window_start=start,
        window_end=end,
        outcome_status="completed",
        exit_code=0,
        exit_kind="done",
        user="ann",
    )

    record = load_records(load_config(coga_os))[0]
    assert record.user == "ann"
    assert record.schema == 2
    assert record.ts == "2026-06-23T13:00:00Z"
    assert record.started_at == "2026-06-23T12:00:00Z"
    assert record.ended_at == "2026-06-23T13:00:00Z"
    assert record.elapsed_seconds == 3600.0
    assert record.human_turns == 2
    assert record.agent_turns == 3
    assert record.request == "Do the work"
    assert record.outcome == "Work completed"
    assert record.content_status == "ok"
    assert record.outcome_status == "completed"
    assert record.exit_code == 0
    assert record.exit_kind == "done"


def test_load_schema_two_record_without_exit_fields_reads_null(
    tmp_path: Path,
) -> None:
    coga_os = tmp_path / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        [agents.codex]
        cli = "codex"
        file = "AGENTS.md"
        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    interrupted = UsageRecord(
        ts="2026-10-15T12:00:00Z",
        title="New work",
        slug="new-work",
        step=None,
        agent="codex",
        cli="codex",
        provider="openai",
        model=None,
        session_id=None,
        input_tokens=None,
        cache_creation_input_tokens=None,
        cache_read_input_tokens=None,
        output_tokens=None,
        usage_status="unknown",
        outcome_status="interrupted",
        exit_code=130,
        exit_kind="crash",
    )
    older = json.loads(dataclasses.replace(interrupted, slug="old-work").to_json())
    del older["exit_code"]
    del older["exit_kind"]
    del older["failure_output"]
    del older["failure_exception"]
    _write(
        _legacy_log(coga_os),
        "2026-10-15 12:00 [old-work] [system] "
        + json.dumps(older, separators=(",", ":"))
        + "\n"
        + "2026-10-15 12:00 [new-work] [system] "
        + interrupted.to_json()
        + "\n",
    )

    old_record, new_record = load_records(load_config(coga_os))

    assert old_record.exit_code is None
    assert old_record.exit_kind is None
    assert old_record.failure_output is None
    assert old_record.failure_exception is None
    assert new_record == interrupted
    with pytest.raises(ValueError, match="exit_kind"):
        UsageRecord.from_json(
            json.dumps({**json.loads(interrupted.to_json()), "exit_kind": "killed"})
        )


def test_load_schema_one_record_with_activity_fields_absent(tmp_path: Path) -> None:
    coga_os = tmp_path / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    old_record = {
        "schema": 1,
        "ts": "2026-06-23T12:00:00Z",
        "title": "Old work",
        "slug": "old-work",
        "step": "implement",
        "agent": "claude",
        "cli": "claude",
        "provider": "anthropic",
        "model": "claude-sonnet-4",
        "session_id": "old-session",
        "input_tokens": 1,
        "cache_creation_input_tokens": 2,
        "cache_read_input_tokens": 3,
        "output_tokens": 4,
        "usage_status": "ok",
    }
    _write(
        _legacy_log(coga_os),
        "2026-06-23 12:00 [old-work] [system] "
        + json.dumps(old_record, separators=(",", ":"))
        + "\n",
    )

    records = load_records(load_config(coga_os))

    assert len(records) == 1
    record = records[0]
    assert record.schema == 1
    assert record.started_at is None
    assert record.human_turns is None
    assert record.content_status is None
    assert record.outcome_status is None
    assert record.exit_code is None
    assert record.exit_kind is None
    assert rollup(records).overall.total_tokens == 10


def test_rollup_filters_and_groups_records() -> None:
    records = [
        UsageRecord(
            ts="2026-06-23T12:00:00Z",
            title="A",
            slug="a",
            step="implement",
            agent="claude",
            cli="claude",
            provider="anthropic",
            model="claude-sonnet-4",
            session_id="a",
            input_tokens=10,
            cache_creation_input_tokens=1,
            cache_read_input_tokens=2,
            output_tokens=3,
            usage_status="ok",
        ),
        UsageRecord(
            ts="2026-06-23T13:00:00Z",
            title="B",
            slug="b",
            step="peer-review",
            agent="codex",
            cli="codex",
            provider="openai",
            model="gpt-5.4",
            session_id="b",
            input_tokens=20,
            cache_creation_input_tokens=None,
            cache_read_input_tokens=4,
            output_tokens=5,
            usage_status="ok",
        ),
        UsageRecord(
            ts="2026-06-24T12:00:00Z",
            title="A",
            slug="a",
            step="implement",
            agent="claude",
            cli="claude",
            provider="anthropic",
            model=None,
            session_id=None,
            input_tokens=None,
            cache_creation_input_tokens=None,
            cache_read_input_tokens=None,
            output_tokens=None,
            usage_status="unknown",
        ),
    ]

    result = rollup(records, by="model", until="2026-06-23")

    assert result.overall.sessions == 2
    assert result.overall.total_tokens == 45
    assert [row.key for row in result.groups] == ["claude-sonnet-4", "gpt-5.4"]


def test_usage_command_outputs_json(tmp_path: Path, monkeypatch) -> None:
    coga_os = tmp_path / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    append_record(
        load_config(coga_os),
        UsageRecord(
            ts="2026-06-23T12:00:00Z",
            title="Work",
            slug="work",
            step="implement",
            agent="claude",
            cli="claude",
            provider="anthropic",
            model="claude-sonnet-4",
            session_id="abc",
            input_tokens=1,
            cache_creation_input_tokens=2,
            cache_read_input_tokens=3,
            output_tokens=4,
            usage_status="ok",
        ),
    )
    monkeypatch.chdir(coga_os)

    result = report_cli(["usage", "--json"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["by"] == "task"
    assert payload["overall"]["total_tokens"] == 10
    assert payload["groups"][0]["key"] == "work"


def _seed_users(tmp_path: Path) -> None:
    cfg = _usage_cfg(tmp_path)
    append_record(cfg, _usage_record(user="ann"))
    append_record(cfg, _usage_record(user="ann", agent="codex", model=None))
    append_record(cfg, _usage_record(user="annie"))
    # Written before the field existed: no `user` key at all.
    old = json.loads(_usage_record().to_json())
    del old["user"]
    _legacy_log(tmp_path / "coga").write_text(
        f"2026-06-23 12:00 [work] [system] {json.dumps(old)}\n",
        encoding="utf-8", newline="\n",
    )


def test_usage_command_groups_by_user(tmp_path: Path, monkeypatch) -> None:
    _seed_users(tmp_path)
    monkeypatch.chdir(tmp_path / "coga")

    result = report_cli(["usage", "--by", "user", "--json"])
    text = report_cli(["usage", "--by", "user"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert [(row["key"], row["sessions"]) for row in payload["groups"]] == [
        ("(unattributed)", 1), ("ann", 2), ("annie", 1),
    ]
    assert payload["overall"]["total_tokens"] == 40
    assert "Usage totals by user" in text.output
    assert "(unattributed)" in text.output


@pytest.mark.parametrize(
    ("user", "sessions"), [("ann", 2), ("(unattributed)", 1), ("an", 0)]
)
def test_usage_command_filters_by_exact_user(
    tmp_path: Path, monkeypatch, user: str, sessions: int
) -> None:
    _seed_users(tmp_path)
    monkeypatch.chdir(tmp_path / "coga")

    result = report_cli(["usage", "--user", user, "--json"])
    text = report_cli(["usage", "--user", user])

    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["overall"]["sessions"] == sessions
    assert f"sessions={sessions} " in text.output


def test_rollup_by_agent_and_model_pairs() -> None:
    records = [_usage_record(), _usage_record(agent="codex", model=None)]

    assert [row.key for row in rollup(records, by="agent/model").groups] == [
        "claude / claude-sonnet-4", "codex / (unknown)",
    ]


def test_usage_command_counts_duplicated_lines_once(
    tmp_path: Path, monkeypatch
) -> None:
    cfg = _usage_cfg(tmp_path)
    known = _usage_record()
    unknown = _usage_record(
        session_id=None,
        ts="2026-06-23T12:10:00.5Z",
        input_tokens=None,
        cache_creation_input_tokens=None,
        cache_read_input_tokens=None,
        output_tokens=None,
        usage_status="unknown",
    )
    _legacy_log(tmp_path / "coga").write_text(
        _record_line(known)
        + _record_line(unknown, "12:10")
        + _record_line(known, "12:20")
        + _record_line(unknown, "12:20")
        + _record_line(known, "12:30"),
        encoding="utf-8",
        newline="\n",
    )
    monkeypatch.chdir(tmp_path / "coga")

    result = report_cli(["usage", "--json"])

    assert result.exit_code == 0, result.output
    overall = json.loads(result.output)["overall"]
    assert overall["sessions"] == 2
    assert overall["unknown_sessions"] == 1
    assert overall["total_tokens"] == 10


def _claude_transcript(cwd: Path, home: Path, session_id: str) -> Path:
    cwd_hash = usage._claude_project_name(str(cwd.resolve()))
    return home / ".claude" / "projects" / cwd_hash / f"{session_id}.jsonl"


def _lines(stamp: str) -> str:
    return (
        '{"type":"assistant","timestamp":"' + stamp + '","message":'
        '{"model":"claude-sonnet-4","usage":{"input_tokens":10,'
        '"cache_creation_input_tokens":2,"cache_read_input_tokens":3,'
        '"output_tokens":4}}}\n'
    )


def test_parse_claude_falls_back_to_resumed_transcript(
    tmp_path: Path, monkeypatch
) -> None:
    """A resumed session keeps writing to the transcript it resumed from, so the
    pinned `--session-id` file is never created. Usage must still be attributed."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    start, end = _window()
    resumed = _claude_transcript(cwd, tmp_path, "resumed-session")
    _write(resumed, _lines("2026-06-23T12:30:00Z"))

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id="pinned-never-materialised",
        pre_existing=None,
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "ok"
    assert parsed.session_id == "resumed-session"
    assert parsed.input_tokens == 10
    assert parsed.output_tokens == 4


def test_parse_claude_fallback_ignores_transcript_outside_window(
    tmp_path: Path, monkeypatch
) -> None:
    """A stale transcript in the same cwd must not be attributed to this run."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    start, end = _window()
    stale = _claude_transcript(cwd, tmp_path, "stale-session")
    _write(stale, _lines("2026-06-23T09:00:00Z"))

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id="pinned-never-materialised",
        pre_existing=None,
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "unknown"
    assert parsed.reason is not None
    assert "transcript not found" in parsed.reason


def test_parse_claude_fallback_reports_ambiguity(tmp_path: Path, monkeypatch) -> None:
    """Concurrent sessions in one cwd must report ambiguity, never guess."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    start, end = _window()
    for name in ("session-a", "session-b"):
        path = _claude_transcript(cwd, tmp_path, name)
        _write(path, _lines("2026-06-23T12:30:00Z"))

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id="pinned-never-materialised",
        pre_existing=None,
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "unknown"
    assert parsed.reason is not None
    assert "multiple claude transcripts matched cwd" in parsed.reason


_MARKER = "11111111-1111-4111-8111-111111111111"
_OTHER_MARKER = "22222222-2222-4222-8222-222222222222"


def _codex_message(role: str, text: str) -> str:
    return json.dumps(
        {
            "type": "response_item",
            "timestamp": "2026-06-23T12:01:00Z",
            "payload": {
                "type": "message",
                "role": role,
                "content": [{"type": "input_text", "text": text}],
            },
        }
    )


def _write_marked_codex_rollout(
    path: Path, *, session_id: str, cwd: Path, messages: list[str], total: int
) -> None:
    meta = json.dumps(
        {
            "type": "session_meta",
            "payload": {
                "id": session_id,
                "cwd": str(cwd.resolve()),
                "model_provider": "openai",
            },
        }
    )
    usage = json.dumps(
        {
            "type": "event_msg",
            "payload": {
                "type": "token_count",
                "info": {
                    "total_token_usage": {
                        "input_tokens": total,
                        "cached_input_tokens": 0,
                        "output_tokens": 0,
                        "reasoning_output_tokens": 0,
                        "total_tokens": total,
                    }
                },
            },
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([meta, *messages, usage]) + "\n", encoding="utf-8", newline="\n")


def _prompt(marker: str) -> str:
    return f"# Coga task\nbody\n\ncoga-launch: {marker}\n"


@pytest.mark.parametrize("prompt_role", ["user", "developer"])
def test_parse_codex_concurrent_rollouts_resolve_by_launch_marker(
    tmp_path: Path, monkeypatch, prompt_role: str
) -> None:
    """Two launches in one cwd: the rollout whose prompt carries this launch's
    marker is ours. An ordinary prompt follows codex's own AGENTS.md user
    message; a discussion prompt is a developer message."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    sessions = tmp_path / ".codex" / "sessions" / "2026" / "06" / "23"
    agents_md = _codex_message("user", "# AGENTS.md instructions for repo")
    _write_marked_codex_rollout(
        sessions / "rollout-ours.jsonl",
        session_id="ours",
        cwd=cwd,
        messages=[agents_md, _codex_message(prompt_role, _prompt(_MARKER))],
        total=100,
    )
    _write_marked_codex_rollout(
        sessions / "rollout-sibling.jsonl",
        session_id="sibling",
        cwd=cwd,
        messages=[agents_md, _codex_message(prompt_role, _prompt(_OTHER_MARKER))],
        total=7,
    )
    start, end = _window()

    parsed = parse_session(
        "codex",
        cwd=cwd,
        session_id=None,
        pre_existing=set(),
        window_start=start,
        window_end=end,
        launch_marker=_MARKER,
    )

    assert parsed.usage_status == "ok"
    assert parsed.session_id == "ours"
    assert parsed.input_tokens == 100


def test_parse_codex_marker_in_tool_output_does_not_match(
    tmp_path: Path, monkeypatch
) -> None:
    """A sibling that saw this launch's argv (say via `ps`) holds the marker
    only in tool output, which never counts — so no rollout claims it."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    sessions = tmp_path / ".codex" / "sessions" / "2026" / "06" / "23"
    leaked = json.dumps(
        {
            "type": "response_item",
            "timestamp": "2026-06-23T12:02:00Z",
            "payload": {
                "type": "function_call_output",
                "output": f"codex ... coga-launch: {_MARKER}",
            },
        }
    )
    for name in ("first", "second"):
        _write_marked_codex_rollout(
            sessions / f"rollout-{name}.jsonl",
            session_id=name,
            cwd=cwd,
            messages=[_codex_message("user", _prompt(_OTHER_MARKER)), leaked],
            total=1,
        )
    start, end = _window()

    parsed = parse_session(
        "codex",
        cwd=cwd,
        session_id=None,
        pre_existing=set(),
        window_start=start,
        window_end=end,
        launch_marker=_MARKER,
    )

    assert parsed.usage_status == "unknown"
    assert parsed.reason is not None
    assert "multiple codex rollouts matched cwd" in parsed.reason


def test_parse_codex_marker_absent_from_all_candidates_stays_unknown(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    sessions = tmp_path / ".codex" / "sessions" / "2026" / "06" / "23"
    for name in ("first", "second"):
        _write_marked_codex_rollout(
            sessions / f"rollout-{name}.jsonl",
            session_id=name,
            cwd=cwd,
            messages=[_codex_message("user", _prompt(_OTHER_MARKER))],
            total=1,
        )
    start, end = _window()

    parsed = parse_session(
        "codex",
        cwd=cwd,
        session_id=None,
        pre_existing=set(),
        window_start=start,
        window_end=end,
        launch_marker=_MARKER,
    )

    assert parsed.usage_status == "unknown"
    assert parsed.session_id is None
    assert parsed.reason is not None
    assert "multiple codex rollouts matched cwd" in parsed.reason


def _claude_user_line(stamp: str, text: str) -> str:
    return (
        json.dumps(
            {"type": "user", "timestamp": stamp, "message": {"content": text}}
        )
        + "\n"
    )


def test_parse_claude_resumed_fallback_resolves_by_launch_marker(
    tmp_path: Path, monkeypatch
) -> None:
    """A resumed session plus a concurrent one in the same cwd: the transcript
    whose in-window user turn carries this launch's marker is ours."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    start, end = _window()
    ours = _claude_transcript(cwd, tmp_path, "resumed-ours")
    _write(
        ours,
        _claude_user_line("2026-06-23T12:10:00Z", _prompt(_MARKER))
        + _lines("2026-06-23T12:30:00Z"),
    )
    sibling = _claude_transcript(cwd, tmp_path, "concurrent-sibling")
    _write(
        sibling,
        _claude_user_line("2026-06-23T12:10:00Z", _prompt(_OTHER_MARKER))
        + _lines("2026-06-23T12:30:00Z")
        + _lines("2026-06-23T12:31:00Z"),
    )

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id="pinned-never-materialised",
        pre_existing=None,
        window_start=start,
        window_end=end,
        launch_marker=_MARKER,
    )

    assert parsed.usage_status == "ok"
    assert parsed.session_id == "resumed-ours"
    assert parsed.input_tokens == 10


def test_parse_claude_empty_pinned_transcript_is_zero(
    tmp_path: Path, monkeypatch
) -> None:
    """The pinned transcript exists but never reached the API: provably zero."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    start, end = _window()
    pinned = _claude_transcript(cwd, tmp_path, "pinned")
    _write(pinned, _claude_user_line("2026-06-23T12:01:00Z", _prompt(_MARKER)))

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id="pinned",
        pre_existing=None,
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "ok"
    assert parsed.session_id == "pinned"
    assert (
        parsed.input_tokens,
        parsed.cache_creation_input_tokens,
        parsed.cache_read_input_tokens,
        parsed.output_tokens,
    ) == (0, 0, 0, 0)


@pytest.mark.parametrize("unreadable_line", [
    "not JSON",
    '{"type":"assistant","message":{"usage":{"input_tokens":100',
])
def test_parse_claude_malformed_pinned_transcript_stays_unknown(
    tmp_path: Path, monkeypatch, unreadable_line: str
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    start, end = _window()
    pinned = _claude_transcript(cwd, tmp_path, "pinned")
    _write(
        pinned,
        _claude_user_line("2026-06-23T12:01:00Z", _prompt(_MARKER))
        + unreadable_line + "\n",
    )

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id="pinned",
        pre_existing=None,
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "unknown"
    assert parsed.input_tokens is None
    assert parsed.output_tokens is None
    assert parsed.reason == f"claude transcript contains malformed JSON: {pinned}"


def test_parse_claude_empty_fallback_transcript_stays_unknown(
    tmp_path: Path, monkeypatch
) -> None:
    """A fallback candidate proves nothing about this launch, so emptiness
    there is not zero."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    start, end = _window()
    resumed = _claude_transcript(cwd, tmp_path, "resumed")
    _write(resumed, _claude_user_line("2026-06-23T12:01:00Z", "hello"))

    parsed = parse_session(
        "claude",
        cwd=cwd,
        session_id="pinned-never-materialised",
        pre_existing=None,
        window_start=start,
        window_end=end,
    )

    assert parsed.usage_status == "unknown"
    assert parsed.reason is not None
    assert "no assistant usage" in parsed.reason


def test_capture_records_usage_reason_for_unknown(
    tmp_path: Path, monkeypatch
) -> None:
    coga_os = tmp_path / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        [agents.codex]
        cli = "codex"
        file = "AGENTS.md"
        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    cwd = _repo_dir(tmp_path)
    start, end = _window()

    capture_session(
        cfg=load_config(coga_os),
        title="Work",
        slug="work",
        step="implement",
        agent="codex",
        cli="codex",
        cwd=cwd,
        session_id=None,
        pre_existing=set(),
        window_start=start,
        window_end=end,
        launch_marker=_MARKER,
    )

    record = load_records(load_config(coga_os))[0]
    assert record.usage_status == "unknown"
    assert record.usage_reason == "codex rollout not found for cwd: <path>"
    assert str(tmp_path) not in session_log(coga_os).read_text(encoding="utf-8")


def test_redact_local_paths_keeps_reason_category() -> None:
    from coga.usage import _redact_local_paths

    assert _redact_local_paths(
        "multiple claude transcripts matched cwd: /home/marc/a.jsonl, "
        "~/.claude/projects/x/b.jsonl"
    ) == "multiple claude transcripts matched cwd: <path>, <path>"
    assert _redact_local_paths(
        "[Errno 2] No such file or directory: '/home/marc/r.jsonl'"
    ) == "[Errno 2] No such file or directory: '<path>'"
    assert _redact_local_paths(r"claude transcript not found: C:\Users\m\t.jsonl") == (
        "claude transcript not found: <path>"
    )
    assert _redact_local_paths("missing claude session id") == (
        "missing claude session id"
    )


def test_deleted_tickets_usage_survives_in_its_retired_log(tmp_path: Path) -> None:
    from coga.delete_task import run_delete_task
    from coga.tasks import resolve_task

    cfg = _usage_cfg(tmp_path)
    ticket = cfg.repo_root / "tasks" / "work"
    _write(ticket / "ticket.md", "---\ntitle: Work\nstatus: done\n---\n\nBody\n")
    record = _usage_record()
    append_record(cfg, record)
    assert (ticket / "events.log").is_file()
    assert not (cfg.repo_root / "log.md").exists()

    run_delete_task(cfg, resolve_task(cfg, "work"))

    assert (cfg.repo_root / "log" / "retired" / "work.log").is_file()
    assert load_records(cfg) == [record]


def test_load_records_reads_every_log_once_per_record(tmp_path: Path) -> None:
    cfg = _usage_cfg(tmp_path)
    one, two, three = (_usage_record(session_id=s) for s in ("one", "two", "three"))
    session = cfg.repo_root / "log" / "s.log"
    session.parent.mkdir(parents=True)
    session.write_text(_record_line(one), encoding="utf-8")
    later = cfg.repo_root / "log" / "t.log"
    later.write_text(_record_line(two).rstrip("\n"), encoding="utf-8")  # no final LF
    retired = cfg.repo_root / "log" / "retired" / "work.log"
    retired.parent.mkdir(parents=True)
    # An interrupted retirement can leave a record in two files.
    retired.write_text(_record_line(two) + _record_line(three), encoding="utf-8")

    assert load_records(cfg) == [one, two, three]


def _failure_capture_setup(tmp_path: Path, monkeypatch) -> Path:
    coga_os = tmp_path / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        [agents.codex]
        cli = "codex"
        file = "AGENTS.md"
        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    monkeypatch.setattr(
        "coga.usage.parse_session",
        lambda *args, **kwargs: ParsedUsage(
            provider="openai",
            model=None,
            session_id=None,
            input_tokens=None,
            cache_creation_input_tokens=None,
            cache_read_input_tokens=None,
            output_tokens=None,
            usage_status="unknown",
            reason="codex rollout not found for cwd: /x",
        ),
    )
    return coga_os


def _capture_failure(coga_os: Path, **kwargs) -> None:
    start, end = _window()
    capture_session(
        cfg=load_config(coga_os),
        title="Work",
        slug="work",
        step="implement",
        agent="codex",
        cli="codex",
        cwd=coga_os,
        session_id=None,
        pre_existing=None,
        window_start=start,
        window_end=end,
        **kwargs,
    )


def test_capture_records_and_prints_failure_output_and_exception(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    coga_os = _failure_capture_setup(tmp_path, monkeypatch)

    _capture_failure(
        coga_os,
        secret_values=("s3cr3t",),
        outcome_status="failed",
        exit_code=1,
        exit_kind="natural",
        failure_output="Error: token s3cr3t rejected",
        failure_exception="OSError: s3cr3t",
    )

    record = load_records(load_config(coga_os))[0]
    assert record.failure_output == "Error: token [REDACTED] rejected"
    assert record.failure_exception == "OSError: [REDACTED]"
    err = capsys.readouterr().err
    assert "Error: token [REDACTED] rejected" in err
    assert "supervisor error: OSError: [REDACTED]" in err
    assert "s3cr3t" not in err


@pytest.mark.parametrize(
    ("secret", "text", "truncated"),
    [
        ("testkey-abcdef", "testkey-abcdef" + "x" * 4080, False),
        ("testkey-abcdef", "key-abcdef\nagent", True),
        ("ab", "ab" * 2048, False),
        ("testkey-abcdef ", "testkey-abcdef \n", False),
    ],
    ids=["text-cut", "raw-cut", "marker-expansion", "trailing-space"],
)
def test_failure_output_redacts_before_clipping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    secret: str, text: str, truncated: bool,
) -> None:
    coga_os = _failure_capture_setup(tmp_path, monkeypatch)
    _write(coga_os / "tasks/work/ticket.md", "Work")
    _capture_failure(
        coga_os,
        secret_values=(secret,),
        outcome_status="failed",
        failure_output=text + " failed",
        failure_output_truncated=truncated,
    )
    record, = load_records(load_config(coga_os))
    assert record.failure_output and record.failure_output.endswith("failed")
    assert len(record.failure_output) <= 4096
    log = (coga_os / "tasks/work/events.log").read_text(encoding="utf-8")
    err = capsys.readouterr().err
    assert record.failure_output in err
    assert "abcdef" not in log + err
    assert "abab" not in log + err


def test_failure_output_short_secret_cannot_expand_a_cut_secret() -> None:
    assert usage._bounded_failure_output(
        "BCDEF1234 request failed", ("ABCDEF1234", "BC"), truncated=True
    ) == "request failed"


@pytest.mark.skipif(os.name != "posix", reason="POSIX PTY supervisor")
@pytest.mark.parametrize("newline", ["\r\n", "\n", "\r"])
@pytest.mark.parametrize("raw_tty", [False, True])
def test_failure_output_redacts_multiline_secret_from_a_real_pty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    newline: str, raw_tty: bool,
) -> None:
    """The PTY rewrites line endings, so the tail never holds the exact value."""
    coga_os = _failure_capture_setup(tmp_path, monkeypatch)
    _write(coga_os / "tasks/work/ticket.md", "Work")
    secret = newline.join(["first-half", "second-half"])
    script = "import os, sys, tty\n"
    if raw_tty:
        script += "tty.setraw(1)\n"
    script += "os.write(1, b'key ' + os.environb[b'KEY'] + b' rejected'); sys.exit(1)"
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    tail = OutputTail()
    out_fd, in_fd = os.open(os.devnull, os.O_WRONLY), os.open(os.devnull, os.O_RDONLY)
    try:
        outcome = run_with_done_marker(
            [sys.executable, "-c", script],
            env={"PATH": os.environ.get("PATH", ""), "KEY": secret},
            output_fd=out_fd, input_fd=in_fd, output_tail=tail,
        )
    finally:
        os.close(out_fd)
        os.close(in_fd)
    assert outcome.exit_code == 1
    _capture_failure(
        coga_os,
        secret_values=(secret,),
        outcome_status="failed",
        failure_output=tail.text(),
        failure_output_truncated=tail.truncated,
    )
    record, = load_records(load_config(coga_os))
    assert record.failure_output == "key [REDACTED] rejected"
    log = (coga_os / "tasks/work/events.log").read_text(encoding="utf-8")
    assert "-half" not in log + capsys.readouterr().err


def test_capture_drops_failure_fields_for_completed_session(
    tmp_path: Path, monkeypatch
) -> None:
    coga_os = _failure_capture_setup(tmp_path, monkeypatch)

    _capture_failure(
        coga_os,
        outcome_status="completed",
        exit_code=0,
        exit_kind="natural",
        failure_output="Bye",
    )

    record = load_records(load_config(coga_os))[0]
    assert record.failure_output is None
    assert record.failure_exception is None


def test_capture_drops_failure_output_when_redaction_is_unknown(
    tmp_path: Path, monkeypatch
) -> None:
    coga_os = _failure_capture_setup(tmp_path, monkeypatch)

    _capture_failure(
        coga_os,
        secret_values=None,
        outcome_status="failed",
        failure_output="maybe a secret",
        failure_exception="RuntimeError: boom",
    )

    record = load_records(load_config(coga_os))[0]
    assert record.failure_output is None
    assert record.failure_exception == "RuntimeError: boom"
