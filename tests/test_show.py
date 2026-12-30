"""`coga show` — the report owned by `bootstrap/show/ticket.py`."""

from __future__ import annotations

import io
from pathlib import Path
from textwrap import dedent

import pytest
from rich.console import Console

from coga.config import load_config
from coga.logfile import append_log, append_session_log
from coga.taskfile import TaskFileError
from coga.ticket import TicketError
from coga.usage import UsageRecord
from report_helpers import report_cli, report_module

show_report = report_module("show")

FENCE = "<!-- coga:blackboard -->"
WORKFLOW = """\
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: implement
    contexts:
    - coga/steps/code/implement
    assignee: agent
    requires: branch
  - name: publish
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    assignee: owner
step: 2 (publish)
"""


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "coga"
    root.mkdir()
    (root / "coga.toml").write_text(
        'version = 1\n[agents.claude]\ncli = "claude"\nfile = "CLAUDE.md"\n',
        encoding="utf-8",
    )
    (root / "coga.local.toml").write_text('user = "marc"\n', encoding="utf-8")
    monkeypatch.chdir(root)
    return root


def _ticket(
    repo: Path,
    *,
    fields: str = "workflow: null\n",
    body: str = "## Description\n\nDo it.\n\n## Context\n\nFacts.\n",
    blackboard: str = "\n",
    newline: str = "\n",
) -> Path:
    path = repo / "tasks" / "demo" / "ticket.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = (
        "---\ntitle: Demo ticket\nstatus: active\nowner: marc\nagent: claude\n"
        f"{fields}---\n\n{body}\n{FENCE}\n{blackboard}"
    )
    path.write_text(text, encoding="utf-8", newline=newline)
    return path


def _record(**changes: object) -> str:
    values: dict = dict(
        ts="2026-12-17T21:33:00Z", title="Demo ticket", slug="demo",
        step="implement", agent="claude", cli="claude", provider="anthropic",
        model="claude-opus-5-5", session_id="s", input_tokens=44,
        cache_creation_input_tokens=108_000, cache_read_input_tokens=1_300_000,
        output_tokens=8_400, usage_status="ok", elapsed_seconds=34_080.0,
        outcome_status="completed", exit_kind="done",
    )
    return UsageRecord(**{**values, **changes}).to_json()


def _show(repo: Path, ref: str = "demo", width: int = 120) -> str:
    console = Console(file=io.StringIO(), width=width)
    show_report.render_show(load_config(repo, require_user=False), ref, console=console)
    # Table cells are padded to their column; only the text matters here.
    return "\n".join(line.rstrip() for line in console.file.getvalue().split("\n"))


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_live_ticket_shows_every_section_in_order(repo: Path) -> None:
    _ticket(repo, fields=WORKFLOW, blackboard="\n## Dev\n\nbranch: x\n")
    cfg = load_config(repo)
    append_log(cfg, "demo", "human:marc", "launched (operator=claude)")
    append_log(cfg, "demo", "system", _record())
    append_log(cfg, "demo", "system", _record(
        step="publish", agent="codex", model="gpt-6", input_tokens=1_000,
        cache_creation_input_tokens=0, cache_read_input_tokens=0, output_tokens=0,
    ))

    out = _show(repo)

    headers = ["━━ demo ━", "━━ History ━", "━━ Usage ━", "━━ Description ━",
               "━━ Context ━", "━━ Blackboard ━", "── Dev ─"]
    positions = [out.index(header) for header in headers]
    assert positions == sorted(positions)
    flat = _flat(out)
    assert "Step 2 of 3, publish" in flat
    assert "Operator claude (derived)" in flat
    assert "code/with-review (enter git/ticket-enter, exit git/ticket-exit)" in flat
    assert "1 implement agent requires branch contexts: coga/steps/code/implement" in flat
    assert "▶ 2 publish agent requires pr, runs git/push-and-open-pr" in flat
    assert out.count("▶") == 1
    assert "marc launched (operator=claude)" in flat
    assert "session: claude, claude-opus-5-5, implement, done, 9h28m" in flat
    assert '"schema"' not in out
    assert "outcome:" not in out
    assert "implement 1 44 8.4k 1.3M 108k" in flat
    assert "claude, claude-opus-5-5 1 44 8.4k 1.3M 108k" in flat
    assert "codex, gpt-6 1 1.0k 0 0 0" in flat
    assert "Total 2 1.0k 8.4k 1.3M 108k" in flat
    assert "minimum" not in out


def test_never_launched_ticket_says_what_is_empty(repo: Path) -> None:
    _ticket(repo)
    out = _show(repo)
    flat = _flat(out)
    assert "Workflow -" in flat
    assert "(no events)" in out
    assert "(no recorded usage)" in out
    assert "(empty blackboard)" in out


