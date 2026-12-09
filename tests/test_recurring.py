from __future__ import annotations

from importlib import import_module
from report_helpers import report_cli

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
import re
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace

import pytest

from conftest import windows_skip

TEST_TREE_ID = 515151 if os.name == "posix" else "Global\\coga-process-" + "a" * 32


from typer.testing import CliRunner

from coga import launch_script
from coga import recurring as recurring_module
from coga import recurring_runner as recurring_cmd
from coga.cli import app
from coga.launch import LaunchBail, LaunchResult
from coga.config import Config, load_config, parse_inline_secrets
from coga.create import create_task
from coga.logfile import append_log, task_log_lines
from coga.blackboard import append_blackboard_report
from coga.paths import log_path, tasks_dir
from coga.period_state import write_snapshot
from coga.recurring import (
    DueScan,
    DueTask,
    RecurringError,
    Template,
    create_named,
    list_templates,
    scan_due,
)
from coga import recurring_state
from coga.taskfile import read_blackboard, upsert_blackboard
from coga.tasks import TaskRef, list_tasks
from coga.ticket import Ticket
from coga.validate import Issue, TaskValidationError
from coga.workspace_discovery import discover_coga_repos

from conftest import (
    derived_operator,
    init_git_repo,
    retired_log_text,
    shared_log_text,
    ticket_log_text,
)


def _sweep_lines(cfg: Config, name: str) -> list[str]:
    """Session-log lines for `recurring/<name>`: sweep outcomes.

    The runner writes `run <period> ...` lines there even while a run ticket
    of the same ref exists; the run's own events stay in its `events.log`.
    """
    tag = f"[recurring/{name}]"
    return [line for line in shared_log_text(cfg.repo_root).splitlines() if tag in line]


def read_serviced_period(template_ticket: Path) -> str | None:
    """The period `recurring/<name>` last serviced, per its `## Recurring`."""
    coga_os = template_ticket.parents[2]
    name = template_ticket.parent.name
    return recurring_state.read_serviced_period(load_config(coga_os), name).period


_TEMPLATES_COGA_OS = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "coga"
    / "resources"
    / "templates"
    / "coga"
)

SHIPPED_DREAM_DIR = _TEMPLATES_COGA_OS / "recurring" / "dream"
SHIPPED_DIRECT_BODY_SKILL_DIR = _TEMPLATES_COGA_OS / "bootstrap" / "skills" / "direct" / "body"
SHIPPED_DIRECT_BODY_WORKFLOW = _TEMPLATES_COGA_OS / "bootstrap" / "workflows" / "direct" / "body.md"
FLOW_WEBHOOK = "https://hooks.slack.com/services/flow"
IMPORTANT_WEBHOOK = "https://hooks.slack.com/services/important"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


def _strip_fence(path: Path) -> None:
    """Remove a template's blackboard fence line, as a run that ate it would."""
    from coga.taskfile import BLACKBOARD_FENCE

    text = path.read_text(encoding="utf-8").replace(f"{BLACKBOARD_FENCE}\n", "")
    path.write_text(text, encoding="utf-8", newline="\n")


def _write_recurring(company: Path, name: str, text: str, *, fence: bool = True) -> None:
    """Write a recurring task as a ticket-format directory.

    A template needs its blackboard fence to hold `## Recurring` state (a
    fenceless one is a template error), so one is added when the text has
    none, unless `fence=False` asks for the fenceless shape itself.
    """
    from coga.taskfile import BLACKBOARD_FENCE

    text = dedent(text).lstrip()
    if fence and BLACKBOARD_FENCE not in text:
        text = text.rstrip("\n") + f"\n\n{BLACKBOARD_FENCE}\n"
    _write(company / "recurring" / name / "ticket.md", text)


def _agent_refusals(scan) -> dict[str, str]:  # type: ignore[no-untyped-def]
    """`{template: reason}` for each agent template the scan could not run."""
    return {name: reason for name, _last_fire, reason in scan.agent_refusals}


def _write_recurring_script(company: Path, name: str, text: str = "") -> Path:
    """Give a recurring template the reserved `ticket.py` deterministic half."""
    path = company / "recurring" / name / "ticket.py"
    _write(path, text or "raise SystemExit(0)\n")
    return path


def _append_legacy(cfg: Config, ref: str, message: str) -> None:
    """One pre-upgrade line in the frozen `coga/log.md` (no command writes it)."""
    with log_path(cfg).open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(f"2026-01-01 00:00 v1 [{ref}] [system] {message}\n")


def _legacy_ledger_line(name: str, period: str, verb: str = "created") -> str:
    """One pre-`## Recurring` serviced-period ledger message."""
    return f"{verb} recurring/{name} for {period}"


def _control_serviced_period(git_repo, name: str) -> str | None:
    """`serviced_period` in the *control* copy of `recurring/<name>`."""
    text = git_repo.git(
        "show", f"main:coga/recurring/{name}/ticket.md", cwd=git_repo.origin
    )
    match = re.search(r"^serviced_period: (\S+)$", text, re.MULTILINE)
    return match.group(1) if match else None


def _seed_serviced_period(company: Path, name: str, period: str) -> None:
    """Record that `recurring/<name>` serviced `period` in its `## Recurring`."""
    recurring_state.write_serviced_period(load_config(company), name, period)


def _seed_template_blackboard(company: Path, name: str, region: str) -> None:
    """Seed a recurring template's persistent working state.

    In the single-file format a template's task-specific cross-run state — its
    `state_keys` values — lives in the blackboard region of
    `recurring/<name>/ticket.md`, not a separate `blackboard.md`.
    `upsert_blackboard` adds the fence if the hand-authored template ticket
    doesn't have one yet.

    The fence must stay on its own line, so the region text is normalized to
    start with a blank line after the fence (matching what `read_blackboard`
    returns).
    """
    region_text = "\n\n" + region.lstrip("\n")
    upsert_blackboard(company / "recurring" / name / "ticket.md", region_text)


def _read_template_blackboard(company: Path, name: str) -> str:
    """Read a recurring template's blackboard region from its `ticket.md`."""
    return read_blackboard(
        company / "recurring" / name / "ticket.md", blackboard_required=False
    )


def _blackboard_of_text(ticket_text: str) -> str:
    """Return the blackboard region (text after the fence) of a ticket string.

    The on-disk `read_blackboard` takes a path; the git tests need the same
    region out of a `git show`-ed ticket blob, so they can compare a period
    task's blackboard state that now lives inside its `ticket.md`.
    """
    from coga.taskfile import _fence_matches

    matches = _fence_matches(ticket_text)
    if not matches:
        return ""
    return ticket_text[matches[0].end():]


def _template_ticket_with_blackboard(company: Path, name: str, region: str) -> str:
    """Return the template `ticket.md` text with its blackboard region replaced.

    Used by the cross-branch race tests that previously pushed a competing
    `blackboard.md`: under the single-file format the load-bearing template
    state is the blackboard region of `ticket.md`, so a competing commit must
    write the whole ticket with that region swapped in.
    """
    from coga.taskfile import BLACKBOARD_FENCE, split_body
    from coga.ticket import Ticket

    path = company / "recurring" / name / "ticket.md"
    ticket = Ticket.read(path)
    above, _ = split_body(ticket.body, blackboard_required=False)
    body = f"{above.rstrip(chr(10))}\n\n{BLACKBOARD_FENCE}\n{region}"
    ticket.body = body
    return ticket.render()


def _seed_global_log(git_repo) -> None:
    """Seed the repo-global `coga/log.md` and its union-merge attribute.

    The `git_repo` conftest fixture seeds `coga/` but no global log or
    `.gitattributes`. Recurring outcome lines (`run <period> ok|failed|skipped`)
    land in this single repo-global log, which the runner publishes with the
    templates' state, and it is marked `merge=union` so concurrent appends
    across branches merge cleanly.
    The caller stages/commits — this only writes the files.
    """
    coga_os = git_repo.coga_os
    (coga_os / "log.md").write_text("", encoding="utf-8", newline="\n")
    (coga_os / ".gitattributes").write_text("/log.md merge=union\n", encoding="utf-8", newline="\n")
    git_repo.git("add", "coga/log.md", "coga/.gitattributes")


def _freeze_recurring_now(monkeypatch, when: datetime) -> None:
    """Pin `coga.recurring`'s wall clock to `when`.

    The deterministic recurring tests inject `now=` straight into `scan_due`
    / `create_named`, but the ones that exercise the CLI (`coga recurring`,
    `coga recurring launch`) can't — the command derives the current period
    from `datetime.now()`. Without this the period key tracks the real ISO
    week, so a test asserting a specific `2026-Wnn` only passes during that
    calendar week. Subclassing keeps every other `datetime` use intact and
    only overrides `.now()`.
    """

    class _FixedNow(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: ARG003 - match datetime.now signature
            return when

    monkeypatch.setattr("coga.recurring.datetime", _FixedNow)


def _seed_direct_body_workflow(company: Path) -> None:
    """Seed the `direct/body` workflow + skill the creator freezes onto
    workflow-less recurring templates (e.g. Dream).

    Recurring tasks create straight to `active` and launch at once, so they
    must carry a workflow: a template that declares none now runs through
    `direct/body`. Real repos get the file from `coga init`; the minimal test
    repos must copy it from the shipped templates or `create_task` fails to
    load the workflow.
    """
    skill_dst = company / "skills" / "direct" / "body"
    skill_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SHIPPED_DIRECT_BODY_SKILL_DIR, skill_dst, dirs_exist_ok=True)
    wf_dst = company / "workflows" / "direct" / "body.md"
    wf_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(SHIPPED_DIRECT_BODY_WORKFLOW, wf_dst)


_AGENT_WORKFLOW = "agent-run/run"
_AGENT_SKILL = "agent-run/run"


def _seed_agent_workflow(company: Path) -> None:
    """Seed a real one-step agent workflow and skill for recurring tests."""
    skill_dir = company / "skills" / _AGENT_SKILL
    skill_dir.mkdir(parents=True, exist_ok=True)
    _write(
        skill_dir / "SKILL.md",
        f"""
        ---
        name: {_AGENT_SKILL}
        description: stub agent skill
        ---

        # Agent run
        """,
    )
    _write(
        company / "workflows" / f"{_AGENT_WORKFLOW}.md",
        f"""
        ---
        name: {_AGENT_WORKFLOW}
        description: One-step agent workflow for tests.
        steps:
          - name: run
            skills:
              - {_AGENT_SKILL}
            assignee: agent
        ---

        ## run

        Agent step. Uses `{_AGENT_SKILL}`.
        """,
    )


def _write_recurring_agent(
    company: Path,
    name: str,
    *,
    schedule: str,
    title: str,
    extra: str = "",
) -> None:
    """Write an agent-backed recurring template.

    `extra` appends additional frontmatter lines (e.g. `state_keys`); each line
    is re-indented to the 8-space block so `dedent` strips uniformly.
    """
    if extra.strip():
        indented = "\n".join(
            "        " + line if line else line
            for line in extra.strip("\n").splitlines()
        )
        extra_block = "\n" + indented
    else:
        extra_block = ""
    _write_recurring(
        company,
        name,
        f"""
        ---
        schedule: "{schedule}"
        title: "{title}"
        workflow: {_AGENT_WORKFLOW}
        owner: marc{extra_block}
        ---

        ## Description

        Run {name}.
        """,
    )


def _seed_period_task_context(company: Path) -> None:
    """Seed the prerequisites the creator needs for a period task:
    the auto-attached `coga/period-task` context and the `direct/body`
    workflow (frozen onto workflow-less templates).

    The creator appends `coga/period-task` to every period task's
    `contexts:`, so the test repo needs a resolvable context file or
    `create_task` rejects the unknown ref.
    """
    _write(
        company / "contexts" / "coga" / "period-task" / "SKILL.md",
        """
        ---
        name: coga/period-task
        description: stub
        ---

        # Period task
        """,
    )
    _seed_direct_body_workflow(company)


def _allow_interactive_recurring(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "coga.recurring_runner.interactive_stdio_has_tty", lambda: True
    )


def _patch_recurring_command_launch(
    monkeypatch: pytest.MonkeyPatch,
    repo: Path,
    child_launch,
) -> None:
    """Delegate agent-backed child launches while the scan runs in-process."""
    def typed_child_launch(task: str, **kwargs):
        result = child_launch(task, **kwargs)
        return result if isinstance(result, LaunchResult) else LaunchResult(result)

    monkeypatch.setattr("coga.launch.launch_recurring_period", typed_child_launch)


def _finish_period_task(coga_os: Path, slug: str) -> None:
    ticket_path = coga_os / "tasks" / slug / "ticket.md"
    ticket = Ticket.read(ticket_path)
    ticket.frontmatter["status"] = "done"
    ticket.write(ticket_path)


