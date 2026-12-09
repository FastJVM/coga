"""Tests for the recurring sweep's autofix loop (`coga/recurring_autofix.py`)."""

from __future__ import annotations

import subprocess
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from coga import recurring_autofix as autofix
from coga.compose import _prompt_text
from coga.config import AgentType, load_config
from coga.recurring import DueScan, DueTask
from coga.recurring_autofix import (
    Analysis,
    RunRecord,
    TaskOutcome,
    blackboard_for_ref,
    build_analyze_command,
    build_prompt,
    parse_analysis,
    scan_lines_for_record,
)
from coga.tasks import TaskRef

from tests.test_recurring import (  # noqa: F401 — shared repo fixture
    _write_recurring,
    repo,
)


# --- parsing the analyst's reply ---------------------------------------------


def test_parses_a_clean_problem_reply() -> None:
    analysis = parse_analysis(
        "VERDICT: problem\n"
        "TITLE: Fix the branch-sweep recipe's timezone handling\n"
        "---\n"
        "The `branch-sweep` recipe exited 1 with a `ZoneInfoNotFoundError`.\n"
    )
    assert analysis.verdict == "problem"
    assert analysis.title == "Fix the branch-sweep recipe's timezone handling"
    assert analysis.body.startswith("The `branch-sweep` recipe exited 1")
    assert "---" not in analysis.body


def test_parse_demotes_analyst_headings_below_the_description() -> None:
    """The body becomes `## Description`; an analyst `##` would end it there."""
    analysis = parse_analysis(
        "VERDICT: problem\n"
        "TITLE: Fix the sweep crash\n"
        "---\n"
        "## What broke\n\nIt crashed.\n\n"
        "### Detail\n\n```markdown\n## Not a heading\n```\n\n"
        "## What a fix has to do\n\nCatch it.\n"
    )
    assert analysis.body == (
        "### What broke\n\nIt crashed.\n\n"
        "#### Detail\n\n```markdown\n## Not a heading\n```\n\n"
        "### What a fix has to do\n\nCatch it."
    )


def test_parse_leaves_shallow_enough_headings_alone() -> None:
    body = "Prose.\n\n### Evidence\n\n#### Log\n\nLine."
    analysis = parse_analysis(f"VERDICT: problem\nTITLE: T\n---\n{body}\n")
    assert analysis.body == body


def test_parses_ok_and_duplicate_verdicts() -> None:
    assert parse_analysis("VERDICT: ok\n").verdict == "ok"
    dup = parse_analysis("VERDICT: duplicate\nDUPLICATE: autofix/branch-sweep-tz\n")
    assert dup.verdict == "duplicate"
    assert dup.duplicate_of == "autofix/branch-sweep-tz"


def test_unparseable_reply_surfaces_as_a_problem() -> None:
    """A broken analyst must not silently swallow the run it was hired to read."""
    analysis = parse_analysis("the branch-sweep recipe blew up and I forgot the format")
    assert analysis.verdict == "problem"
    assert analysis.title == "the branch-sweep recipe blew up and I forgot the format"
    assert "branch-sweep recipe blew up" in analysis.body


def test_long_titles_are_clipped_to_one_line() -> None:
    analysis = parse_analysis(
        "VERDICT: problem\nTITLE: " + "fix the thing " * 20 + "\n---\nbody\n"
    )
    assert len(analysis.title) <= 70
    assert "\n" not in analysis.title


# --- the argv for the one-shot call ------------------------------------------


def test_known_clis_get_built_in_one_shot_argv() -> None:
    claude = AgentType(name="claude", cli="claude", file="CLAUDE.md", mode="local")
    assert build_analyze_command(claude, "hello") == ["claude", "-p", "hello"]
    codex = AgentType(name="codex", cli="codex", file="AGENTS.md", mode="local")
    assert build_analyze_command(codex, "hello") == ["codex", "exec", "hello"]


def test_configured_analyze_template_wins() -> None:
    agent = AgentType(
        name="custom",
        cli="mycli",
        file="AGENTS.md",
        mode="local",
        analyze="--batch --input {prompt}",
    )
    assert build_analyze_command(agent, "hi") == [
        "mycli",
        "--batch",
        "--input",
        "hi",
    ]


def test_unknown_cli_without_a_template_refuses_rather_than_guessing() -> None:
    """A positional fallback would open a REPL nobody can drive — the exact hang
    this loop exists to report."""
    agent = AgentType(name="weird", cli="weirdcli", file="AGENTS.md", mode="local")
    with pytest.raises(autofix.AutofixUnavailable) as exc:
        build_analyze_command(agent, "hi")
    message = str(exc.value)
    assert "analyze" in message
    assert "coga.toml or coga.local.toml" in message


def test_missing_analysis_cli_uses_the_shared_coga_toml_remedy(
    cfg_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """This check once carried its own wording, which drifted from every other
    point of need. It must route through the shared message so agent CLIs are
    only ever a `coga.toml` matter."""
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: None)

    with pytest.raises(autofix.AutofixUnavailable) as exc:
        autofix.analyze_record(cfg_repo, "healthy run")

    message = str(exc.value)
    assert "not found." in message
    assert "in coga.toml" in message
    assert "[agents." in message
    assert "cannot be analyzed" in message
    assert "PATH" not in message


def test_analysis_agent_does_not_inherit_1password_auth(
    cfg_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    op_auth = ("OP_SERVICE_ACCOUNT_TOKEN", "OP_CONNECT_TOKEN", "OP_CONNECT_HOST", "OP_SESSION_my")
    for key in op_auth:
        monkeypatch.setenv(key, "secret")
    envs: list[dict[str, str]] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        envs.append(kwargs["env"])
        return subprocess.CompletedProcess(cmd, 0, "VERDICT: ok\n", "")

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")

    assert autofix.analyze_record(cfg_repo, "healthy run").verdict == "ok"
    assert envs and all(not [k for k in env if k in op_auth] for env in envs)


def test_a_working_claude_api_key_is_used_without_an_auth_probe(
    cfg_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "working-key")
    calls: list[tuple[list[str], dict[str, str]]] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append((cmd, kwargs["env"]))
        return subprocess.CompletedProcess(
            cmd,
            0,
            "VERDICT: problem\n"
            "TITLE: Fix the exhausted downstream key\n"
            "---\n"
            "The run reported: Credit balance is too low.\n",
            "",
        )

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")

    assert autofix.analyze_record(cfg_repo, "failing run").verdict == "problem"
    assert len(calls) == 1
    assert calls[0][1]["ANTHROPIC_API_KEY"] == "working-key"


def test_claude_billing_failure_retries_with_a_verified_subscription(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, capfd
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "out-of-credit-key")
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    monkeypatch.delenv("ANTHROPIC_CUSTOM_HEADERS", raising=False)
    calls: list[tuple[list[str], dict[str, str]]] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        env = kwargs["env"]
        calls.append((cmd, env))
        if cmd[1:] == ["auth", "status"]:
            return subprocess.CompletedProcess(
                cmd,
                0,
                '{"loggedIn":true,"authMethod":"claude.ai",'
                '"apiProvider":"firstParty","subscriptionType":"max",'
                '"forcedLoginMethod":"claudeai"}',
                "",
            )
        analysis_attempt = sum(
            previous[0][1:] != ["auth", "status"] for previous in calls
        )
        if analysis_attempt == 1:
            return subprocess.CompletedProcess(
                cmd, 1, "Credit balance is too low", ""
            )
        return subprocess.CompletedProcess(cmd, 0, "VERDICT: ok\n", "")

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")

    assert autofix.analyze_record(cfg_repo, "healthy run").verdict == "ok"
    assert [cmd[1:] == ["auth", "status"] for cmd, _env in calls] == [
        False,
        True,
        False,
    ]
    assert calls[0][1]["ANTHROPIC_API_KEY"] == "out-of-credit-key"
    assert "ANTHROPIC_API_KEY" not in calls[1][1]
    assert "ANTHROPIC_API_KEY" not in calls[2][1]
    assert "retrying with the signed-in claude.ai subscription" in (
        capfd.readouterr().err
    )


@pytest.mark.parametrize(
    "status_payload",
    (
        '{"loggedIn":false,"authMethod":"none"}',
        '{"loggedIn":true,"authMethod":"claude.ai",'
        '"subscriptionType":null}',
        '{"loggedIn":true,"authMethod":"claude.ai",'
        '"subscriptionType":"max","forcedLoginMethod":"console"}',
        '{"loggedIn":true,"authMethod":"claude.ai",'
        '"subscriptionType":"max","apiKeySource":"apiKeyHelper"}',
    ),
    ids=("signed-out", "no-entitlement", "forced-console", "other-api-key"),
)
def test_claude_api_key_failure_stays_loud_without_a_usable_subscription(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, status_payload: str
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "out-of-credit-key")
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    monkeypatch.delenv("ANTHROPIC_CUSTOM_HEADERS", raising=False)
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(cmd)
        if cmd[1:] == ["auth", "status"]:
            return subprocess.CompletedProcess(cmd, 0, status_payload, "")
        return subprocess.CompletedProcess(cmd, 1, "Credit balance is too low", "")

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")

    with pytest.raises(autofix.AutofixUnavailable, match="Credit balance"):
        autofix.analyze_record(cfg_repo, "healthy run")
    assert [cmd[1:] == ["auth", "status"] for cmd in calls] == [False, True]


def test_a_custom_claude_analyze_argv_never_switches_authentication(
    cfg_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "out-of-credit-key")
    cfg_repo.agents["claude"] = replace(
        cfg_repo.agents["claude"],
        analyze="--settings analyst-settings.json -p {prompt}",
    )
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, "Credit balance is too low", "")

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")

    with pytest.raises(autofix.AutofixUnavailable, match="Credit balance"):
        autofix.analyze_record(cfg_repo, "healthy run")
    assert len(calls) == 1
    assert "--settings" in calls[0]