def test_validation_findings_are_listed_and_do_not_fail(repo: Path) -> None:
    _ticket(repo, fields="workflow: null\nwatchers: []\n")
    result = report_cli(["show", "demo"])
    assert result.exit_code == 0, result.output
    assert "Validation" in result.output
    assert "error " in result.output
    assert "watchers" in result.output


def test_clean_ticket_says_clean(repo: Path) -> None:
    _ticket(repo)
    assert "Validation clean" in _flat(_show(repo))


def test_mixed_orphan_keys_report_both_warnings(repo: Path) -> None:
    _ticket(repo, fields="workflow: null\noff: false\nextra: text\n")
    out = _flat(_show(repo))
    assert "false false extra text" in out
    assert out.count("warn orphan-extension") == 2


@pytest.mark.parametrize(
    ("fields", "finding"),
    [
        (WORKFLOW.replace("2 (publish)", "2"), "does not point at a valid workflow step"),
        (WORKFLOW.replace("assignee: agent", "assignee: []"), "assignee [] must be"),
    ],
)
def test_invalid_routing_shows_findings_without_guessing_operator(
    repo: Path, fields: str, finding: str
) -> None:
    _ticket(repo, fields=fields)
    out = _flat(_show(repo))
    assert "Operator (unresolved) (derived)" in out
    assert "error bad-shape" in out and finding in out


def test_every_field_shape_is_readable(repo: Path) -> None:
    _ticket(repo, fields=dedent("""\
        workflow: null
        contexts:
        - one/topic
        - two/topic
        secrets:
        - TOKEN: env:TOKEN
        nothing:
        blank: ''
        no_items: []
        no_keys: {}
        disabled: false
        zero: 0
        day: 2026-01-02
        moment: 2026-01-02 03:04:05
        nested:
          inner:
            deep: null
          items: [a, 1]
        prose: |
          first line
          second line
        carriage: "left\\r\\nright"
        tags: !!set {red}
        """))
    out = _show(repo)
    flat = _flat(out.split("━━ History")[0])
    for expected in (
        "Contexts - one/topic - two/topic", "Secrets - TOKEN: env:TOKEN",
        "nothing -", "blank -", "no_items -", "no_keys -", "disabled false", "zero 0",
        "day 2026-01-02", "moment 2026-01-02 03:04:05",
        "nested inner: deep: - items: - a - 1", "tags - red",
    ):
        assert expected in flat
    assert "{'" not in out and "datetime." not in out and "None" not in out
    lines = out.split("\n")
    for first, second in (("first line", "second line"), ("left", "right")):
        index = next(i for i, line in enumerate(lines) if line.endswith(first))
        assert lines[index + 1] == " " * lines[index].index(first) + second


def test_unusual_workflow_shape_prints_as_a_field(repo: Path) -> None:
    _ticket(repo, fields="workflow: code/with-review\n")
    assert "Workflow code/with-review" in _flat(_show(repo))


def test_nested_workflow_metadata_keeps_labels_and_current_step(repo: Path) -> None:
    _ticket(repo, fields=WORKFLOW.replace("code/with-review", "{x: 1}"))
    out = _show(repo)
    assert "workflow.name missing or not a string" in out
    assert "{'x': 1}" not in out
    assert "Workflow name: x: 1 enter: git/ticket-enter exit: git/ticket-exit" in _flat(out)
    assert "▶ 2 publish" in _flat(out)


def test_incomplete_session_shows_its_diagnostics(repo: Path) -> None:
    _ticket(repo)
    cfg = load_config(repo)
    append_log(cfg, "demo", "system", _record())
    append_log(cfg, "demo", "system", _record(
        model=None, step=None, input_tokens=None, output_tokens=None,
        cache_creation_input_tokens=None, cache_read_input_tokens=None,
        usage_status="unknown", outcome_status="failed", exit_kind="crash",
        elapsed_seconds=None, usage_reason="codex rollout not found",
        failure_exception="OSError: gone", failure_output="line one\r\nline two",
    ))
    append_log(cfg, "demo", "system", _record(outcome_status="timed_out"))

    out = _show(repo)

    flat = _flat(out)
    assert "session: claude, crash outcome: failed usage: unknown" in flat
    assert "usage reason: codex rollout not found" in flat
    assert "failure: OSError: gone" in flat
    assert "last output: line one line two" in flat
    assert "outcome: timed_out" in flat
    assert "unknown for 1 of 3 session(s), so these totals are a minimum" in flat


def test_history_and_usage_keep_sessions_with_incomplete_metadata(repo: Path) -> None:
    _ticket(repo)
    cfg = load_config(repo)
    append_log(cfg, "demo", "system", _record(
        ts="invalid", outcome_status=None, exit_kind="crash", failure_output="startup error",
    ))
    out = _flat(_show(repo))
    assert "crash, 9h28m last output: startup error" in out
    assert "Total 1 44 8.4k 1.3M 108k" in out