def _finishing_launch(coga_os: Path, calls: list | None = None, record=None):
    """A fake child launch that closes the run's step (`done`), as a session
    that finished its work does; `record(slug, kwargs)` is appended to
    `calls` first."""

    def launch(slug: str, **kwargs) -> LaunchResult:  # type: ignore[no-untyped-def]
        if calls is not None:
            calls.append(record(slug, kwargs) if record else slug)
        _finish_period_task(coga_os, slug)
        return LaunchResult(None)

    return launch


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    company = tmp_path / "coga"
    _write(
        company / "coga.toml",
        """
        version = 1
        [notification.slack]
        webhook = "env:SLACK_WEBHOOK_URL"
        important_webhook = "env:COGA_IMPORTANT_WEBHOOK_URL"
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(company / "coga.local.toml", 'user = "marc"\n')
    monkeypatch.setenv("SLACK_WEBHOOK_URL", FLOW_WEBHOOK)
    monkeypatch.setenv("COGA_IMPORTANT_WEBHOOK_URL", IMPORTANT_WEBHOOK)
    _seed_period_task_context(company)
    _write_recurring(
        company,
        "weekly-check",
        """
        ---
        schedule: "0 9 * * 1"
        title: "Weekly deliverability check"
        owner: marc
        ---

        ## Description

        Run the full deliverability diagnostic suite.
        """,
    )
    return company


def test_address_pr_comments_period_inherits_repository_routing(repo: Path) -> None:
    """A shipped period must materialize when Claude is not configured."""
    config_path = repo / "coga.toml"
    config_path.write_text(
        config_path.read_text(encoding="utf-8").replace("claude", "codex").replace("CLAUDE.md", "AGENTS.md"),
        encoding="utf-8", newline="\n",
    )
    shutil.copytree(
        _TEMPLATES_COGA_OS / "recurring" / "address-pr-comments",
        repo / "recurring" / "address-pr-comments",
    )
    outcome = create_named(
        load_config(repo), "address-pr-comments", now=datetime(2026, 9, 21, 8, 0)
    )
    ticket = Ticket.read(outcome.ref.ticket_path)
    assert ticket.frontmatter["owner"] == "marc"
    assert ticket.frontmatter["agent"] == "codex"
    assert ticket.frontmatter["delegate"] == "bootstrap/address-pr-comments"


# --- coga recurring list: the read-only schedule view ------------------------


def test_bare_recurring_head_runs_registered_scan_recipe_with_argv(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, list[str]]] = []

    def fake_run_recipe(cfg, name: str, argv: list[str]) -> int:  # type: ignore[no-untyped-def]
        assert cfg.repo_root == repo.resolve()
        calls.append((name, argv))
        return 0

    monkeypatch.chdir(repo)
    monkeypatch.setattr("coga.commands.recurring.run_recipe", fake_run_recipe)

    result = CliRunner().invoke(
        app, ["recurring", "--force", "--interactive", "--agent", "claude"]
    )

    assert result.exit_code == 0, result.output
    assert calls == [
        (
            "recurring-scan",
            ["--force", "--interactive", "--agent", "claude"],
        )
    ]


def test_recurring_all_runs_each_discovered_repo_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspaces"
    first = root / "alpha" / "coga"
    second = root / "teams" / "beta" / "coga"
    ignored = root / "node_modules" / "fixture" / "coga"
    excluded = root / "_scratch" / "throwaway" / "coga"
    nested_fixture = first.parent / "example" / "coga"
    for coga_os in (first, second, ignored, excluded, nested_fixture):
        _write(coga_os / "coga.toml", "version = 1\n")
    for coga_os in (first, second):
        _write(coga_os / "coga.local.toml", 'user = "marc"\n')

    calls: list[tuple[Path, bool, bool, str | None]] = []

    def fake_run(
        coga_os: Path,
        *,
        force: bool,
        interactive: bool,
        agent_override: str | None,
    ) -> int:
        calls.append((coga_os, force, interactive, agent_override))
        return 0

    monkeypatch.setattr(recurring_cmd, "_run_repo_recurring", fake_run)

    result = CliRunner().invoke(
        app,
        [
            "recurring",
            "--all",
            str(root),
            "--force",
            "--interactive",
            "--agent",
            "codex",
        ],
    )

    assert result.exit_code == 0, result.output
    assert calls == [
        (first, True, True, "codex"),
        (second, True, True, "codex"),
    ]
    assert "Found 2 Coga repo(s)" in result.output
    assert "Swept 2 of 2 Coga repo(s)." in result.output


def test_recurring_all_skips_unconfigured_repos_compactly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspaces"
    missing_user = root / "missing-user" / "coga"
    stale_config = root / "stale-config" / "coga"
    alias_collision = root / "alias-collision" / "coga"
    unknown_alias_target = root / "unknown-alias-target" / "coga"
    configured = root / "configured" / "coga"
    _write(missing_user / "coga.toml", "version = 1\n")
    _write(
        stale_config / "coga.toml",
        """
        version = 1
        [megalaunch]
        max_tasks = 10
        """,
    )
    _write(
        alias_collision / "coga.toml",
        """
        version = 1
        [aliases]
        launch = "status"
        """,
    )
    _write(
        unknown_alias_target / "coga.toml",
        """
        version = 1
        [aliases]
        custom = "not-a-command"
        """,
    )
    for coga_os in (alias_collision, unknown_alias_target):
        _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    _write(configured / "coga.toml", "version = 1\n")
    _write(configured / "coga.local.toml", 'user = "marc"\n')
    seen: list[Path] = []

    monkeypatch.setattr(
        recurring_cmd,
        "_run_repo_recurring",
        lambda coga_os, **kwargs: seen.append(coga_os) or 0,
    )

    result = CliRunner().invoke(app, ["recurring", "--all", str(root)])

    assert result.exit_code == 0, result.output
    assert seen == [configured]
    assert "Swept 1 of 5 Coga repo(s)." in result.output
    assert "Skipped 4 unconfigured repos." in result.output
    assert "recurring exited" not in result.output


# --- the committed `owner` gate: one operator launches recurring -------------


def _set_owner(company: Path, owner: str) -> None:
    """Name the repo's recurring owner in the committed coga.toml."""
    path = company / "coga.toml"
    path.write_text(f'owner = "{owner}"\n' + path.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")


def test_recurring_ungated_when_no_owner_is_configured(repo: Path) -> None:
    """A repo that names no owner keeps today's behavior — nothing to opt into."""
    assert recurring_cmd.recurring_owner_refusal(load_config(repo)) is None


def test_recurring_refusal_names_the_configured_owner(repo: Path) -> None:
    _set_owner(repo, "nick")

    refusal = recurring_cmd.recurring_owner_refusal(load_config(repo))

    assert refusal is not None
    assert "'nick'" in refusal
    assert "runs as 'marc'" in refusal


def test_recurring_refusal_reports_a_checkout_with_no_user(repo: Path) -> None:
    """A clone that never set `user` is a non-owner, not a silent owner."""
    _set_owner(repo, "nick")
    (repo / "coga.local.toml").unlink()

    refusal = recurring_cmd.recurring_owner_refusal(
        load_config(repo, require_user=False)
    )

    assert refusal is not None
    assert "'nick'" in refusal
    assert "no `user` set in coga.local.toml" in refusal


def test_recurring_scan_refuses_non_owner_before_scanning(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """The gate runs before any period state is read or written."""
    _set_owner(repo, "nick")

    def unreachable(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("scan_due ran for a non-owner")

    monkeypatch.setattr(recurring_cmd, "scan_due", unreachable)

    assert recurring_cmd.run_recurring_scan(load_config(repo)) == 2
    assert "belong to 'nick'" in capsys.readouterr().err


def test_recurring_scan_force_stays_gated_for_non_owner(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--force` forces the schedule and status filters, not the owner gate."""
    _set_owner(repo, "nick")

    def unreachable(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("scan_due ran for a non-owner")

    monkeypatch.setattr(recurring_cmd, "scan_due", unreachable)

    assert recurring_cmd.run_recurring_scan(load_config(repo), force=True) == 2


def test_recurring_scan_runs_for_the_configured_owner(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_owner(repo, "marc")
    scanned: list[Path] = []

    def fake_scan(cfg, **kwargs):  # type: ignore[no-untyped-def]
        scanned.append(cfg.repo_root)
        return DueScan(tasks=[], errors=[])

    monkeypatch.setattr(recurring_cmd, "scan_due", fake_scan)

    assert recurring_cmd.run_recurring_scan(load_config(repo)) == 0
    assert scanned == [repo]


def test_recurring_launch_refuses_non_owner_before_creating(
    repo: Path, capsys
) -> None:
    _set_owner(repo, "nick")

    code = recurring_cmd.run_recurring_named(load_config(repo), "weekly-check")

    assert code == 2
    assert not (repo / "tasks" / "recurring").exists()
    assert "belong to 'nick'" in capsys.readouterr().err


def _add_control_worktree(
    git_repo, name: str = "control", workspace_rel: Path = Path("coga")
) -> Path:
    """A second worktree of the fixture repo holding the control branch.

    Mirrors `git worktree add` as an operator runs it: `coga.local.toml` is
    gitignored, so the new checkout does **not** get one. Call it *after*
    moving the primary checkout off `main` — git refuses to check one branch
    out twice, which is precisely why a create-a-worktree design cannot serve
    this layout.
    """
    path = git_repo.root.parent / name
    git_repo.git("worktree", "add", str(path), "main")
    assert not (path / workspace_rel / "coga.local.toml").exists()
    return path


def _intercept_relay(monkeypatch: pytest.MonkeyPatch, handler) -> None:
    """Stand in for the relayed `coga` child, leaving other git calls real.

    `recurring_cmd.subprocess` is the shared `subprocess` module, so patching
    its `Popen` wholesale would also swallow `git.toplevel` and the worktree
    listing this path depends on. Only the `-m coga.cli` spawn is intercepted.
    """
    real_popen = subprocess.Popen

    def dispatch(cmd, **kwargs):  # type: ignore[no-untyped-def]
        if list(cmd)[1:3] == ["-m", "coga.cli"]:
            result = handler(list(cmd), kwargs)
            return SimpleNamespace(wait=lambda: result.returncode)
        return real_popen(cmd, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", dispatch)


@pytest.fixture()
def relay_calls(monkeypatch: pytest.MonkeyPatch) -> list[SimpleNamespace]:
    """Capture the relayed child instead of spawning a real `coga` process."""
    calls: list[SimpleNamespace] = []

    def record(cmd, kwargs):  # type: ignore[no-untyped-def]
        calls.append(
            SimpleNamespace(
                cmd=cmd, cwd=Path(kwargs["cwd"]), env=dict(kwargs["env"])
            )
        )
        return subprocess.CompletedProcess(cmd, 0)

    _intercept_relay(monkeypatch, record)
    return calls


def _no_relay(monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    _intercept_relay(monkeypatch, lambda cmd, kwargs: pytest.fail(why))


def test_local_git_disablement_does_not_bypass_the_owner_gate(
    git_repo, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """`[git].enabled = false` is the sync opt-out, not an authorization override.

    It is machine-local and uncommitted, so honoring it here would let a stale
    clone read no owner at all — while the sweep still created period state and
    launched real work.
    """
    config = git_repo.coga_os / "coga.toml"
    local = git_repo.coga_os / "coga.local.toml"
    local.write_text(local.read_text(encoding="utf-8") + "\n[git]\nenabled = false\n", encoding="utf-8", newline="\n")
    _set_owner(git_repo.coga_os, "nick")
    stale_cfg = load_config(git_repo.coga_os)
    assert stale_cfg.obsolete_git_config and stale_cfg.owner == "nick"

    monkeypatch.setattr(
        recurring_cmd,
        "scan_due",
        lambda *args, **kwargs: pytest.fail("git-disabled sweep reached scan_due"),
    )

    assert recurring_cmd.run_recurring_scan(stale_cfg) == 2
    assert "belong to 'nick'" in capsys.readouterr().err


def _clone_bare_with_owner(git_repo, owner: str) -> Path:
    """A second bare repo whose control tip names `owner`."""
    bare = git_repo.origin.parent / f"push-origin-{owner}.git"
    work = git_repo.origin.parent / f"push-work-{owner}"
    git_repo.git("clone", "--bare", str(git_repo.origin), str(bare), cwd=git_repo.root)
    git_repo.git("clone", str(bare), str(work), cwd=git_repo.origin.parent)
    git_repo.git("config", "user.email", "other@example.com", cwd=work)
    git_repo.git("config", "user.name", "Other", cwd=work)
    git_repo.git("config", "commit.gpgsign", "false", cwd=work)
    git_repo.git("checkout", "-B", "main", "origin/main", cwd=work)
    config = work / "coga" / "coga.toml"
    kept = [
        line
        for line in config.read_text(encoding="utf-8").splitlines(keepends=True)
        if not line.startswith("owner =")
    ]
    config.write_text(f'owner = "{owner}"\n' + "".join(kept), encoding="utf-8", newline="\n")
    git_repo.git("add", "--", "coga/coga.toml", cwd=work)
    git_repo.git("commit", "-m", f"push-side owner {owner}", cwd=work)
    git_repo.git("push", "origin", "main", cwd=work)
    return bare


def test_recurring_all_skips_repos_owned_by_someone_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The gate is per repo: sweep the ones this operator owns, skip the rest."""
    root = tmp_path / "workspaces"
    mine = root / "mine" / "coga"
    theirs = root / "theirs" / "coga"
    _write(mine / "coga.toml", 'version = 1\nowner = "marc"\n')
    _write(theirs / "coga.toml", 'version = 1\nowner = "nick"\n')
    for coga_os in (mine, theirs):
        _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    seen: list[Path] = []

    monkeypatch.setattr(
        recurring_cmd,
        "_run_repo_recurring",
        lambda coga_os, **kwargs: seen.append(coga_os) or 0,
    )
    result = CliRunner().invoke(app, ["recurring", "--all", str(root)])

    assert result.exit_code == 0, result.output
    assert seen == [mine]
    assert "Swept 1 of 2 Coga repo(s)." in result.output
    assert "Skipped 1 repo(s) owned by another operator." in result.output
    assert "theirs — Recurring launches in this repo belong to 'nick'" in result.output


@pytest.mark.parametrize("malformed", [b"version = [\n", b"version = 1\n# caf\xe9\n"])
def test_recurring_all_isolates_malformed_config_before_dispatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, malformed: bytes
) -> None:
    root = tmp_path / "workspaces"
    first = root / "alpha" / "coga"
    second = root / "beta" / "coga"
    first.mkdir(parents=True)
    (first / "coga.toml").write_bytes(malformed)
    _write(second / "coga.toml", "version = 1\n")
    _write(second / "coga.local.toml", 'user = "marc"\n')
    seen: list[Path] = []

    def fake_run(coga_os: Path, **kwargs) -> int:  # type: ignore[no-untyped-def]
        seen.append(coga_os)
        return 2 if coga_os == first else 0

    monkeypatch.setattr(recurring_cmd, "_run_repo_recurring", fake_run)

    assert recurring_cmd.run_recurring_all_repos(root) == 1
    assert seen == [second]


def test_recurring_all_continues_after_repo_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspaces"
    first = root / "alpha" / "coga"
    second = root / "beta" / "coga"
    for coga_os in (first, second):
        _write(coga_os / "coga.toml", "version = 1\n")
        _write(coga_os / "coga.local.toml", 'user = "marc"\n')

    seen: list[Path] = []

    def fake_run(coga_os: Path, **kwargs) -> int:  # type: ignore[no-untyped-def]
        seen.append(coga_os)
        return 7 if coga_os == first else 0

    monkeypatch.setattr(recurring_cmd, "_run_repo_recurring", fake_run)

    result = CliRunner().invoke(app, ["recurring", "--all", str(root)])

    assert result.exit_code == 1
    assert seen == [first, second]
    # The failures stay on stdout, so a log that keeps only stdout shows them.
    assert "Swept 1 of 2 Coga repo(s)." in result.stdout
    assert "alpha — recurring exited 7" in result.stdout
    assert "Recurring failed in 1 repo(s): alpha." in result.stdout


def test_recurring_all_accepts_coga_workspace_as_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    coga_os = tmp_path / "project" / "coga"
    _write(coga_os / "coga.toml", "version = 1\n")
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    seen: list[Path] = []
    monkeypatch.setattr(
        recurring_cmd,
        "_run_repo_recurring",
        lambda found, **kwargs: seen.append(found) or 0,
    )

    result = CliRunner().invoke(app, ["recurring", "--all", str(coga_os)])

    assert result.exit_code == 0, result.output
    assert seen == [coga_os]


def test_recurring_all_fails_loud_when_no_repos_exist(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["recurring", "--all", str(tmp_path)])

    assert result.exit_code == 1
    assert "No Coga repos found" in result.output


def test_recurring_sweep_flags_are_rejected_for_subcommands(repo: Path) -> None:
    result = CliRunner().invoke(app, ["recurring", "--force", "list"])

    assert result.exit_code == 2
    assert "apply to recurring sweeps" in result.output


def test_recurring_list_is_read_only_and_shows_schedule(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(repo)
    monkeypatch.setenv("COLUMNS", "200")  # avoid Rich truncating the cells
    result = report_cli(["recurring", "list"])
    assert result.exit_code == 0, result.output
    assert "weekly-check" in result.output
    assert "0 9 * * 1" in result.output  # the schedule cron
    # Listing creates nothing — a view never mutates (principle 6).
    assert list_tasks(load_config(repo)) == []


def test_recurring_list_shows_picked_tasks(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = load_config(repo)
    fixed_now = datetime(2026, 4, 22, 10, 0, 0)  # a Wednesday after Monday 9am
    scan_due(cfg, now=fixed_now)  # instantiate this period's task
    monkeypatch.chdir(repo)
    monkeypatch.setenv("COLUMNS", "200")
    result = report_cli(["recurring", "list"])
    assert result.exit_code == 0, result.output
    assert "Run tickets (open or unpublished)" in result.output
    assert "recurring/weekly-check" in result.output
    assert "open run (active)" in result.output


def test_recurring_list_reports_prior_period_done_task_as_due(repo: Path) -> None:
    """A `done` leftover is not an open run: the next sweep deletes it, so the
    template is due exactly when its serviced period is behind."""
    cfg = load_config(repo)
    week_17 = datetime(2026, 4, 22, 10, 0, 0)
    first = scan_due(cfg, now=week_17)
    ticket = Ticket.read(first.tasks[0].ref.ticket_path)
    ticket.frontmatter["status"] = "done"
    ticket.frontmatter.pop("step", None)
    ticket.write(first.tasks[0].ref.ticket_path)

    current = list_templates(cfg, now=week_17)[0]
    assert current.instance == first.tasks[0].ref
    assert current.instance_status == "done"
    assert current.stale_done is True
    assert current.open_run is False
    assert current.serviced is True
    assert current.due is False

    next_period = list_templates(
        cfg, now=datetime(2026, 4, 29, 10, 0, 0)
    )[0]
    assert next_period.instance == first.tasks[0].ref
    assert next_period.instance_status == "done"
    assert next_period.stale_done is True
    assert next_period.due is True
    # The read-only view does not delete the leftover itself.
    assert Ticket.read(first.tasks[0].ref.ticket_path).status == "done"
    assert read_serviced_period(
        repo / "recurring" / "weekly-check" / "ticket.md"
    ) == "2026-W17"


def test_recurring_list_reports_deleted_serviced_run_as_ran(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A serviced period whose run was deleted at completion is not due.

    The sweep skips it as "ran this period" (the template's `## Recurring`
    covers the firing); `list` must agree instead of showing "due — not
    created"."""
    cfg = load_config(repo)
    week_17 = datetime(2026, 4, 22, 10, 0, 0)
    scan = scan_due(cfg, now=week_17)
    shutil.rmtree(scan.tasks[0].ref.path)  # deleted at completion

    current = list_templates(cfg, now=week_17)[0]
    assert current.instance is None
    assert current.serviced is True
    assert current.due is False

    # The next period is genuinely due again.
    next_period = list_templates(cfg, now=datetime(2026, 4, 29, 10, 0, 0))[0]
    assert next_period.serviced is False
    assert next_period.due is True

    monkeypatch.chdir(repo)
    monkeypatch.setenv("COLUMNS", "200")
    _freeze_recurring_now(monkeypatch, week_17)
    from report_helpers import report_module
    result = CliRunner().invoke(report_module("recurring-list").app, [])
    assert result.exit_code == 0, result.output
    assert "ran this period" in result.output
    assert "due — not created" not in result.output


# --- scan_due: the bare `coga recurring` library layer -----------------------


def test_scan_due_creates_task(repo: Path) -> None:
    cfg = load_config(repo)
    fixed_now = datetime(2026, 4, 22, 10, 0, 0)  # a Wednesday after Monday 9am
    scan = scan_due(cfg, now=fixed_now)
    assert scan.errors == []
    assert len(scan.tasks) == 1
    task = scan.tasks[0]
    assert task.created is True
    assert task.launchable is True  # creates straight to `active`
    assert task in scan.due

    ticket = Ticket.read(task.ref.path / "ticket.md")
    assert ticket.title == "Weekly deliverability check"
    assert "mode" not in ticket.frontmatter
    assert ticket.owner == "marc"
    assert task.ref.directory == "recurring"
    assert task.ref.slug == "weekly-check"
    assert task.ref.id_slug == "recurring/weekly-check"
    assert task.ref.path == repo / "tasks" / "recurring" / "weekly-check"
    assert read_serviced_period(
        repo / "recurring" / "weekly-check" / "ticket.md"
    ) == "2026-W17"
    body = (task.ref.path / "ticket.md").read_text(encoding="utf-8")
    assert "Run the full deliverability diagnostic suite" in body


def test_create_auto_attaches_period_task_context(repo: Path) -> None:
    """Every period task gets `coga/period-task` appended to its contexts.

    The recurring template above declares no contexts; after creating, the
    period task should carry exactly `["coga/period-task"]`. This is what
    teaches the launched run that persistent state lives in the parent
    recurring task's blackboard, not the per-period one.
    """
    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    ticket = Ticket.read(scan.tasks[0].ref.path / "ticket.md")
    assert ticket.contexts == ["coga/period-task"]


def test_create_does_not_duplicate_explicit_period_task_context(
    repo: Path,
) -> None:
    """A recurring task that already lists `coga/period-task` doesn't get
    it appended again — the append is idempotent."""
    _write_recurring(
        repo,
        "explicit-period",
        """
        ---
        schedule: "0 9 * * 1"
        title: "Already lists period-task"
        owner: marc
        contexts:
          - coga/period-task
        ---

        ## Description

        Body.
        """,
    )
    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    task = next(t for t in scan.tasks if t.template == "explicit-period")
    ticket = Ticket.read(task.ref.path / "ticket.md")
    assert ticket.contexts == ["coga/period-task"]


def test_create_preserves_non_description_template_sections(repo: Path) -> None:
    """Template sections beyond `## Description` survive into the period task.

    Regression: the creator used to keep only the `## Description` slice, so
    a template's extra run configuration was dropped. The full template body
    must be carried verbatim, with a `## Context` appended.
    """
    _write_recurring(
        repo,
        "run-config-template",
        """
        ---
        schedule: "0 9 * * 1"
        title: "Has run config"
        owner: marc
        state_keys:
        - cursor
        ---

        ## Description

        Verify daily that every row has an alert.

        ## Run config

        ```yaml
        mode: watchdog
        ```

        ## Output

        Writes one JSON summary to stdout.
        """,
    )
    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    task = next(t for t in scan.tasks if t.template == "run-config-template")
    body = (task.ref.path / "ticket.md").read_text(encoding="utf-8")
    assert "## Run config" in body
    assert "mode: watchdog" in body
    assert "## Output" in body
    # The canonical `## Context` section is still appended for body uniformity.
    assert "## Context" in body


def test_create_preserves_recurring_template_secrets(repo: Path) -> None:
    """An explicitly empty template declaration reaches the period as "none".

    Absent, `null`, and `[]` all mean "no secrets declared", so the period task
    simply does not carry the key — and injects nothing either way.
    """
    _write_recurring(
        repo,
        "locked-down",
        """
        ---
        title: "Locked down"
        schedule: "0 9 * * 1"
        secrets: []
        ---

        ## Description

        No secrets for this recurring run.
        """,
    )

    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 27, 9, 0), allow_interactive=True)
    task = next(t for t in scan.tasks if t.template == "locked-down")
    ticket = Ticket.read(task.ref.path / "ticket.md")
    assert "secrets" not in ticket.frontmatter
    assert parse_inline_secrets(ticket.secrets) == []


def test_create_preserves_a_nonempty_recurring_template_secret_list(
    repo: Path,
) -> None:
    """A real declaration passes through with its ordering and refs intact."""
    _write_recurring(
        repo,
        "needs-a-token",
        """
        ---
        title: "Needs a token"
        schedule: "0 9 * * 1"
        secrets:
          - REPORT_TOKEN: env:REPORT_TOKEN
          - VAULT_KEY: op://vault/item/field
        ---

        ## Description

        Run the report.
        """,
    )

    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 27, 9, 0), allow_interactive=True)
    task = next(t for t in scan.tasks if t.template == "needs-a-token")
    ticket = Ticket.read(task.ref.path / "ticket.md")
    assert ticket.secrets == [
        {"REPORT_TOKEN": "env:REPORT_TOKEN"},
        {"VAULT_KEY": "op://vault/item/field"},
    ]
    assert parse_inline_secrets(ticket.secrets) == [
        ("REPORT_TOKEN", "env:REPORT_TOKEN"),
        ("VAULT_KEY", "op://vault/item/field"),
    ]


def test_scan_due_idempotent(repo: Path) -> None:
    cfg = load_config(repo)
    now = datetime(2026, 4, 22, 10, 0, 0)
    first = scan_due(cfg, now=now)
    second = scan_due(cfg, now=now)
    assert first.tasks[0].created is True
    # Same period: the task already exists, so it is found, not recreated.
    assert second.tasks[0].created is False
    assert len(list_tasks(cfg)) == 1


def test_scan_due_different_period_creates_new(repo: Path) -> None:
    cfg = load_config(repo)
    first = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))  # week 17
    ticket = Ticket.read(first.tasks[0].ref.path / "ticket.md")
    ticket.frontmatter["status"] = "done"
    ticket.write(first.tasks[0].ref.path / "ticket.md")
    shutil.rmtree(first.tasks[0].ref.path)

    scan = scan_due(cfg, now=datetime(2026, 4, 29, 10, 0, 0))  # week 18
    assert scan.tasks[0].created is True
    assert scan.tasks[0].ref.id_slug == "recurring/weekly-check"
    assert read_serviced_period(
        repo / "recurring" / "weekly-check" / "ticket.md"
    ) == "2026-W18"
    assert len(list_tasks(cfg)) == 1


def _write_stale_done_template(repo: Path, name: str) -> TaskRef:
    """Materialize `name` and `weekly-check` for week 17 and leave both
    `done`, so a week-18 scan takes the replace-done path for each. Templates
    scan in name order, so give `name` one that sorts before `weekly-check`."""
    _write_recurring(
        repo,
        name,
        """
        ---
        schedule: "0 9 * * 1"
        title: "Ghost"
        owner: marc
        ---

        ## Description

        Ghost.
        """,
    )
    cfg = load_config(repo)
    first = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert first.errors == []
    for task in first.tasks:
        ticket = Ticket.read(task.ref.ticket_path)
        ticket.frontmatter["status"] = "done"
        ticket.write(task.ref.ticket_path)
        _seed_serviced_period(repo, task.template, "2026-W17")
    return next(t.ref for t in first.tasks if t.template == name)


def _assert_stale_done_kept_and_sweep_continued(
    repo: Path, name: str, ref: TaskRef, scan: DueScan
) -> None:
    (template_name, detail) = scan.errors[0]
    assert template_name == name
    assert len(scan.errors) == 1
    # The stale done task is untouched: no delete without a replacement.
    assert ref.ticket_path.is_file()
    assert Ticket.read(ref.ticket_path).status == "done"
    cfg = load_config(repo)
    log = "\n".join(task_log_lines(cfg, f"recurring/{name}"))
    assert "deleted completed prior-period task" not in log
    # The template sorted after it still ran.
    assert [t.template for t in scan.tasks] == ["weekly-check"]
    assert scan.tasks[0].created is True
    assert scan.tasks[0].replaced_done is True
    assert scan.tasks[0].status == "active"


def test_scan_due_reports_missing_workflow_on_fresh_create(repo: Path) -> None:
    """The fresh-create path degrades the same way: per-template error."""
    _write_recurring(
        repo,
        "a-ghost",
        """
        ---
        schedule: "0 9 * * 1"
        title: "Ghost"
        workflow: does/not-exist
        owner: marc
        ---

        ## Description

        Ghost.
        """,
    )

    scan = scan_due(load_config(repo), now=datetime(2026, 4, 22, 10, 0, 0))

    assert [name for name, _ in scan.errors] == ["a-ghost"]
    assert str(Path("does/not-exist")) in scan.errors[0][1]
    assert scan.unknown_workflow
    assert [t.template for t in scan.tasks] == ["weekly-check"]


def test_scan_due_deletes_a_done_leftover_and_skips_the_serviced_period(
    repo: Path,
) -> None:
    """A `done` run whose deletion did not happen is deleted by the next scan
    and treated as absent; its period stays serviced."""
    cfg = load_config(repo)
    now = datetime(2026, 4, 22, 10, 0, 0)
    first = scan_due(cfg, now=now)
    ref = first.tasks[0].ref
    ticket = Ticket.read(ref.ticket_path)
    ticket.frontmatter["status"] = "done"
    ticket.frontmatter.pop("step", None)
    ticket.write(ref.ticket_path)

    scan = scan_due(cfg, now=now)

    assert [r.id_slug for r in scan.removed_runs] == ["recurring/weekly-check"]
    assert not ref.path.exists()
    assert scan.tasks[0].ref is None  # serviced: "ran this period"
    assert scan.tasks[0].open_run is False
    assert scan.due == []
    log = shared_log_text(cfg.repo_root)  # sweep lines: the session log
    assert "deleted finished run left by an earlier completion" in log

    # The next period creates a fresh run.
    later = scan_due(cfg, now=datetime(2026, 4, 29, 10, 0, 0))
    assert later.tasks[0].created is True
    assert later.removed_runs == []


def test_scan_due_keeps_a_done_run_with_a_pending_exit_handoff_open(
    repo: Path,
) -> None:
    """A `done` run carrying `## Step exit failure` is a pending handoff: an
    open run, never deleted, even under `--force`."""
    cfg = load_config(repo)
    first = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    ref = first.tasks[0].ref
    ticket = Ticket.read(ref.ticket_path)
    ticket.frontmatter["status"] = "done"
    ticket.frontmatter.pop("step", None)
    ticket.write(ref.ticket_path)
    append_blackboard_report(
        cfg, ref.ticket_path,
        "## Step exit failure\n\n2026-04-22T10:00:00\n\nrejected push\n",
    )

    for force in (False, True):
        scan = scan_due(cfg, now=datetime(2026, 4, 29, 10, 0, 0), force=force)
        assert scan.removed_runs == []
        assert ref.ticket_path.is_file()
        task = scan.tasks[0]
        assert task.open_run is True
        assert task.status == "done"
        assert "rejected push" in task.detail
        assert scan.due == []


def test_scan_due_skips_an_open_run_instead_of_a_new_period(
    repo: Path,
) -> None:
    """An `active` run from an earlier period is an open run: the sweep does
    not resume, replace or relaunch it, and records nothing for the new period.
    """
    cfg = load_config(repo)
    first = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))  # week 17
    ref = first.tasks[0].ref

    scan = scan_due(cfg, now=datetime(2026, 4, 29, 10, 0, 0))  # week 18

    assert scan.errors == []
    assert len(scan.tasks) == 1
    task = scan.tasks[0]
    assert task.open_run is True
    assert task.created is False
    assert task.launchable is False
    assert task.status == "active"
    assert task.ref.id_slug == ref.id_slug == "recurring/weekly-check"
    assert scan.due == []
    assert read_serviced_period(
        repo / "recurring" / "weekly-check" / "ticket.md"
    ) == "2026-W17"
    assert {r.id_slug for r in list_tasks(cfg)} == {"recurring/weekly-check"}

    shutil.rmtree(ref.path)
    next_scan = scan_due(cfg, now=datetime(2026, 4, 29, 10, 0, 0))
    assert next_scan.tasks[0].created is True
    assert read_serviced_period(
        repo / "recurring" / "weekly-check" / "ticket.md"
    ) == "2026-W18"


def test_scan_due_does_not_recreate_after_period_task_deleted(
    repo: Path,
) -> None:
    """A completed-this-period run that has been deleted stays completed.

    Finished runs are deleted at completion; a human `coga delete` is the
    other case. The template's `## Recurring` / `serviced_period:` carries
    the period, so a successful run isn't silently re-launched by the next
    `coga recurring`.
    """
    cfg = load_config(repo)
    now = datetime(2026, 4, 22, 10, 0, 0)  # a Wednesday after Monday 9am

    first = scan_due(cfg, now=now)
    assert first.tasks[0].created is True
    ref = first.tasks[0].ref

    # The load-bearing period state is the template's `## Recurring`; the log
    # carries no ledger record any more.
    log = "\n".join(task_log_lines(cfg, "recurring/weekly-check"))
    bb_path = repo / "recurring" / "weekly-check" / "ticket.md"
    assert "for 2026-W17" not in log
    assert "## Recurring\n\nserviced_period: 2026-W17" in bb_path.read_text()
    assert read_serviced_period(bb_path) == "2026-W17"

    # Simulate the run completing and being deleted.
    shutil.rmtree(ref.path)

    second = scan_due(cfg, now=now)
    assert second.errors == []
    assert len(second.tasks) == 1
    completed = second.tasks[0]
    assert completed.created is False
    assert completed.launchable is False
    assert completed.ref is None
    assert second.due == []
    # The directory stays gone — no re-create.
    assert list_tasks(cfg) == []


def test_scan_due_recognizes_serviced_period(repo: Path) -> None:
    """A period recorded in the template's `## Recurring` is honored."""
    now = datetime(2026, 4, 22, 10, 0, 0)  # week 17
    _seed_serviced_period(repo, "weekly-check", "2026-W17")

    cfg = load_config(repo)
    scan = scan_due(cfg, now=now)
    assert scan.errors == []
    assert len(scan.tasks) == 1
    assert scan.tasks[0].created is False  # recognized as already handled
    assert scan.due == []
    assert list_tasks(cfg) == []  # not re-created


def test_scan_due_honors_serviced_period_without_a_log(repo: Path) -> None:
    """The serviced period lives in template state, not `coga/log.md`."""
    now = datetime(2026, 4, 22, 10, 0, 0)  # week 17
    _seed_serviced_period(repo, "weekly-check", "2026-W17")
    cfg = load_config(repo)
    if log_path(cfg).exists():
        log_path(cfg).unlink()

    scan = scan_due(cfg, now=now)

    assert scan.errors == []
    assert [task.created for task in scan.tasks] == [False]
    assert scan.due == []
    assert list_tasks(cfg) == []
    assert not log_path(cfg).exists()  # a skip writes nothing to the log


def test_legacy_ledger_is_empty_without_a_log(repo: Path) -> None:
    """The migration guard reads nothing, and never raises, once the log is gone."""
    from coga.recurring import LegacyLedger

    cfg = load_config(repo)
    if log_path(cfg).exists():
        log_path(cfg).unlink()

    ledger = LegacyLedger(cfg)
    assert ledger.refs == frozenset()
    assert ledger.has("weekly-check") is False


def test_scan_due_skips_bad_template(repo: Path, capsys) -> None:
    _write(repo / "recurring" / "bad" / "ticket.md", "no frontmatter here\n")
    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert len(scan.tasks) == 1  # good one still created
    assert len(scan.errors) == 1
    assert scan.errors[0][0] == "bad"
    assert "skipping bad" in capsys.readouterr().err


def test_scan_due_skips_template_with_invalid_context_artifact(
    repo: Path, tmp_path: Path, capsys
) -> None:
    """An invalid local context (here a symlink) raises `ConfigError` from the
    resolver; that must be reported for its template, not abort the sweep."""
    outside = tmp_path / "outside.md"
    outside.write_text("# outside\n", encoding="utf-8", newline="\n")
    artifact = repo / "contexts" / "linked" / "ctx" / "SKILL.md"
    artifact.parent.mkdir(parents=True)
    artifact.symlink_to(outside)
    _write_recurring(
        repo,
        "bad-context",
        """
        ---
        schedule: "0 9 * * 1"
        title: "Uses a symlinked context"
        owner: marc
        contexts:
          - linked/ctx
        ---

        ## Description

        Never materializes.
        """,
    )
    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert [due.template for due in scan.tasks] == ["weekly-check"]
    assert [name for name, _ in scan.errors] == ["bad-context"]
    assert "symlink" in scan.errors[0][1]
    assert "skipping bad-context" in capsys.readouterr().err