@pytest.mark.parametrize(
    "routing_env", ("ANTHROPIC_BASE_URL", "ANTHROPIC_CUSTOM_HEADERS")
)
def test_custom_claude_auth_routing_never_switches_authentication(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, routing_env: str
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "out-of-credit-key")
    monkeypatch.setenv(routing_env, "configured")
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, "Credit balance is too low", "")

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")

    with pytest.raises(autofix.AutofixUnavailable, match="Credit balance"):
        autofix.analyze_record(cfg_repo, "healthy run")
    assert len(calls) == 1


def test_an_unrelated_claude_failure_never_switches_authentication(
    cfg_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "configured-key")
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, "network unavailable", "")

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")

    with pytest.raises(autofix.AutofixUnavailable, match="network unavailable"):
        autofix.analyze_record(cfg_repo, "healthy run")
    assert len(calls) == 1


# --- what a failed analyst reports, and what it is handed --------------------


def test_a_failed_analyst_reports_both_streams_labelled(
    cfg_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`stderr or stdout` hid the real cause on stdout behind an unrelated
    stderr warning (the 20260825T105618 sweep). Both streams, each labelled."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        return subprocess.CompletedProcess(
            cmd,
            1,
            "Credit balance is too low\n",
            "⚠ claude.ai connectors are disabled because ANTHROPIC_API_KEY "
            "or another auth source is set\n",
        )

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")

    with pytest.raises(autofix.AutofixUnavailable) as exc:
        autofix.analyze_record(cfg_repo, "failing run")
    message = str(exc.value)
    assert message.startswith("claude exited 1:")
    assert "stdout: Credit balance is too low" in message
    assert "stderr: ⚠ claude.ai connectors are disabled" in message
    assert message.index("stdout:") < message.index("stderr:")


def test_a_failed_analyst_omits_an_empty_stream_rather_than_labelling_it(
    cfg_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        return subprocess.CompletedProcess(cmd, 2, "", "usage: claude [options]\n")

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")

    with pytest.raises(autofix.AutofixUnavailable) as exc:
        autofix.analyze_record(cfg_repo, "failing run")
    message = str(exc.value)
    assert "stderr: usage: claude [options]" in message
    assert "stdout:" not in message


def test_each_stream_keeps_its_own_tail() -> None:
    """A chatty stderr must not crowd the cause out of stdout: the 500-char
    tail applies per stream, not to the pair."""
    result = subprocess.CompletedProcess(
        ["claude"], 1, "x" * 600 + "CAUSE", "y" * 600 + "WARNING"
    )
    detail = autofix._labelled_streams(result)
    assert detail.count("[... truncated ...]") == 2
    assert "CAUSE" in detail
    assert "WARNING" in detail


def test_the_analyst_never_inherits_the_sweeps_stdin(
    cfg_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`codex exec` appends a piped stdin to the prompt as a `<stdin>` block,
    so an inherited pipe would graft unrelated bytes onto the analysis."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    stdins: list[object] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        stdins.append(kwargs.get("stdin"))
        return subprocess.CompletedProcess(cmd, 0, "VERDICT: ok\n", "")

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")

    assert autofix.analyze_record(cfg_repo, "healthy run").verdict == "ok"
    assert stdins == [subprocess.DEVNULL]


def test_the_auth_probe_never_inherits_stdin_either(
    cfg_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "exhausted-key")
    stdins: list[object] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        stdins.append(kwargs.get("stdin"))
        if cmd[1:] == ["auth", "status"]:
            return subprocess.CompletedProcess(cmd, 1, "", "not logged in")
        return subprocess.CompletedProcess(cmd, 1, "Credit balance is too low", "")

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")

    with pytest.raises(autofix.AutofixUnavailable, match="Credit balance"):
        autofix.analyze_record(cfg_repo, "failing run")
    assert stdins == [subprocess.DEVNULL, subprocess.DEVNULL]


# --- which agent analyzes: --agent > [autofix].agent > default_agent() --------


def _with_codex_and_autofix_agent(repo: Path, agent: str) -> None:
    toml = repo / "coga.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8")
        + '\n[agents.codex]\ncli = "codex"\nfile = "AGENTS.md"\n'
        + f'\n[autofix]\nagent = "{agent}"\n',
        encoding="utf-8", newline="\n",
    )


def test_the_autofix_agent_key_beats_the_first_declared_default(repo: Path) -> None:
    """`[autofix].agent` is the narrow lever: it moves the analyst and nothing
    else, so the default (claude, first-declared) still covers ticket creation."""
    _with_codex_and_autofix_agent(repo, "codex")
    cfg = load_config(repo)
    assert cfg.default_agent().name == "claude"
    assert autofix._analyze_agent(cfg, None).name == "codex"


def test_the_explicit_agent_override_beats_the_autofix_agent_key(repo: Path) -> None:
    _with_codex_and_autofix_agent(repo, "codex")
    cfg = load_config(repo)
    assert autofix._analyze_agent(cfg, "claude").name == "claude"


def test_without_the_key_the_analyst_keeps_the_first_declared_default(
    cfg_repo,
) -> None:
    assert cfg_repo.autofix_agent is None
    assert autofix._analyze_agent(cfg_repo, None).name == "claude"