def test_history_keeps_long_and_multiline_messages(repo: Path) -> None:
    _ticket(repo)
    words = " ".join(f"word{i}" for i in range(80))
    append_log(load_config(repo), "demo", "agent:claude", f"blocked: {words}\r\nnext\nlast")
    out = _show(repo, width=80)
    assert words in _flat(out)
    assert "\\n" not in out and "\r" not in out
    indent = next(line for line in out.split("\n") if "blocked:" in line).index("blocked:")
    assert " " * indent + "next\n" + " " * indent + "last\n" in out


def test_legacy_continuations_and_unparsed_lines_are_shown(repo: Path) -> None:
    path = _ticket(repo)
    (path.parent / "events.log").write_text(
        "2026-01-02 03:04 [demo] [system] legacy\ncontinued\n"
        "2026-01-02 03:05 v9 [demo] [system] future\n",
        encoding="utf-8",
    )
    flat = _flat(_show(repo))
    assert "2026-01-02 03:04 system legacy continued" in flat
    assert "2026-01-02 03:05 v9 [demo] [system] future" in flat


def test_crlf_files_give_the_same_output(repo: Path) -> None:
    kwargs = dict(fields=WORKFLOW, blackboard="\n## Dev\n\nnotes\n")
    log = _ticket(repo, **kwargs).parent / "events.log"
    append_log(load_config(repo), "demo", "human:marc", "one\r\ntwo")
    append_log(load_config(repo), "demo", "system", _record())
    expected = _show(repo)

    _ticket(repo, newline="\r\n", **kwargs)
    log.write_bytes(log.read_bytes().replace(b"\n", b"\r\n"))

    assert b"\r\n" in log.read_bytes()
    assert _show(repo) == expected
    assert "\r" not in expected


def test_text_keeps_refs_links_fenced_headings_and_preamble(repo: Path) -> None:
    long_heading = "A heading " + "that goes on " * 10 + "to the end"
    _ticket(repo, body=dedent("""\
        <!-- guide comment -->

        Lead text.

        ## Description

        Run `coga show` on <ref> now, see [docs](https://example.com/x).

        ```
        ## not a header
        ```

        | a | b |
        | - | - |
        | ~~old~~ | """) + "x" * 100 + f" |\n\n## {long_heading}\n\nEnd.\n")
    out = _show(repo, width=80)
    assert "guide comment" not in out
    assert out.index("━━ Text ━") < out.index("Lead text.") < out.index("━━ Description")
    assert "on <ref> now" in out
    assert "https://example.com/x" in out
    assert "## not a header" in out and "━━ not a header" not in out
    assert out.count("x" * 10) and "…" not in out
    assert long_heading in _flat(out)


def test_output_fits_80_columns(repo: Path) -> None:
    _ticket(repo, fields=WORKFLOW + f"a_very_long_extension_field_name: {'v' * 200}\n")
    cfg = load_config(repo)
    append_log(cfg, "demo", "human:marc", "m" * 300)
    append_log(cfg, "demo", "system", _record(model="model-" + "n" * 60))
    out = _show(repo, width=80)
    assert max(len(line) for line in out.split("\n")) <= 80
    assert "".join(out.split()).count("m" * 300) == 1
    assert "cache write" in out and "108k" in out


def test_bootstrap_target_omits_task_only_lines(repo: Path) -> None:
    append_session_log(load_config(repo), "bootstrap/orient", "human:marc", "launched")
    out = _show(repo, "bootstrap/orient")
    assert "marc" in out and "launched" in out
    header = out.split("━━ History")[0]
    assert "Operator" not in header and "Validation" not in header
    assert "━━ Blackboard" not in out


@pytest.mark.parametrize(
    ("text", "error", "message"),
    [
        ("---\ntitle: [\n---\n\nbody\n", TicketError, "Invalid YAML frontmatter"),
        ("no frontmatter\n", TicketError, "must begin with YAML frontmatter"),
        ("---\ntitle: X\n---\n\nbody\n", TaskFileError, "missing its blackboard fence"),
    ],
)
def test_malformed_ticket_fails_without_output(
    repo: Path, text: str, error: type[Exception], message: str
) -> None:
    _ticket(repo).write_text(text, encoding="utf-8")
    with pytest.raises(error, match=message):
        _show(repo)
    result = report_cli(["show", "demo"])
    assert result.exit_code == 2
    assert message in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize(
    ("count", "expected"),
    [(0, "0"), (999, "999"), (1000, "1.0k"), (8_449, "8.4k"), (108_000, "108k"),
     (999_700, "1.0M"), (1_300_000, "1.3M")],
)
def test_token_counts(count: int, expected: str) -> None:
    assert show_report._tokens(count) == expected