@pytest.mark.parametrize("legacy_value", ['""', "[]", "not-registered"])
def test_template_ignores_the_deleted_recipe_key(
    repo: Path, legacy_value: str
) -> None:
    """`recipe:` is gone from the format, so a leftover key is inert.

    Execution is deduced from the reserved `ticket.py` sibling alone. A stale
    declaration no longer selects a mode, and — like the legacy `script: null`
    keys — it is not an error either.
    """
    _write_recurring(
        repo,
        "legacy-recipe",
        f"""
        ---
        schedule: "0 9 * * *"
        title: Legacy recipe
        recipe: {legacy_value}
        ---
        """,
    )

    template = Template.load(repo / "recurring" / "legacy-recipe")

    assert template.script_entry_point is None
    assert not hasattr(template, "recipe")


def test_script_template_bypasses_agent_tty_gate(repo: Path) -> None:
    """A `ticket.py` template runs headlessly; the agent template is gated."""
    _write_recurring(
        repo,
        "script-check",
        """
        ---
        schedule: "0 9 * * *"
        title: Script check
        owner: marc
        ---

        ## Description

        Run a deterministic half.
        """,
    )
    _write_recurring_script(repo, "script-check")

    scan = scan_due(
        load_config(repo),
        now=datetime(2026, 4, 22, 10, 0, 0),
        allow_interactive=False,
    )

    task = next(task for task in scan.tasks if task.template == "script-check")
    assert task.status == "active"
    assert (task.ref.task_dir / "ticket.py").is_file()
    assert "weekly-check" in _agent_refusals(scan)
    assert scan.errors == []


@pytest.mark.parametrize(
    ("status", "force"),
    [
        ("active", False),
        ("active", True),
        ("blocked", True),
    ],
)
def test_headless_scan_reports_an_existing_run_as_open_not_as_a_script(
    repo: Path, capsys, status: str, force: bool
) -> None:
    """A later template script cannot turn an existing agent run headless.

    The existing run is an open run whatever the admission rules for a new
    run would say: it is skipped, never launched, and not counted as an
    agent refusal.
    """
    cfg = load_config(repo)
    outcome = create_named(
        cfg, "weekly-check", now=datetime(2026, 4, 22, 10, 0, 0)
    )
    ticket = Ticket.read(outcome.ref.ticket_path)
    ticket.frontmatter["status"] = status
    ticket.write(outcome.ref.ticket_path)

    _write_recurring_script(repo, "weekly-check")
    reason = "temporary control worktree accepts recipe periods only"

    scan = scan_due(
        cfg,
        now=datetime(2026, 4, 22, 10, 1, 0),
        allow_interactive=False,
        force=force,
        agent_unavailable_reason=reason,
    )

    [task] = [task for task in scan.tasks if task.template == "weekly-check"]
    assert task.open_run is True
    assert task.status == status
    assert task not in scan.due
    assert "weekly-check" not in _agent_refusals(scan)
    assert not (outcome.ref.task_dir / "ticket.py").exists()
    assert Ticket.read(outcome.ref.ticket_path).status == status


@pytest.mark.parametrize("status", ["canceled", "blocked"])
def test_headless_scan_does_not_refuse_unlaunchable_current_period(
    repo: Path, status: str
) -> None:
    """An existing run nothing would launch is an open run, not an agent
    refusal, even in a sweep that cannot spawn agents."""
    cfg = load_config(repo)
    outcome = create_named(
        cfg, "weekly-check", now=datetime(2026, 4, 22, 10, 0, 0)
    )
    ticket = Ticket.read(outcome.ref.ticket_path)
    ticket.frontmatter["status"] = status
    ticket.write(outcome.ref.ticket_path)

    scan = scan_due(
        cfg,
        now=datetime(2026, 4, 22, 10, 1, 0),
        allow_interactive=False,
        agent_unavailable_reason="temporary control worktree",
    )

    assert "weekly-check" not in _agent_refusals(scan)
    assert scan.errors == []
    [task] = [task for task in scan.tasks if task.template == "weekly-check"]
    assert task.status == status
    assert task.open_run is True
    assert task not in scan.due


@pytest.mark.parametrize(
    (
        "starting_status",
        "script_code",
        "expected_status",
        "failure_important",
        "expected_url",
    ),
    [
        ("active", 0, "active", True, None),
        ("active", 17, "active", False, FLOW_WEBHOOK),
        ("active", 17, "active", True, IMPORTANT_WEBHOOK),
        ("active", 0, "active", True, None),
    ],
)
def test_period_script_runs_with_period_context_secrets_and_lifecycle(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    starting_status: str,
    script_code: int,
    expected_status: str,
    failure_important: bool,
    expected_url: str | None,
) -> None:
    """The copied `ticket.py` runs with the period task's scoped environment.

    The launcher never advances the workflow on the script's behalf, so the
    status it leaves behind is `active` in every case — the shim's own
    `coga bump` is what closes the step.
    """
    _write_recurring(
        repo,
        "script-check",
        """
        ---
        schedule: "0 9 * * *"
        title: Script check
        owner: marc
        secrets:
          - JOB_TOKEN: env:SCRIPT_SOURCE_TOKEN
        ---

        ## Description

        Run a deterministic half.
        """,
    )
    template_script = _write_recurring_script(repo, "script-check")
    monkeypatch.setenv("SCRIPT_SOURCE_TOKEN", "source-secret")
    monkeypatch.setenv("COGA_TASK_SLUG", "inherited-parent")
    cfg = load_config(repo)
    outcome = create_named(cfg, "script-check", now=datetime(2026, 4, 22, 10, 0, 0))
    ref = outcome.ref

    # The template's deterministic half travels into the period task; every
    # other sibling stays with the template.
    copied = ref.task_dir / "ticket.py"
    assert copied.is_file()
    assert copied.read_text(encoding="utf-8") == template_script.read_text(encoding="utf-8")

    ticket = Ticket.read(ref.ticket_path)
    ticket.frontmatter["status"] = starting_status
    ticket.write(ref.ticket_path)
    ticket = Ticket.read(ref.ticket_path)

    captured: dict[str, object] = {}

    def fake_run_teeing_stderr(command, **kwargs):  # type: ignore[no-untyped-def]
        captured["command"] = command
        captured.update(kwargs)
        return script_code, ("period: why it failed" if script_code else None)

    monkeypatch.setattr(launch_script, "_run_teeing_stderr", fake_run_teeing_stderr)
    monkeypatch.setattr(launch_script, "append_log", lambda *a, **k: None)

    deliveries: list[tuple[str, str]] = []

    def capture_post(url, json=None, timeout=None):  # type: ignore[no-untyped-def]
        deliveries.append((url, (json or {}).get("text", "")))

        class Response:
            status_code = 200
            text = "ok"

        return Response()

    monkeypatch.setattr("requests.post", capture_post)

    result = launch_script.run_script_phase(
        cfg,
        ref,
        ticket,
        stateless=False,
        failure_important=failure_important,
    )

    assert result.exit_code == script_code
    assert Ticket.read(ref.ticket_path).status == expected_status
    assert captured["command"] == [launch_script.sys.executable, str(copied)]
    assert captured["cwd"] == repo.parent
    env = captured["env"]
    assert env["JOB_TOKEN"] == "source-secret"
    assert "SCRIPT_SOURCE_TOKEN" not in env
    assert env["COGA_TASK_SLUG"] == "recurring/script-check"
    assert env["COGA_TASK_DIR"] == str(ref.path.resolve())
    assert env["COGA_TASK_TICKET"] == str(ref.ticket_path.resolve())
    assert env["COGA_TASK_BLACKBOARD"] == str(ref.ticket_path.resolve())
    assert env["COGA_COGA_OS_ROOT"] == str(repo.resolve())
    assert env["COGA_REPO_ROOT"] == str(repo.parent.resolve())
    failures = [
        (url, text)
        for url, text in deliveries
        if "💥 script failed" in text
    ]
    assert bool(failures) is (script_code != 0)
    assert [url for url, _text in failures] == (
        [] if expected_url is None else [expected_url]
    )
    if script_code != 0:
        assert f"exit {script_code}" in failures[0][1]
        assert "period: why it failed" in failures[0][1]


def _write_delegating_template(company: Path, name: str) -> None:
    """Write a recurring template that delegates to a bootstrap ticket."""
    _write_recurring(
        company,
        name,
        """
        ---
        schedule: "0 9 * * *"
        title: "Delegated sweep"
        delegate: bootstrap/resolve-conflicts
        owner: marc
        ---

        ## Description

        Delegate the period's work to the stateless bootstrap target.
        """,
    )


@pytest.mark.parametrize(
    ("delegate_value", "message"),
    [
        ('""', "`delegate` must be a non-empty string"),
        ("[]", "`delegate` must be a non-empty string"),
        ("resolve-conflicts", "must name a stateless bootstrap command"),
        ("bootstrap/", "must name a stateless bootstrap command"),
        ("bootstrap/nested/name", "must name a stateless bootstrap command"),
        ("bootstrap/.", "must name a stateless bootstrap command"),
        ("bootstrap/..", "must name a stateless bootstrap command"),
        (r"'bootstrap/nested\name'", "must name a stateless bootstrap command"),
    ],
)
def test_template_rejects_invalid_delegate_declarations(
    repo: Path, delegate_value: str, message: str
) -> None:
    _write_recurring(
        repo,
        "delegate-check",
        f"""
        ---
        schedule: "0 9 * * *"
        title: Delegate check
        delegate: {delegate_value}
        ---
        """,
    )

    with pytest.raises(recurring_cmd.RecurringError, match=message):
        Template.load(repo / "recurring" / "delegate-check")


def test_template_rejects_delegate_combined_with_script(repo: Path) -> None:
    """`delegate:` and a `ticket.py` sibling pick opposite admission classes —
    one template cannot be both TTY-gated agent work and a headless script.

    The `recipe:` field this rule originally guarded against is gone; the
    reserved entry point is what selects deterministic execution now, so the
    exclusion is against that file's presence.
    """
    _write_recurring(
        repo,
        "delegate-check",
        """
        ---
        schedule: "0 9 * * *"
        title: Delegate check
        delegate: bootstrap/resolve-conflicts
        ---
        """,
    )
    (repo / "recurring" / "delegate-check" / "ticket.py").write_text(
        "raise SystemExit(0)\n",
        encoding="utf-8", newline="\n",
    )

    with pytest.raises(
        recurring_cmd.RecurringError, match="mutually exclusive"
    ):
        Template.load(repo / "recurring" / "delegate-check")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("assignee", "codex"),
        ("human", "marc"),
        ("slug", "weekly-check"),
        ("watchers", "[]"),
    ],
)
def test_recurring_templates_reject_removed_metadata_before_creation(
    repo: Path, field: str, value: str
) -> None:
    from coga.validate import run

    config_path = repo / "coga.toml"
    config_path.write_text(
        config_path.read_text(encoding="utf-8")
        + '\n[agents.codex]\ncli = "codex"\nfile = "AGENTS.md"\n',
        encoding="utf-8", newline="\n",
    )
    _write_recurring(repo, "weekly-check", f"""
        ---
        schedule: "0 9 * * 1"
        title: Weekly check
        owner: marc
        {field}: {value}
        ---

        ## Description

        Check the weekly report.

        <!-- coga:blackboard -->
    """)
    template_dir = repo / "recurring" / "weekly-check"
    before = (template_dir / "ticket.md").read_bytes()
    cfg = load_config(repo)
    now = datetime(2026, 9, 7, 10)

    with pytest.raises(RecurringError, match=field):
        Template.load(template_dir, now=now)
    with pytest.raises(RecurringError, match=field):
        create_named(cfg, "weekly-check", now=now)

    scan = scan_due(cfg, now=now, allow_interactive=True)
    assert scan.tasks == []
    assert len(scan.errors) == 1
    assert scan.errors[0][0] == "weekly-check"
    assert field in scan.errors[0][1]
    issue = next(i for i in run(cfg).issues if i.kind == "bad-recurring-template")
    assert issue.task == "recurring/weekly-check"
    assert issue.severity == "error"
    assert field in issue.message
    assert "simplified ticket format removed" in issue.message
    assert not (tasks_dir(cfg) / "recurring" / "weekly-check").exists()
    assert not log_path(cfg).exists()
    assert (template_dir / "ticket.md").read_bytes() == before


@pytest.mark.parametrize("scope", ["clone", "machine"])
def test_removed_scope_values_are_template_errors(repo: Path, scope: str) -> None:
    _write_recurring(repo, "local-sweep", f"""
        ---
        schedule: "0 9 * * 1"
        title: Local sweep
        scope: {scope}
        ---

        ## Description

        Sweep.

        <!-- coga:blackboard -->
    """)
    cfg = load_config(repo)
    now = datetime(2026, 9, 7, 10)

    with pytest.raises(RecurringError, match=f"`scope: {scope}` was removed"):
        Template.load(repo / "recurring" / "local-sweep", now=now)
    scan = scan_due(cfg, now=now, allow_interactive=True)
    assert "local-sweep" not in [task.template for task in scan.tasks]
    assert [name for name, _ in scan.errors] == ["local-sweep"]


def test_obsolete_repo_scope_runs_as_an_ordinary_repo_job(repo: Path) -> None:
    _write_recurring(repo, "weekly-check", """
        ---
        schedule: "0 9 * * 1"
        title: Weekly check
        scope: repo
        ---

        ## Description

        Check.

        <!-- coga:blackboard -->
    """)
    cfg = load_config(repo)
    outcome = create_named(cfg, "weekly-check", now=datetime(2026, 9, 7, 10))
    assert outcome.created
    assert outcome.ref.id_slug == "recurring/weekly-check"


def test_headless_scan_refuses_delegating_template_at_admission(
    repo: Path, capsys
) -> None:
    """A no-TTY sweep refuses a delegating template *before* the period task
    exists — the refusal stays at admission, exactly like any agent-backed
    template, instead of relocating into a mid-run agent-launch failure.
    """
    _write_delegating_template(repo, "delegate-check")

    cfg = load_config(repo)
    scan = scan_due(
        cfg, now=datetime(2026, 4, 22, 10, 0, 0), allow_interactive=False
    )

    refusals = _agent_refusals(scan)
    assert "an agent run requires a TTY" in refusals["delegate-check"]
    assert all(task.template != "delegate-check" for task in scan.tasks)
    assert not any(
        ref.id_slug == "recurring/delegate-check" for ref in list_tasks(cfg)
    )
    assert "skipping delegate-check" in capsys.readouterr().err


@pytest.mark.parametrize(
    (
        "starting_status",
        "launch_kind",
        "expected_code",
        "expected_status",
        "expected_transitions",
    ),
    [
        ("active", "done", 0, "done", ["done", "exit"]),
        ("active", "timeout", 124, "active", []),
        ("active", "natural", 2, "active", []),
        ("active", "crash", 2, "active", []),
    ],
)
def test_delegated_task_launches_target_and_owns_lifecycle(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    starting_status: str,
    launch_kind: str,
    expected_code: int,
    expected_status: str,
    expected_transitions: list[str],
) -> None:
    """The runner owns the delegating period task's lifecycle: it launches the
    bootstrap target in-process (never an agent session on the period task)
    with no start write, then marks `done` only for its done sentinel.
    A timeout and natural/crashed exits fail and leave the run `active` for
    the caller (`_launch_period`) to block.
    """
    _write_delegating_template(repo, "delegate-check")
    cfg = load_config(repo)
    outcome = create_named(
        cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0)
    )
    ref = outcome.ref
    ticket = Ticket.read(ref.ticket_path)
    ticket.frontmatter["status"] = starting_status
    ticket.write(ref.ticket_path)

    transitions: list[str] = []
    launches: list[tuple] = []

    def fake_mark_done(
        task_cfg, task_ref, current: Ticket, **kwargs  # type: ignore[no-untyped-def]
    ) -> None:
        transitions.append("done")
        current.frontmatter["status"] = "done"
        current.frontmatter.pop("step", None)
        current.write(task_ref.ticket_path)

    def fake_launch(task: str, **kwargs) -> LaunchResult:  # type: ignore[no-untyped-def]
        launches.append(
            (
                task,
                kwargs.get("agent_override"),
                kwargs.get("idle_timeout"),
                kwargs.get("max_session"),
                kwargs.get("return_timeout"),
                                kwargs.get("launch_context"),
            )
        )
        kwargs["before_spawn"]()
        return LaunchResult(launch_kind, 124 if launch_kind == "timeout" else 0)

    monkeypatch.setattr(recurring_cmd, "mark_done", fake_mark_done)
    monkeypatch.setattr(
        recurring_cmd, "run_exit_after_transition",
        lambda *a, **k: transitions.append("exit") or 0,
    )
    monkeypatch.setattr("coga.launch.launch_with_before_spawn", fake_launch)

    delegated = recurring_cmd._run_delegated_task(
        cfg,
        ref,
        agent_override="claude",
        idle_timeout=900.0,
        max_session=None,
        launch_context="recurring",
    )

    assert delegated.exit_code == expected_code
    assert delegated.kind == launch_kind
    assert transitions == expected_transitions
    assert Ticket.read(ref.ticket_path).status == expected_status
    # The delegated launch targets the bootstrap ticket — never the period
    # task — with the sweep's liveness and queue posture threaded through.
    assert launches == [
        (
            "bootstrap/resolve-conflicts",
            "claude",
            900.0,
            None,
            True,
            "recurring",
        )
    ]


def test_delegated_completion_reloads_post_session_config(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Completion validates, publishes, and notifies with live post-child config."""
    _write_delegating_template(repo, "delegate-check")
    cfg = load_config(repo)
    outcome = create_named(
        cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0)
    )
    completion_configs: list[Config] = []

    def fake_mark_done(
        task_cfg: Config, task_ref, current: Ticket, **kwargs  # type: ignore[no-untyped-def]
    ) -> None:
        completion_configs.append(task_cfg)
        current.frontmatter["status"] = "done"
        current.frontmatter.pop("step", None)
        current.write(task_ref.ticket_path)

    def fake_launch(task: str, **kwargs) -> LaunchResult:  # type: ignore[no-untyped-def]
        kwargs["before_spawn"]()
        config_path = repo / "coga.toml"
        config_path.write_text(
            'owner = "post-session"\n' + config_path.read_text(encoding="utf-8"),
            encoding="utf-8", newline="\n",
        )
        return LaunchResult("done")

    monkeypatch.setattr(recurring_cmd, "mark_done", fake_mark_done)
    monkeypatch.setattr("coga.launch.launch_with_before_spawn", fake_launch)

    delegated = recurring_cmd._run_delegated_task(
        cfg,
        outcome.ref,
        idle_timeout=900.0,
        max_session=None,
    )

    assert delegated == recurring_cmd.DelegatedRunResult(0, "done")
    assert len(completion_configs) == 1
    assert completion_configs[0] is not cfg
    assert completion_configs[0].owner == "post-session"


@pytest.mark.parametrize("exit_code", [0, 3])
def test_delegated_period_runs_its_step_scripts_around_the_delegate(
    repo: Path, monkeypatch: pytest.MonkeyPatch, exit_code: int
) -> None:
    """The delegate launches a bootstrap target, so the runner itself runs the
    period's `enter` before the delegate starts and its `exit` after marking
    the period done; a failed `exit` fails the run."""
    _write_delegating_template(repo, "delegate-check")
    cfg = load_config(repo)
    outcome = create_named(cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0))
    events: list[str] = []
    before = outcome.ref.ticket_path.read_bytes()

    def fake_enter(task_cfg, task_ref, workflow, scope):  # type: ignore[no-untyped-def]
        assert workflow["enter"] == "git/recurring-enter"
        events.append("enter")
        return True

    def fake_exit(task_cfg, task_ref, workflow):  # type: ignore[no-untyped-def]
        assert workflow["exit"] == "git/recurring-exit"
        events.append("exit")
        return exit_code

    def fake_mark_done(task_cfg, task_ref, current: Ticket, **kwargs) -> None:  # type: ignore[no-untyped-def]
        events.append("done")
        current.frontmatter["status"] = "done"
        current.frontmatter.pop("step", None)
        current.write(task_ref.ticket_path)

    def fake_launch(task: str, **kwargs) -> LaunchResult:  # type: ignore[no-untyped-def]
        events.append("delegate")
        kwargs["before_spawn"]()
        assert outcome.ref.ticket_path.read_bytes() == before
        return LaunchResult("done")

    monkeypatch.setattr(recurring_cmd, "run_enter_before_step", fake_enter)
    monkeypatch.setattr(recurring_cmd, "run_exit_after_transition", fake_exit)
    monkeypatch.setattr(recurring_cmd, "mark_done", fake_mark_done)
    monkeypatch.setattr("coga.launch.launch_with_before_spawn", fake_launch)

    delegated = recurring_cmd._run_delegated_task(
        cfg, outcome.ref, idle_timeout=900.0, max_session=None,
    )

    assert events == ["enter", "delegate", "done", "exit"]
    expected = (0, "done") if exit_code == 0 else (exit_code, "refused")
    assert (delegated.exit_code, delegated.kind) == expected


def test_delegated_period_without_description_refuses_before_enter(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Launch readiness runs before the period's `enter`: an emptied
    `## Description` refuses with the `coga ticket` fix, and no step script or
    delegate runs."""
    from coga.taskfile import join_task_body, split_body

    _write_delegating_template(repo, "delegate-check")
    cfg = load_config(repo)
    outcome = create_named(cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0))
    ticket = Ticket.read(outcome.ref.ticket_path)
    _above, below = split_body(ticket.body)
    ticket.body = join_task_body("## Description\n\n", below or "")
    ticket.write(outcome.ref.ticket_path)
    before = outcome.ref.ticket_path.read_bytes()
    monkeypatch.setattr(
        recurring_cmd, "run_enter_before_step",
        lambda *a, **kw: pytest.fail("enter ran for an undescribed period"),
    )
    monkeypatch.setattr(
        "coga.launch.launch_with_before_spawn",
        lambda *a, **kw: pytest.fail("delegate started for an undescribed period"),
    )

    delegated = recurring_cmd._run_delegated_task(
        cfg, outcome.ref, idle_timeout=900.0, max_session=None,
    )

    assert (delegated.exit_code, delegated.kind) == (2, "refused")
    assert "`## Description` is empty" in delegated.detail
    assert f"coga ticket {outcome.ref.id_slug}" in delegated.detail
    assert outcome.ref.ticket_path.read_bytes() == before


def test_delegated_enter_failure_names_the_refusal_in_the_run_record(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A delegated period whose `enter` fails records why, as an ordinary
    period's `Cannot start … enter script … failed` note does, and starts no
    delegate."""
    from coga.step_scripts import StepScriptError

    _write_delegating_template(repo, "delegate-check")
    cfg = load_config(repo)
    outcome = create_named(cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0))
    launched: list[str] = []

    def failing_enter(task_cfg, task_ref, workflow, scope):  # type: ignore[no-untyped-def]
        raise StepScriptError("enter script 'git/recurring-enter' failed (exit 1)", code=1)

    monkeypatch.setattr(recurring_cmd, "run_enter_before_step", failing_enter)
    monkeypatch.setattr(
        "coga.launch.launch_with_before_spawn",
        lambda task, **kwargs: launched.append(task),
    )
    monkeypatch.setattr(recurring_cmd, "run_exit_after_transition", lambda *a, **k: 0)
    record = recurring_cmd.RunRecord(started=datetime.now(), repo="repo")
    pub = recurring_cmd._Publication()

    ok = recurring_cmd._launch_period(
        cfg, outcome.ref, template="delegate-check", period=outcome.period_key,
        interactive=False, agent_override=None, record=record, pub=pub,
    )

    assert ok is False
    assert launched == []
    # The runner blocks the unfinished run with the refusal as its ask.
    after = Ticket.read(outcome.ref.ticket_path)
    assert after.status == "blocked"
    assert "enter script 'git/recurring-enter' failed (exit 1)" in after.body
    [task_outcome] = record.outcomes
    assert task_outcome.result == "unfinished" and task_outcome.exit_code == 2
    assert f"Cannot start {outcome.ref.id_slug} step 1" in task_outcome.detail
    assert "enter script 'git/recurring-enter' failed (exit 1)" in task_outcome.detail
    line = _sweep_lines(cfg, "delegate-check")[-1]
    assert f"run {outcome.period_key} failed (the runner blocked it: Cannot start" in line
    assert "] run " not in ticket_log_text(outcome.ref.path)


def test_delegated_period_with_a_failed_exit_record_does_not_start(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coga.taskfile import read_blackboard, replace_blackboard

    _write_delegating_template(repo, "delegate-check")
    cfg = load_config(repo)
    outcome = create_named(cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0))
    path = outcome.ref.ticket_path
    replace_blackboard(
        path, read_blackboard(path) + "\n## Step exit failure\n\nrecurring-exit failed\n",
    )
    launched: list[str] = []
    monkeypatch.setattr(
        "coga.launch.launch_with_before_spawn",
        lambda task, **kwargs: launched.append(task),
    )

    delegated = recurring_cmd._run_delegated_task(
        cfg, outcome.ref, idle_timeout=900.0, max_session=None,
    )

    assert (delegated.exit_code, delegated.kind) == (2, "refused")
    assert "recurring-exit failed" in delegated.detail
    assert launched == []


def test_delegated_done_refuses_a_malformed_replacement_ticket(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Present but unparsable ticket bytes are not a deleted run."""
    _write_delegating_template(repo, "delegate-check")
    cfg = load_config(repo)
    outcome = create_named(
        cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0)
    )
    malformed = b"\xffnot a ticket\n"

    def fake_launch(task: str, **kwargs) -> LaunchResult:  # type: ignore[no-untyped-def]
        kwargs["before_spawn"]()
        outcome.ref.ticket_path.write_bytes(malformed)
        return LaunchResult("done")

    monkeypatch.setattr(
        "coga.launch.launch_with_before_spawn", fake_launch
    )
    monkeypatch.setattr(
        recurring_cmd,
        "mark_done",
        lambda *args, **kwargs: pytest.fail(
            "malformed replacement state must not be completed"
        ),
    )

    delegated = recurring_cmd._run_delegated_task(
        cfg,
        outcome.ref,
        idle_timeout=900.0,
        max_session=None,
    )

    assert (delegated.exit_code, delegated.kind) == (2, "refused")
    assert delegated.detail.startswith("Cannot finalize delegated run")
    assert outcome.ref.ticket_path.read_bytes() == malformed