def test_without_the_autofix_key_the_analyst_follows_the_default_agent_key(
    repo: Path,
) -> None:
    toml = repo / "coga.toml"
    toml.write_text(
        'default_agent = "codex"\n'
        + toml.read_text(encoding="utf-8")
        + '\n[agents.codex]\ncli = "codex"\nfile = "AGENTS.md"\n',
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    assert cfg.autofix_agent is None
    assert autofix._analyze_agent(cfg, None).name == "codex"


def test_the_analysis_argv_follows_the_autofix_agent(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end: the one-shot argv is built for the configured analyst."""
    _with_codex_and_autofix_agent(repo, "codex")
    cfg = load_config(repo)
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "VERDICT: ok\n", "")

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: f"/usr/bin/{_cli}")

    assert autofix.analyze_record(cfg, "healthy run").verdict == "ok"
    assert calls[0][:2] == ["codex", "exec"]


# --- one timeout budget across the fallback -----------------------------------
#
# `COGA_AUTOFIX_TIMEOUT` is documented as the bound on the analysis call, so the
# retry path must not be able to double it (or add the auth probe on top). These
# drive a fake clock so the assertions are on the timeouts actually handed to
# each subprocess rather than on wall time.


class _FakeClock:
    """A `time` stand-in whose monotonic reading only moves when told to."""

    def __init__(self) -> None:
        self.now = 1_000.0

    def monotonic(self) -> float:
        return self.now


def _auth_fallback_calls(
    monkeypatch: pytest.MonkeyPatch,
    *,
    spend: dict[str, float],
    retry_returncode: int = 0,
    retry_stdout: str = "VERDICT: ok\n",
) -> tuple[_FakeClock, list[tuple[list[str], float | None]]]:
    """Fake a failing API-key call, an entitled auth probe, and the retry.

    `spend` says how many seconds each leg burns off the clock, keyed
    `first` / `probe` / `retry`. Returns the clock plus every `(cmd, timeout)`
    the module asked `subprocess.run` for.
    """
    monkeypatch.setenv("ANTHROPIC_API_KEY", "out-of-credit-key")
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    monkeypatch.delenv("ANTHROPIC_CUSTOM_HEADERS", raising=False)
    clock = _FakeClock()
    seen: list[tuple[list[str], float | None]] = []

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        timeout = kwargs.get("timeout")
        seen.append((cmd, timeout))
        if cmd[1:] == ["auth", "status"]:
            clock.now += spend.get("probe", 0.0)
            return subprocess.CompletedProcess(
                cmd,
                0,
                '{"loggedIn":true,"authMethod":"claude.ai",'
                '"apiProvider":"firstParty","subscriptionType":"max",'
                '"forcedLoginMethod":"claudeai"}',
                "",
            )
        analyses = sum(1 for prev, _t in seen if prev[1:] != ["auth", "status"])
        if analyses == 1:
            clock.now += spend.get("first", 0.0)
            return subprocess.CompletedProcess(
                cmd, 1, "Credit balance is too low", ""
            )
        clock.now += spend.get("retry", 0.0)
        if retry_returncode:
            raise subprocess.TimeoutExpired(cmd, timeout or 0.0)
        return subprocess.CompletedProcess(cmd, retry_returncode, retry_stdout, "")

    monkeypatch.setattr(autofix, "time", clock)
    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")
    return clock, seen


def test_the_subscription_retry_spends_the_remaining_budget_not_a_fresh_one(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, capfd
) -> None:
    """The documented bound is on the analysis, not on each subprocess in it."""
    monkeypatch.setenv("COGA_AUTOFIX_TIMEOUT", "100")
    _clock, seen = _auth_fallback_calls(
        monkeypatch, spend={"first": 95.0, "probe": 2.0}
    )

    assert autofix.analyze_record(cfg_repo, "failing run").verdict == "ok"
    first, probe, retry = seen
    assert first[1] == pytest.approx(100.0)
    # Only 5s of the budget is left, so the deadline beats the 10s probe cap...
    assert probe[1] == pytest.approx(5.0)
    # ...and the retry gets what the probe left, not a second full budget.
    assert retry[1] == pytest.approx(3.0)
    assert retry[1] < 100.0


def test_the_auth_probe_keeps_its_own_cap_inside_a_large_budget(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, capfd
) -> None:
    """A hung status call must not eat the budget the retry still needs."""
    monkeypatch.setenv("COGA_AUTOFIX_TIMEOUT", "300")
    _clock, seen = _auth_fallback_calls(
        monkeypatch, spend={"first": 10.0, "probe": 1.0}
    )

    assert autofix.analyze_record(cfg_repo, "failing run").verdict == "ok"
    _first, probe, retry = seen
    assert probe[1] == pytest.approx(10.0)
    assert retry[1] == pytest.approx(289.0)
    capfd.readouterr()


def test_a_spent_budget_declines_the_fallback_and_keeps_the_first_failure(
    cfg_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No budget left is not a reason to start two more subprocesses."""
    monkeypatch.setenv("COGA_AUTOFIX_TIMEOUT", "30")
    _clock, seen = _auth_fallback_calls(
        monkeypatch, spend={"first": 30.0}
    )

    with pytest.raises(
        autofix.AutofixUnavailable, match="Credit balance is too low"
    ):
        autofix.analyze_record(cfg_repo, "failing run")
    assert [cmd[1:] == ["auth", "status"] for cmd, _t in seen] == [False]


def test_a_timed_out_retry_reports_the_configured_bound(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, capfd
) -> None:
    """The operator set 100s; a retry that inherited 8s did not fail 'within 8s'."""
    monkeypatch.setenv("COGA_AUTOFIX_TIMEOUT", "100")
    _clock, _seen = _auth_fallback_calls(
        monkeypatch,
        spend={"first": 90.0, "probe": 2.0},
        retry_returncode=1,
    )

    with pytest.raises(autofix.AutofixUnavailable) as exc:
        autofix.analyze_record(cfg_repo, "failing run")
    assert "did not answer within 100s" in str(exc.value)
    capfd.readouterr()


def test_a_disarmed_budget_leaves_the_whole_fallback_unbounded(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, capfd
) -> None:
    """`COGA_AUTOFIX_TIMEOUT=0` disarms the analysis; the probe keeps its cap."""
    monkeypatch.setenv("COGA_AUTOFIX_TIMEOUT", "0")
    _clock, seen = _auth_fallback_calls(
        monkeypatch, spend={"first": 5_000.0, "probe": 5.0}
    )

    assert autofix.analyze_record(cfg_repo, "failing run").verdict == "ok"
    first, probe, retry = seen
    assert first[1] is None
    assert probe[1] == pytest.approx(10.0)
    assert retry[1] is None
    capfd.readouterr()


# --- the run record ------------------------------------------------------------


def _record() -> RunRecord:
    record = RunRecord(started=datetime(2026, 8, 24, 9, 0, 0), repo="coga")
    record.scan_lines = ["branch-sweep        ready (Mon 09:00)      launch"]
    record.add(
        TaskOutcome(
            template="branch-sweep",
            slug="recurring/branch-sweep",
            result="failed",
            exit_code=1,
            final_status="active",
            blackboard="## Branch sweep\n\nTraceback...\nZoneInfoNotFoundError\n",
        )
    )
    record.add(
        TaskOutcome(
            template="dream",
            slug="recurring/dream",
            result="completed",
            final_status="done",
        )
    )
    return record


def test_record_renders_outcomes_and_flags_problems() -> None:
    record = _record()
    assert [o.slug for o in record.problems] == ["recurring/branch-sweep"]
    text = record.render()
    assert "recurring/branch-sweep — failed" in text
    assert "exit code: 1" in text
    assert "ZoneInfoNotFoundError" in text
    assert "recurring/dream — completed" in text


def test_record_counts_template_errors_as_problems() -> None:
    """A non-empty `## Template errors` section must not read `problems: 0`."""
    record = RunRecord(
        started=datetime(2026, 8, 24, 9, 0, 0),
        scan_errors=[("bad-cron", "`schedule` is not a valid cron expression")],
    )
    text = record.render()
    assert "- problems: 1" in text
    assert "## Template errors" in text


def test_record_scan_gives_agent_refusals_a_row() -> None:
    """A refused agent template is a scan row, not a vanished template."""
    scan = DueScan(
        tasks=[],
        errors=[],
        agent_refusals=[
            ("autoclose-merged", datetime(2026, 8, 24, 8, 0, 0), "not run here")
        ],
        agent_refusal_label="control branch not checked out",
    )

    [line] = scan_lines_for_record(scan)

    assert line.startswith("autoclose-merged ")
    assert line.endswith("skip (control branch not checked out)")


def test_record_strips_ansi_and_keeps_the_tail_of_a_long_blackboard() -> None:
    record = RunRecord(started=datetime(2026, 8, 24, 9, 0, 0))
    record.add(
        TaskOutcome(
            template="noisy",
            slug="recurring/noisy",
            result="failed",
            exit_code=2,
            blackboard=(
                "\x1b[31m" + ("filler line\n" * 5000) + "the real error\x1b[0m\n"
            ),
        )
    )
    text = record.render()
    assert "\x1b[" not in text
    assert "the real error" in text
    assert "truncated" in text


def test_an_on_demand_run_is_not_labelled_a_sweep() -> None:
    """`coga dream` runs one template; calling that a sweep that scanned
    nothing would mislead the analyst about what it is reading."""
    record = RunRecord(
        started=datetime(2026, 8, 24, 9, 0, 0), repo="coga", on_demand="dream"
    )
    record.add(
        TaskOutcome(template="dream", slug="recurring/dream", result="completed")
    )
    text = record.render()
    assert "# Recurring launch: dream" in text
    assert "on-demand `coga recurring launch dream`" in text
    assert "templates scanned" not in text


def test_record_scan_reports_an_open_run_with_its_status() -> None:
    """An existing run ticket is an open run: a skip row naming its status."""
    task = DueTask(
        template="digest",
        ref=TaskRef(slug="digest", path=Path("/nowhere/digest"), directory="recurring"),
        last_fire=datetime(2026, 8, 26, 9, 0, 0),
        created=False,
        status="blocked",
        period_key="2026-08-26",
        open_run=True,
    )

    [line] = scan_lines_for_record(DueScan(tasks=[task], errors=[]))

    assert line.endswith("open run (blocked)")


def test_prompt_lists_open_autofix_tickets_for_dedupe() -> None:
    prompt = build_prompt(
        "run record here",
        [("autofix/branch-sweep-tz", "Fix the branch-sweep timezone", "active")],
    )
    assert "run record here" in prompt
    assert "autofix/branch-sweep-tz" in prompt
    assert "VERDICT:" in prompt


# --- reading what a run reported ----------------------------------------------


def test_blackboard_is_read_from_the_period_task(cfg_repo) -> None:
    """The record reads the run's own report channel, not console bytes."""
    from coga.create import create_task
    from coga.tasks import resolve_task

    created = create_task(
        cfg=cfg_repo,
        title="Period task",
        workflow_name=None,
        contexts=[],
        owner="tester",
        status="active",
    )
    ref = resolve_task(cfg_repo, created["slug"])
    ticket = ref.ticket_path.read_text(encoding="utf-8")
    ref.ticket_path.write_text(ticket + "\nvalidate-drift found 3 broken refs.\n", encoding="utf-8", newline="\n")

    assert "validate-drift found 3 broken refs." in blackboard_for_ref(ref)


def test_a_missing_or_reaped_task_still_leaves_an_outcome(cfg_repo) -> None:
    """A run worth analyzing must not be lost because its ticket went away."""
    assert blackboard_for_ref(None) == ""

    from coga.tasks import TaskRef

    gone = TaskRef(
        slug="ghost",
        path=cfg_repo.repo_root / "tasks" / "ghost",
        directory=None,
    )
    assert blackboard_for_ref(gone) == ""


# --- classifying one task's run -----------------------------------------------


def _ref_with_status(cfg, status: str):  # type: ignore[no-untyped-def]
    from coga.create import create_task
    from coga.tasks import resolve_task
    from coga.ticket import Ticket

    created = create_task(
        cfg=cfg,
        title=f"Period {status}",
        workflow_name=None,
        contexts=[],
        owner="tester",
        status="active",
    )
    ref = resolve_task(cfg, created["slug"])
    ticket = Ticket.read(ref.ticket_path)
    ticket.frontmatter["status"] = status
    ticket.write(ref.ticket_path)
    return ref


def test_a_script_that_closed_its_step_is_completed_not_unfinished(cfg_repo) -> None:
    """`kind == "script"` only means the deterministic phase ended the launch.

    The ordinary success — `ticket.py` closing the step itself — comes back as
    "script" too, so reading that as a failure reported every healthy template
    as unfinished.
    """
    from coga.recurring_runner import _task_outcome

    ref = _ref_with_status(cfg_repo, "done")
    outcome = _task_outcome(cfg_repo, "nightly-check", ref, kind="script")
    assert outcome.result == "completed"
    assert not outcome.is_problem


def test_a_script_that_stopped_early_is_unfinished(cfg_repo) -> None:
    from coga.recurring_runner import _task_outcome

    ref = _ref_with_status(cfg_repo, "active")
    outcome = _task_outcome(cfg_repo, "nightly-check", ref, kind="script")
    assert outcome.result == "unfinished"
    assert "before the step closed" in outcome.detail


def test_a_wedged_run_is_recorded_as_timed_out(cfg_repo) -> None:
    from coga.recurring_runner import _task_outcome

    ref = _ref_with_status(cfg_repo, "blocked")
    outcome = _task_outcome(cfg_repo, "nightly-check", ref, kind="timeout")
    assert outcome.result == "timed-out"
    assert outcome.is_problem


def test_done_run_with_late_teardown_is_completed(cfg_repo) -> None:
    from coga.recurring_runner import _task_outcome

    ref = _ref_with_status(cfg_repo, "done")
    outcome = _task_outcome(cfg_repo, "nightly-check", ref, kind="timeout", exit_code=124)
    assert outcome.result == "completed"
    assert outcome.final_status == "done"
    assert outcome.exit_code == 124  # Preserve the actual process result.
    assert "late teardown" in outcome.detail
    assert "done signal not observed" in outcome.detail
    assert not outcome.is_problem


def test_canceled_run_requires_human_disposition(cfg_repo) -> None:
    from coga.recurring_runner import _task_outcome

    ref = _ref_with_status(cfg_repo, "canceled")
    outcome = _task_outcome(cfg_repo, "nightly-check", ref, kind="timeout", exit_code=124)
    assert outcome.is_problem
    assert outcome.final_status == "canceled"


def test_missing_ticket_after_timeout_is_still_a_timeout(cfg_repo) -> None:
    from coga.recurring_runner import _task_outcome

    ref = _ref_with_status(cfg_repo, "done")
    ref.ticket_path.unlink()
    outcome = _task_outcome(cfg_repo, "nightly-check", ref, kind="timeout")
    assert outcome.result == "timed-out"
    assert outcome.is_problem


def test_a_blocked_script_phase_names_the_script(cfg_repo) -> None:
    from coga.recurring_runner import _task_outcome

    ref = _ref_with_status(cfg_repo, "blocked")
    outcome = _task_outcome(cfg_repo, "nightly-check", ref, kind="script")
    assert outcome.result == "unfinished"
    assert "`ticket.py` phase recorded a blocker" in outcome.detail


def test_a_blocked_agent_run_counts_as_a_problem(cfg_repo) -> None:
    """Dream ending blocked on stranded Retro work must not read `problems: 0`."""
    from coga.recurring_runner import _task_outcome

    ref = _ref_with_status(cfg_repo, "blocked")
    outcome = _task_outcome(cfg_repo, "dream", ref, kind="done")
    assert outcome.result == "unfinished"
    assert outcome.is_problem
    assert "the agent blocked on a human answer" in outcome.detail


def test_the_outcome_carries_the_run_blackboard(cfg_repo) -> None:
    from coga.recurring_runner import _task_outcome

    ref = _ref_with_status(cfg_repo, "done")
    ref.ticket_path.write_text(
        ref.ticket_path.read_text(encoding="utf-8") + "\nvalidate-drift found 3 broken refs.\n",
        encoding="utf-8", newline="\n",
    )
    outcome = _task_outcome(cfg_repo, "nightly-check", ref, kind="script")
    assert "validate-drift found 3 broken refs." in outcome.blackboard


# --- a firing that eats its own template --------------------------------------


def _fenced_template(repo: Path, name: str, *, description: str, notes: str) -> None:
    """A recurring template shaped the way the format requires: instructions
    above the fence, cross-run state below it."""
    _write_recurring(repo, name, f"""
        ---
        schedule: "0 8 * * 1"
        title: "{name}"
        ---

        ## Description

        {description}

        <!-- coga:blackboard -->

        ## Run Summary

        {notes}
        """)


def test_a_firing_that_rewrites_only_its_blackboard_is_clean(cfg_repo) -> None:
    """Writing cross-run state below the fence is what a firing is *supposed*
    to do, so it must not read as damage."""
    from coga.recurring_runner import _template_damage, _template_description

    _fenced_template(
        cfg_repo.repo_root, "sweeper", description="Rebase stale branches.", notes="W35."
    )
    before = _template_description(cfg_repo, "sweeper")
    _fenced_template(
        cfg_repo.repo_root, "sweeper", description="Rebase stale branches.", notes="W36."
    )

    assert before is not None
    assert _template_damage(before, _template_description(cfg_repo, "sweeper")) is None


def test_a_firing_that_overwrote_its_template_description_is_a_problem(
    cfg_repo,
) -> None:
    """The failure this guard exists for: the ticket reached `done`, so status
    alone reported the run `completed` and the sweep printed `problems: 0`."""
    from coga.recurring_runner import (
        _task_outcome,
        _template_damage,
        _template_description,
    )

    _fenced_template(
        cfg_repo.repo_root, "sweeper", description="Rebase stale branches.", notes="W35."
    )
    before = _template_description(cfg_repo, "sweeper")
    _fenced_template(
        cfg_repo.repo_root, "sweeper", description="W36 run: 5 branches.", notes="W36."
    )

    damage = _template_damage(before, _template_description(cfg_repo, "sweeper"))
    ref = _ref_with_status(cfg_repo, "done")
    outcome = _task_outcome(
        cfg_repo, "sweeper", ref, kind="script", template_damage=damage
    )

    assert outcome.final_status == "done"
    assert outcome.result == "damaged-template"
    assert outcome.is_problem
    assert "rewrote its recurring template's Description" in outcome.detail


def test_a_firing_that_ate_the_fence_names_the_composition_risk(cfg_repo) -> None:
    from coga.recurring_runner import (
        _task_outcome,
        _template_damage,
        _template_description,
    )

    _fenced_template(
        cfg_repo.repo_root, "sweeper", description="Rebase stale branches.", notes="W35."
    )
    before = _template_description(cfg_repo, "sweeper")
    _write_recurring(cfg_repo.repo_root, "sweeper", """
        ---
        schedule: "0 8 * * 1"
        title: "sweeper"
        ---

        ## Description

        W36 run: 5 branches.
        """, fence=False)

    damage = _template_damage(before, _template_description(cfg_repo, "sweeper"))
    outcome = _task_outcome(
        cfg_repo,
        "sweeper",
        _ref_with_status(cfg_repo, "done"),
        kind="script",
        template_damage=damage,
    )

    assert outcome.result == "damaged-template"
    assert "compose this run's output as its instructions" in outcome.detail


def test_a_template_that_never_had_a_fence_is_not_blamed_on_this_run(
    cfg_repo,
) -> None:
    """No baseline means no verdict. A template that was already fence-less is
    `coga validate`'s `recurring-template-fence` finding, not this firing's."""
    from coga.recurring_runner import _template_damage, _template_description

    _write_recurring(cfg_repo.repo_root, "fenceless", """
        ---
        schedule: "0 8 * * 1"
        title: "fenceless"
        ---

        ## Description

        Hand-authored, predates the single-file format.
        """, fence=False)

    before = _template_description(cfg_repo, "fenceless")
    assert before is None
    assert _template_damage(before, _template_description(cfg_repo, "fenceless")) is None


def test_an_unreadable_template_does_not_abort_the_sweep(cfg_repo) -> None:
    """A check that only observes must never be the thing that crashes the run.

    `Ticket.read` goes through `read_text`, so non-UTF-8 bytes raise
    `UnicodeDecodeError` — a `ValueError`, not an `OSError`.
    """
    from coga.recurring_runner import _template_description

    _fenced_template(
        cfg_repo.repo_root, "sweeper", description="Rebase stale branches.", notes="W35."
    )
    path = cfg_repo.repo_root / "recurring" / "sweeper" / "ticket.md"
    path.write_bytes(b"---\ntitle: \xff\xfe broken\n---\n")

    assert _template_description(cfg_repo, "sweeper") is None


def test_a_missing_template_directory_yields_no_baseline(cfg_repo) -> None:
    from coga.recurring_runner import _template_description

    assert _template_description(cfg_repo, "never-existed") is None


# --- the loop end to end -------------------------------------------------------


@pytest.fixture
def cfg_repo(repo: Path):  # noqa: F811 — the shared recurring fixture
    return load_config(repo)


def _fake_agent_reply(
    monkeypatch, reply: str, *, returncode: int = 0
) -> list[list[str]]:
    calls: list[list[str]] = []
    real_run = subprocess.run

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        if cmd[0] not in {"claude", "codex"}:
            return real_run(cmd, **kwargs)
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode, reply, "")

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")
    return calls


@pytest.mark.parametrize("settings", ["", "\n[autofix]\ncontexts = []\n"])
def test_run_autofix_creates_an_active_ticket_in_the_autofix_directory(
    repo: Path, settings: str, monkeypatch: pytest.MonkeyPatch, autofix_enabled,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from coga.ticket import Ticket

    toml = repo / "coga.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + settings, encoding="utf-8", newline="\n")
    cfg_repo = load_config(repo)
    calls = _fake_agent_reply(
        monkeypatch,
        "VERDICT: problem\n"
        "TITLE: Fix the branch-sweep recipe timezone crash\n"
        "---\n"
        "`branch-sweep` exited 1 with ZoneInfoNotFoundError.\n",
    )
    posts: list[str] = []
    monkeypatch.setattr(autofix, "post", lambda cfg, msg, **kw: posts.append(msg))

    autofix.run_autofix(cfg_repo, _record())

    assert len(calls) == 1
    task_dir = cfg_repo.repo_root / "tasks" / "autofix"
    created = list(task_dir.iterdir())
    assert len(created) == 1
    ticket = (created[0] / "ticket.md").read_text(encoding="utf-8")
    assert "status: active" in ticket
    assert "Fix the branch-sweep recipe timezone crash" in ticket
    # A single-agent repo has no `other-agent` peer, so the ticket falls back
    # to self-review rather than stalling at `unresolvable-step-assignee`.
    assert "code/with-self-review" in ticket
    assert "no peer agent resolves" in capsys.readouterr().err
    assert Ticket.read(created[0] / "ticket.md").contexts == []
    assert Ticket.read(created[0] / "ticket.md").frontmatter["agent"] == "claude"
    # The run that produced the finding travels with the ticket.
    assert "ZoneInfoNotFoundError" in (created[0] / "run-log.md").read_text(encoding="utf-8")
    assert posts and "autofix created" in posts[0]


@pytest.fixture
def autofix_contexts_repo(repo: Path) -> Path:
    """A repo with local triage guidance, a local override, and a bundled ref."""
    for ref in ("team/triage", "coga/architecture"):
        path = repo / "contexts" / ref / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"---\nname: {ref}\ndescription: Repo triage policy.\n---\n"
            f"Use this repo's {ref} guidance to diagnose the failure.\n",
            encoding="utf-8", newline="\n",
        )
    toml = repo / "coga.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8")
        + '\n[agents.codex]\ncli = "codex"\nfile = "AGENTS.md"\n'
        + '\n[autofix]\ncontexts = ["team/triage", "coga/architecture", "coga/context-layout"]\n',
        encoding="utf-8", newline="\n",
    )
    return repo