def test_delegated_preflight_refusal_does_not_start_period(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refusal before agent spawn leaves the active period untouched."""
    _write_delegating_template(repo, "delegate-check")
    cfg = load_config(repo)
    outcome = create_named(
        cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0)
    )
    ref = outcome.ref
    before = ref.ticket_path.read_bytes()
    log_before = shared_log_text(repo), ticket_log_text(ref.path)

    def refuse_before_spawn(task: str, **kwargs) -> LaunchResult:  # type: ignore[no-untyped-def]
        raise SystemExit(2)

    monkeypatch.setattr(
        "coga.launch.launch_with_before_spawn", refuse_before_spawn
    )

    with pytest.raises(SystemExit) as excinfo:
        recurring_cmd._run_delegated_task(
            cfg,
            ref,
            agent_override="claude",
            idle_timeout=900.0,
            max_session=None,
            launch_context="recurring",
        )

    assert excinfo.value.code == 2
    assert ref.ticket_path.read_bytes() == before
    assert (shared_log_text(repo), ticket_log_text(ref.path)) == log_before


def test_materialized_delegate_is_frozen_when_template_changes(repo: Path) -> None:
    """A live run dispatches from its task snapshot, never mutable template
    frontmatter. Removing delegation affects only the next materialization.
    """
    _write_delegating_template(repo, "delegate-check")
    cfg = load_config(repo)
    outcome = create_named(
        cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0)
    )
    assert Ticket.read(outcome.ref.ticket_path).delegate == (
        "bootstrap/resolve-conflicts"
    )

    template_path = repo / "recurring" / "delegate-check" / "ticket.md"
    template_path.write_text(
        template_path.read_text(encoding="utf-8").replace(
            "delegate: bootstrap/resolve-conflicts\n", ""
        ),
        encoding="utf-8", newline="\n",
    )

    scan = scan_due(
        cfg, now=datetime(2026, 4, 22, 10, 1, 0), allow_interactive=True
    )
    existing = next(task for task in scan.tasks if task.template == "delegate-check")
    assert existing.ref == outcome.ref
    assert existing.open_run is True  # never relaunched by a sweep
    # The run's own snapshot still names the delegate it was created with.
    assert Ticket.read(outcome.ref.ticket_path).delegate == (
        "bootstrap/resolve-conflicts"
    )


def test_launch_due_tasks_skips_a_later_run_removed_by_an_earlier_child(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A child teardown may remove a later admitted path without aborting."""
    cfg = load_config(repo)
    now = datetime(2026, 4, 22, 10, 0, 0)
    refs: list[TaskRef] = []
    due: list[DueTask] = []
    for name in ("first-check", "later-check"):
        created = create_task(
            cfg=cfg,
            title=name,
            workflow_name="direct/body",
            contexts=[],
            owner="marc",
            agent="claude",
            status="active",
            slug_override=f"recurring/{name}",
        )
        ref = next(
            item for item in list_tasks(cfg) if item.id_slug == created["slug"]
        )
        refs.append(ref)
        due.append(
            DueTask(
                template=name,
                ref=ref,
                last_fire=now,
                created=True,
                status="active",
            )
        )

    launches: list[str] = []

    def fake_ordinary_launch(task: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        launches.append(task)
        if task == refs[0].id_slug:
            refs[1].ticket_path.unlink()

    _patch_recurring_command_launch(monkeypatch, repo, fake_ordinary_launch)
    monkeypatch.setattr(recurring_cmd, "_block_if_unfinished", lambda *a, **k: False)
    records = []
    monkeypatch.setattr(recurring_cmd, "scan_due", lambda *a, **kw: DueScan(due, []))
    monkeypatch.setattr(recurring_cmd, "run_autofix", lambda cfg, record, **kw: records.append(record))

    result = recurring_cmd.run_recurring_scan(cfg, interactive=True)

    # The vanished run is not launched; it is reported as refused, not a crash.
    assert result == 2
    assert launches == [refs[0].id_slug]
    outcomes = {o.template: o for o in records[0].outcomes}
    assert outcomes["later-check"].result == "refused"


def test_script_backed_delegate_is_rejected_before_period_creation(
    repo: Path,
) -> None:
    """A bootstrap script is already deterministic; admitting it as an agent
    delegate would create a period before launch returns through script mode.
    """
    _write(
        repo / "bootstrap" / "scripted" / "ticket.md",
        """
        ---
        title: Scripted command
        ---

        Run deterministically.
        """,
    )
    _write(repo / "bootstrap" / "scripted" / "ticket.py", "raise SystemExit(0)\n")
    _write_delegating_template(repo, "delegate-check")
    template_path = repo / "recurring" / "delegate-check" / "ticket.md"
    template_path.write_text(
        template_path.read_text(encoding="utf-8").replace(
            "bootstrap/resolve-conflicts", "bootstrap/scripted"
        ),
        encoding="utf-8", newline="\n",
    )

    cfg = load_config(repo)
    with pytest.raises(RecurringError, match="script-backed"):
        create_named(
            cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0)
        )

    assert not any(
        ref.id_slug == "recurring/delegate-check" for ref in list_tasks(cfg)
    )


def test_bare_recurring_launches_delegate_target_directly(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The sweep services a delegating template by launching its bootstrap
    target in-process; no launch of the period task itself ever happens."""
    shutil.rmtree(repo / "recurring" / "weekly-check")
    _write_delegating_template(repo, "delegate-check")
    monkeypatch.chdir(repo)
    _allow_interactive_recurring(monkeypatch)

    launches: list[tuple[str, str | None, bool | None]] = []

    def fake_launch(task: str, **kwargs) -> LaunchResult:  # type: ignore[no-untyped-def]
        launches.append(
            (task, kwargs.get("agent_override"), kwargs.get("launch_context"))
        )
        kwargs["before_spawn"]()
        return LaunchResult("done")

    monkeypatch.setattr("coga.launch.launch_with_before_spawn", fake_launch)

    def capture_slack(url, json=None, timeout=None):  # type: ignore[no-untyped-def]
        class R:
            status_code = 200
            text = "ok"

        return R()

    monkeypatch.setattr("requests.post", capture_slack)

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 0, result.output
    assert launches == [("bootstrap/resolve-conflicts", None, "recurring")]
    # Finished: the exit script deleted the run (no Git work tree here).
    assert not (repo / "tasks" / "recurring" / "delegate-check").exists()
    cfg = load_config(repo)
    [line] = _sweep_lines(cfg, "delegate-check")[-1:]
    assert " ok" in line and "run " in line


def test_direct_launch_routes_frozen_recurring_delegate(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ordinary `coga launch` recognizes a materialized delegate instead of
    starting the obsolete wrapper task session, even after its template moves.
    """
    _write_delegating_template(repo, "delegate-check")
    monkeypatch.chdir(repo)
    cfg = load_config(repo)
    outcome = create_named(
        cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0)
    )
    (repo / "recurring" / "delegate-check" / "ticket.md").unlink()
    launches: list[str] = []

    def fake_launch(task: str, **kwargs) -> LaunchResult:  # type: ignore[no-untyped-def]
        launches.append(task)
        kwargs["before_spawn"]()
        return LaunchResult("done")

    monkeypatch.setattr("coga.launch.launch_with_before_spawn", fake_launch)
    monkeypatch.setattr(recurring_cmd, "run_autofix", lambda *args, **kwargs: 0)

    result = CliRunner().invoke(app, ["launch", outcome.ref.id_slug])

    assert result.exit_code == 0, result.output
    assert launches == ["bootstrap/resolve-conflicts"]
    # Done, then deleted at completion by the exit script.
    assert not outcome.ref.ticket_path.exists()


def test_sweep_records_delegated_timeout_as_timed_out(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A delegated timeout blocks the run with a specific reason, fails the
    sweep, and keeps the timeout classification in the run record."""
    shutil.rmtree(repo / "recurring" / "weekly-check")
    _write_delegating_template(repo, "delegate-check")
    monkeypatch.chdir(repo)
    _allow_interactive_recurring(monkeypatch)
    records = []

    def fake_launch(task: str, **kwargs) -> LaunchResult:  # type: ignore[no-untyped-def]
        kwargs["before_spawn"]()
        return LaunchResult("timeout")

    monkeypatch.setattr("coga.launch.launch_with_before_spawn", fake_launch)
    monkeypatch.setattr(
        recurring_cmd,
        "run_autofix",
        lambda cfg, record, **kwargs: records.append(record) or 0,
    )

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 2, result.output
    assert records[-1].outcomes[0].result == "timed-out"
    ticket = Ticket.read(
        repo / "tasks" / "recurring" / "delegate-check" / "ticket.md"
    )
    assert ticket.status == "blocked"
    assert "timed out after" in ticket.body
    line = _sweep_lines(load_config(repo), "delegate-check")[-1]
    assert "failed (the runner blocked it: timed out after" in line


def test_named_recurring_delegate_timeout_fails_and_remains_retryable(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The one-task entrypoint must not turn a timeout kill into success:
    the run is blocked, and a second explicit launch skips the open run
    instead of relaunching it."""
    shutil.rmtree(repo / "recurring" / "weekly-check")
    _write_delegating_template(repo, "delegate-check")
    monkeypatch.chdir(repo)
    _allow_interactive_recurring(monkeypatch)
    outcomes = iter(("timeout", "done"))

    def fake_launch(task: str, **kwargs) -> LaunchResult:  # type: ignore[no-untyped-def]
        assert task == "bootstrap/resolve-conflicts"
        kwargs["before_spawn"]()
        return LaunchResult(next(outcomes))

    monkeypatch.setattr("coga.launch.launch_with_before_spawn", fake_launch)

    def capture_slack(url, json=None, timeout=None):  # type: ignore[no-untyped-def]
        class R:
            status_code = 200
            text = "ok"

        return R()

    monkeypatch.setattr("requests.post", capture_slack)

    first = CliRunner().invoke(app, ["recurring", "launch", "delegate-check"])
    assert first.exit_code == 2, first.output
    ticket_path = (
        repo / "tasks" / "recurring" / "delegate-check" / "ticket.md"
    )
    assert Ticket.read(ticket_path).status == "blocked"

    retry = CliRunner().invoke(app, ["recurring", "launch", "delegate-check"])
    assert retry.exit_code == 2, retry.output
    assert "open run (blocked)" in retry.output
    assert Ticket.read(ticket_path).status == "blocked"
    assert next(outcomes) == "done"  # the retry launched nothing
    lines = _sweep_lines(load_config(repo), "delegate-check")
    assert "skipped (open run (blocked))" in lines[-1]


def test_scan_due_explains_removed_megalaunch_skill(repo: Path) -> None:
    _write(
        repo / "workflows" / "megalaunch.md",
        """
        ---
        name: megalaunch
        description: Legacy recurring megalaunch workflow.
        steps:
          - name: run
            skills:
              - coga/megalaunch/run
            assignee: agent
        ---
        """,
    )
    _write_recurring(
        repo,
        "megalaunch",
        """
        ---
        schedule: "0 9 * * *"
        title: "Megalaunch"
        workflow: megalaunch
        owner: marc
        ---

        ## Description

        Legacy recurring megalaunch.
        """,
    )

    scan = scan_due(
        load_config(repo), now=datetime(2026, 4, 22, 10, 0, 0)
    )

    error = next(message for name, message in scan.errors if name == "megalaunch")
    assert "megalaunch is now on-demand only" in error
    assert "`coga/recurring/megalaunch/`" in error
    assert "`coga/workflows/megalaunch/`" in error


def test_scan_due_skips_malformed_schedule(repo: Path, capsys) -> None:
    _write_recurring(
        repo,
        "bad-cron",
        """
        ---
        schedule: "not a cron"
        title: "Bad cron"
        owner: marc
        ---

        ## Description

        Bad schedule.
        """,
    )
    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert len(scan.tasks) == 1  # the good template still creates
    assert scan.tasks[0].template == "weekly-check"
    assert len(scan.errors) == 1
    assert scan.errors[0][0] == "bad-cron"
    assert "`schedule` is not a valid cron expression" in scan.errors[0][1]
    assert "skipping bad-cron" in capsys.readouterr().err


def test_scan_due_rejects_non_five_field_year_scoped_schedule(
    repo: Path, capsys
) -> None:
    _write_recurring(
        repo,
        "year-scoped",
        """
        ---
        schedule: "0 0 1 1 * * 2026"
        title: "Year-scoped"
        owner: marc
        ---

        ## Description

        Year-scoped schedule.
        """,
    )
    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 6, 1, 10, 0, 0))
    assert [task.template for task in scan.tasks] == ["weekly-check"]
    assert scan.errors == [
        (
            "year-scoped",
            "`schedule` is not a valid cron expression: expected exactly "
            "5 fields, got 7",
        )
    ]
    assert "skipping year-scoped" in capsys.readouterr().err


def test_scan_due_skips_template_missing_ticket_md(repo: Path, capsys) -> None:
    # A directory with definition files but no ticket.md is an incomplete
    # override. (An empty or cache-only directory is absent, so a package
    # fallback survives a deleted definition's leftover `__pycache__/`.)
    (repo / "recurring" / "missing-ticket").mkdir(parents=True)
    (repo / "recurring" / "missing-ticket" / "ticket.py").write_text("", encoding="utf-8")
    (repo / "recurring" / "empty").mkdir(parents=True)
    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert len(scan.tasks) == 1  # the good template still creates
    assert len(scan.errors) == 1
    assert scan.errors[0][0] == "missing-ticket"
    assert "no ticket.md" in scan.errors[0][1]
    assert "skipping missing-ticket" in capsys.readouterr().err


def test_scan_due_flags_legacy_md_file(repo: Path, capsys) -> None:
    """A leftover single-file `<name>.md` is flagged, not silently ignored."""
    _write(
        repo / "recurring" / "legacy.md",
        '---\nschedule: "0 9 * * 1"\n---\n',
    )
    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert len(scan.tasks) == 1  # the real directory still creates
    assert scan.errors[0][0] == "legacy.md"
    assert "legacy single-file" in scan.errors[0][1]
    assert "skipping legacy.md" in capsys.readouterr().err


def test_scan_due_ignores_leftover_mode_key(repo: Path, capsys) -> None:
    """The removed `mode:` field is inert: a stale template still scans.

    A leftover `mode:` key — any value — neither dispatches nor fails.
    """
    _write_recurring(
        repo,
        "daily-auto",
        """
        ---
        schedule: "0 9 * * *"
        title: "Daily auto"
        mode: auto
        owner: marc
        ---

        ## Description

        Auto.
        """,
    )
    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert {task.template for task in scan.tasks} == {"weekly-check", "daily-auto"}
    assert scan.errors == []


def test_scan_due_skips_interactive_template_without_tty(
    repo: Path, capsys
) -> None:
    """Unattended scans skip agent templates before creating.

    The error lands in
    `DueScan.errors`, so `coga recurring` can post its scan-error summary and
    still continue to other due templates. A `ticket.py` template bypasses the
    TTY gate, so it still creates while the agent template is skipped.
    """
    _write_recurring(
        repo,
        "z-script-check",
        """
        ---
        schedule: "0 9 * * *"
        title: "Script check"
        owner: marc
        ---

        ## Description

        Run a deterministic half.
        """,
    )
    _write_recurring_script(repo, "z-script-check")
    cfg = load_config(repo)
    scan = scan_due(
        cfg, now=datetime(2026, 4, 22, 10, 0, 0), allow_interactive=False
    )
    assert len(scan.tasks) == 1
    assert scan.tasks[0].template == "z-script-check"
    assert scan.errors == []
    assert list(_agent_refusals(scan)) == ["weekly-check"]
    assert "an agent run requires a TTY" in _agent_refusals(scan)["weekly-check"]
    assert "skipping weekly-check" in capsys.readouterr().err


def test_scan_due_reports_created_task_validation_failure(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A run that fails validation after create is deleted, reported per
    template, and its period is not recorded, so the next sweep retries."""

    def reject_created_task(  # type: ignore[no-untyped-def]
        cfg, ref, *, action: str
    ) -> None:
        raise TaskValidationError(
            [
                Issue(
                    kind="broken-ref",
                    task=ref.id_slug,
                    message="generated recurring ticket is malformed",
                    severity="error",
                )
            ],
            action=action,
        )

    monkeypatch.setattr("coga.validate.assert_task_valid", reject_created_task)
    cfg = load_config(repo)

    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))

    assert scan.tasks == []
    assert scan.errors == [
        (
            "weekly-check",
            "task validation failed after create:\n"
            "[ERROR] recurring/weekly-check: broken-ref — "
            "generated recurring ticket is malformed",
        )
    ]
    assert "skipping weekly-check" in capsys.readouterr().err
    assert not (repo / "tasks" / "recurring" / "weekly-check").exists()
    template_ticket = repo / "recurring" / "weekly-check" / "ticket.md"
    assert read_serviced_period(template_ticket) is None
    assert scan.error_periods["weekly-check"] == "2026-W17"

    monkeypatch.undo()
    retry = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert retry.errors == []
    assert retry.tasks[0].created is True
    assert read_serviced_period(template_ticket) == "2026-W17"


def test_scan_due_reports_create_value_error_per_template(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A pre-write create failure skips the template instead of crashing."""

    def reject_create(*args: object, **kwargs: object) -> None:
        raise ValueError("Unknown contexts: nonexistent/ctx")

    monkeypatch.setattr("coga.recurring.create_task", reject_create)
    cfg = load_config(repo)

    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))

    assert scan.tasks == []
    assert scan.errors == [
        ("weekly-check", "Unknown contexts: nonexistent/ctx")
    ]
    assert "skipping weekly-check" in capsys.readouterr().err


def test_scan_due_template_without_script_deduces_agent(
    repo: Path, capsys
) -> None:
    """A template with no `ticket.py` is an agent run."""
    _write_recurring(
        repo,
        "no-mode",
        """
        ---
        schedule: "0 9 * * *"
        title: "No mode"
        owner: marc
        ---

        ## Description

        Legacy template.
        """,
    )
    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert {task.template for task in scan.tasks} == {"weekly-check", "no-mode"}
    assert scan.errors == []


def test_template_deduction_unresolvable_workflow_is_agent(
    repo: Path, capsys
) -> None:
    """An unresolvable `workflow:` deduces to agent (the sweep TTY-gates it)
    rather than crashing the scan — create/launch fail loud on the missing
    workflow later, with better remedies."""
    _write_recurring(
        repo,
        "ghost-workflow",
        """
        ---
        schedule: "0 9 * * *"
        title: "Ghost workflow"
        workflow: does/not-exist
        owner: marc
        ---

        ## Description

        Ghost.
        """,
    )
    cfg = load_config(repo)
    scan = scan_due(
        cfg, now=datetime(2026, 4, 22, 10, 0, 0), allow_interactive=False
    )
    assert "Workflow not found" in dict(scan.errors)["ghost-workflow"]


def test_scan_due_skips_underscore_template(repo: Path, capsys) -> None:
    # `_template/` is a create, not a live recurring task — must be ignored
    # silently (no stderr complaint) even though its placeholder fields wouldn't
    # validate.
    _write_recurring(
        repo,
        "_template",
        """
        ---
        schedule: "0 9 * * 1"
        title: placeholder
        ---
        """,
    )
    cfg = load_config(repo)
    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert len(scan.tasks) == 1  # only the real one
    assert scan.errors == []
    assert "_template" not in capsys.readouterr().err


def test_scan_due_excludes_handled_task(repo: Path) -> None:
    """A task already past `active` is not relaunched — it drops out of `.due`."""
    cfg = load_config(repo)
    now = datetime(2026, 4, 22, 10, 0, 0)
    first = scan_due(cfg, now=now)
    task = first.tasks[0]

    # Simulate the task having been picked up / finished.
    ticket = Ticket.read(task.ref.path / "ticket.md")
    ticket.frontmatter["status"] = "done"
    ticket.write(task.ref.path / "ticket.md")

    second = scan_due(cfg, now=now)
    assert second.tasks[0].status == "done"
    assert second.tasks[0].launchable is False
    assert second.due == []


def test_scan_due_skips_an_active_run_left_by_a_dead_sweep(repo: Path) -> None:
    """A dead sweep's run is still `active`; the next sweep does not relaunch it.

    Existence of the run ticket means an open run: the sweep reports it and
    leaves it for a human to finish or delete.
    """
    cfg = load_config(repo)
    now = datetime(2026, 4, 22, 10, 0, 0)
    scan_due(cfg, now=now)

    second = scan_due(cfg, now=now)
    existing = second.tasks[0]
    assert existing.status == "active"
    assert existing.created is False
    assert existing.open_run is True
    assert existing.launchable is False
    assert second.due == []
    assert second.open_runs == [existing]


@pytest.mark.parametrize("status", ["blocked", "canceled"])
def test_scan_due_skips_an_open_run_in_any_status_even_under_force(
    repo: Path, status: str
) -> None:
    """Any non-`done` run is an open run: `--force` does not relaunch,
    reactivate or replace it, and a headless forced sweep does not report it
    as an agent refusal."""
    cfg = load_config(repo)
    now = datetime(2026, 4, 22, 10, 0, 0)
    first = scan_due(cfg, now=now)
    ref = first.tasks[0].ref
    ticket = Ticket.read(ref.ticket_path)
    ticket.frontmatter["status"] = status
    ticket.write(ref.ticket_path)
    parked = ref.ticket_path.read_bytes()

    for kwargs in ({}, {"force": True}, {"force": True, "allow_interactive": False}):
        scan = scan_due(cfg, now=now, **kwargs)
        [task] = scan.tasks
        assert task.status == status
        assert task.open_run is True
        assert task.launchable is False
        assert scan.due == []
        assert "weekly-check" not in _agent_refusals(scan)
        assert ref.ticket_path.read_bytes() == parked


def test_scan_due_serviced_done_period_skips_without_tty(
    repo: Path, capsys
) -> None:
    """A done period that already serviced this firing launches nothing, so
    a TTY-less scan reports it as `done` rather than as a template error —
    even when it carries no frozen `ticket.py`."""
    cfg = load_config(repo)
    first = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))  # week 17
    ref = first.tasks[0].ref
    assert not (ref.path / "ticket.py").exists()
    ticket = Ticket.read(ref.path / "ticket.md")
    ticket.frontmatter["status"] = "done"
    ticket.write(ref.path / "ticket.md")

    scan = scan_due(
        cfg, now=datetime(2026, 4, 23, 10, 0, 0), allow_interactive=False
    )
    assert scan.errors == []
    assert [(t.template, t.status, t.created) for t in scan.tasks] == [
        ("weekly-check", "done", False)
    ]
    assert "requires a TTY" not in capsys.readouterr().err


@pytest.fixture
def dream_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repo carrying the real shipped `recurring/dream/` recurring task.

    `coga recurring launch` and a bare `coga recurring` are the two entry
    points into the same create path; these tests prove they converge.
    """
    company = tmp_path / "coga"
    _write(
        company / "coga.toml",
        """
        version = 1

        [notification.slack]
        enabled = false

        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(company / "coga.local.toml", 'user = "marc"\n')
    _seed_period_task_context(company)
    (company / "tasks").mkdir(parents=True)
    (company / "recurring").mkdir(parents=True)
    shutil.copytree(SHIPPED_DREAM_DIR, company / "recurring" / "dream")
    monkeypatch.chdir(company)
    return company