@pytest.mark.parametrize("analyst", [None, "codex"])
def test_run_autofix_attaches_and_composes_repo_default_contexts(
    autofix_contexts_repo: Path, analyst: str | None,
    monkeypatch: pytest.MonkeyPatch, autofix_enabled,
) -> None:
    from coga.compose import compose_prompt_report
    from coga.paths import bootstrap_context_path
    from coga.tasks import list_tasks, read_ticket

    repo = autofix_contexts_repo
    if analyst is not None:
        toml = repo / "coga.toml"
        toml.write_text(toml.read_text(encoding="utf-8") + f'agent = "{analyst}"\n', encoding="utf-8", newline="\n")
    cfg = load_config(repo)
    calls = _fake_agent_reply(
        monkeypatch, "VERDICT: problem\nTITLE: Fix the sweep crash\n---\nIt crashed.\n"
    )
    monkeypatch.setattr(autofix, "post", lambda cfg, msg, **kw: None)

    autofix.run_autofix(cfg, _record())

    ref = next(t for t in list_tasks(cfg) if t.directory == "autofix")
    ticket = read_ticket(ref)
    refs = ["team/triage", "coga/architecture", "coga/context-layout"]
    assert ticket.frontmatter["contexts"] == refs
    assert ticket.frontmatter["agent"] == "claude"
    assert calls[0][0] == (analyst or "claude")
    assert ticket.frontmatter["status"] == "active"
    assert ticket.frontmatter["workflow"]["name"] == "code/with-review"
    assert "ZoneInfoNotFoundError" in (ref.ticket_path.parent / "run-log.md").read_text(encoding="utf-8")

    report = compose_prompt_report(cfg, ref, ticket)
    layers = [layer for layer in report.layers if layer.layer == "ticket_context"]
    assert [layer.ref for layer in layers] == refs
    assert [layer.text for layer in layers] == [
        _prompt_text(path.read_text(encoding="utf-8"), drop_title=True)
        for path in (
            repo / "contexts" / "team" / "triage" / "SKILL.md",
            repo / "contexts" / "coga" / "architecture" / "SKILL.md",
            bootstrap_context_path(cfg, "coga/context-layout"),
        )
    ]
    assert "Use this repo's team/triage guidance" in layers[0].text