def test_recurring_launch_creates_dream_task(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "coga.launch.launch_recurring_period", lambda *a, **k: LaunchResult(None)
    )
    result = CliRunner().invoke(app, ["recurring", "launch", "dream"])

    # The fake session ends with the step open, so the runner blocks the run.
    assert result.exit_code == 2, result.output
    assert "Created recurring/dream" in result.output
    assert "blocked — agent session ended with the step open" in result.output

    cfg = load_config(dream_repo)
    refs = list_tasks(cfg)
    assert len(refs) == 1
    assert refs[0].directory == "recurring"
    assert refs[0].slug == "dream"
    assert refs[0].id_slug == "recurring/dream"
    ticket = Ticket.read(refs[0].path / "ticket.md")
    assert ticket.title == "Dream"
    assert "mode" not in ticket.frontmatter
    assert ticket.status == "blocked"
    # Dream's template declares no workflow, so it creates with the
    # `direct/body` workflow: it runs its body's ordered phases directly,
    # but is still a workflow-carrying, bumpable, valid active task.
    assert isinstance(ticket.workflow, dict)
    assert ticket.workflow["name"] == "recurring/body"
    # The recurring template's `## Description` body composes into the ticket.
    assert "Run the Dream cleanup pass for this Coga repo." in ticket.body
    # The task path carries recurring identity; the period lives in the
    # recurring template blackboard, not the slug.
    assert refs[0].id_slug != "dream"
    assert read_serviced_period(
        dream_repo / "recurring" / "dream" / "ticket.md"
    ) is not None