def test_autofix_context_defaults_leave_existing_tickets_unchanged(cfg_repo) -> None:
    from coga.ticket import Ticket

    _, old_dir = autofix.create_autofix_ticket(
        cfg_repo, Analysis(verdict="problem", title="Old failure", body="Old finding."),
        run_log="Old run.",
    )
    old_bytes = (old_dir / "ticket.md").read_bytes()
    toml = cfg_repo.repo_root / "coga.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + '\n[autofix]\ncontexts = ["coga/architecture"]\n', encoding="utf-8", newline="\n")

    _, new_dir = autofix.create_autofix_ticket(
        load_config(cfg_repo.repo_root),
        Analysis(verdict="problem", title="New failure", body="New finding."),
        run_log="New run.",
    )

    assert Ticket.read(new_dir / "ticket.md").contexts == ["coga/architecture"]
    assert (old_dir / "ticket.md").read_bytes() == old_bytes


def test_run_autofix_composes_an_h2_headed_write_up_in_full(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled
) -> None:
    """Whatever headings the analyst picks, the whole write-up reaches the
    `task_description` layer `coga launch --prompt-report` sizes."""
    from coga.compose import compose_prompt_report
    from coga.tasks import list_tasks, read_ticket

    _fake_agent_reply(
        monkeypatch,
        "VERDICT: problem\n"
        "TITLE: Fix the branch-sweep recipe timezone crash\n"
        "---\n"
        "## What broke\n\n`branch-sweep` exited 1.\n\n"
        "## Evidence\n\nZoneInfoNotFoundError in the record.\n\n"
        "## What a fix has to do\n\nLoad tzdata.\n",
    )
    monkeypatch.setattr(autofix, "post", lambda cfg, msg, **kw: None)

    autofix.run_autofix(cfg_repo, _record())

    ref = next(t for t in list_tasks(cfg_repo) if t.directory == "autofix")
    report = compose_prompt_report(cfg_repo, ref, read_ticket(ref))
    description = next(
        layer.text for layer in report.layers if layer.layer == "task_description"
    )
    for part in (
        "### What broke\n\n`branch-sweep` exited 1.",
        "### Evidence\n\nZoneInfoNotFoundError in the record.",
        "### What a fix has to do\n\nLoad tzdata.",
        "not a verified diagnosis",
    ):
        assert part in description