def test_recurring_scan_launches_a_create_that_autocrlf_rewrote_on_disk(
    git_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`core.autocrlf=true` does not stop a sweep from creating, launching,
    deleting and publishing a run, nor its template's serviced period."""
    coga_os = git_repo.coga_os
    git_repo.git("config", "core.autocrlf", "true")
    _seed_period_task_context(coga_os)
    _write_recurring(
        coga_os,
        "weekly-check",
        """
        ---
        schedule: "0 9 * * 1"
        title: "Weekly check"
        owner: marc
        ---

        ## Description

        Run the weekly check.

        <!-- coga:blackboard -->
        """,
    )
    _seed_global_log(git_repo)
    git_repo.git("add", "coga/contexts", "coga/recurring/weekly-check")
    git_repo.git("commit", "-m", "seed recurring template")
    git_repo.git("push", "origin", "main")

    cfg = load_config(coga_os)
    ticket_path = coga_os / "tasks" / "recurring" / "weekly-check" / "ticket.md"
    launched: list[str] = []

    def fake_launch(slug: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        launched.append(slug)
        finished = Ticket.read(ticket_path)
        finished.frontmatter["status"] = "done"
        finished.frontmatter.pop("step", None)
        finished.write(ticket_path)

    _allow_interactive_recurring(monkeypatch)
    _freeze_recurring_now(monkeypatch, datetime(2026, 4, 22, 10, 0, 0))
    _patch_recurring_command_launch(monkeypatch, coga_os, fake_launch)

    assert recurring_cmd.run_recurring_scan(cfg) == 0
    assert launched == ["recurring/weekly-check"]
    assert _control_serviced_period(git_repo, "weekly-check") == "2026-W17"
    # The fake launch wrote `done` without the exit script, so the run is a
    # leftover: the next sweep deletes it and publishes the removal.
    assert Ticket.read(ticket_path).status == "done"
    assert recurring_cmd.run_recurring_scan(cfg) == 0
    assert launched == ["recurring/weekly-check"]
    assert not ticket_path.exists()
    tree = git_repo.git(
        "ls-tree", "-r", "--name-only", "main", cwd=git_repo.origin
    )
    assert "coga/tasks/recurring/weekly-check/ticket.md" not in tree


def test_recurring_launch_defaults_the_main_agent_to_the_configured_default(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A recurring task (Dream) with no template `agent:` selects the repo's
    configured default at creation — period tasks create straight into a live
    status, so they make the same choice activation would, and `direct/body`'s
    `assignee: agent` step then derives that agent."""
    monkeypatch.setattr(
        "coga.launch.launch_recurring_period", lambda *a, **k: LaunchResult(None)
    )
    CliRunner().invoke(app, ["recurring", "launch", "dream"])

    cfg = load_config(dream_repo)
    refs = list_tasks(cfg)
    ticket = Ticket.read(refs[0].path / "ticket.md")
    assert ticket.workflow["name"] == "recurring/body"
    assert ticket.agent == "claude"
    assert derived_operator(dream_repo, refs[0].id_slug) == "claude"


def test_recurring_launch_is_idempotent(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second named launch while the first run is open skips it (exit 2)
    instead of creating a second run or relaunching the first."""
    launches: list[str] = []
    monkeypatch.setattr(
        "coga.launch.launch_recurring_period",
        lambda slug, **k: launches.append(slug) or LaunchResult(None),
    )
    runner = CliRunner()
    args = ["recurring", "launch", "dream"]
    first = runner.invoke(app, args)
    second = runner.invoke(app, args)

    assert first.exit_code == 2, first.output  # blocked: step left open
    assert second.exit_code == 2, second.output
    assert "Created recurring/dream" in first.output
    assert "recurring/dream is an open run (blocked)" in second.output
    assert launches == ["recurring/dream"]
    # Idempotent: one task directory, not two.
    assert len(list_tasks(load_config(dream_repo))) == 1
    lines = _sweep_lines(load_config(dream_repo), "dream")
    assert "skipped (open run (blocked))" in lines[-1]


def test_recurring_launch_and_scan_converge(dream_repo: Path) -> None:
    """A manual `launch dream` and a bare `coga recurring` produce one dir."""
    cfg = load_config(dream_repo)
    now = datetime(2026, 5, 20, 10, 0, 0)  # a Wednesday

    manual = create_named(cfg, "dream", now=now)
    assert manual.created is True

    # The bare-recurring scan, same period, sees the run already exists.
    scan = scan_due(cfg, now=now)
    assert [t.created for t in scan.tasks] == [False]
    assert [t.open_run for t in scan.tasks] == [True]
    assert scan.errors == []
    assert len(list_tasks(cfg)) == 1


# --- coga recurring --force (forced full run) ----------------------------------


def test_scan_due_force_replaces_a_done_leftover_with_a_fresh_run(
    repo: Path,
) -> None:
    """`--force` (`force=True`) never reactivates a finished run: the `done`
    leftover is deleted and a fresh copy of the template created for launch,
    at the same `recurring/<name>` path — no `-dbg-` scratch run."""
    cfg = load_config(repo)
    now = datetime(2026, 4, 22, 10, 0, 0)

    period = scan_due(cfg, now=now)
    period_slug = period.tasks[0].ref.id_slug
    ticket_path = period.tasks[0].ref.path / "ticket.md"
    t = Ticket.read(ticket_path)
    t.frontmatter["status"] = "done"
    ticket_path.write_text(t.render(), encoding="utf-8", newline="\n")

    forced = scan_due(cfg, now=now, force=True)
    assert forced.errors == []
    assert [r.id_slug for r in forced.removed_runs] == [period_slug]
    [run] = forced.tasks
    assert run.ref.id_slug == period_slug
    assert "-dbg-" not in run.ref.id_slug
    assert run.created is True
    assert run.status == "active"
    assert forced.due == [run]
    assert Ticket.read(ticket_path).status == "active"
    assert len(list_tasks(cfg)) == 1


def test_scan_due_force_does_not_advance_live_prior_period_task(
    repo: Path,
) -> None:
    """A force scan neither relaunches an open prior-period run nor records
    the newer period as serviced; its frozen state snapshot is untouched."""
    _write_recurring(
        repo,
        "weekly-check",
        """
        ---
        schedule: "0 9 * * 1"
        title: "Weekly deliverability check"
        owner: marc
        state_keys:
        - cursor
        ---

        ## Description

        Run the full deliverability diagnostic suite.
        """,
    )
    _seed_template_blackboard(repo, "weekly-check", "cursor: old\n")
    cfg = load_config(repo)

    first = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    ref = first.tasks[0].ref
    _seed_template_blackboard(repo, "weekly-check", "cursor: new\n")
    _seed_serviced_period(repo, "weekly-check", "2026-W17")

    forced = scan_due(cfg, now=datetime(2026, 4, 29, 10, 0, 0), force=True)

    assert forced.open_runs[0].ref == ref
    assert forced.open_runs[0].status == "active"
    assert forced.due == []
    assert read_serviced_period(
        repo / "recurring" / "weekly-check" / "ticket.md"
    ) == "2026-W17"
    assert '"cursor": "old"' in (ref.path / ".state-snapshot.json").read_text(encoding="utf-8")


def test_scan_due_force_recreates_serviced_deleted_period(repo: Path) -> None:
    """`--force` bypasses `serviced_period`: a period that already ran and
    had its run deleted is re-created as a real run."""
    cfg = load_config(repo)
    now = datetime(2026, 4, 22, 10, 0, 0)

    # First real run, then delete the run (as its completion does).
    first = scan_due(cfg, now=now)
    shutil.rmtree(first.tasks[0].ref.path)

    # Normal sweep skips it — already serviced and the dir is gone.
    skipped = scan_due(cfg, now=now)
    assert skipped.tasks[0].ref is None
    assert skipped.due == []

    # Force re-creates the real period task instead.
    forced = scan_due(cfg, now=now, force=True)
    assert len(forced.due) == 1
    run = forced.due[0]
    assert run.ref is not None
    assert run.created is True
    assert "-dbg-" not in run.ref.id_slug
    assert run.status == "active"
    assert read_serviced_period(
        repo / "recurring" / "weekly-check" / "ticket.md"
    ) == "2026-W17"


def test_recurring_force_launches_every_template(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launched: list[str] = []
    _allow_interactive_recurring(monkeypatch)
    _patch_recurring_command_launch(
        monkeypatch, repo, _finishing_launch(repo, launched)
    )
    monkeypatch.chdir(repo)
    result = CliRunner().invoke(app, ["recurring", "--force"])

    assert result.exit_code == 0, result.output
    assert len(launched) == 1
    slug = launched[0]
    # The REAL period task is launched — not a `-dbg-` scratch run, and no
    # fold-back-to-template-log / scratch-removal step runs.
    assert slug == "recurring/weekly-check"
    assert "-dbg-" not in slug
    assert "scratch dir removed" not in result.output
    assert (repo / "tasks" / "recurring" / "weekly-check" / "ticket.md").is_file()
    assert not any("-dbg-" in p.name for p in (repo / "tasks").iterdir())


def test_recurring_force_skips_interactive_template_without_tty(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launched: list[str] = []
    monkeypatch.setattr(
        "coga.recurring_runner.interactive_stdio_has_tty", lambda: False
    )
    _patch_recurring_command_launch(
        monkeypatch, repo, lambda slug, **k: launched.append(slug)
    )
    monkeypatch.chdir(repo)

    result = CliRunner().invoke(app, ["recurring", "--force"])

    # A refused due template is a problem the sweep reports with exit 2.
    assert result.exit_code == 2, result.output
    assert launched == []
    assert "No due recurring tasks could be launched." in result.output
    combined = result.output + (result.stderr or "")
    assert "skipping weekly-check" in combined
    assert "an agent run requires a TTY" in combined
    assert list_tasks(load_config(repo)) == []


def test_recurring_launch_unknown_template_fails(dream_repo: Path) -> None:
    result = CliRunner().invoke(app, ["recurring", "launch", "nope"])
    assert result.exit_code == 2
    assert "no recurring task `recurring/nope/`" in result.output


def test_recurring_launch_invokes_launch(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`coga recurring launch` hands the created `active` task to launch."""
    calls: list[str] = []

    def fake_launch(task: str, **kwargs) -> LaunchResult:
        assert kwargs["idle_timeout"] == 900.0
        assert kwargs["max_session"] is None
        assert kwargs["launch_context"] == "recurring"
        ticket = Ticket.read(dream_repo / "tasks" / task / "ticket.md")
        assert ticket.status == "active"
        calls.append(task)
        _finish_period_task(dream_repo, task)
        return LaunchResult(None)

    monkeypatch.setattr("coga.launch.launch_recurring_period", fake_launch)

    result = CliRunner().invoke(app, ["recurring", "launch", "dream"])

    assert result.exit_code == 0, result.output
    assert len(calls) == 1
    assert calls == ["recurring/dream"]


@pytest.mark.parametrize(
    "args",
    [
        ["recurring", "launch", "dream", "--agent", "codex"],
        ["recurring", "--agent", "codex", "launch", "dream"],
    ],
)
def test_recurring_launch_passes_ephemeral_agent_override(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    """A named recurring launch can use another configured agent temporarily."""
    coga_toml = dream_repo / "coga.toml"
    coga_toml.write_text(
        coga_toml.read_text(encoding="utf-8")
        + '\n[agents.codex]\ncli = "codex"\nfile = "AGENTS.md"\n',
        encoding="utf-8", newline="\n",
    )
    seen: list[str | None] = []
    monkeypatch.setattr(
        "coga.launch.launch_recurring_period",
        _finishing_launch(dream_repo, seen, lambda _s, kw: kw.get("agent_override")),
    )

    result = CliRunner().invoke(app, args)

    assert result.exit_code == 0, result.output
    assert seen == ["codex"]
    # The override selects the worker for that one launch; the ticket's own
    # main-agent choice is untouched.
    ticket = Ticket.read(dream_repo / "tasks" / "recurring" / "dream" / "ticket.md")
    assert ticket.agent == "claude"


def test_recurring_rejects_unknown_agent_even_when_nothing_is_due(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert recurring_cmd.run_recurring_scan(
        load_config(repo), agent_override="goat"
    ) == 2
    assert "Agent type 'goat' is not defined" in capsys.readouterr().err


def test_recurring_launch_threads_configured_timeout_limits(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On-demand recurring launches pass concrete launch-limit values."""
    coga_toml = dream_repo / "coga.toml"
    coga_toml.write_text(
        coga_toml.read_text(encoding="utf-8") + "\n[launch]\nidle_timeout = 120\nmax_session = 3600\n",
        encoding="utf-8", newline="\n",
    )
    seen: list[tuple[float | None, float | None, bool]] = []

    fake_launch = _finishing_launch(
        dream_repo, seen,
        lambda _s, kw: (kw.get("idle_timeout"), kw.get("max_session")),
    )
    monkeypatch.setattr("coga.launch.launch_recurring_period", fake_launch)

    result = CliRunner().invoke(app, ["recurring", "launch", "dream"])

    assert result.exit_code == 0, result.output
    assert seen == [(120.0, 3600.0)]


def test_recurring_launch_skips_an_active_orphan(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`coga recurring launch <name>` does not relaunch an existing run.

    An `active` run left by a dead supervisor is an open run: the named
    launch notifies, writes a `skipped` outcome line and exits 2.
    """
    calls: list[str] = []
    monkeypatch.setattr(
        "coga.launch.launch_recurring_period",
        lambda task, **k: calls.append(task) or LaunchResult(None),
    )
    cfg = load_config(dream_repo)
    orphan = create_named(cfg, "dream")
    assert Ticket.read(orphan.ref.ticket_path).status == "active"

    result = CliRunner().invoke(app, ["recurring", "launch", "dream"])

    assert result.exit_code == 2, result.output
    assert "recurring/dream is an open run (active)" in result.output
    assert calls == []
    assert Ticket.read(orphan.ref.ticket_path).status == "active"
    line = _sweep_lines(cfg, "dream")[-1]
    assert "[system:recurring]" in line
    assert "skipped (open run (active))" in line
    assert "skipped" not in ticket_log_text(orphan.ref.path)


def test_recurring_launch_deletes_a_done_leftover_and_runs_again(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A named launch is an explicit request: a `done` leftover is deleted
    and the current period runs again, whatever `serviced_period` says."""
    calls: list[str] = []
    monkeypatch.setattr(
        "coga.launch.launch_recurring_period", _finishing_launch(dream_repo, calls)
    )

    first = CliRunner().invoke(app, ["recurring", "launch", "dream"])
    assert first.exit_code == 0, first.output
    cfg = load_config(dream_repo)
    [ref] = list_tasks(cfg)
    assert Ticket.read(ref.ticket_path).status == "done"  # leftover

    result = CliRunner().invoke(app, ["recurring", "launch", "dream"])

    assert result.exit_code == 0, result.output
    assert "Deleted finished run recurring/dream" in result.output
    assert "Created recurring/dream" in result.output
    assert calls == ["recurring/dream", "recurring/dream"]
    period = read_serviced_period(dream_repo / "recurring" / "dream" / "ticket.md")
    lines = _sweep_lines(cfg, "dream")
    assert any("deleted finished run left by an earlier completion" in l for l in lines)
    assert [l for l in lines if f"run {period} ok" in l].__len__() == 2


def test_recurring_launch_interactive_leaves_limits_unarmed(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--interactive` is a human-stepped run and leaves limits unarmed."""
    seen: list[tuple[float | None, float | None]] = []
    monkeypatch.setattr(
        "coga.launch.launch_recurring_period",
        _finishing_launch(
            dream_repo, seen,
            lambda _s, k: (k.get("idle_timeout"), k.get("max_session")),
        ),
    )

    result = CliRunner().invoke(
        app, ["recurring", "launch", "dream", "--interactive"]
    )

    assert result.exit_code == 0, result.output
    assert seen == [(None, None)]


def test_bare_recurring_scans_and_launches_due(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bare `coga recurring` creates the due task and launches it."""
    calls: list[str] = []
    _allow_interactive_recurring(monkeypatch)

    def fake_launch(task: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        calls.append(task)
        ticket = Ticket.read(dream_repo / "tasks" / task / "ticket.md")
        ticket.frontmatter["status"] = "done"
        ticket.write(dream_repo / "tasks" / task / "ticket.md")

    _patch_recurring_command_launch(monkeypatch, dream_repo, fake_launch)

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 0, result.output
    assert "Recurring scan" in result.output
    assert len(calls) == 1
    assert calls == ["recurring/dream"]


def test_bare_recurring_passes_agent_override_to_agent_tasks(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The sweep threads `--agent` into agent-backed period tasks."""
    coga_toml = dream_repo / "coga.toml"
    coga_toml.write_text(
        coga_toml.read_text(encoding="utf-8")
        + '\n[agents.codex]\ncli = "codex"\nfile = "AGENTS.md"\n',
        encoding="utf-8", newline="\n",
    )
    _allow_interactive_recurring(monkeypatch)
    seen: list[str | None] = []

    def fake_launch(task: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        seen.append(kwargs.get("agent_override"))
        ticket = Ticket.read(dream_repo / "tasks" / task / "ticket.md")
        ticket.frontmatter["status"] = "done"
        ticket.write(dream_repo / "tasks" / task / "ticket.md")

    _patch_recurring_command_launch(monkeypatch, dream_repo, fake_launch)

    result = CliRunner().invoke(app, ["recurring", "--agent", "codex"])

    assert result.exit_code == 0, result.output
    assert seen == ["codex"]


def _dream_with_codex(dream_repo: Path, *, default_agent: str | None) -> None:
    """Declare codex after claude; optionally name a `default_agent`."""
    coga_toml = dream_repo / "coga.toml"
    text = coga_toml.read_text(encoding="utf-8") + '\n[agents.codex]\ncli = "codex"\nfile = "AGENTS.md"\n'
    if default_agent is not None:
        text = f'default_agent = "{default_agent}"\n' + text
    coga_toml.write_text(text, encoding="utf-8", newline="\n")


def _record_dream_agent(
    monkeypatch: pytest.MonkeyPatch, dream_repo: Path, seen: list[str | None]
) -> None:
    """Fake the child launch: record the period ticket's agent, then finish it."""

    def fake_launch(task: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        path = dream_repo / "tasks" / task / "ticket.md"
        ticket = Ticket.read(path)
        seen.append(ticket.agent)
        ticket.frontmatter["status"] = "done"
        ticket.write(path)

    _patch_recurring_command_launch(monkeypatch, dream_repo, fake_launch)


def test_bare_recurring_materializes_dream_with_the_default_agent_key(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`default_agent = "codex"` moves Dream to codex with no `[agents.*]`
    reorder and no `--agent`: the new period ticket is stamped at create."""
    _dream_with_codex(dream_repo, default_agent="codex")
    _allow_interactive_recurring(monkeypatch)
    seen: list[str | None] = []
    _record_dream_agent(monkeypatch, dream_repo, seen)

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 0, result.output
    assert seen == ["codex"]


def test_forced_dream_rerun_creates_a_fresh_run_with_the_new_default_agent(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--force` never reactivates a finished run: it deletes the `done`
    leftover and creates a fresh copy, stamped with the current default."""
    _dream_with_codex(dream_repo, default_agent=None)
    _allow_interactive_recurring(monkeypatch)
    seen: list[str | None] = []
    _record_dream_agent(monkeypatch, dream_repo, seen)

    first = CliRunner().invoke(app, ["recurring"])
    assert first.exit_code == 0, first.output
    assert seen == ["claude"]

    coga_toml = dream_repo / "coga.toml"
    coga_toml.write_text('default_agent = "codex"\n' + coga_toml.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    assert load_config(dream_repo).default_agent().name == "codex"

    rerun = CliRunner().invoke(app, ["recurring", "--force"])
    assert rerun.exit_code == 0, rerun.output
    assert "Deleted finished run recurring/dream" in rerun.output
    assert seen == ["claude", "codex"]


def test_bare_recurring_skips_interactive_without_tty_and_continues(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unattended recurring skips agent work and runs a later script."""
    _write_recurring(
        repo,
        "z-script-check",
        """
        ---
        schedule: "* * * * *"
        title: "Script check"
        owner: marc
        ---

        ## Description

        Run the deterministic half.
        """,
    )
    _write_recurring_script(repo, "z-script-check")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(
        "coga.recurring_runner.interactive_stdio_has_tty", lambda: False
    )
    launched: list[str] = []
    slack_msgs: list[str] = []

    def capture_slack(url, json=None, timeout=None):  # type: ignore[no-untyped-def]
        slack_msgs.append(json["text"])

        class R:
            status_code = 200
            text = "ok"

        return R()

    _patch_recurring_command_launch(
        monkeypatch, repo, _finishing_launch(repo, launched)
    )
    monkeypatch.setattr("requests.post", capture_slack)

    result = CliRunner().invoke(app, ["recurring"])

    # The refused agent template makes the sweep exit 2 after the script ran.
    assert result.exit_code == 2, result.output
    assert launched == ["recurring/z-script-check"]
    combined = result.output + (result.stderr or "")
    assert "skipping weekly-check" in combined
    assert "an agent run requires a TTY" in combined
    assert any(
        "skipped 1 template" in msg and "weekly-check" in msg
        for msg in slack_msgs
    )


def test_bare_recurring_skips_malformed_schedule_and_continues(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bad cron is a per-template skip, not a sweep-killer."""
    _write_recurring(
        repo,
        "bad-cron",
        """
        ---
        schedule: "not a cron"
        title: "Bad cron"
        owner: marc
        ---

        ## Description

        Bad schedule.
        """,
    )
    _write_recurring(
        repo,
        "z-agent-check",
        """
        ---
        schedule: "0 9 * * *"
        title: "Agent check"
        owner: marc
        ---

        ## Description

        Agent work.
        """,
    )
    monkeypatch.chdir(repo)
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://example.invalid/webhook")
    _freeze_recurring_now(monkeypatch, datetime(2026, 4, 22, 10, 0, 0))
    _allow_interactive_recurring(monkeypatch)
    calls: list[str] = []
    slack_msgs: list[str] = []

    def fake_launch(task: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        calls.append(task)
        ticket = Ticket.read(repo / "tasks" / task / "ticket.md")
        ticket.frontmatter["status"] = "done"
        ticket.write(repo / "tasks" / task / "ticket.md")

    def capture_slack(url, json=None, timeout=None):  # type: ignore[no-untyped-def]
        slack_msgs.append(json["text"])

        class R:
            status_code = 200
            text = "ok"

        return R()

    _patch_recurring_command_launch(monkeypatch, repo, fake_launch)
    monkeypatch.setattr("requests.post", capture_slack)

    result = CliRunner().invoke(app, ["recurring"])

    # Every due template still ran; the template error makes the sweep exit 2.
    assert result.exit_code == 2, result.output
    assert calls == ["recurring/weekly-check", "recurring/z-agent-check"]
    bad_lines = _sweep_lines(load_config(repo), "bad-cron")
    assert len(bad_lines) == 1
    assert "[system:recurring] run - failed (`schedule` is not a valid cron" in bad_lines[0]
    combined = result.output + (result.stderr or "")
    assert "skipping bad-cron" in combined
    assert "`schedule` is not a valid cron expression" in combined
    assert any(
        "skipped 1 template" in msg and "bad-cron" in msg for msg in slack_msgs
    )


def test_bare_recurring_continues_past_unfinished_interactive_task(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An agent session that ends with the step open blocks its run, not the
    sweep: the runner blocks that run under its own actor with a specific
    reason and proceeds to the next due run. The next sweep skips both open
    runs instead of relaunching them.
    """
    _write_recurring(
        repo,
        "z-weekly-check",
        """
        ---
        schedule: "0 9 * * 1"
        title: "Second weekly check"
        owner: marc
        ---

        ## Description

        Run the second diagnostic suite.
        """,
    )
    monkeypatch.chdir(repo)
    calls: list[str] = []
    _allow_interactive_recurring(monkeypatch)

    def fake_launch(task: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        calls.append(task)

    _patch_recurring_command_launch(monkeypatch, repo, fake_launch)

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 2, result.output
    assert calls == ["recurring/weekly-check", "recurring/z-weekly-check"]
    assert "blocked — agent session ended with the step open" in result.output

    cfg = load_config(repo)
    refs = list_tasks(cfg)
    assert {Ticket.read(ref.path / "ticket.md").status for ref in refs} == {"blocked"}
    for ref in refs:
        body = Ticket.read(ref.ticket_path).body
        assert "agent session ended with the step open" in body

    for ref in refs:
        # Each run's block lands in its own `events.log`, not the shared log.
        assert ticket_log_text(ref.path).count(
            "[system:recurring] blocked: agent session ended with the step open"
        ) == 1
    assert "] blocked:" not in shared_log_text(repo)

    calls.clear()
    second = CliRunner().invoke(app, ["recurring"])
    assert second.exit_code == 2, second.output
    assert calls == []
    assert "open run (blocked)" in second.output
    for name in ("weekly-check", "z-weekly-check"):
        lines = _sweep_lines(cfg, name)
        assert "skipped (open run (blocked))" in lines[-1]


def _in_progress_period(repo: Path) -> tuple[Config, TaskRef]:
    cfg = load_config(repo)
    ref = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0)).tasks[0].ref
    assert ref is not None
    ticket = Ticket.read(ref.ticket_path)
    ticket.frontmatter["status"] = "active"
    ticket.write(ref.ticket_path)
    return cfg, ref


@pytest.mark.parametrize(
    ("status", "open_ask", "exit_failed", "blocks"),
    [
        ("active", False, False, True),
        ("active", True, False, True),
        ("blocked", False, False, False),
        ("active", False, True, False),
    ],
    ids=["active", "active-with-ask", "script-blocked", "exit-failure"],
)
def test_block_if_unfinished_blocks_only_an_open_active_run(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
    status: str, open_ask: bool, exit_failed: bool, blocks: bool,
) -> None:
    """The runner blocks a run the launch left `active` the way `coga block`
    would; a run its own script already blocked keeps its ask, an existing
    open ask gets no second one, and a pending exit handoff is left alone."""
    from coga.blackboard import append_blocker, open_blockers

    cfg, ref = _in_progress_period(repo)
    if open_ask:
        append_blocker(ref.ticket_path, "agent:claude", "which mirror to sync?")
    if exit_failed:
        append_blackboard_report(
            cfg, ref.ticket_path,
            "## Step exit failure\n\n2026-04-22T10:00:00\n\nrejected push\n",
        )
    ticket = Ticket.read(ref.ticket_path)
    ticket.frontmatter["status"] = status
    ticket.write(ref.ticket_path)
    before = ref.ticket_path.read_bytes()
    exits: list[str] = []
    monkeypatch.setattr(
        recurring_cmd, "run_exit_after_transition",
        lambda c, r, w: exits.append(r.id_slug) or 0,
    )

    assert recurring_cmd._block_if_unfinished(cfg, ref, "timed out after 900s") is blocks

    after = Ticket.read(ref.ticket_path)
    if not blocks:
        assert ref.ticket_path.read_bytes() == before
        assert exits == []
        return
    assert after.status == "blocked"
    assert exits == [ref.id_slug]
    asks = open_blockers(ref.ticket_path)
    assert len(asks) == 1
    expected = "which mirror to sync?" if open_ask else "timed out after 900s"
    assert expected in ref.ticket_path.read_text(encoding="utf-8")
    line = task_log_lines(cfg, ref.id_slug)[-1]
    assert "[system:recurring] blocked: timed out after 900s" in line


def test_bare_recurring_blocks_a_timed_out_run(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A launch that ends in a liveness timeout blocks the run with the
    timeout as its reason, under the runner's actor, and fails the sweep."""
    monkeypatch.chdir(repo)
    calls: list[str] = []
    _allow_interactive_recurring(monkeypatch)

    def fake_launch(task: str, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(task)
        return "timeout"

    _patch_recurring_command_launch(monkeypatch, repo, fake_launch)

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 2, result.output
    assert len(calls) == 1
    assert "blocked — timed out after" in result.output

    cfg = load_config(repo)
    ref = list_tasks(cfg)[0]
    assert Ticket.read(ref.path / "ticket.md").status == "blocked"
    lines = task_log_lines(cfg, ref.id_slug)
    assert any("[system:recurring] blocked: timed out after" in l for l in lines)
    assert all(f"[human:{cfg.current_user}]" not in l for l in lines)
    [outcome] = _sweep_lines(cfg, "weekly-check")[-1:]
    assert "run 2026-W" in outcome
    assert "failed (the runner blocked it: timed out after" in outcome


def test_bare_recurring_blocks_a_run_whose_ticket_py_failed(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `ticket.py` that exits non-zero leaves the step open: the runner
    blocks the run with the script's exit code as the reason."""
    shutil.rmtree(repo / "recurring" / "weekly-check")
    _write_recurring(
        repo,
        "script-check",
        """
        ---
        schedule: "0 9 * * *"
        title: Script check
        owner: marc
        ---

        ## Description

        Run a deterministic half.

        <!-- coga:blackboard -->
        """,
    )
    _write_recurring_script(repo, "script-check", "raise SystemExit(3)\n")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(recurring_cmd, "run_autofix", lambda *a, **k: None)
    monkeypatch.setattr("coga.recurring_runner.interactive_stdio_has_tty", lambda: False)
    _freeze_recurring_now(monkeypatch, datetime(2026, 4, 22, 10, 0, 0))

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 2, result.output
    cfg = load_config(repo)
    ticket = Ticket.read(repo / "tasks" / "recurring" / "script-check" / "ticket.md")
    assert ticket.status == "blocked"
    assert "ticket.py exited 3" in ticket.body
    line = _sweep_lines(cfg, "script-check")[-1]
    assert "run 2026-04-22 failed (the runner blocked it: ticket.py exited 3" in line


def test_a_launch_refused_before_ticket_py_is_not_reported_as_its_exit(
    repo: Path,
) -> None:
    _write_recurring_script(repo, "weekly-check")
    ref = create_named(
        load_config(repo), "weekly-check", now=datetime(2026, 4, 22, 10, 0, 0)
    ).ref
    assert (ref.task_dir / "ticket.py").is_file()

    reason = recurring_cmd._unfinished_reason(
        ref, kind=None, code=2, detail="Cannot launch: refused", elapsed=0.0,
        agent_spawn_refusal=None,
    )

    assert reason == "Cannot launch: refused"
    # Only a `ticket.py` phase that ran and failed is named as its exit.
    reason = recurring_cmd._unfinished_reason(
        ref, kind="script-failed", code=3, detail="", elapsed=0.0,
        agent_spawn_refusal=None,
    )
    assert reason == "ticket.py exited 3"


def test_bare_recurring_interactive_leaves_limits_unarmed(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`coga recurring --interactive` leaves liveness limits unarmed."""
    seen: list[tuple[float | None, float | None]] = []
    _allow_interactive_recurring(monkeypatch)

    def fake_launch(task: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        seen.append((kwargs.get("idle_timeout"), kwargs.get("max_session")))
        ticket = Ticket.read(dream_repo / "tasks" / task / "ticket.md")
        ticket.frontmatter["status"] = "done"
        ticket.write(dream_repo / "tasks" / task / "ticket.md")

    _patch_recurring_command_launch(monkeypatch, dream_repo, fake_launch)

    result = CliRunner().invoke(app, ["recurring", "--interactive"])

    assert result.exit_code == 0, result.output
    assert seen == [(None, None)]


def test_bare_recurring_uses_ticket_mode(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bare recurring does not pass a mode override to launch."""
    seen: list[bool] = []
    _allow_interactive_recurring(monkeypatch)

    def fake_launch(task: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        seen.append("mode_override" in kwargs)
        ticket = Ticket.read(dream_repo / "tasks" / task / "ticket.md")
        ticket.frontmatter["status"] = "done"
        ticket.write(dream_repo / "tasks" / task / "ticket.md")

    _patch_recurring_command_launch(monkeypatch, dream_repo, fake_launch)

    result = CliRunner().invoke(app, ["recurring"])

    assert result.exit_code == 0, result.output
    assert seen == [False]


def _capture_idle_timeout(
    repo: Path, monkeypatch: pytest.MonkeyPatch, argv: list[str]
) -> list[float | None]:
    """Run a recurring sweep with a stubbed launch and return the
    `idle_timeout` each launch was called with."""
    seen: list[float | None] = []
    _allow_interactive_recurring(monkeypatch)

    def fake_launch(task: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        seen.append(kwargs.get("idle_timeout"))
        ticket = Ticket.read(repo / "tasks" / task / "ticket.md")
        ticket.frontmatter["status"] = "done"
        ticket.write(repo / "tasks" / task / "ticket.md")

    _patch_recurring_command_launch(monkeypatch, repo, fake_launch)
    assert CliRunner().invoke(app, argv).exit_code == 0
    return seen


def test_bare_recurring_arms_idle_timeout(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The automatic sweep arms the default idle backstop on each launch."""
    assert _capture_idle_timeout(dream_repo, monkeypatch, ["recurring"]) == [900.0]


def test_bare_recurring_config_can_disarm_idle_timeout(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`[launch].idle_timeout = 0` explicitly disables the built-in default."""
    coga_toml = dream_repo / "coga.toml"
    coga_toml.write_text(coga_toml.read_text(encoding="utf-8") + "\n[launch]\nidle_timeout = 0\n", encoding="utf-8", newline="\n")

    assert _capture_idle_timeout(dream_repo, monkeypatch, ["recurring"]) == [None]


def test_bare_recurring_interactive_leaves_idle_timeout_off(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--interactive` (a human driving by hand) leaves the REPL unbounded."""
    assert _capture_idle_timeout(
        dream_repo, monkeypatch, ["recurring", "--interactive"]
    ) == [None]


def _timeout_cfg(
    *,
    idle: float | None = None,
    idle_present: bool = False,
    max_session: float | None = None,
) -> SimpleNamespace:
    """Minimal stand-in for `Config` carrying only the launch-limit fields the
    timeout resolvers read — keeps these unit tests free of a full repo."""
    return SimpleNamespace(
        launch_idle_timeout=idle,
        launch_idle_timeout_present=idle_present,
        launch_max_session=max_session,
    )


def test_recurring_idle_timeout_env_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`COGA_REPL_IDLE_TIMEOUT` overrides the default window; a `<= 0`,
    non-finite, or unparseable value disarms the backstop."""
    from functools import partial
    from coga.recurring_runner import _RECURRING_IDLE_TIMEOUT_SECONDS
    from coga.session_limits import resolve_idle_timeout
    _recurring_idle_timeout = partial(resolve_idle_timeout, default=_RECURRING_IDLE_TIMEOUT_SECONDS)

    cfg = _timeout_cfg()
    monkeypatch.delenv("COGA_REPL_IDLE_TIMEOUT", raising=False)
    assert _recurring_idle_timeout(cfg) == _RECURRING_IDLE_TIMEOUT_SECONDS

    monkeypatch.setenv("COGA_REPL_IDLE_TIMEOUT", "30")
    assert _recurring_idle_timeout(cfg) == 30.0

    for disarm in ("0", "-5", "inf", "nan", "later"):
        monkeypatch.setenv("COGA_REPL_IDLE_TIMEOUT", disarm)
        assert _recurring_idle_timeout(cfg) is None, disarm


def test_recurring_idle_timeout_config_precedence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Precedence is env > `[launch].idle_timeout` > the built-in default; an
    env override wins even to disarm a committed config value."""
    from functools import partial
    from coga.recurring_runner import _RECURRING_IDLE_TIMEOUT_SECONDS
    from coga.session_limits import resolve_idle_timeout
    _recurring_idle_timeout = partial(resolve_idle_timeout, default=_RECURRING_IDLE_TIMEOUT_SECONDS)

    monkeypatch.delenv("COGA_REPL_IDLE_TIMEOUT", raising=False)
    # Config value used when no env override is set.
    assert (
        _recurring_idle_timeout(_timeout_cfg(idle=120.0, idle_present=True))
        == 120.0
    )
    assert _recurring_idle_timeout(_timeout_cfg(idle=None, idle_present=True)) is None
    # No config and no env → built-in default.
    assert _recurring_idle_timeout(_timeout_cfg()) == _RECURRING_IDLE_TIMEOUT_SECONDS
    # Env beats config, including the disarm case.
    monkeypatch.setenv("COGA_REPL_IDLE_TIMEOUT", "45")
    assert (
        _recurring_idle_timeout(_timeout_cfg(idle=120.0, idle_present=True))
        == 45.0
    )
    monkeypatch.setenv("COGA_REPL_IDLE_TIMEOUT", "0")
    assert (
        _recurring_idle_timeout(_timeout_cfg(idle=120.0, idle_present=True)) is None
    )


def test_recurring_max_session_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Max-session has no built-in default — None unless config or env sets it.
    Precedence mirrors idle-timeout: env > `[launch].max_session` > None."""
    from coga.session_limits import resolve_max_session as _recurring_max_session

    monkeypatch.delenv("COGA_REPL_MAX_SESSION", raising=False)
    assert _recurring_max_session(_timeout_cfg()) is None
    assert _recurring_max_session(_timeout_cfg(max_session=600.0)) == 600.0

    monkeypatch.setenv("COGA_REPL_MAX_SESSION", "90")
    assert _recurring_max_session(_timeout_cfg(max_session=600.0)) == 90.0
    for disarm in ("0", "-5", "inf", "nan", "later"):
        monkeypatch.setenv("COGA_REPL_MAX_SESSION", disarm)
        assert _recurring_max_session(_timeout_cfg(max_session=600.0)) is None, disarm


def test_bare_recurring_nothing_due(
    dream_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second bare run in the same period whose task is `done` is a no-op.

    (An `active` task is not a no-op — it is relaunched; see
    `test_scan_due_relaunches_an_active_period_left_by_a_dead_sweep`.)
    """
    _patch_recurring_command_launch(monkeypatch, dream_repo, lambda *a, **k: None)
    _allow_interactive_recurring(monkeypatch)
    runner = CliRunner()
    runner.invoke(app, ["recurring"])  # creates + "launches" (no-op stub)

    # Mark the created task done so it is no longer launchable.
    cfg = load_config(dream_repo)
    ref = list_tasks(cfg)[0]
    ticket = Ticket.read(ref.path / "ticket.md")
    ticket.frontmatter["status"] = "done"
    ticket.write(ref.path / "ticket.md")

    result = runner.invoke(app, ["recurring"])
    assert result.exit_code == 0, result.output
    assert "No recurring tasks due." in result.output


def test_automatic_sweep_launches_select_recurring_conduct(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Automatic recurring launches select the recurring queue conduct layer
    so the agent announces-and-continues and ends owner decisions in
    `coga block` instead of hanging the queue on a conversational ask."""
    cfg = load_config(repo)
    seen: list[dict] = []

    def fake_launch(slug: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        seen.append(kwargs)
        ticket_path = repo / "tasks" / "recurring" / "weekly-check" / "ticket.md"
        finished = Ticket.read(ticket_path)
        finished.frontmatter["status"] = "done"
        finished.frontmatter.pop("step", None)
        finished.write(ticket_path)

    _allow_interactive_recurring(monkeypatch)
    _freeze_recurring_now(monkeypatch, datetime(2026, 4, 22, 10, 0, 0))
    _patch_recurring_command_launch(monkeypatch, repo, fake_launch)

    assert recurring_cmd.run_recurring_scan(cfg) == 0

    assert len(seen) == 1
    assert seen[0]["launch_context"] == "recurring"


def test_authorized_sweep_uses_the_internal_period_launch_seam(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An already-gated sweep never re-enters public recurring admission."""
    cfg = load_config(repo)
    launched: list[str] = []
    kwargs_seen: list[str] = []

    def fake_period_launch(slug: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        launched.append(slug)
        kwargs_seen.append(kwargs["launch_context"])
        ticket_path = repo / "tasks" / slug / "ticket.md"
        finished = Ticket.read(ticket_path)
        finished.frontmatter["status"] = "done"
        finished.frontmatter.pop("step", None)
        finished.write(ticket_path)

    _allow_interactive_recurring(monkeypatch)
    _freeze_recurring_now(monkeypatch, datetime(2026, 4, 22, 10, 0, 0))
    _patch_recurring_command_launch(monkeypatch, repo, fake_period_launch)
    monkeypatch.setattr(
        "coga.launch.launch",
        lambda *args, **kwargs: pytest.fail(
            "an authorized sweep must not call the public launch gate"
        ),
    )

    assert recurring_cmd.run_recurring_scan(cfg) == 0
    assert launched == ["recurring/weekly-check"]
    assert kwargs_seen == ["recurring"]


def test_interactive_sweep_launches_select_attended_conduct(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--interactive` is a human stepping through by hand — attended
    conduct, so the agent may ask and wait instead of blocking."""
    cfg = load_config(repo)
    seen: list[dict] = []

    def fake_launch(slug: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        seen.append(kwargs)
        ticket_path = repo / "tasks" / "recurring" / "weekly-check" / "ticket.md"
        finished = Ticket.read(ticket_path)
        finished.frontmatter["status"] = "done"
        finished.frontmatter.pop("step", None)
        finished.write(ticket_path)

    _allow_interactive_recurring(monkeypatch)
    _freeze_recurring_now(monkeypatch, datetime(2026, 4, 22, 10, 0, 0))
    _patch_recurring_command_launch(monkeypatch, repo, fake_launch)

    assert recurring_cmd.run_recurring_scan(cfg, interactive=True) == 0

    assert len(seen) == 1
    assert seen[0]["launch_context"] == "attended"


def test_named_recurring_launch_selects_recurring_conduct(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On-demand `coga recurring launch <name>` (and the `coga dream` alias)
    is an automatic launch too — same conduct as the sweep."""
    cfg = load_config(repo)
    seen: list[dict] = []

    fake_launch = _finishing_launch(repo, seen, lambda _slug, kwargs: kwargs)

    _allow_interactive_recurring(monkeypatch)
    _freeze_recurring_now(monkeypatch, datetime(2026, 4, 22, 10, 0, 0))
    monkeypatch.setattr("coga.launch.launch_recurring_period", fake_launch)

    assert recurring_cmd.run_recurring_named(cfg, "weekly-check") == 0

    assert len(seen) == 1
    assert seen[0]["launch_context"] == "recurring"


# --- coga promote-recurring: task → template authoring ------------------------


def _run_promote(
    repo: Path, args: list[str], *, git_enabled: bool = False,
) -> subprocess.CompletedProcess[str]:
    if not git_enabled:
        _write(repo / "coga.local.toml", 'user = "marc"\n[git]\nenabled = false\n')
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", "promote-recurring", *args],
        cwd=repo, capture_output=True, encoding="utf-8", timeout=30,
    )


def _write_task(company: Path, slug: str, text: str) -> None:
    """Write a task (`tasks/<slug>/ticket.md`), the shape `coga create`
    produces for a ticket."""
    _write(company / "tasks" / slug / "ticket.md", text)


def test_promote_moves_task_into_a_valid_recurring_template(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The move a human would otherwise hand-do: the ticket leaves `tasks/`,
    lands as `recurring/<slug>/ticket.md`, and loads as a template."""
    monkeypatch.chdir(repo)
    _write_task(
        repo,
        "deliverability-review",
        """
        ---
        title: Deliverability review
        status: active
        owner: marc
        created: 2026-04-22 10:00
        agent: claude
        contexts:
        - coga/period-task
        workflow: null
        ---

        ## Description

        Run the deliverability diagnostic suite.

        ## Context

        Uses the shared sending domain.

        <!-- coga:blackboard -->

        Scratch from the one-off run.
        """,
    )

    result = _run_promote(repo, ["deliverability-review", "--schedule", "0 9 * * 1"])

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (repo / "tasks" / "deliverability-review").exists()
    ticket_path = repo / "recurring" / "deliverability-review" / "ticket.md"
    template = Template.load(ticket_path.parent)
    assert template.schedule == "0 9 * * 1"
    assert template.frontmatter["title"] == "Deliverability review"
    assert template.frontmatter["owner"] == "marc"
    # A main-agent choice is a real preference, so promotion keeps it rather
    # than making every future period re-pick the configured default.
    assert template.frontmatter["agent"] == "claude"
    # Per-run state never reaches a template; the creator re-derives it.
    for dropped in ("status", "step", "created", "skills", "assignee", "human", "watchers"):
        assert dropped not in template.frontmatter
    # An empty/`null` passthrough is omitted rather than written as `null`.
    assert "workflow" not in template.frontmatter
    assert "script" not in template.frontmatter
    # `coga/period-task` is auto-attached per period; it is not template state.
    assert "contexts" not in template.frontmatter
    assert "Run the deliverability diagnostic suite." in template.body
    assert "Uses the shared sending domain." in template.body
    blackboard = read_blackboard(ticket_path, blackboard_required=False)
    assert "Scratch from the one-off run." not in blackboard
    assert "cross-run state" in blackboard


def test_promote_reports_the_move_and_what_it_dropped(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(repo)
    _write_task(
        repo,
        "weekly-audit",
        """
        ---
        title: Weekly audit
        status: active
        owner: marc
        skills:
        - infra/tests
        workflow:
          name: code/with-review
          steps:
          - name: implement
            skills:
            - code/implement
            assignee: agent
        step: 1 (implement)
        ---

        ## Description

        Audit the thing.

        <!-- coga:blackboard -->

        Notes.
        """,
    )

    result = _run_promote(repo, ["weekly-audit", "--schedule", "0 9 * * 1"])

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Promoted weekly-audit → recurring/weekly-audit" in (result.stdout + result.stderr)
    assert "infra/tests" in (result.stdout + result.stderr)
    assert "blackboard" in (result.stdout + result.stderr)
    template = Template.load(repo / "recurring" / "weekly-audit")
    # A frozen workflow snapshot collapses back to the name the creator freezes
    # per period.
    assert template.frontmatter["workflow"] == "code/with-review"
    assert "step" not in template.frontmatter


def test_promote_names_template_and_preserves_attachments(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A directory-form task promotes under an explicit name, siblings and all."""
    monkeypatch.chdir(repo)
    _write(
        repo / "tasks" / "old-slug" / "ticket.md",
        """
        ---
        title: Nightly drain
        status: active
        owner: marc
        ---

        ## Description

        Drain the queue.

        <!-- coga:blackboard -->
        """,
    )
    (repo / "tasks" / "old-slug" / "notes.txt").write_text("supporting material\n", encoding="utf-8", newline="\n")
    (repo / "tasks" / "old-slug" / ".state-snapshot.json").write_text("{}\n", encoding="utf-8", newline="\n")

    result = _run_promote(
        repo, ["old-slug", "--schedule", "0 3 * * *", "--name", "nightly-drain"]
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (repo / "tasks" / "old-slug").exists()
    dest = repo / "recurring" / "nightly-drain"
    assert (dest / "notes.txt").is_file()
    # A period task's create-time baseline is not template state.
    assert not (dest / ".state-snapshot.json").exists()
    assert "script" not in Template.load(dest).frontmatter


def test_promote_preserves_sibling_symlinks_without_reading_their_targets(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Promotion is a move: symlink siblings and nested links remain links
    rather than turning external target contents into committed attachments."""
    monkeypatch.chdir(repo)
    source = repo / "tasks" / "linked-task"
    _write(
        source / "ticket.md",
        """
        ---
        title: Linked task
        status: active
        owner: marc
        ---

        ## Description

        Keep the links as links.

        <!-- coga:blackboard -->
        """,
    )
    external_file = repo.parent / "outside.txt"
    external_file.write_text("outside the repository\n", encoding="utf-8", newline="\n")
    external_dir = repo.parent / "outside-dir"
    external_dir.mkdir()
    (external_dir / "payload.txt").write_text("also outside\n", encoding="utf-8", newline="\n")
    (source / "file-link").symlink_to(external_file)
    (source / "dir-link").symlink_to(external_dir, target_is_directory=True)
    attachments = source / "attachments"
    attachments.mkdir()
    (attachments / "nested-link").symlink_to(external_file)
    file_target = (source / "file-link").readlink()
    dir_target = (source / "dir-link").readlink()
    nested_target = (attachments / "nested-link").readlink()

    result = _run_promote(repo, ["linked-task", "--schedule", "0 3 * * *"])

    assert result.returncode == 0, result.stdout + result.stderr
    dest = repo / "recurring" / "linked-task"
    assert (dest / "file-link").is_symlink()
    assert (dest / "file-link").readlink() == file_target
    assert (dest / "dir-link").is_symlink()
    assert (dest / "dir-link").readlink() == dir_target
    assert (dest / "attachments" / "nested-link").is_symlink()
    assert (dest / "attachments" / "nested-link").readlink() == nested_target


def test_promote_refuses_a_missing_collapsed_workflow_before_deleting_source(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A terminal task can outlive its workflow definition. Promotion must
    catch that stale snapshot before replacing the recoverable source ticket."""
    monkeypatch.chdir(repo)
    _write_task(
        repo,
        "stale-workflow",
        """
        ---
        title: Stale workflow
        status: done
        owner: marc
        workflow:
          name: removed/weekly
          steps:
          - name: run
            skills: []
            assignee: agent
        ---

        ## Description

        This must still be launchable after promotion.

        <!-- coga:blackboard -->
        """,
    )

    result = _run_promote(repo, ["stale-workflow", "--schedule", "0 3 * * *"])

    assert result.returncode == 2
    assert "workflow 'removed/weekly'" in (result.stdout + result.stderr)
    assert (repo / "tasks" / "stale-workflow" / "ticket.md").is_file()
    assert not (repo / "recurring" / "stale-workflow").exists()


def test_promote_refuses_an_existing_template_and_leaves_the_task(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(repo)
    _write_task(
        repo,
        "weekly-check",
        """
        ---
        title: Weekly check
        status: active
        owner: marc
        ---

        ## Description

        Check.

        <!-- coga:blackboard -->
        """,
    )
    before = (repo / "recurring" / "weekly-check" / "ticket.md").read_text(encoding="utf-8")

    result = _run_promote(repo, ["weekly-check", "--schedule", "0 9 * * 1"])

    assert result.returncode == 2
    assert "already exists" in (result.stdout + result.stderr)
    assert (repo / "tasks" / "weekly-check" / "ticket.md").is_file()
    assert (repo / "recurring" / "weekly-check" / "ticket.md").read_text(encoding="utf-8") == before


@pytest.mark.parametrize(
    "schedule",
    [
        pytest.param("every monday", id="malformed"),
        pytest.param("* * * * * *", id="six-fields"),
        pytest.param("@daily", id="alias"),
    ],
)
def test_promote_validates_the_cron_before_moving_anything(
    schedule: str,
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bad schedule fails up front — the source ticket is untouched and no
    half-built template is left behind."""
    monkeypatch.chdir(repo)
    _write_task(
        repo,
        "bad-cron",
        """
        ---
        title: Bad cron
        status: active
        owner: marc
        ---

        ## Description

        Nope.

        <!-- coga:blackboard -->
        """,
    )

    result = _run_promote(repo, ["bad-cron", "--schedule", schedule])

    assert result.returncode == 2
    assert "not a valid cron expression" in (result.stdout + result.stderr)
    if schedule in {"* * * * * *", "@daily"}:
        assert "exactly 5 fields" in (result.stdout + result.stderr)
    assert (repo / "tasks" / "bad-cron" / "ticket.md").is_file()
    assert not (repo / "recurring" / "bad-cron").exists()


@pytest.mark.parametrize(
    ("status", "step"), [("blocked", ""), ("active", "step: 2 (review)")]
)
def test_promote_refuses_a_live_run(
    repo: Path, monkeypatch: pytest.MonkeyPatch, status: str, step: str
) -> None:
    """A `blocked` task, or an `active` one past its first step, carries step
    or blocker state a template cannot hold; land the run first rather than
    silently dropping the handoff."""
    monkeypatch.chdir(repo)
    _write_task(
        repo,
        "mid-flight",
        f"""
        ---
        title: Mid flight
        status: {status}
        owner: marc
        {step}
        ---

        ## Description

        Running.

        <!-- coga:blackboard -->
        """,
    )

    result = _run_promote(repo, ["mid-flight", "--schedule", "0 9 * * 1"])

    assert result.returncode == 2
    assert f"is {status!r}" in (result.stdout + result.stderr)
    assert "cannot hold a live" in (result.stdout + result.stderr)
    assert (repo / "tasks" / "mid-flight" / "ticket.md").is_file()
    assert not (repo / "recurring" / "mid-flight").exists()


def test_promoted_template_creates_a_real_period_task(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end: the promoted template fires like any other, creating
    `tasks/recurring/<name>/` with the body and roles it carried."""
    monkeypatch.chdir(repo)
    _write_task(
        repo,
        "monthly-report",
        """
        ---
        title: Monthly report
        status: active
        owner: marc
        ---

        ## Description

        Write the monthly report.

        <!-- coga:blackboard -->
        """,
    )
    result = _run_promote(repo, ["monthly-report", "--schedule", "0 9 1 * *"])
    assert result.returncode == 0, result.stdout + result.stderr

    cfg = load_config(repo)
    outcome = create_named(cfg, "monthly-report", now=datetime(2026, 4, 1, 10, 0, 0))

    assert outcome.created is True
    ticket = Ticket.read(outcome.ref.path / "ticket.md")
    assert outcome.ref.id_slug == "recurring/monthly-report"
    assert ticket.frontmatter["title"] == "Monthly report"
    assert ticket.frontmatter["status"] == "active"
    assert ticket.frontmatter["agent"] == "claude"
    assert "coga/period-task" in ticket.contexts
    assert "Write the monthly report." in ticket.body
    assert (
        read_serviced_period(repo / "recurring" / "monthly-report" / "ticket.md")
        == "2026-04"
    )


@pytest.mark.parametrize(
    ("failed_operation", "keeps_destination"),
    [("validate", False), ("copy", False), ("cleanup", True), ("delete", True)],
)
def test_promote_keeps_source_and_reports_partial_failures(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
    failed_operation: str, keeps_destination: bool,
) -> None:
    promotion = import_module(
        "coga.resources.templates.coga.bootstrap.recurring-promote.promotion"
    )
    source = repo / "tasks" / "sample-promotion"
    _write(
        source / "ticket.md",
        "---\ntitle: Sample promotion\nstatus: active\n---\n",
    )
    _write(source / "attachment", "supporting material")
    cfg = load_config(repo)
    ref = TaskRef("sample-promotion", source)

    def fail(*args, **kwargs):
        raise OSError("simulated promotion failure")

    if failed_operation in ("validate", "cleanup"):
        monkeypatch.setattr(promotion.Template, "load", fail)
    if failed_operation == "copy":
        monkeypatch.setattr(promotion.shutil, "copy2", fail)
    if failed_operation == "cleanup":
        monkeypatch.setattr(promotion.shutil, "rmtree", fail)
    if failed_operation == "delete":
        monkeypatch.setattr(promotion, "run_delete_task", fail)

    error = promotion.RetainedPromotionError if keeps_destination else OSError
    with pytest.raises(error, match="simulated promotion failure") as caught:
        promotion.promote_task(cfg, ref, schedule="0 9 * * 1")

    dest = repo / "recurring" / "sample-promotion"
    assert (source / "ticket.md").is_file()
    assert dest.exists() is keeps_destination
    if keeps_destination:
        assert str(dest) in str(caught.value)
        assert str(source) in str(caught.value)
    log = log_path(cfg)
    assert not log.exists() or "promoted to recurring template" not in log.read_text(
        encoding="utf-8"
    )


@pytest.mark.parametrize("extra", [None, "ignored"])
def test_promote_moves_the_whole_ticket_locally(git_repo, extra: str | None) -> None:
    """One publication carries the source deletion, template and audit. A
    gitignored attachment is copied locally but never required to publish."""
    source = git_repo.coga_os / "tasks" / "sample-promotion"
    _write(
        source / "ticket.md",
        """
        ---
        title: Sample promotion
        status: active
        ---

        ## Description

        Promote this task.

        <!-- coga:blackboard -->
        """,
    )
    _write(source / "attachment", "supporting material")
    _write(git_repo.coga_os / "log.md", "")
    if extra == "ignored":
        gitignore = git_repo.root / ".gitignore"
        with gitignore.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write("__pycache__/\n")
        git_repo.git("add", ".gitignore")
    git_repo.git("add", "coga/tasks", "coga/log.md")
    git_repo.git("commit", "-m", "Seed task")
    git_repo.git("push", "origin", "main")
    if extra == "ignored":
        _write(source / "__pycache__" / "helper.cpython-311.pyc", "bytecode")

    result = _run_promote(
        git_repo.coga_os, ["sample-promotion", "--schedule", "0 9 * * 1"],
        git_enabled=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    published = "coga/recurring/sample-promotion"
    original = "coga/tasks/sample-promotion/ticket.md"
    dest = git_repo.root / published
    log = git_repo.git("show", "main:coga/log.md", cwd=git_repo.origin)
    assert not source.exists()
    assert (dest / "attachment").is_file()
    # The session publish pushes the source removal and its retired log; the
    # template under `recurring/` is not session state and stays local.
    assert not git_repo.origin_tracks(original)
    assert not git_repo.origin_tracks(f"{published}/ticket.md")
    assert "promoted to recurring template" not in log
    # Recorded before the source is deleted, so the line retires with the
    # ticket's own log; the shared log never sees it.
    assert "promoted to recurring template" in retired_log_text(git_repo.coga_os, "sample-promotion")
    assert "promoted to recurring template" not in shared_log_text(git_repo.coga_os)
    assert git_repo.origin_tracks("coga/log/retired/sample-promotion.log")
    if extra == "ignored":
        assert (dest / "__pycache__" / "helper.cpython-311.pyc").is_file()


def test_promote_preserves_local_symlink_attachments(git_repo) -> None:
    """Guarded publication refuses symlinks, so a Git-enabled promotion
    refuses them up front and leaves the task untouched."""
    source = git_repo.coga_os / "tasks" / "sample-promotion"
    _write(
        source / "ticket.md",
        """
        ---
        title: Sample promotion
        status: active
        ---

        ## Description

        Promote this task.

        <!-- coga:blackboard -->
        """,
    )
    _write(source / "attachment", "supporting material")
    _write(git_repo.coga_os / "log.md", "")
    git_repo.git("add", "coga/tasks", "coga/log.md")
    git_repo.git("commit", "-m", "Seed task")
    git_repo.git("push", "origin", "main")
    (source / "local-link").symlink_to("attachment")
    head = git_repo.git("rev-parse", "main", cwd=git_repo.origin)

    result = _run_promote(
        git_repo.coga_os, ["sample-promotion", "--schedule", "0 9 * * 1"],
        git_enabled=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert not source.exists()
    dest = git_repo.coga_os / "recurring" / "sample-promotion"
    assert (dest / "local-link").is_symlink()
    assert (dest / "local-link").read_text() == "supporting material"
    assert git_repo.git("rev-parse", "main", cwd=git_repo.origin) != head
    assert not git_repo.origin_tracks("coga/tasks/sample-promotion/ticket.md")
    assert not git_repo.origin_tracks("coga/recurring/sample-promotion/ticket.md")


def test_promote_names_a_shadowed_bundled_definition(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A name taken only by a bundled job names that definition rather than
    claiming a local directory exists."""
    monkeypatch.chdir(repo)
    _write(
        repo / "tasks" / "dream-notes" / "ticket.md",
        """
        ---
        title: Dream notes
        status: active
        ---

        ## Description

        Notes.

        <!-- coga:blackboard -->
        """,
    )

    result = _run_promote(repo, ["dream-notes", "--name", "dream", "--schedule", "0 9 * * 1"])

    assert result.returncode == 2, result.stdout + result.stderr
    assert "already used by the definition at" in result.stderr
    assert "already exists" not in result.stderr
    assert (repo / "tasks" / "dream-notes" / "ticket.md").is_file()
    assert not (repo / "recurring" / "dream").exists()


# --- the serviced period lives in the template's `## Recurring` ----------------


@pytest.mark.parametrize(
    "rewritten",
    ["### Run State\n\ncursor: 9\n", "## Recurring\n\nserviced_period: 2020-W01\n",
     "## Recurring\n\nserviced_period: 2026-W17\nspurious: added\n"],
    ids=["section-erased", "period-rewritten", "other-section-content-rewritten"],
)
def test_run_that_rewrites_recurring_section_is_restored_with_a_note(
    repo: Path, monkeypatch: pytest.MonkeyPatch, rewritten: str
) -> None:
    """`## Recurring` is sweep-owned. A run that rewrites the template
    blackboard and drops or changes it gets it restored after the launch, and
    the outcome line says so; the period stays serviced."""
    cfg = load_config(repo)
    template_ticket = repo / "recurring" / "weekly-check" / "ticket.md"

    def rewriting_launch(slug: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        assert read_serviced_period(template_ticket) == "2026-W17"
        _seed_template_blackboard(repo, "weekly-check", rewritten)
        _finish_period_task(repo, slug)

    monkeypatch.chdir(repo)
    _allow_interactive_recurring(monkeypatch)
    _freeze_recurring_now(monkeypatch, datetime(2026, 4, 22, 10, 0, 0))
    _patch_recurring_command_launch(monkeypatch, repo, rewriting_launch)

    assert recurring_cmd.run_recurring_scan(cfg) == 0

    assert read_serviced_period(template_ticket) == "2026-W17"
    text = template_ticket.read_text(encoding="utf-8")
    assert text.count("## Recurring") == 1
    assert "spurious:" not in text
    if "cursor" in rewritten:
        assert "cursor: 9" in text  # the run's own state is kept
    [line] = _sweep_lines(cfg, "weekly-check")[-1:]
    assert "run 2026-W17 ok (recurring state rewritten by run; restored)" in line

    again = scan_due(cfg, now=datetime(2026, 4, 22, 11, 0, 0))
    assert again.tasks[0].created is False
    assert again.due == []


def test_repeated_scans_in_one_period_service_it_once(repo: Path) -> None:
    """Three `coga recurring` invocations inside one period, one run."""
    _write_recurring(
        repo,
        "daily-report",
        """
        ---
        schedule: "0 9 * * *"
        title: "Daily report"
        owner: marc
        ---

        ## Description

        Post the report.
        """,
    )
    cfg = load_config(repo)
    created = 0
    removed = 0
    for hour in (10, 11, 12):
        scan = scan_due(cfg, now=datetime(2026, 4, 22, hour, 0, 0))
        removed += len(scan.removed_runs)
        if scan.tasks[0].created:
            created += 1
            _finish_period_task(repo, "recurring/daily-report")

    assert created == 1
    assert removed == 1  # the leftover is deleted once, then nothing
    assert read_serviced_period(
        repo / "recurring" / "daily-report" / "ticket.md"
    ) == "2026-04-22"


def test_create_failure_keeps_template_state_and_retries_next_sweep(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A creation failure deletes the partial run and leaves the template's
    blackboard — `state_keys` cursor included — exactly as it was, so the next
    sweep services the period with the cursor intact."""
    _seed_agent_workflow(repo)
    _write_recurring_agent(
        repo, "weekly-check", schedule="0 9 * * 1", title="Weekly check",
        extra="state_keys:\n- cursor",
    )
    _seed_template_blackboard(repo, "weekly-check", "cursor: 41\n")
    template_ticket = repo / "recurring" / "weekly-check" / "ticket.md"
    before = template_ticket.read_bytes()
    cfg = load_config(repo)

    def reject(cfg, ref, *, action):  # type: ignore[no-untyped-def]
        raise TaskValidationError(
            [Issue(kind="broken-ref", task=ref.id_slug, message="bad", severity="error")],
            action=action,
        )

    with monkeypatch.context() as patched:
        patched.setattr("coga.validate.assert_task_valid", reject)
        failed = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert [name for name, _ in failed.errors] == ["weekly-check"]
    assert not (repo / "tasks" / "recurring" / "weekly-check").exists()
    assert template_ticket.read_bytes() == before

    retry = scan_due(cfg, now=datetime(2026, 4, 22, 10, 5, 0))
    assert retry.errors == []
    [run] = retry.tasks
    assert run.created is True and run in retry.due
    assert read_serviced_period(template_ticket) == "2026-W17"
    assert "cursor: 41" in template_ticket.read_text(encoding="utf-8")
    snapshot = (run.ref.path / ".state-snapshot.json").read_text(encoding="utf-8")
    assert '"cursor": "41"' in snapshot


def test_sweep_writes_exactly_one_outcome_line_per_considered_template(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Created-and-finished, created-and-blocked, open run, serviced, template
    error and agent refusal: each template the sweep considered gets one
    `run <period> ok|failed|skipped` line; a serviced one gets none."""
    _seed_agent_workflow(repo)
    for name in ("b-blocks", "c-open", "d-serviced"):
        _write_recurring_agent(repo, name, schedule="0 9 * * 1", title=name)
    _write(repo / "recurring" / "e-broken" / "ticket.md", "no frontmatter\n")
    cfg = load_config(repo)
    now = datetime(2026, 4, 22, 10, 0, 0)
    create_named(cfg, "c-open", now=now)  # an open run from before
    _seed_serviced_period(repo, "d-serviced", "2026-W17")
    names = ("weekly-check", "b-blocks", "c-open", "d-serviced", "e-broken")
    before = {name: len(_sweep_lines(cfg, name)) for name in names}

    def launch(slug: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        if slug == "recurring/weekly-check":
            _finish_period_task(repo, slug)

    monkeypatch.chdir(repo)
    _allow_interactive_recurring(monkeypatch)
    _freeze_recurring_now(monkeypatch, now)
    _patch_recurring_command_launch(monkeypatch, repo, launch)
    monkeypatch.setattr(recurring_cmd, "notify", lambda *a, **k: None)

    assert recurring_cmd.run_recurring_scan(cfg) == 2

    def new_lines(name: str) -> list[str]:
        lines = _sweep_lines(cfg, name)[before[name]:]
        return [line for line in lines if "] run " in line]

    expected = {
        "weekly-check": "run 2026-W17 ok",
        "b-blocks": "run 2026-W17 failed (the runner blocked it: agent session ended",
        "c-open": "run 2026-W17 skipped (open run (active))",
        "e-broken": "run - failed (",
    }
    for name, text in expected.items():
        [line] = new_lines(name)
        assert "[system:recurring]" in line and text in line, (name, line)
    assert new_lines("d-serviced") == []
    # Outcome lines go only to the shared log, never to a run's own log.
    for name in names:
        assert "] run " not in ticket_log_text(repo / "tasks" / "recurring" / name)


def test_headless_sweep_writes_a_skipped_line_for_an_agent_refusal(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = load_config(repo)
    monkeypatch.chdir(repo)
    monkeypatch.setattr(
        "coga.recurring_runner.interactive_stdio_has_tty", lambda: False
    )
    monkeypatch.setattr(recurring_cmd, "notify", lambda *a, **k: None)

    assert recurring_cmd.run_recurring_scan(cfg) == 2

    [line] = _sweep_lines(cfg, "weekly-check")
    assert re.search(r"\[system:recurring\] run \d{4}-W\d{2} skipped \(.*TTY", line)
    assert list_tasks(cfg) == []


def _write_malformed_serviced_period(repo: Path, name: str = "weekly-check") -> None:
    _seed_template_blackboard(repo, name, "## Recurring\n\nserviced_period: none\n")


def test_scan_due_reports_malformed_period_and_continues(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_recurring(
        repo,
        "daily-check",
        """
        ---
        schedule: "0 9 * * *"
        title: "Daily check"
        owner: marc
        ---

        ## Description

        Run the daily check.
        """,
    )
    _write_malformed_serviced_period(repo)
    cfg = load_config(repo)

    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))

    assert [task.template for task in scan.tasks] == ["daily-check"]
    assert len(scan.errors) == 1
    assert scan.errors[0][0] == "weekly-check"
    assert "invalid serviced_period 'none'" in scan.errors[0][1]
    assert "recurring/weekly-check" in scan.errors[0][1]
    assert "skipping weekly-check" in capsys.readouterr().err
    assert not (repo / "tasks" / "recurring" / "weekly-check").exists()


def test_scan_due_reports_a_recurring_section_without_a_period(repo: Path) -> None:
    _seed_template_blackboard(repo, "weekly-check", "## Recurring\n\nnote: hi\n")
    scan = scan_due(load_config(repo), now=datetime(2026, 4, 22, 10, 0, 0))
    assert scan.tasks == []
    [(name, message)] = scan.errors
    assert name == "weekly-check"
    assert "has no `serviced_period:` value" in message


def test_recurring_views_render_malformed_period_as_error(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_malformed_serviced_period(repo)
    cfg = load_config(repo)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("COLUMNS", "240")

    statuses = list_templates(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert len(statuses) == 1
    assert statuses[0].error is not None
    assert "invalid serviced_period 'none'" in statuses[0].error

    # `recurring list` keeps the error row; `status` names the template and
    # its diagnostic under its one-line summary instead of a healthy count.
    for argv, expected in (
        (["recurring", "list"], "error: invalid serviced_period 'none'"),
        (["status"], "error: weekly-check — invalid serviced_period 'none'"),
    ):
        result = report_cli(argv)
        assert result.exit_code == 0, result.output
        assert expected in result.output
        assert "ran this period" not in result.output
    assert "1 template · 0 due · 1 error" in result.output


# --- unmigrated serviced-period ledgers ----------------------------------------


def test_scan_due_refuses_a_template_with_an_unmigrated_ledger(repo: Path) -> None:
    """A template with legacy ledger lines and no `## Recurring` is an error
    naming the migration command — never "never serviced", so it cannot rerun
    a period the ledger says already ran."""
    cfg = load_config(repo)
    _append_legacy(cfg, "recurring/weekly-check", _legacy_ledger_line("weekly-check", "2026-W17"))

    scan = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))

    assert scan.tasks == []
    [(name, message)] = scan.errors
    assert name == "weekly-check"
    assert recurring_module.MIGRATION_HINT in message
    assert list_tasks(cfg) == []
    [status] = list_templates(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert status.error is not None
    assert recurring_module.MIGRATION_HINT in status.error

    # Once migrated, the ledger lines no longer matter.
    _seed_serviced_period(repo, "weekly-check", "2026-W17")
    migrated = scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))
    assert migrated.errors == []
    assert migrated.due == []


def test_sweep_with_an_unmigrated_ledger_fails_that_template_and_continues(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_agent_workflow(repo)
    _write_recurring_agent(repo, "z-check", schedule="0 9 * * 1", title="z")
    cfg = load_config(repo)
    _append_legacy(cfg, "recurring/weekly-check", _legacy_ledger_line("weekly-check", "2026-W16", verb="reused"))
    launched: list[str] = []
    monkeypatch.chdir(repo)
    _allow_interactive_recurring(monkeypatch)
    _freeze_recurring_now(monkeypatch, datetime(2026, 4, 22, 10, 0, 0))
    _patch_recurring_command_launch(monkeypatch, repo, _finishing_launch(repo, launched))
    monkeypatch.setattr(recurring_cmd, "notify", lambda *a, **k: None)

    assert recurring_cmd.run_recurring_scan(cfg) == 2

    assert launched == ["recurring/z-check"]
    line = _sweep_lines(cfg, "weekly-check")[-1]
    assert "run 2026-W17 failed (" in line
    assert "still holds serviced-period ledger records" in line


def test_named_launch_with_an_unmigrated_ledger_is_refused(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = load_config(repo)
    _append_legacy(cfg, "recurring/weekly-check", _legacy_ledger_line("weekly-check", "2026-W17"))
    launched: list[str] = []
    _allow_interactive_recurring(monkeypatch)
    _patch_recurring_command_launch(monkeypatch, repo, _finishing_launch(repo, launched))
    monkeypatch.setattr(recurring_cmd, "run_autofix", lambda *a, **k: None)

    assert recurring_cmd.run_recurring_named(cfg, "weekly-check") == 2

    assert launched == []
    assert list_tasks(cfg) == []
    assert recurring_module.MIGRATION_HINT in capsys.readouterr().err
    assert "failed (" in _sweep_lines(cfg, "weekly-check")[-1]


def test_creation_log_line_is_not_mistaken_for_a_legacy_ledger(repo: Path) -> None:
    """The run's own `created (status=active)` line must not trip the guard."""
    cfg = load_config(repo)
    now = datetime(2026, 4, 22, 10, 0, 0)
    first = scan_due(cfg, now=now)
    assert any(
        "created" in line for line in task_log_lines(cfg, "recurring/weekly-check")
    )
    template_ticket = repo / "recurring" / "weekly-check" / "ticket.md"
    # Remove the section: with no ledger lines the template is never-serviced.
    _seed_template_blackboard(repo, "weekly-check", "")
    shutil.rmtree(first.tasks[0].ref.path)
    again = scan_due(cfg, now=now)
    assert again.errors == []
    assert again.tasks[0].created is True
    assert read_serviced_period(template_ticket) == "2026-W17"


def test_list_templates_walks_the_task_tree_once(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Per-template lookups share one read-only walk instead of one each."""
    _write_recurring_agent(
        repo, "daily-check", schedule="0 9 * * *", title="Daily check"
    )
    cfg = load_config(repo)
    calls: list[int] = []
    real = recurring_module.list_tasks

    def counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(recurring_module, "list_tasks", counting)

    statuses = list_templates(cfg, now=datetime(2026, 4, 22, 10, 0, 0))

    assert len(statuses) >= 2
    assert len(calls) == 1


def test_scan_due_compares_serviced_periods_after_schedule_change(repo: Path) -> None:
    """An early ISO week must not sort after a later calendar month."""
    _write_recurring(
        repo,
        "weekly-check",
        """
        ---
        schedule: "0 9 1 * *"
        title: "Monthly check"
        owner: marc
        ---

        ## Description

        Run the monthly check.
        """,
    )
    _seed_serviced_period(repo, "weekly-check", "2026-W01")

    scan = scan_due(
        load_config(repo), now=datetime(2026, 12, 2, 10, 0, 0)
    )

    assert scan.errors == []
    assert len(scan.tasks) == 1
    assert scan.tasks[0].created is True


def test_scan_does_not_silently_add_a_fence_to_a_fenceless_template(
    repo: Path,
) -> None:
    from coga.validate import run as validate_run

    template_ticket = repo / "recurring" / "weekly-check" / "ticket.md"
    _strip_fence(template_ticket)
    assert "coga:blackboard" not in template_ticket.read_text(encoding="utf-8")
    cfg = load_config(repo)
    kinds = lambda: {i.kind for i in validate_run(load_config(repo)).issues}
    assert "recurring-template-fence" in kinds()

    scan_due(cfg, now=datetime(2026, 4, 22, 10, 0, 0))

    assert "recurring-template-fence" in kinds()


def _seed_fenceless_agent_templates(git_repo, names: tuple[str, ...]) -> Config:
    """Commit and push agent templates written without a blackboard fence."""
    coga_os = git_repo.coga_os
    _seed_period_task_context(coga_os)
    _seed_agent_workflow(coga_os)
    for name in names:
        _write_recurring_agent(coga_os, name, schedule="0 9 * * 1", title=name)
        _strip_fence(coga_os / "recurring" / name / "ticket.md")
    _seed_global_log(git_repo)
    git_repo.git("add", "coga")
    git_repo.git("commit", "-m", "seed recurring templates")
    git_repo.git("push", "origin", "main")
    return load_config(coga_os)


def test_sweep_refuses_a_template_committed_without_a_fence(
    git_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fenceless template cannot hold `## Recurring` state: a template error
    every sweep (exit 2), no run created, and no fence added on its behalf."""
    cfg = _seed_fenceless_agent_templates(git_repo, ("fenceless",))
    template = git_repo.coga_os / "recurring" / "fenceless" / "ticket.md"
    before = template.read_bytes()
    _allow_interactive_recurring(monkeypatch)
    _freeze_recurring_now(monkeypatch, datetime(2026, 4, 22, 10, 0, 0))
    launched: list[str] = []
    _patch_recurring_command_launch(
        monkeypatch, git_repo.coga_os, _finishing_launch(git_repo.coga_os, launched)
    )
    monkeypatch.setattr(recurring_cmd, "run_autofix", lambda *a, **k: None)

    code = recurring_cmd.run_recurring_scan(cfg)

    assert code == 2
    assert launched == []
    assert not (git_repo.coga_os / "tasks" / "recurring" / "fenceless").exists()
    assert template.read_bytes() == before
    log = shared_log_text(git_repo.coga_os)
    assert "[recurring/fenceless] [system:recurring] run 2026-W17 failed (" in log
    assert "exactly one blackboard fence" in log


def _seed_recipe_template_on_control(git_repo, name: str = "z-script-check") -> None:
    """Commit and push a recipe-backed template that is due every minute.

    The temp-worktree run is a real subprocess whose clock this process cannot
    freeze, so the schedule fires whatever the wall time is and the assertions
    read the outcome lines rather than a fixed period key.
    """
    coga_os = git_repo.coga_os
    # Gitignored, so the temp worktree only has it because the run copies it —
    # without that copy `load_config` raises on the missing `user` before the
    # inner scan starts.
    (coga_os / "coga.local.toml").write_text(
        'user = "marc"\n[notification.slack]\nenabled = false\n',
        encoding="utf-8", newline="\n",
    )
    _seed_period_task_context(coga_os)
    _write_recurring(
        coga_os,
        name,
        f"""
        ---
        schedule: "* * * * *"
        title: "Script check"
        owner: marc
        ---

        ## Description

        Run {name}.

        <!-- coga:blackboard -->
        """,
    )
    # The deterministic half completes its own step, exactly as the shipped
    # recipe templates do — otherwise the launch stops at the agent phase and
    # the run is not a clean end-to-end sweep to assert on.
    _write_recurring_script(
        coga_os,
        name,
        """
        import os
        import subprocess
        import sys

        sys.exit(
            subprocess.run(
                [sys.executable, "-m", "coga.cli", "bump",
                 os.environ["COGA_TASK_SLUG"]],
                check=False,
            ).returncode
        )
        """,
    )
    _seed_global_log(git_repo)
    git_repo.git("add", "-A")
    git_repo.git("commit", "-m", "seed recipe template")
    git_repo.git("push", "origin", "main")


def _checkout_state(git_repo) -> tuple[str, str, str, str]:
    """Project state the temporary sweep must not change or lose."""
    return (
        git_repo.git("rev-parse", "HEAD"),
        git_repo.git("rev-parse", "--abbrev-ref", "HEAD"),
        git_repo.git("status", "--porcelain", "--untracked-files=all"),
        git_repo.git("stash", "list"),
    )


def test_sweep_launches_every_crlf_recipe_template_and_leaves_nothing_staged(
    git_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Runs copied from CRLF `ticket.py` templates publish as `git add` would.

    Under `core.autocrlf=input` a template's working `ticket.py` can be CRLF
    while its blob is LF. Every run must still launch its recipe, be
    published and removed, and leave nothing staged. Nothing is stubbed but
    the autofix analyst.
    """
    git_repo.git("config", "core.autocrlf", "input")
    names = ("a-script-check", "b-script-check")
    for name in names:
        _seed_recipe_template_on_control(git_repo, name)
        script = git_repo.coga_os / "recurring" / name / "ticket.py"
        script.write_bytes(script.read_bytes().replace(b"\n", b"\r\n"))
    git_repo.git("add", "-A")  # refresh stat info; the content is unchanged
    assert git_repo.git("status", "--porcelain") == ""
    records: list[recurring_cmd.RunRecord] = []
    monkeypatch.setattr(
        recurring_cmd, "run_autofix", lambda cfg, record, **kw: records.append(record)
    )

    cfg = load_config(git_repo.coga_os)
    assert recurring_cmd.run_recurring_scan(cfg) == 0

    assert [(o.slug, o.result, o.exit_code) for o in records[0].outcomes] == [
        (f"recurring/{name}", "completed", None) for name in names
    ]
    assert git_repo.git("diff", "--cached", "--name-only") == ""
    for name in names:
        # Finished: `git/recurring-exit` published the removal, then deleted
        # the run; the runner published the template's serviced period.
        assert not (git_repo.coga_os / "tasks" / "recurring" / name).exists()
        assert not git_repo.origin_tracks(f"coga/tasks/recurring/{name}/ticket.md")
        assert _control_serviced_period(git_repo, name) is not None
        [line] = [
            l for l in _sweep_lines(cfg, name) if "] run " in l
        ]
        assert " ok" in line


def test_sweep_records_why_a_child_launch_bailed_before_its_recipe(
    git_repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pre-recipe launch refusal names its reason in the run record.

    The refusal leaves the period blackboard blank, so without its message
    the record shows only an exit code.
    """
    from coga import launch as launch_module

    _seed_recipe_template_on_control(git_repo)
    reason = "Cannot launch recurring/z-script-check: test refusal."

    def refuse(task: str, *args, **kwargs) -> bool:  # type: ignore[no-untyped-def]
        launch_module._bail(reason)
        return True

    monkeypatch.setattr(
        launch_module, "launch_recurring_period", refuse
    )
    records: list[recurring_cmd.RunRecord] = []
    monkeypatch.setattr(
        recurring_cmd, "run_autofix", lambda cfg, record, **kw: records.append(record)
    )

    cfg = load_config(git_repo.coga_os)
    assert recurring_cmd.run_recurring_scan(cfg) == 2

    [outcome] = records[0].outcomes
    # The run is left open, so the runner blocks it with the refusal as reason.
    assert (outcome.result, outcome.exit_code) == ("unfinished", 2)
    assert outcome.detail.startswith("the runner blocked it: ")
    assert outcome.detail.endswith(reason)
    assert reason in records[0].render()
    ticket = git_repo.coga_os / "tasks" / "recurring" / "z-script-check" / "ticket.md"
    assert Ticket.read(ticket).status == "blocked"
    assert reason in ticket.read_text(encoding="utf-8")


# --- the approved delegated-workflow bound ------------------------------------
#
# A delegated period represents *one bootstrap agent job*: the runner launches
# the frozen target and completes the whole period on that target's done signal,
# without advancing the period workflow. So its workflow must promise nothing
# more — exactly one step, explicitly `assignee: agent`, no completion gate.


def _write_delegated_shape_workflow(company: Path, steps: list[str]) -> None:
    """Write a one-off workflow whose steps are given as raw YAML lines."""
    lines = "\n".join(f"  {line}" for line in steps)
    sections = "".join(
        f"\n## {line.split(': ', 1)[1]}\n\nDo it.\n"
        for line in steps
        if line.startswith("- name: ")
    )
    (company / "workflows").mkdir(parents=True, exist_ok=True)
    (company / "workflows" / "delegated-shape.md").write_text(
        "---\nname: delegated-shape\n"
        "description: A candidate workflow for a delegated period.\n"
        f"steps:\n{lines}\n---\n{sections}",
        encoding="utf-8", newline="\n",
    )


@pytest.mark.parametrize(
    ("steps", "reason"),
    [
        pytest.param(
            ["- name: execute", "  assignee: other-agent"],
            "assignee='other-agent'",
            id="peer-step",
        ),
        pytest.param(
            ["- name: execute", "  assignee: owner"],
            "assignee='owner'",
            id="owner-step",
        ),
        pytest.param(["- name: execute"], "assignee=omitted", id="omitted-role"),
        pytest.param(
            [
                "- name: execute",
                "  assignee: agent",
                "- name: approve",
                "  assignee: owner",
            ],
            "has 2 steps",
            id="later-owner-gate",
        ),
        pytest.param(
            [
                "- name: execute",
                "  assignee: agent",
                "- name: again",
                "  assignee: agent",
            ],
            "has 2 steps",
            id="extra-agent-step",
        ),
        pytest.param(
            ["- name: execute", "  assignee: agent", "  requires: pr"],
            "requires='pr'",
            id="completion-gate",
        ),
    ],
)
def test_delegated_template_refuses_an_unbounded_workflow_before_creation(
    repo: Path, steps: list[str], reason: str
) -> None:
    """A refusal must leave no period task on disk to roll back."""
    _write_delegated_shape_workflow(repo, steps)
    _write_delegating_template(repo, "delegate-check")
    template_path = repo / "recurring" / "delegate-check" / "ticket.md"
    template_path.write_text(
        template_path.read_text(encoding="utf-8").replace(
            "delegate: bootstrap/resolve-conflicts",
            "delegate: bootstrap/resolve-conflicts\nworkflow: delegated-shape",
        ),
        encoding="utf-8", newline="\n",
    )

    cfg = load_config(repo)
    with pytest.raises(RecurringError) as excinfo:
        create_named(cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0))
    assert reason in str(excinfo.value)
    assert "exactly one step" in str(excinfo.value)
    assert not any(
        ref.id_slug == "recurring/delegate-check" for ref in list_tasks(cfg)
    )


def test_delegated_template_accepts_a_custom_one_step_agent_workflow(
    repo: Path,
) -> None:
    """The bound is a shape, not a name — `direct/body` is just the default."""
    _write_delegated_shape_workflow(
        repo, ["- name: sweep", "  assignee: agent"]
    )
    _write_delegating_template(repo, "delegate-check")
    template_path = repo / "recurring" / "delegate-check" / "ticket.md"
    template_path.write_text(
        template_path.read_text(encoding="utf-8").replace(
            "delegate: bootstrap/resolve-conflicts",
            "delegate: bootstrap/resolve-conflicts\nworkflow: delegated-shape",
        ),
        encoding="utf-8", newline="\n",
    )

    cfg = load_config(repo)
    outcome = create_named(cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0))

    assert outcome.created is True
    ticket = Ticket.read(outcome.ref.ticket_path)
    assert ticket.workflow["name"] == "delegated-shape"
    assert ticket.step == "1 (sweep)"


def test_delegated_period_refuses_an_edited_snapshot_before_dispatch(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A snapshot edited after materialization is caught before any spawn."""
    _write_delegating_template(repo, "delegate-check")
    cfg = load_config(repo)
    outcome = create_named(cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0))
    ticket = Ticket.read(outcome.ref.ticket_path)
    assert isinstance(ticket.workflow, dict)
    # Slip in a later owner gate the whole-period completion would skip.
    ticket.workflow["steps"].append({"name": "approve", "assignee": "owner"})
    ticket.write(outcome.ref.ticket_path)

    launched: list[str] = []
    monkeypatch.setattr(
        "coga.launch.launch_with_before_spawn",
        lambda *a, **k: LaunchResult(launched.append("spawned") or "done"),
    )

    result = recurring_cmd._run_delegated_task(cfg, outcome.ref)

    assert (result.exit_code, result.kind) == (2, "refused")
    assert launched == [], "no target may be spawned by a refused period"
    # Untouched: no advance, no completion.
    after = Ticket.read(outcome.ref.ticket_path)
    assert after.status == "active"
    assert after.step == "1 (execute)"


def test_validate_reports_an_unbounded_delegated_period(repo: Path) -> None:
    """The same violation is visible in a sweep, not only at dispatch."""
    from coga.validate import run as validate_run

    _write_delegating_template(repo, "delegate-check")
    cfg = load_config(repo)
    outcome = create_named(cfg, "delegate-check", now=datetime(2026, 4, 22, 10, 0, 0))
    ticket = Ticket.read(outcome.ref.ticket_path)
    assert isinstance(ticket.workflow, dict)
    ticket.workflow["steps"][0]["requires"] = "pr"
    ticket.write(outcome.ref.ticket_path)

    issue = next(
        issue
        for issue in validate_run(cfg).issues
        if issue.kind == "unbounded-delegated-workflow"
    )
    assert issue.severity == "error"
    assert issue.task == "recurring/delegate-check"


@pytest.mark.parametrize("value", ['"true"', '1', 'null', '[]'])
def test_run_when_inactive_must_be_boolean(repo: Path, value: str) -> None:
    from coga.validate import run

    path = repo / "recurring/weekly-check/ticket.md"
    path.write_text(path.read_text(encoding="utf-8").replace('schedule:', f'run_when_inactive: {value}\nschedule:', 1), encoding="utf-8", newline="\n")
    with pytest.raises(RecurringError, match="run_when_inactive"):
        Template.load(path.parent)
    scan = scan_due(load_config(repo), inactive_since="2026-09-04")
    assert "run_when_inactive" in scan.errors[0][1]
    assert any("run_when_inactive" in i.message for i in run(load_config(repo)).issues)


@pytest.mark.parametrize(
    "inactive_since, exempt, force, skipped",
    [("2026-09-04", False, False, True), ("2026-09-04", True, False, False),
     (None, False, False, False), ("2026-09-04", False, True, False)],
    ids=["inactive", "inactive-exempt", "active", "forced"],
)
def test_inactive_sweep_skips_broken_template_without_strict_load(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys,
    inactive_since: str | None, exempt: bool, force: bool, skipped: bool,
) -> None:
    from datetime import date
    from coga.recurring_activity import RepoActivity

    path = repo / "recurring/weekly-check/ticket.md"
    extra = "assignee: agent\n" + ("run_when_inactive: true\n" if exempt else "")
    path.write_text(path.read_text(encoding="utf-8").replace("schedule:", f"{extra}schedule:", 1), encoding="utf-8", newline="\n")
    if skipped:
        monkeypatch.setattr(
            Template, "load", lambda *a, **kw: pytest.fail("strict template load ran")
        )
    scan = scan_due(load_config(repo), inactive_since=inactive_since, force=force)
    if skipped:
        assert scan.errors == []
        assert [name for name, _ in scan.inactivity_skips] == ["weekly-check"]
    else:
        assert scan.inactivity_skips == []
        assert "assignee" in scan.errors[0][1]
    assert not scan.tasks

    if skipped:
        monkeypatch.setattr(recurring_cmd, "check_activity", lambda *a: RepoActivity(date(2026, 9, 4), True))
        monkeypatch.setattr(recurring_cmd, "notify", lambda *a, **kw: pytest.fail("alerted"))
        monkeypatch.setattr(recurring_cmd, "run_autofix", lambda *a, **kw: pytest.fail("autofix ran"))
        capsys.readouterr()
        assert recurring_cmd.run_recurring_scan(load_config(repo)) == 0
        captured = capsys.readouterr()
        assert "skip (repo inactive since 2026-09-04)" in captured.out
        assert "assignee" not in captured.out + captured.err


@pytest.mark.parametrize("frontmatter", ["- a list", "[]", "false", "0", "null"])
def test_inactive_sweep_reports_unreadable_frontmatter(repo: Path, frontmatter: str) -> None:
    (repo / "recurring/weekly-check/ticket.md").write_text(f"---\n{frontmatter}\n---\nbody\n", encoding="utf-8", newline="\n")
    scan = scan_due(load_config(repo), inactive_since="2026-09-04")
    assert scan.inactivity_skips == []
    assert "mapping" in scan.errors[0][1]


@pytest.mark.parametrize("inactive_since, force", [("never", False), (None, False), ("never", True)])
def test_sweep_reports_malformed_yaml_and_continues(
    repo: Path, inactive_since: str | None, force: bool,
) -> None:
    _write_recurring(repo, "broken", "---\nschedule: [unclosed\n---\n")
    scan = scan_due(load_config(repo), inactive_since=inactive_since, force=force)
    assert len(scan.errors) == 1
    assert scan.errors[0][0] == "broken"
    assert "invalid YAML frontmatter" in scan.errors[0][1]
    if inactive_since is not None and not force:
        assert [name for name, _ in scan.inactivity_skips] == ["weekly-check"]
    else:
        assert [task.template for task in scan.tasks] == ["weekly-check"]


def test_inactive_sweep_skips_template_with_bad_schedule(repo: Path) -> None:
    from coga.recurring_autofix import scan_lines_for_record

    path = repo / "recurring/weekly-check/ticket.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(re.sub(r"^schedule:.*$", 'schedule: "not a cron"', text, count=1, flags=re.M), encoding="utf-8", newline="\n")
    scan = scan_due(load_config(repo), inactive_since="never")
    assert scan.errors == []
    assert scan.inactivity_skips == [("weekly-check", None)]
    assert "skip (repo inactive since never)" in "\n".join(scan_lines_for_record(scan))


def test_inactive_template_exemption_does_not_pass_to_period(repo: Path) -> None:
    path = repo / "recurring/weekly-check/ticket.md"
    assert not Template.load(path.parent).runs_when_inactive
    path.write_text(path.read_text(encoding="utf-8").replace('schedule:', 'run_when_inactive: true\nschedule:', 1), encoding="utf-8", newline="\n")
    assert Template.load(path.parent).runs_when_inactive
    scan = scan_due(load_config(repo), inactive_since="never")
    assert len(scan.due) == 1
    assert "run_when_inactive" not in Ticket.read(scan.due[0].ref.ticket_path).frontmatter
    assert scan.inactivity_skips == []


@pytest.mark.parametrize("status", ["absent", "active", "blocked"])
def test_inactive_sweep_leaves_periods_untouched_and_skips_autofix(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys, status: str,
) -> None:
    from datetime import date
    from coga.recurring_activity import RepoActivity
    from coga.recurring_autofix import scan_lines_for_record

    cfg = load_config(repo)
    if status != "absent":
        cfg, ref = _in_progress_period(repo)
        ticket = Ticket.read(ref.ticket_path)
        ticket.frontmatter["status"] = status
        ticket.write(ref.ticket_path)
    saved = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    monkeypatch.setattr(recurring_cmd, "check_activity", lambda *a: RepoActivity(date(2026, 9, 4), True))
    monkeypatch.setattr(recurring_cmd, "run_autofix", lambda *a, **kw: pytest.fail("autofix ran"))
    monkeypatch.setattr(recurring_cmd, "notify", lambda *a, **kw: pytest.fail("notified"))
    monkeypatch.setattr(
        "coga.launch.launch_recurring_period", lambda *a, **kw: pytest.fail("launched")
    )
    assert recurring_cmd.run_recurring_scan(cfg) == 0
    output = capsys.readouterr().out
    assert "skip (repo inactive since 2026-09-04)" in output
    assert "Local ticket activity last recorded 2026-09-04" in output
    assert "window 14 days" in output
    assert "needs attention" not in output
    assert {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()} == saved
    scan = scan_due(cfg, inactive_since="2026-09-04")
    assert not scan.tasks and not scan.agent_refusals and not scan.errors
    assert "skip (repo inactive since 2026-09-04)" in scan_lines_for_record(scan)[0]


@pytest.mark.parametrize("override", ["force", "named", "exempt", "disabled"])
def test_inactivity_override_launches(repo: Path, monkeypatch: pytest.MonkeyPatch, override: str) -> None:
    from datetime import date
    from coga.recurring_activity import RepoActivity

    path = repo / "recurring/weekly-check/ticket.md"
    if override == "exempt":
        path.write_text(path.read_text(encoding="utf-8").replace('schedule:', 'run_when_inactive: true\nschedule:', 1), encoding="utf-8", newline="\n")
    if override == "disabled":
        with (repo / "coga.toml").open("a") as stream:
            stream.write("\n[recurring]\nidle_days = 0\n")
    else:
        def activity(*args):
            if override != "exempt":
                pytest.fail("override consulted activity")
            return RepoActivity(date(2026, 9, 4), True)
        monkeypatch.setattr(recurring_cmd, "check_activity", activity)
    monkeypatch.setattr(recurring_cmd, "interactive_stdio_has_tty", lambda: True)
    launched = []
    records = []

    def finish(slug: str, **kwargs) -> None:
        launched.append(slug)
        ticket_path = repo / "tasks" / slug / "ticket.md"
        ticket = Ticket.read(ticket_path)
        ticket.frontmatter["status"] = "done"
        ticket.write(ticket_path)

    _patch_recurring_command_launch(monkeypatch, repo, finish)
    monkeypatch.setattr(recurring_cmd, "run_autofix", lambda cfg, record, **kw: records.append(record))
    cfg = load_config(repo)
    if override == "named":
        assert recurring_cmd.run_recurring_named(cfg, "weekly-check") == 0
    else:
        assert recurring_cmd.run_recurring_scan(cfg, force=override == "force") == 0
    assert launched == ["recurring/weekly-check"]
    assert len(records) == 1
    assert len(records[0].outcomes) == 1


def test_shipped_inactivity_exemptions() -> None:
    exempt = sorted(p.name for p in (_TEMPLATES_COGA_OS / "recurring").iterdir()
                    if (p / "ticket.md").is_file() and not p.name.startswith("_") and Template.load(p).runs_when_inactive)
    assert exempt == ["trim-log"]


def test_activity_failure_prints_one_note_and_runs(repo: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    from coga.recurring_activity import RepoActivity

    monkeypatch.setattr(recurring_cmd, "check_activity", lambda *a: RepoActivity(error="git failed"))
    monkeypatch.setattr(recurring_cmd, "interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr(recurring_cmd, "run_autofix", lambda *a, **kw: None)
    launched = []

    def finish(slug: str, **kwargs) -> None:
        launched.append(slug)
        path = repo / "tasks" / slug / "ticket.md"
        ticket = Ticket.read(path)
        ticket.frontmatter["status"] = "done"
        ticket.write(path)

    _patch_recurring_command_launch(monkeypatch, repo, finish)
    assert recurring_cmd.run_recurring_scan(load_config(repo)) == 0
    assert launched == ["recurring/weekly-check"]
    assert capsys.readouterr().err.count("Recurring activity unknown") == 1




def test_creation_failure_preserves_existing_directory(repo: Path) -> None:
    attachment = repo / "tasks/recurring/weekly-check/child/ticket.md"
    _write(attachment, "independent work")
    scan = scan_due(load_config(repo))
    assert scan.errors and "already exists" in scan.errors[0][1]
    assert attachment.read_text() == "independent work"
    assert read_serviced_period(repo / "recurring/weekly-check/ticket.md") is None