def test_run_autofix_creates_nothing_on_an_ok_verdict(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled
) -> None:
    _fake_agent_reply(monkeypatch, "VERDICT: ok\n")
    autofix.run_autofix(cfg_repo, _record())
    assert not (cfg_repo.repo_root / "tasks" / "autofix").exists()


def test_run_autofix_creates_nothing_for_an_already_ticketed_problem(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled
) -> None:
    _fake_agent_reply(
        monkeypatch, "VERDICT: duplicate\nDUPLICATE: autofix/branch-sweep-tz\n"
    )
    autofix.run_autofix(cfg_repo, _record())
    assert not (cfg_repo.repo_root / "tasks" / "autofix").exists()


def test_a_failing_analyst_never_breaks_the_sweep(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled, capfd
) -> None:
    _fake_agent_reply(monkeypatch, "", returncode=1)
    autofix.run_autofix(cfg_repo, _record())  # must not raise
    assert "analysis skipped" in capfd.readouterr().err
    assert not (cfg_repo.repo_root / "tasks" / "autofix").exists()


def test_a_hung_analyst_is_bounded_by_a_timeout(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled, capfd
) -> None:
    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout") or 300)

    monkeypatch.setattr(autofix.subprocess, "run", fake_run)
    monkeypatch.setattr(autofix.shutil, "which", lambda _cli: "/usr/bin/claude")
    autofix.run_autofix(cfg_repo, _record())
    assert "did not answer within" in capfd.readouterr().err


def test_env_switch_disables_the_loop(
    cfg_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COGA_AUTOFIX", "0")

    def unreachable(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("the disabled loop ran an analysis")

    monkeypatch.setattr(autofix, "analyze_record", unreachable)
    autofix.run_autofix(cfg_repo, _record())


def test_an_empty_record_is_not_worth_a_call(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled
) -> None:
    """An early refusal never scanned anything; there is no run to analyze."""

    def unreachable(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("analyzed a sweep that never ran")

    monkeypatch.setattr(autofix, "analyze_record", unreachable)
    autofix.run_autofix(cfg_repo, RunRecord(started=datetime(2026, 8, 24, 9, 0)))


def test_the_run_log_is_written_machine_locally_even_without_a_ticket(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled
) -> None:
    _fake_agent_reply(monkeypatch, "VERDICT: ok\n")
    autofix.run_autofix(cfg_repo, _record())
    logs = list((cfg_repo.repo_root / ".coga" / "recurring-runs").glob("*.md"))
    assert len(logs) == 1
    assert "ZoneInfoNotFoundError" in logs[0].read_text(encoding="utf-8")


# --- the on-demand entry point -------------------------------------------------


def test_on_demand_launch_closes_the_same_loop(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled
) -> None:
    """`coga recurring launch <name>` — and so `coga dream` — analyzes its run.

    It creates and launches a real template, so a wedge or a failed
    `ticket.py` there is exactly as worth ticketing as one in the sweep.
    """
    from coga import recurring_runner
    from coga.launch import LaunchResult

    from coga.ticket import Ticket

    ref = _ref_with_status(cfg_repo, "active")

    def finishing_launch(slug, **kwargs):  # type: ignore[no-untyped-def]
        ticket = Ticket.read(ref.ticket_path)
        ticket.frontmatter["status"] = "done"
        ticket.write(ref.ticket_path)
        return LaunchResult(None)

    monkeypatch.setattr(
        "coga.launch.launch_recurring_period", finishing_launch
    )

    record = RunRecord(started=datetime(2026, 8, 24, 9, 0))
    ok = recurring_runner._launch_period(
        cfg_repo,
        ref,
        record=record,
        pub=recurring_runner._Publication(),
        template="nightly-check",
        period="2026-08-24",
        interactive=False,
        agent_override=None,
    )

    assert ok
    assert [o.result for o in record.outcomes] == ["completed"]
    assert record.outcomes[0].template == "nightly-check"


def test_an_on_demand_firing_that_eats_its_template_warns_without_autofix(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`coga dream` and friends fire through `_launch_period`, like the sweep.

    Dream is the actor that overwrote a template's Description in the first
    place, so the on-demand path is exactly where this must not be missed. The
    ticket still reaches `done`, and `COGA_AUTOFIX=0` must disable only the
    optional analyst — not the direct warning.
    """
    from coga import recurring_runner
    from coga.launch import LaunchResult

    from coga.ticket import Ticket

    monkeypatch.setenv("COGA_AUTOFIX", "0")

    _fenced_template(
        cfg_repo.repo_root, "sweeper", description="Rebase stale branches.", notes="W35."
    )
    ref = _ref_with_status(cfg_repo, "active")

    def eats_its_template(slug, **kwargs):  # type: ignore[no-untyped-def]
        _fenced_template(
            cfg_repo.repo_root,
            "sweeper",
            description="W36 run: 5 branches.",
            notes="W36.",
        )
        ticket = Ticket.read(ref.ticket_path)
        ticket.frontmatter["status"] = "done"
        ticket.write(ref.ticket_path)
        return LaunchResult(None)

    monkeypatch.setattr(
        "coga.launch.launch_recurring_period", eats_its_template
    )

    record = RunRecord(started=datetime(2026, 8, 24, 9, 0))
    assert not recurring_runner._launch_period(
        cfg_repo,
        ref,
        record=record,
        pub=recurring_runner._Publication(),
        template="sweeper",
        period="2026-W35",
        interactive=False,
        agent_override=None,
    )

    assert [o.result for o in record.outcomes] == ["damaged-template"]
    assert record.outcomes[0].final_status == "done"
    assert record.problems
    warning = capsys.readouterr().err
    assert "Recurring template 'sweeper' was damaged" in warning
    assert "Repair the template from git history before another firing" in warning


def test_an_on_demand_firing_that_leaves_its_template_alone_is_clean(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled
) -> None:
    """The guard must not turn every on-demand run into a reported problem."""
    from coga import recurring_runner
    from coga.launch import LaunchResult

    from coga.ticket import Ticket

    _fenced_template(
        cfg_repo.repo_root, "sweeper", description="Rebase stale branches.", notes="W35."
    )
    ref = _ref_with_status(cfg_repo, "active")

    def finishing_launch(slug, **kwargs):  # type: ignore[no-untyped-def]
        ticket = Ticket.read(ref.ticket_path)
        ticket.frontmatter["status"] = "done"
        ticket.write(ref.ticket_path)
        return LaunchResult(None)

    monkeypatch.setattr(
        "coga.launch.launch_recurring_period", finishing_launch
    )

    record = RunRecord(started=datetime(2026, 8, 24, 9, 0))
    assert recurring_runner._launch_period(
        cfg_repo,
        ref,
        record=record,
        pub=recurring_runner._Publication(),
        template="sweeper",
        period="2026-W35",
        interactive=False,
        agent_override=None,
    )

    assert [o.result for o in record.outcomes] == ["completed"]
    assert not record.problems


def test_a_run_that_is_not_active_is_refused_without_launching(
    cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled
) -> None:
    """Only a run this call created (active) is launched; anything else is a
    refusal the record and outcome line report."""
    from coga import recurring_runner
    from coga.launch import LaunchResult

    monkeypatch.setattr(
        "coga.launch.launch_recurring_period",
        lambda slug, **kwargs: pytest.fail("launched a parked template"),
    )

    ref = _ref_with_status(cfg_repo, "blocked")
    record = RunRecord(started=datetime(2026, 8, 24, 9, 0))
    assert not recurring_runner._launch_period(
        cfg_repo,
        ref,
        record=record,
        pub=recurring_runner._Publication(),
        template="nightly-check",
        period="2026-08-24",
        interactive=False,
        agent_override=None,
    )
    assert [o.result for o in record.outcomes] == ["refused"]
    assert "run is blocked; not launched" in record.outcomes[0].detail


# --- the bootstrap/autofix-analyze command ticket ------------------------------


_ANALYZE_TICKET = (
    Path(__file__).resolve().parents[1]
    / "src/coga/resources/templates/coga/bootstrap/autofix-analyze/ticket.py"
)


@pytest.fixture
def replay(cfg_repo, monkeypatch: pytest.MonkeyPatch):
    """The packaged replay script, loaded by path as launch would run it."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("coga_autofix_analyze_ticket", _ANALYZE_TICKET)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("COGA_COGA_OS_ROOT", str(cfg_repo.repo_root))
    monkeypatch.delenv("COGA_INVOCATION_CWD", raising=False)
    monkeypatch.delenv("COGA_SCRIPT_HELP", raising=False)
    return module


def _write_run(cfg_repo, name: str, text: str) -> Path:
    runs = cfg_repo.repo_root / ".coga" / "recurring-runs"
    runs.mkdir(parents=True, exist_ok=True)
    path = runs / name
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def test_replay_analyzes_the_latest_run_log_by_file_name(
    replay, cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled, capfd
) -> None:
    import os

    newest = _write_run(cfg_repo, "20260824T090000.md", "branch-sweep exited 1\n")
    older = _write_run(cfg_repo, "20260101T000000.md", "older run\n")
    # Selection is by stamped file name, not modification time.
    os.utime(newest, (1, 1))
    os.utime(older, (2_000_000_000, 2_000_000_000))
    calls = _fake_agent_reply(monkeypatch, "VERDICT: ok\n")

    assert replay.main([]) == 0
    assert "branch-sweep exited 1" in calls[0][-1]
    assert capfd.readouterr().out == "20260824T090000.md: no problem found.\n"


def test_replay_reports_a_duplicate(
    replay, cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled, capfd
) -> None:
    log = _write_run(cfg_repo, "run.md", "branch-sweep exited 1\n")
    _fake_agent_reply(monkeypatch, "VERDICT: duplicate autofix/fix-sweep\n")

    assert replay.main([str(log)]) == 0
    out = capfd.readouterr().out
    assert out.startswith("run.md: already tracked by ")


def test_replay_dry_run_reports_without_creating_a_ticket(
    replay, cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled, capfd
) -> None:
    log = _write_run(cfg_repo, "run.md", "branch-sweep exited 1\n")
    _fake_agent_reply(
        monkeypatch,
        "VERDICT: problem\nTITLE: Fix branch-sweep\n---\nIt crashed.\n",
    )

    assert replay.main([str(log), "--dry-run"]) == 0
    assert capfd.readouterr().out == "run.md: problem — Fix branch-sweep\n\nIt crashed.\n"
    assert not (cfg_repo.repo_root / "tasks" / "autofix").exists()


def test_replay_creates_and_announces_a_ticket(
    replay, cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled, capfd
) -> None:
    log = _write_run(cfg_repo, "run.md", "branch-sweep exited 1\n")
    _fake_agent_reply(
        monkeypatch,
        "VERDICT: problem\nTITLE: Fix branch-sweep\n---\nIt crashed.\n",
    )
    posts: list[str] = []
    monkeypatch.setattr(replay, "post", lambda cfg, msg, **kw: posts.append(msg))

    from coga.tasks import list_tasks

    assert replay.main([str(log)]) == 0
    ref = next(t for t in list_tasks(cfg_repo) if t.directory == "autofix")
    assert f"run.md: created {ref.id_slug} — Fix branch-sweep" in capfd.readouterr().out
    assert (ref.path / "run-log.md").read_text(encoding="utf-8") == "branch-sweep exited 1\n"
    assert posts == [f"🩹 autofix created *{ref.id_slug}* \"Fix branch-sweep\" from run.md"]


def test_replay_resolves_a_relative_path_against_the_invoking_directory(
    replay, cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled, tmp_path, capfd
) -> None:
    caller = tmp_path / "elsewhere" / "sub"
    caller.mkdir(parents=True)
    (caller / "mine.md").write_text("from the caller\n", encoding="utf-8", newline="\n")
    # A same-named file at the script's cwd must not be the one read.
    monkeypatch.chdir(cfg_repo.repo_root)
    (cfg_repo.repo_root / "mine.md").write_text("decoy\n", encoding="utf-8", newline="\n")
    monkeypatch.setenv("COGA_INVOCATION_CWD", str(caller))
    calls = _fake_agent_reply(monkeypatch, "VERDICT: ok\n")

    assert replay.main(["mine.md"]) == 0
    assert "from the caller" in calls[0][-1]


def test_replay_exits_1_when_the_analyst_is_unavailable(
    replay, cfg_repo, monkeypatch: pytest.MonkeyPatch, autofix_enabled, capfd
) -> None:
    log = _write_run(cfg_repo, "run.md", "x\n")
    _fake_agent_reply(monkeypatch, "", returncode=3)

    assert replay.main([str(log)]) == 1
    assert "Autofix: analysis skipped — " in capfd.readouterr().err


def test_replay_fails_loud_with_no_run_log(replay, autofix_enabled, capfd) -> None:
    assert replay.main([]) == 2
    assert "No run log to analyze" in capfd.readouterr().err


def test_replay_refuses_a_help_marker_consumed_as_a_value(
    replay, cfg_repo, monkeypatch, autofix_enabled
) -> None:
    """Help-only dispatch that reaches the command body fails before effects."""
    monkeypatch.setenv("COGA_SCRIPT_HELP", "1")
    monkeypatch.setattr(replay, "load_config", lambda: pytest.fail("loaded config"))
    log = _write_run(cfg_repo, "run.md", "x\n")
    assert replay.main([str(log)]) == 2


def test_replay_parser_keeps_the_recipe_operands_under_its_new_prog(replay, capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        replay.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert out.startswith("usage: coga autofix-analyze [-h] [--agent AGENT] [--dry-run] [run_log]")
    assert "Defaults to the most recent one under .coga/recurring-runs/." in " ".join(out.split())
    with pytest.raises(SystemExit) as exc:
        replay.main(["a.md", "b.md"])
    assert exc.value.code == 2


def _coga(cwd: Path, *args: str, agent_reply: str | None = None, tmp: Path):
    """The real CLI, so `autofix-analyze` goes through its alias and launch."""
    import os
    import sys

    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    env["COGA_AUTOFIX"] = "1"
    env.pop("SLACK_WEBHOOK_URL", None)
    env.pop("COGA_IMPORTANT_WEBHOOK_URL", None)
    if agent_reply is not None:
        bin_dir = tmp / "bin"
        bin_dir.mkdir(exist_ok=True)
        fake = bin_dir / "claude"
        reply = tmp / "reply.txt"
        reply.write_text(agent_reply, encoding="utf-8", newline="\n")
        fake.write_text(f"#!/bin/sh\ncat '{reply}'\n", encoding="utf-8", newline="\n")
        fake.chmod(0o755)
        env["PATH"] = str(bin_dir) + os.pathsep + env["PATH"]
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", *args], cwd=cwd, env=env,
        capture_output=True, text=True, encoding="utf-8", check=False,
    )


@pytest.mark.skipif(__import__("os").name == "nt", reason="POSIX fake agent CLI")
def test_alias_replays_a_relative_log_from_a_subdirectory(repo: Path, tmp_path: Path) -> None:
    sub = repo / "recurring" / "weekly-check"
    (sub / "mine.md").write_text("from the caller\n", encoding="utf-8", newline="\n")
    (repo / "mine.md").write_text("decoy\n", encoding="utf-8", newline="\n")

    result = _coga(sub, "autofix-analyze", "mine.md", "--dry-run",
                   agent_reply="VERDICT: problem\nTITLE: Fix it\n---\nBody.\n", tmp=tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "→ coga launch bootstrap/autofix-analyze -- mine.md --dry-run" in result.stderr
    assert "mine.md: problem — Fix it\n\nBody.\n" in result.stdout
    assert not (repo / "tasks" / "autofix").exists()


@pytest.mark.skipif(__import__("os").name == "nt", reason="POSIX fake agent CLI")
def test_alias_replays_the_newest_log_in_the_selected_workspace(repo: Path, tmp_path: Path) -> None:
    # Both directories are valid Coga workspaces. Launch selects the inner
    # workspace, then starts the script with the outer one as its cwd.
    for name in ("coga.toml", "coga.local.toml"):
        (repo.parent / name).write_bytes((repo / name).read_bytes())
    outer_runs = repo.parent / ".coga" / "recurring-runs"
    outer_runs.mkdir(parents=True)
    (outer_runs / "outer.md").write_text("outer run\n", encoding="utf-8")
    runs = repo / ".coga" / "recurring-runs"
    runs.mkdir(parents=True)
    (runs / "20260824T090000.md").write_text("run\n", encoding="utf-8", newline="\n")

    result = _coga(repo, "autofix-analyze", agent_reply="VERDICT: ok\n", tmp=tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "20260824T090000.md: no problem found.\n" in result.stdout


@pytest.mark.skipif(__import__("os").name == "nt", reason="POSIX fake agent CLI")
def test_alias_keeps_ticket_and_reports_webhook_failure(repo: Path, tmp_path: Path) -> None:
    log = repo / "run.md"
    log.write_text("failed run\n", encoding="utf-8")
    result = _coga(repo, "autofix-analyze", str(log),
                   agent_reply="VERDICT: problem\nTITLE: Fix it\n---\nBody.\n", tmp=tmp_path)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "Slack is selected" in result.stderr
    assert "Traceback" not in result.stderr
    assert (repo / "tasks/autofix/fix-it/run-log.md").read_bytes() == log.read_bytes()


def test_alias_refuses_invalid_workspace_configuration(repo: Path, tmp_path: Path) -> None:
    (repo / "coga.toml").write_text("version = 10\n", encoding="utf-8")
    result = _coga(repo, "autofix-analyze", tmp=tmp_path)

    assert result.returncode == 2
    assert "Unsupported coga.toml version" in result.stderr


def test_alias_exit_codes_for_help_bad_operands_missing_log_and_failed_analysis(
    repo: Path, tmp_path: Path
) -> None:
    help_result = _coga(repo, "autofix-analyze", "--help", tmp=tmp_path)
    assert help_result.returncode == 0, help_result.stderr
    assert help_result.stdout.startswith("usage: coga autofix-analyze ")

    bad = _coga(repo, "autofix-analyze", "a.md", "b.md", tmp=tmp_path)
    assert bad.returncode == 2
    assert "coga autofix-analyze: error: unrecognized arguments: b.md" in bad.stderr

    missing = _coga(repo, "autofix-analyze", tmp=tmp_path)
    assert missing.returncode == 2
    assert "No run log to analyze" in missing.stderr

    (repo / "run.md").write_text("x\n", encoding="utf-8", newline="\n")
    failed = _coga(repo, "autofix-analyze", "run.md", "--agent", "nope", tmp=tmp_path)
    assert failed.returncode == 1, failed.stdout + failed.stderr
    assert "Autofix: analysis skipped — " in failed.stderr

    old = _coga(repo, "run", "autofix-analyze", tmp=tmp_path)
    assert old.returncode == 2
    assert "unknown recipe 'autofix-analyze'" in old.stderr
