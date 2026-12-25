from __future__ import annotations

import json
import os
from pathlib import Path
from textwrap import dedent

import pytest

from conftest import windows_skip

import requests

from coga.create import create_task
from conftest import seed_direct_body_workflow
from coga.config import load_config
from coga.taskfile import replace_blackboard
from coga.tasks import list_tasks
from coga.ticket import Ticket
from coga.validate import _main, apply_safe_fixes, probe_slack, run, validate_task


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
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
    # This fixture models a repo that has not opted into notifications. The
    # suite-wide Slack transport stub exports the deprecated compatibility env
    # var for command tests, which would otherwise infer Slack here.
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("COGA_IMPORTANT_WEBHOOK_URL", raising=False)
    _write(company / "contexts" / "email" / "payment-flow" / "SKILL.md", "---\nname: x\n---\n")
    _write(company / "contexts" / "infra" / "tests" / "SKILL.md", "---\nname: x\n---\n")
    _write(
        company / "workflows" / "code" / "with-review.md",
        """
        ---
        name: code/with-review
        description: Standard code workflow.
        steps:
          - name: implement
            assignee: agent
          - name: pr
            assignee: agent
        ---

        ## implement
        Write the code.

        ## pr
        Open the pull request.
        """,
    )
    return company


def _write_contextless_release_workflow(
    repo: Path, *, instructions: str = "Ship the release."
) -> Path:
    workflow_path = repo / "workflows" / "custom" / "release.md"
    _write(workflow_path, f"""
        ---
        name: custom/release
        description: Release workflow.
        steps:
          - name: release
            assignee: agent
        ---

        ## release

        {instructions}
    """)
    return workflow_path


def test_clean_repo_has_no_issues(repo: Path) -> None:
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name="code/with-review",
        contexts=["email/payment-flow"],
        owner="marc",
        agent="claude",
        status="active",
        description="Described.",
    )
    report = run(cfg)
    assert report.issues == []
    assert report.ok_count == 1


@pytest.mark.parametrize("root_kind", ["directory", "file", "broken-link"])
def test_leftover_resources_directory_is_an_error(repo: Path, root_kind: str) -> None:
    """The retired `resources/` override path fails loud instead of being
    silently ignored, whatever shape the leftover entry has."""
    root = repo / "resources"
    if root_kind == "directory":
        _write(root / "prompt.md", "Repo base prompt.\n")
    elif root_kind == "file":
        root.write_text("Not a directory.", encoding="utf-8", newline="\n")
    else:
        root.symlink_to("missing-resources")

    issues = [i for i in run(load_config(repo)).issues if i.task == "(resources)"]

    assert [(i.kind, i.severity) for i in issues] == [
        ("retired-resource-overrides", "error"),
    ]
    assert str(root) in issues[0].message


def test_validate_accepts_absent_resources_directory(repo: Path) -> None:
    assert not (repo / "resources").exists()

    report = run(load_config(repo))

    assert not [i for i in report.issues if i.task == "(resources)"]


def test_unresolvable_other_agent_step_is_an_error(repo: Path) -> None:
    toml = repo / "coga.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8")
        + '\n[agents.codex]\ncli = "codex"\nfile = "AGENTS.md"\n'
        + '\n[agents.local-llm]\ncli = "ollama"\nfile = "AGENTS.md"\n',
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="X",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ticket = Ticket.read(created["path"] / "ticket.md")
    assert isinstance(ticket.workflow, dict)
    ticket.frontmatter["status"] = "active"
    ticket.workflow["steps"][1]["assignee"] = "other-agent"
    ticket.write(created["path"] / "ticket.md")

    issue = next(
        issue for issue in run(cfg).issues
        if issue.kind == "unresolvable-step-assignee"
    )
    assert issue.severity == "error"
    assert 'add peer = "<type>" to [agents.claude]' in issue.message


@pytest.mark.parametrize(
    ("other_agents", "peer", "expect_error"),
    [
        ([], None, True),
        (["codex"], None, False),
        (["codex", "local-llm"], None, True),
        (["codex", "local-llm"], "codex", False),
    ],
)
def test_other_agent_step_validates_the_main_agents_peer(
    repo: Path,
    other_agents: list[str],
    peer: str | None,
    expect_error: bool,
) -> None:
    config_path = repo / "coga.toml"
    config_text = config_path.read_text(encoding="utf-8")
    if peer is not None:
        config_text += f'peer = "{peer}"\n'
    for name in other_agents:
        config_text += f'\n[agents.{name}]\ncli = "{name}"\nfile = "AGENTS.md"\n'
    config_path.write_text(config_text, encoding="utf-8", newline="\n")
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Prospective peer",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        status="active",
        description="Described.",
    )
    ticket = Ticket.read(created["path"] / "ticket.md")
    assert ticket.agent == "claude"
    assert isinstance(ticket.workflow, dict)
    ticket.workflow["steps"][1]["assignee"] = "other-agent"
    assert ticket.step_index() == 1
    ticket.write(created["path"] / "ticket.md")
    before = (created["path"] / "ticket.md").read_bytes()

    report = run(cfg)

    if expect_error:
        issues = [i for i in report.issues if i.kind == "unresolvable-step-assignee"]
        assert len(issues) == 1
        assert issues[0].severity == "error"
        assert "workflow step #2" in issues[0].message
        assert "claude" in issues[0].message
    else:
        assert report.issues == []
    assert (created["path"] / "ticket.md").read_bytes() == before


@pytest.mark.parametrize(
    "malformed_agent", [None, "", False, 0, ["claude"], {"name": "claude"}]
)
def test_other_agent_check_preserves_bad_shape_for_malformed_agent(
    repo: Path, malformed_agent: object
) -> None:
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="X",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ticket = Ticket.read(created["path"] / "ticket.md")
    assert isinstance(ticket.workflow, dict)
    ticket.frontmatter["status"] = "active"
    ticket.frontmatter["agent"] = malformed_agent
    ticket.workflow["steps"][1]["assignee"] = "other-agent"
    ticket.write(created["path"] / "ticket.md")

    issues = run(cfg).issues
    assert any(
        issue.kind == "bad-shape"
        and "'agent' must be a non-empty string" in issue.message
        for issue in issues
    )
    assert all(issue.kind != "unresolvable-step-assignee" for issue in issues)


def test_broken_step_context_ref(repo: Path) -> None:
    cfg = load_config(repo)
    # Directly write a ticket with a bogus context in its frozen workflow step.
    task_dir = repo / "tasks" / "001-x"
    task_dir.mkdir(parents=True)
    (task_dir / "ticket.md").write_text(dedent("""
        ---
        title: X
        status: active
        owner: marc
        workflow:
          name: x
          steps:
            - name: a
              contexts:
                - does/not/exist
              assignee: agent
        step: 1 (a)
        ---

        ## Description
    """).lstrip(), encoding="utf-8", newline="\n")
    report = run(cfg)
    issue = next(i for i in report.issues if i.kind == "broken-context")
    assert "step 'a' context 'does/not/exist'" in issue.message


@pytest.mark.parametrize("key", ["skills", "skill"])
def test_frozen_step_skills_key_is_a_shape_error(repo: Path, key: str) -> None:
    cfg = load_config(repo)
    task_dir = repo / "tasks" / "001-x"
    task_dir.mkdir(parents=True)
    (task_dir / "ticket.md").write_text(dedent(f"""
        ---
        title: X
        status: active
        owner: marc
        workflow:
          name: x
          steps:
            - name: a
              {key}:
                - code/implement
              assignee: agent
        step: 1 (a)
        ---

        ## Description

        Do it.

        <!-- coga:blackboard -->
    """).lstrip(), encoding="utf-8", newline="\n")
    report = run(cfg)
    assert any(
        i.kind == "bad-shape" and f"unknown key `{key}:`" in i.message
        for i in report.issues
    )


def test_ticket_level_skills_key_is_rejected(repo: Path) -> None:
    cfg = load_config(repo)
    task_dir = repo / "tasks" / "001-x"
    task_dir.mkdir(parents=True)
    (task_dir / "ticket.md").write_text(dedent("""
        ---
        title: X
        status: active
        owner: marc
        skills:
          - code/implement
        workflow: code/with-review
        ---

        ## Description

        Do it.

        <!-- coga:blackboard -->
    """).lstrip(), encoding="utf-8", newline="\n")
    report = run(cfg)
    issue = next(i for i in report.issues if i.kind == "removed-ticket-field")
    assert "skills" in issue.message and "`contexts:`" in issue.message


def test_validate_recurring_template_unknown_step_context_lists_checked_paths(
    repo: Path,
) -> None:
    cfg = load_config(repo)
    _write(repo / "workflows" / "custom.md", """
        ---
        name: custom
        description: Locally customized recurring workflow.
        steps:
          - name: run
            contexts:
              - local/missing
            assignee: agent
        ---
    """)
    _write(repo / "recurring" / "custom" / "ticket.md", """
        ---
        schedule: "0 9 * * *"
        title: Custom
        workflow: custom
        ---

        ## Description

        Custom recurring task.
    """)

    report = run(cfg)

    issue = next(
        issue for issue in report.issues
        if issue.kind == "broken-context" and issue.task == "recurring/custom"
    )
    assert "checked:" in issue.message
    assert str(repo / "contexts" / "local" / "missing" / "SKILL.md") in issue.message
    assert str(Path("bootstrap/contexts/local/missing/SKILL.md")) in issue.message


def test_validate_reports_unknown_recurring_template_workflow(repo: Path) -> None:
    _write(repo / "recurring" / "custom" / "ticket.md", """
        ---
        schedule: "0 9 * * *"
        title: Custom
        workflow: code/with-reveiw
        ---

        <!-- coga:blackboard -->
    """)

    report = run(load_config(repo))

    [issue] = [issue for issue in report.issues if issue.kind == "broken-workflow"]
    assert issue.task == "recurring/custom"
    assert issue.severity == "error"
    assert "did you mean: code/with-review" in issue.message


def test_validate_reports_recurring_template_that_lost_its_blackboard_fence(
    repo: Path,
) -> None:
    """A firing that overwrites its own template makes the whole file
    Description, so the next firing composes the last run's notes as its
    instructions. `_check_task` enforces the fence for `tasks/` only, which is
    why this went unreported through a full drift scan."""
    _write(repo / "recurring" / "sweeper" / "ticket.md", """
        ---
        schedule: "0 8 * * 1"
        title: Sweeper
        ---

        ## Description

        6. **Summarize** — replace the `## Run Summary`

        Serviced 2026-W36. Three branches rebased.
    """)

    report = run(load_config(repo))

    issue = next(
        issue for issue in report.issues
        if issue.kind == "recurring-template-fence"
    )
    assert issue.task == "recurring/sweeper"
    assert issue.severity == "error"
    assert "found 0" in issue.message
    assert "do not just append" in issue.message


def test_validate_reports_recurring_template_with_two_blackboard_fences(
    repo: Path,
) -> None:
    _write(repo / "recurring" / "doubled" / "ticket.md", """
        ---
        schedule: "0 8 * * 1"
        title: Doubled
        ---

        ## Description

        Fires weekly.

        <!-- coga:blackboard -->

        First region.

        <!-- coga:blackboard -->

        Second region.
    """)

    report = run(load_config(repo))

    issue = next(
        issue for issue in report.issues
        if issue.kind == "recurring-template-fence"
    )
    assert issue.task == "recurring/doubled"
    assert "found 2" in issue.message


def test_validate_accepts_a_recurring_template_with_one_fence(repo: Path) -> None:
    _write(repo / "recurring" / "healthy" / "ticket.md", """
        ---
        schedule: "0 8 * * 1"
        title: Healthy
        ---

        ## Description

        Fires weekly.

        <!-- coga:blackboard -->

        ## Run Summary

        Serviced 2026-W36.
    """)

    report = run(load_config(repo))

    assert not [
        issue for issue in report.issues
        if issue.kind == "recurring-template-fence"
    ]


def _scoped_template(repo: Path, scope: str) -> None:
    _write(repo / "recurring" / "scoped" / "ticket.md", f"""
        ---
        schedule: "0 8 * * 1"
        title: Scoped
        scope: {scope}
        ---

        ## Description

        Fires weekly.

        <!-- coga:blackboard -->
    """)


def test_validate_rejects_removed_clone_scope(repo: Path) -> None:
    _scoped_template(repo, "clone")

    issues = [
        issue for issue in run(load_config(repo)).issues
        if issue.task == "recurring/scoped"
    ]

    assert [(i.kind, i.severity) for i in issues] == [
        ("bad-recurring-template", "error")
    ]
    assert "`scope: clone` was removed" in issues[0].message


def test_validate_warns_on_obsolete_repo_scope(repo: Path) -> None:
    _scoped_template(repo, "repo")

    issues = [
        issue for issue in run(load_config(repo)).issues
        if issue.task == "recurring/scoped"
    ]

    assert [(i.kind, i.severity) for i in issues] == [("obsolete-key", "warn")]
    assert "'scope'" in issues[0].message


@pytest.mark.parametrize("key", ["status: active", "step: body", "created: 2026-06-01"])
def test_validate_rejects_run_ticket_keys_on_a_recurring_template(
    repo: Path, key: str
) -> None:
    """A template written from a task by hand must drop the lifecycle keys the
    task creator sets on each run ticket."""
    _write(repo / "recurring" / "copied" / "ticket.md", f"""
        ---
        schedule: "0 8 * * 1"
        title: Copied
        {key}
        ---

        ## Description

        Fires weekly.

        <!-- coga:blackboard -->
    """)

    issues = [
        issue for issue in run(load_config(repo)).issues
        if issue.task == "recurring/copied"
    ]

    assert [(i.kind, i.severity) for i in issues] == [
        ("bad-recurring-template", "error")
    ]
    assert f"run-ticket keys ['{key.split(':')[0]}']" in issues[0].message


@pytest.mark.parametrize("name", ["bad name", "-dash", "_.hidden"])
def test_validate_reports_a_recurring_directory_with_an_invalid_name(
    repo: Path, name: str
) -> None:
    """The catalog skips a directory whose name cannot be a job; validate names
    it so a hand-written template there does not silently never fire."""
    _write(repo / "recurring" / name / "ticket.md", """
        ---
        schedule: "0 8 * * 1"
        title: Misnamed
        ---

        ## Description

        Never fires.

        <!-- coga:blackboard -->
    """)

    issues = [
        issue for issue in run(load_config(repo)).issues
        if issue.kind == "invalid-recurring-name"
    ]

    assert [(i.task, i.severity) for i in issues] == [(f"recurring/{name}", "error")]
    assert "Rename or remove the directory" in issues[0].message


def test_validate_reports_recurring_template_without_a_schedule(repo: Path) -> None:
    """A template with no `schedule:` never fires. Catch it statically instead
    of letting the next sweep skip it with a stderr warning."""
    _write(repo / "recurring" / "orphan" / "ticket.md", """
        ---
        title: Orphan
        ---

        ## Description

        Never fires.
    """)

    report = run(load_config(repo))

    issue = next(
        issue for issue in report.issues
        if issue.kind == "invalid-recurring-schedule"
    )
    assert issue.task == "recurring/orphan"
    assert issue.severity == "error"
    assert "no `schedule:`" in issue.message
    assert "_orphan" in issue.message


@pytest.mark.parametrize(
    "schedule",
    [
        pytest.param("every monday", id="malformed"),
        pytest.param("* * * * * *", id="six-fields"),
        pytest.param("@daily", id="alias"),
    ],
)
def test_validate_reports_malformed_recurring_schedule(
    repo: Path, schedule: str
) -> None:
    _write(repo / "recurring" / "broken" / "ticket.md", f"""
        ---
        schedule: "{schedule}"
        title: Broken
        ---

        ## Description

        Malformed cron.
    """)

    report = run(load_config(repo))

    issue = next(
        issue for issue in report.issues
        if issue.kind == "invalid-recurring-schedule"
    )
    assert issue.task == "recurring/broken"
    assert "not a valid cron expression" in issue.message
    if schedule in {"* * * * * *", "@daily"}:
        assert "exactly 5 fields" in issue.message


def test_validate_accepts_a_valid_recurring_schedule_and_skips_parked_ones(
    repo: Path,
) -> None:
    """A good cron passes, and a `_`-prefixed parked template is inert — the
    schedule check must not resurrect it as an error."""
    _write(repo / "recurring" / "weekly" / "ticket.md", """
        ---
        schedule: "0 9 * * 1"
        title: Weekly
        ---

        ## Description

        Fires weekly.
    """)
    _write(repo / "recurring" / "_parked" / "ticket.md", """
        ---
        title: Parked
        ---

        ## Description

        Parked, no schedule.
    """)

    report = run(load_config(repo))

    assert not [
        issue for issue in report.issues
        if issue.kind == "invalid-recurring-schedule"
    ]


@pytest.mark.parametrize(
    "recipe_line",
    ['recipe: ""', "recipe: []", "recipe: not-registered"],
)
def test_validate_tolerates_the_deleted_recurring_recipe_key(
    repo: Path, recipe_line: str
) -> None:
    """`recipe:` left the template format; a leftover key is inert, not an error.

    Deterministic execution is deduced from the reserved `ticket.py` sibling,
    so validation has no registry to check the stale value against — exactly
    like the legacy `script: null` keys below.
    """
    _write(
        repo / "recurring" / "recipe-check" / "ticket.md",
        f"""
        ---
        schedule: "0 9 * * *"
        title: Recipe check
        {recipe_line}
        ---
        """,
    )

    report = run(load_config(repo))

    assert not [
        issue
        for issue in report.issues
        if issue.kind == "bad-recurring-template"
    ]


def test_validate_reports_broken_recurring_template_entry_point(
    repo: Path,
) -> None:
    """A template's `ticket.py` is checked before any period task exists.

    It is copied verbatim into every period task, so a file that cannot even
    compile is a run that fails at the next firing — the same class of surprise
    the deleted `recipe:` registry check used to catch.
    """
    _write(
        repo / "recurring" / "script-check" / "ticket.md",
        """
        ---
        schedule: "0 9 * * *"
        title: Script check
        ---
        """,
    )
    (repo / "recurring" / "script-check" / "ticket.py").write_text(
        "def broken(\n",
        encoding="utf-8", newline="\n",
    )

    report = run(load_config(repo))

    issue = next(
        issue
        for issue in report.issues
        if issue.kind == "unrunnable-script-entry-point"
    )
    assert issue.task == "recurring/script-check"
    assert "does not compile" in issue.message


def test_validate_rejects_unknown_recurring_delegate_target(repo: Path) -> None:
    """A `delegate:` target is resolved statically, so a template pointing at
    a missing bootstrap ticket fails validation instead of the sweep."""
    _write(
        repo / "recurring" / "delegate-check" / "ticket.md",
        """
        ---
        schedule: "0 9 * * *"
        title: Delegate check
        delegate: bootstrap/does-not-exist
        ---
        """,
    )

    report = run(load_config(repo))

    issue = next(
        issue
        for issue in report.issues
        if issue.kind == "unknown-delegate-target"
    )
    assert issue.task == "recurring/delegate-check"
    assert "bootstrap/does-not-exist" in issue.message


@pytest.mark.parametrize(
    "delegate",
    ["bootstrap/resolve-conflicts"],
)
def test_validate_accepts_recurring_delegate_to_shipped_bootstrap(
    repo: Path, delegate: str
) -> None:
    """A delegate target resolves like any bootstrap launch target — each
    packaged agent-backed command ticket satisfies the check."""
    _write(
        repo / "recurring" / "delegate-check" / "ticket.md",
        f"""
        ---
        schedule: "0 9 * * *"
        title: Delegate check
        delegate: {delegate}
        ---
        """,
    )

    report = run(load_config(repo))

    assert not [
        issue
        for issue in report.issues
        if issue.kind
        in {
            "unknown-delegate-target",
            "script-backed-delegate-target",
            "bad-recurring-template",
        }
    ]


def test_validate_rejects_script_backed_recurring_delegate(repo: Path) -> None:
    """Delegation is the agent-to-agent shape; deterministic bootstrap work
    belongs in the recurring template's own reserved entry point.
    """
    _write(
        repo / "bootstrap" / "scripted" / "ticket.md",
        """
        ---
        title: Scripted command
        ---
        """,
    )
    _write(repo / "bootstrap" / "scripted" / "ticket.py", "raise SystemExit(0)\n")
    _write(
        repo / "recurring" / "delegate-check" / "ticket.md",
        """
        ---
        schedule: "0 9 * * *"
        title: Delegate check
        delegate: bootstrap/scripted
        ---
        """,
    )

    report = run(load_config(repo))

    issue = next(
        issue
        for issue in report.issues
        if issue.kind == "script-backed-delegate-target"
    )
    assert issue.task == "recurring/delegate-check"
    assert "template's own `ticket.py`" in issue.message


def test_validate_rejects_frozen_delegate_combined_with_period_script(
    repo: Path,
) -> None:
    """Validation refuses a materialized period with two dispatch signals."""
    seed_direct_body_workflow(repo)
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Conflicting delegated period",
        workflow_name="direct/body",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        slug_override="recurring/delegate-check",
        delegate="bootstrap/resolve-conflicts",
    )
    task_dir = Path(created["path"])
    _write(task_dir / "ticket.py", "raise SystemExit(0)\n")

    report = run(cfg)

    issue = next(
        issue
        for issue in report.issues
        if issue.kind == "conflicting-delegate-script"
    )
    assert issue.task == "recurring/delegate-check"
    assert "mutually exclusive" in issue.message


@pytest.mark.parametrize(
    "delegate",
    ["bootstrap/.", "bootstrap/..", r"bootstrap/nested\name"],
)
def test_validate_rejects_unsafe_frozen_delegate_component(
    repo: Path, delegate: str
) -> None:
    """Frozen dispatch accepts one real path component on every platform."""
    seed_direct_body_workflow(repo)
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Unsafe delegated period",
        workflow_name="direct/body",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        slug_override="recurring/delegate-check",
        delegate="bootstrap/resolve-conflicts",
    )
    ticket_path = Path(created["path"]) / "ticket.md"
    ticket = Ticket.read(ticket_path)
    ticket.frontmatter["delegate"] = delegate
    ticket.write(ticket_path)

    report = run(cfg)

    issue = next(
        issue
        for issue in report.issues
        if issue.kind == "bad-shape" and issue.task == "recurring/delegate-check"
    )
    assert "one path component" in issue.message


def test_validate_tolerates_legacy_null_script_key(repo: Path) -> None:
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Legacy null",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Described.",
    )
    path = Path(created["path"]) / "ticket.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("status: active\n", "status: active\nscript: null\n"), encoding="utf-8", newline="\n")

    ticket = Ticket.read(path)
    report = run(cfg)

    # No special-case pop any more: an inert `script: null` is simply an orphan
    # extension, reported as a warning like any other stale key.
    assert ticket.frontmatter["script"] is None
    issues = [issue for issue in report.issues if issue.task == created["slug"]]
    assert issues and all(issue.severity == "warn" for issue in issues)
    assert all(issue.kind == "orphan-extension" for issue in issues)


def test_validate_tolerates_legacy_non_null_script_key(repo: Path) -> None:
    """A leftover `script: run.py` from the retired launch seam survives parse
    as an inert orphan extension: it is never executed, and it degrades to a
    warning rather than failing validation for the whole repo."""
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Legacy run.py",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    path = Path(created["path"]) / "ticket.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("status: active\n", "status: active\nscript: run.py\n"), encoding="utf-8", newline="\n")

    ticket = Ticket.read(path)
    report = run(cfg)

    assert ticket.frontmatter["script"] == "run.py"
    issues = [issue for issue in report.issues if issue.task == created["slug"]]
    assert issues, "a leftover script key should still be reported as an orphan"
    assert all(issue.severity == "warn" for issue in issues)


def test_validate_checks_only_the_reserved_ticket_py_entry_point(repo: Path) -> None:
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="Deterministic task",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    task_dir = Path(created["path"])
    (task_dir / "helper.py").write_text("this is not valid Python\n", encoding="utf-8", newline="\n")
    (task_dir / "ticket.py").write_text("print('ok')\n", encoding="utf-8", newline="\n")

    good = validate_task(cfg, created["slug"])

    assert not [
        issue
        for issue in good.issues
        if issue.kind == "unrunnable-script-entry-point"
    ]

    (task_dir / "ticket.py").write_text("def broken(:\n", encoding="utf-8", newline="\n")
    broken = validate_task(cfg, created["slug"])

    issue = next(
        issue
        for issue in broken.issues
        if issue.kind == "unrunnable-script-entry-point"
    )
    assert issue.task == created["slug"]
    assert issue.severity == "error"
    assert "ticket.py" in issue.message
    assert "does not compile" in issue.message


def _write_shebang_script(repo: Path, mode: int) -> Path:
    script = repo / "workflows" / "_scripts" / "infra" / "tests" / "run.sh"
    _write(script, "#!/usr/bin/env bash\necho ok\n")
    script.chmod(mode)
    return script


@windows_skip("POSIX filesystem mode bits and permissions")
def test_validate_reports_non_executable_shebang_workflow_script(repo: Path) -> None:
    # The shebang is the author's declaration that the file is run directly,
    # so a `100644` copy fails permission-denied on every fresh clone. An
    # import-only module carries no shebang and stays `100644` legitimately.
    cfg = load_config(repo)
    script = _write_shebang_script(repo, 0o644)
    module = script.with_name("helper.py")
    _write(module, "def helper():\n    return 1\n")
    module.chmod(0o644)

    report = run(cfg)
    flagged = [i for i in report.issues if i.kind == "non-executable-script"]
    assert [i.task for i in flagged] == ["workflows/_scripts/infra/tests/run.sh"]
    assert flagged[0].severity == "error"
    assert "chmod +x" in flagged[0].message

    script.chmod(0o755)
    clean = run(cfg)
    assert not [i for i in clean.issues if i.kind == "non-executable-script"]


@windows_skip("requires trustworthy POSIX modes")
def test_validate_ignores_global_filemode_outside_git(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    global_config = tmp_path / "global.gitconfig"
    global_config.write_text("[core]\nfileMode = false\n", encoding="utf-8", newline="\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(global_config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(repo.parent))
    cfg = load_config(repo)
    script = _write_shebang_script(repo, 0o644)

    flagged = [i for i in run(cfg).issues if i.kind == "non-executable-script"]
    assert [i.task for i in flagged] == ["workflows/_scripts/infra/tests/run.sh"]

    script.chmod(0o755)
    assert not [i for i in run(cfg).issues if i.kind == "non-executable-script"]


def test_validate_prunes_script_dependencies_before_scanning(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = load_config(repo)
    script = _write_shebang_script(repo, 0o755)
    skipped = {
        script.parent / name
        for name in (".git", "__pycache__", "node_modules", ".venv")
    }
    for directory in skipped:
        _write(directory / "nested" / "dependency.py", "#!/usr/bin/env python3\n")
    scanned: list[Path] = []
    real_scandir = os.scandir

    def record_scandir(path: str | Path | int):  # type: ignore[no-untyped-def]
        # tmp_path cleanup (rmtree) can run while this patch is active and
        # passes directory file descriptors; only record path scans.
        if not isinstance(path, int):
            scanned.append(Path(path))
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", record_scandir)
    report = run(cfg)
    assert not [i for i in report.issues if i.kind == "non-executable-script"]
    assert not skipped.intersection(scanned)


@windows_skip("POSIX filesystem mode bits and permissions")
def test_validate_checks_bundled_shebang_scripts(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = load_config(repo)
    bundled = repo / "bundled"
    script = _write_shebang_script(bundled, 0o644)
    monkeypatch.setattr(
        "coga.validate.packaged_template_path",
        lambda *parts: bundled.joinpath(*parts[1:]),
    )

    flagged = [i for i in run(cfg).issues if i.kind == "non-executable-script"]
    assert [i.task for i in flagged] == ["bootstrap/workflows/_scripts/infra/tests/run.sh"]
    assert "upgrade or reinstall Coga" in flagged[0].message
    assert "git add" not in flagged[0].message
    script.chmod(0o755)
    assert not [i for i in run(cfg).issues if i.kind == "non-executable-script"]


def test_step_requires_unknown_gate_is_error(repo: Path) -> None:
    """A frozen step's `requires:` must name a registered completion gate; a
    bogus token is a hard `bad-shape` error (the activation/bump gate would
    otherwise fail loud at runtime with no static warning)."""
    cfg = load_config(repo)
    task_dir = repo / "tasks" / "001-x"
    task_dir.mkdir(parents=True)
    (task_dir / "ticket.md").write_text(dedent("""
        ---
        title: X
        status: active
        owner: marc
        workflow:
          name: x
          steps:
            - name: open-pr
              requires: not-a-real-gate
              assignee: agent
        step: 1 (open-pr)
        ---

        ## Description
    """).lstrip(), encoding="utf-8", newline="\n")
    report = run(cfg)
    assert any(
        i.kind == "bad-shape" and "requires" in i.message for i in report.issues
    )


def test_step_requires_known_gate_is_clean(repo: Path) -> None:
    """`requires: pr` on a frozen step validates clean."""
    cfg = load_config(repo)
    task_dir = repo / "tasks" / "002-y"
    task_dir.mkdir(parents=True)
    (task_dir / "ticket.md").write_text(dedent("""
        ---
        title: Y
        status: active
        owner: marc
        workflow:
          name: x
          steps:
            - name: open-pr
              requires: pr
              assignee: agent
        step: 1 (open-pr)
        ---

        ## Description
    """).lstrip(), encoding="utf-8", newline="\n")
    report = run(cfg)
    assert not any(
        i.kind == "bad-shape" and "requires" in i.message for i in report.issues
    )


@pytest.mark.parametrize("requires", ["[pr]", "{artifact: pr}"])
def test_step_requires_non_string_is_error(repo: Path, requires: str) -> None:
    cfg = load_config(repo)
    task_dir = repo / "tasks" / "003-z"
    task_dir.mkdir(parents=True)
    (task_dir / "ticket.md").write_text(dedent(f"""
        ---
        title: Z
        status: active
        owner: marc
        workflow:
          name: x
          steps:
            - name: open-pr
              requires: {requires}
              assignee: agent
        step: 1 (open-pr)
        ---

        ## Description
    """).lstrip(), encoding="utf-8", newline="\n")

    report = run(cfg)

    assert any(
        issue.kind == "bad-shape" and "requires" in issue.message
        for issue in report.issues
    )


def test_frozen_step_legacy_checkout_key_is_silent(repo: Path) -> None:
    """Older snapshots carry an ignored `checkout:` key. It is not reported, so
    nobody rewrites the snapshot, and it does not mask the step's real errors."""
    cfg = load_config(repo)
    task_dir = repo / "tasks" / "004-legacy"
    task_dir.mkdir(parents=True)
    (task_dir / "ticket.md").write_text(dedent("""
        ---
        title: Legacy
        status: active
        owner: marc
        workflow:
          name: x
          steps:
            - name: implement
              assignee: agent
              checkout: branch
            - name: open-pr
              assignee: agent
              checkout: main
              requires: not-a-real-gate
        step: 1 (implement)
        ---

        ## Description
    """).lstrip(), encoding="utf-8", newline="\n")

    issues = [i for i in run(cfg).issues if i.task == "004-legacy"]

    assert not [i for i in issues if "checkout" in i.message]
    assert not [i for i in issues if i.kind == "obsolete-key"]
    assert [
        i.severity for i in issues
        if i.kind == "bad-shape"
        and "workflow step #2 requires 'not-a-real-gate'" in i.message
    ] == ["error"]


def test_unfrozen_workflow_string_does_not_crash(repo: Path) -> None:
    """A ticket carrying `workflow: <name>` (a string ref) is the normal shape
    of an unlaunched ticket: launch freezes it. It used to crash the validator
    at `wf.get("steps", [])`, then drew a warning on every unlaunched ticket.
    A resolvable name now validates without an issue."""
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ref = list_tasks(cfg)[0]
    t = Ticket.read(ref.ticket_path)
    t.frontmatter["workflow"] = "code/with-review"
    t.write(ref.ticket_path)
    report = run(cfg)
    kinds = {i.kind for i in report.issues}
    assert not kinds & {"unfrozen-workflow", "broken-workflow", "broken-context"}
    assert all(i.severity != "error" for i in report.issues)


@pytest.mark.parametrize(
    ("attachment", "kind"),
    [("contexts", "broken-context"), ("skills", "broken-workflow")],
)
def test_validate_checks_unfrozen_step_attachments(repo: Path, attachment: str, kind: str) -> None:
    cfg = load_config(repo)
    created = create_task(cfg=cfg, title="Check", workflow_name=None, contexts=[], owner="marc")
    path = created["path"] / "ticket.md"
    ticket = Ticket.read(path)
    ticket.frontmatter["workflow"] = "custom"
    ticket.write(path)
    _write(repo / "workflows/custom.md", f"""
        ---
        name: custom
        steps:
          - name: review
            {attachment}: [missing/procedure]
        ---
    """)
    issues = validate_task(cfg, "check").issues
    problem, = [issue for issue in issues if issue.kind == kind]
    assert problem.severity == "error"
    assert "review" in problem.message
    assert ("missing/procedure" if attachment == "contexts" else "skills:") in problem.message


def test_unfrozen_workflow_group_name_is_a_broken_workflow(repo: Path) -> None:
    """A string `workflow:` naming a workflow directory fails validation with
    the group's members, instead of passing until activation refuses it."""
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ref = list_tasks(cfg)[0]
    t = Ticket.read(ref.ticket_path)
    t.frontmatter["workflow"] = "code"
    t.write(ref.ticket_path)
    report = run(cfg)
    broken = [i for i in report.issues if i.kind == "broken-workflow"]
    assert len(broken) == 1
    assert broken[0].severity == "error"
    assert "'code' is a workflow group; use one of: code/agent-merge" in broken[0].message


@pytest.mark.parametrize(
    "status", ["active", "blocked"]
)
def test_validate_json_flags_deleted_frozen_workflow(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    status: str,
) -> None:
    workflow_path = _write_contextless_release_workflow(repo)
    cfg = load_config(repo)
    task = create_task(
        cfg=cfg,
        title="Release",
        workflow_name="custom/release",
        contexts=[],
        owner="marc",
        agent="claude",
        status=status,
    )
    monkeypatch.chdir(repo)

    assert _main(["--json"]) == 0
    before = json.loads(capsys.readouterr().out)
    assert not [
        issue for issue in before["issues"]
        if issue["kind"] == "broken-workflow"
    ]

    workflow_path.unlink()

    assert _main(["--json"]) == 1
    after = json.loads(capsys.readouterr().out)
    issue = next(
        issue for issue in after["issues"]
        if issue["kind"] == "broken-workflow"
    )
    assert issue["task"] == task["slug"]
    assert issue["severity"] == "error"
    assert "custom/release" in issue["message"]


def test_validate_flags_malformed_current_frozen_workflow(repo: Path) -> None:
    workflow_path = _write_contextless_release_workflow(repo)
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="Release",
        workflow_name="custom/release",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    _write(workflow_path, """
        ---
        name: custom/release
        description: Release workflow.
        steps: []
        ---
    """)

    report = run(cfg)

    issue = next(
        issue for issue in report.issues
        if issue.kind == "broken-workflow"
    )
    assert issue.severity == "error"
    assert "steps" in issue.message


def test_validate_json_flags_empty_instructions_for_contextless_frozen_step(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _write_contextless_release_workflow(repo)
    cfg = load_config(repo)
    task = create_task(
        cfg=cfg,
        title="Release",
        workflow_name="custom/release",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    monkeypatch.chdir(repo)

    assert _main(["--json"]) == 0
    capsys.readouterr()

    _write_contextless_release_workflow(repo, instructions="")

    assert _main(["--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    issue = next(
        issue for issue in payload["issues"]
        if issue["kind"] == "missing-step-instructions"
    )
    assert issue["task"] == task["slug"]
    assert issue["severity"] == "error"
    assert "release" in issue["message"]


def test_context_backed_frozen_step_does_not_require_inline_instructions(
    repo: Path,
) -> None:
    _write(repo / "workflows" / "custom" / "release.md", """
        ---
        name: custom/release
        description: Release workflow.
        steps:
          - name: release
            contexts:
              - infra/tests
            assignee: agent
        ---
    """)
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="Release",
        workflow_name="custom/release",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )

    report = run(cfg)

    assert "missing-step-instructions" not in [
        issue.kind for issue in report.issues
    ]


@pytest.mark.parametrize("status", ["done", "canceled"])
def test_non_live_ticket_does_not_require_frozen_workflow_to_resolve(
    repo: Path,
    status: str,
) -> None:
    workflow_path = _write_contextless_release_workflow(repo)
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="Release",
        workflow_name="custom/release",
        contexts=[],
        owner="marc",
        agent="claude",
        status=status,
    )
    workflow_path.unlink()

    report = run(cfg)

    assert not [
        issue for issue in report.issues
        if issue.kind in {"broken-workflow", "missing-step-instructions"}
    ]


def test_invalid_status(repo: Path) -> None:
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ref = list_tasks(cfg)[0]
    t = Ticket.read(ref.ticket_path)
    t.frontmatter["status"] = "bogus"
    t.write(ref.ticket_path)
    report = run(cfg)
    assert any(i.kind == "invalid-status" for i in report.issues)


def test_canceled_is_valid_terminal_status_without_step(repo: Path) -> None:
    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title="Declined",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="canceled",
    )

    ticket = Ticket.read(ref["path"] / "ticket.md")
    assert ticket.step is None
    report = run(cfg)
    assert not [
        issue for issue in report.issues
        if issue.task == ref["slug"]
        and issue.kind in {"invalid-status", "missing-step", "bad-shape"}
    ]


def test_canceled_ticket_with_step_is_invalid(repo: Path) -> None:
    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title="Declined",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="canceled",
    )
    ticket = Ticket.read(ref["path"] / "ticket.md")
    ticket.frontmatter["step"] = "1 (implement)"
    ticket.write(ref["path"] / "ticket.md")

    report = run(cfg)

    assert any(
        issue.kind == "bad-shape"
        and "must be absent when status is `canceled`" in issue.message
        for issue in report.issues
    )

    # The terminal invariant is independent of whether the workflow itself is
    # frozen yet; a hand-authored string ref must not hide the stale step.
    ticket.frontmatter["workflow"] = "code/with-review"
    ticket.write(ref["path"] / "ticket.md")
    report = run(cfg)
    assert any(
        issue.kind == "bad-shape"
        and "must be absent when status is `canceled`" in issue.message
        for issue in report.issues
    )


def _ticket_with_secrets(repo: Path, cfg, secrets_value) -> None:
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ref = list_tasks(cfg)[0]
    t = Ticket.read(ref.ticket_path)
    t.frontmatter["secrets"] = secrets_value
    t.write(ref.ticket_path)


def test_secrets_null_is_valid(repo: Path) -> None:
    cfg = load_config(repo)
    _ticket_with_secrets(repo, cfg, None)
    report = run(cfg)
    assert not [i for i in report.issues if "secret" in i.kind]


def test_secrets_non_list_is_error(repo: Path) -> None:
    cfg = load_config(repo)
    _ticket_with_secrets(repo, cfg, "stripe_key")
    report = run(cfg)
    bad = [i for i in report.issues if i.kind == "bad-shape" and "secrets" in i.message]
    assert bad and bad[0].severity == "error"


def test_secrets_bad_shape_errors(repo: Path) -> None:
    """No catalog: a bare-string entry (the removed catalog-key form) or a raw
    literal value is a hard `bad-shape` error, not a warning."""
    cfg = load_config(repo)
    # Bare string entry — the removed catalog-key form.
    _ticket_with_secrets(repo, cfg, ["nope"])
    report = run(cfg)
    issues = [i for i in report.issues if i.kind == "bad-shape"]
    assert issues and issues[0].severity == "error"

    # A raw literal value (not op://… or env:VAR) is also rejected.
    _ticket_with_secrets(repo, cfg, [{"API": "just-a-value"}])
    report = run(cfg)
    issues = [i for i in report.issues if i.kind == "bad-shape"]
    assert issues and issues[0].severity == "error"


def test_secrets_unset_env_warns(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MISSINGVAR", raising=False)
    cfg = load_config(repo)
    _ticket_with_secrets(repo, cfg, [{"API": "env:MISSINGVAR"}])
    report = run(cfg)
    issues = [i for i in report.issues if i.kind == "unset-secret-env"]
    assert issues and issues[0].severity == "warn"
    assert "MISSINGVAR" in issues[0].message


def test_secrets_declared_and_set_is_clean(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SETVAR", "sk_test_abc")
    cfg = load_config(repo)
    # An env ref whose var is set, plus an op:// ref (never probed by validate).
    _ticket_with_secrets(
        repo, cfg, [{"API": "env:SETVAR"}, {"DB_PASS": "op://Prod/db/pass"}]
    )
    report = run(cfg)
    assert not [i for i in report.issues if "secret" in i.kind]


def test_missing_blackboard_fence_is_error(repo: Path) -> None:
    # Single-file format: ticket.md is the only required per-task file, and it
    # must carry exactly one blackboard fence (the body/blackboard split). A
    # fence-less ticket.md — the structural-integrity failure that replaces the
    # old missing-blackboard.md check — is a `blackboard-fence` error.
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ref = list_tasks(cfg)[0]
    ticket_path = ref.ticket_path
    ticket_path.write_text(
        ticket_path.read_text(encoding="utf-8").replace("<!-- coga:blackboard -->\n", ""),
        encoding="utf-8", newline="\n",
    )
    report = run(cfg)
    assert any(
        i.kind == "blackboard-fence" and i.severity == "error"
        for i in report.issues
    )


def test_apply_safe_fixes_adds_missing_blackboard_fence(repo: Path) -> None:
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ref = list_tasks(cfg)[0]
    # Single-file format: strip the blackboard fence so the ticket.md is
    # fence-less; the safe fix re-appends a fence + rendered region.
    ticket_path = ref.ticket_path
    ticket_path.write_text(
        ticket_path.read_text(encoding="utf-8").replace("<!-- coga:blackboard -->\n", ""),
        encoding="utf-8", newline="\n",
    )

    fixes = apply_safe_fixes(cfg)

    assert [fix.message for fix in fixes] == ["added blackboard fence + region"]
    assert all(fix.kind == "blackboard-fence" for fix in fixes)
    from coga.taskfile import fence_count
    assert fence_count(ticket_path.read_text(encoding="utf-8")) == 1


def test_run_fix_repairs_before_reporting(repo: Path) -> None:
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ref = list_tasks(cfg)[0]
    # Single-file format: strip the fence so the ticket.md is fence-less; the
    # fix pass re-adds it before the issue scan runs.
    ticket_path = ref.ticket_path
    ticket_path.write_text(
        ticket_path.read_text(encoding="utf-8").replace("<!-- coga:blackboard -->\n", ""),
        encoding="utf-8", newline="\n",
    )

    report = run(cfg, fix=True)

    assert len(report.fixes) == 1
    assert report.fixes[0].message == "added blackboard fence + region"
    assert not any(i.kind == "blackboard-fence" for i in report.issues)


def test_large_blackboard_warns(repo: Path) -> None:
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ref = list_tasks(cfg)[0]
    # Single-file format: the measured blackboard is the region below the fence
    # in ticket.md, not a sibling blackboard.md. The region content starts on its
    # own line after the fence (as every real blackboard writer leaves it).
    replace_blackboard(ref.ticket_path, "\n\n" + "x" * 2048 + "\n")

    report = run(cfg, max_blackboard_bytes=1024)
    issue = next(i for i in report.issues if i.kind == "large-blackboard")
    assert issue.severity == "warn"
    assert "included in launch prompts" in issue.message


def test_empty_description_warns_as_title_only(repo: Path) -> None:
    cfg = load_config(repo)
    # `coga create` without `--description` leaves the canonical skeleton with
    # nothing under `## Description`: the title-only shape.
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )

    report = run(cfg)

    issue = next(i for i in report.issues if i.kind == "empty-description")
    assert issue.severity == "warn"
    assert "title-only" in issue.message
    assert "Do not cancel it just to clear this warning" in issue.message
    # A warning, not an error: the task still counts as ok and nothing that
    # gates on `assert_task_valid` (create itself, mark, bump) refuses it.
    assert report.ok_count == 1


def test_empty_description_warns_when_heading_is_missing(repo: Path) -> None:
    cfg = load_config(repo)
    path = repo / "tasks" / "headless" / "ticket.md"
    _write(
        path,
        """
        ---
        title: Headless
        status: active
        owner: marc
        workflow: null
        ---

        ## Context

        Only context, no description heading at all.

        <!-- coga:blackboard -->

        Nothing yet.
        """,
    )

    report = run(cfg)

    assert [i.kind for i in report.issues if i.task == "headless"] == [
        "empty-description"
    ]


def test_empty_description_is_silent_on_terminal_tickets(repo: Path) -> None:
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ref = list_tasks(cfg)[0]
    # A finished or abandoned ticket with an empty body is history, not
    # capture debt: nothing downstream will ever need its intent.
    ticket = Ticket.read(ref.ticket_path)
    ticket.frontmatter["status"] = "canceled"
    ticket.write(ref.ticket_path)

    report = run(cfg)

    assert not [i for i in report.issues if i.kind == "empty-description"]


def test_described_ticket_has_no_empty_description_issue(repo: Path) -> None:
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="One sentence is enough to make the intent recoverable.",
    )

    report = run(cfg)

    assert not [i for i in report.issues if i.kind == "empty-description"]


def _write_spec_ticket(repo: Path, body: str, *, status: str = "active") -> None:
    _write(
        repo / "tasks" / "spec" / "ticket.md",
        "---\ntitle: Spec\nstatus: " + status + "\nowner: marc\n"
        "workflow: null\n---\n\n" + body,
    )


def test_uncomposed_section_names_each_heading_and_the_repair(repo: Path) -> None:
    """Description opens with prose, so `empty-description` stays quiet, but
    every `##` that no prompt carries is named. Fenced examples, the
    blackboard, and the operational `## PR` are not sections to report."""
    cfg = load_config(repo)
    _write_spec_ticket(
        repo,
        dedent(
            """
            ## Description

            Introductory prose.

            ~~~markdown
            ## Fenced example
            ~~~

            ## Notes

            Cut off.

            ## Context

            ## Acceptance Criteria

            - One.

            ## Proposed Shape

            ## PR

            Legacy preparation prose.

            <!-- coga:blackboard -->

            ## Dev

            branch: spec
            """
        ),
    )

    report = run(cfg)

    issues = [i for i in report.issues if i.task == "spec"]
    assert [i.kind for i in issues] == ["uncomposed-section"]
    message = issues[0].message
    assert issues[0].severity == "warn"
    assert (
        "`## Notes`, `## Acceptance Criteria`, `## Proposed Shape`." in message
    )
    for absent in ("Fenced example", "`## PR`", "`## Dev`"):
        assert absent not in message
    assert "Demote each heading to `###`" in message
    assert report.ok_count == 1


def test_uncomposed_sections_replace_empty_description(repo: Path) -> None:
    """The autofix shape: the write-up sits under H2s right after
    `## Description`. It is not title-only, so do not tell anyone to cancel."""
    cfg = load_config(repo)
    _write_spec_ticket(
        repo,
        "## Description\n\n## What broke\n\nThe sweep crashed.\n\n"
        "## Context\n\n<!-- coga:blackboard -->\n",
        status="active",
    )

    report = run(cfg)

    issues = {i.kind: i for i in report.issues if i.task == "spec"}
    assert "`## What broke`" in issues["uncomposed-section"].message
    # Not title-only: no empty-description asking a human to rewrite it.
    assert "empty-description" not in issues


def test_uncomposed_section_is_silent_on_terminal_tickets(repo: Path) -> None:
    cfg = load_config(repo)
    _write_spec_ticket(
        repo,
        "## Description\n\nDone.\n\n## Outcome\n\nShipped.\n\n"
        "<!-- coga:blackboard -->\n",
        status="done",
    )

    report = run(cfg)

    assert not [i for i in report.issues if i.kind == "uncomposed-section"]


@pytest.mark.parametrize("sections", ["", "## Description\nIntent.\n## Context\nContext.\n"])
@pytest.mark.parametrize("preamble", ["Lost prose.\n\n", " \t\n\n"])
def test_uncomposed_preamble_warning(repo: Path, sections: str, preamble: str) -> None:
    from coga.taskfile import uncomposed_sections_warning

    cfg = load_config(repo)
    _write_spec_ticket(repo, preamble + sections + "<!-- coga:blackboard -->\n")

    issues = {i.kind: i for i in run(cfg).issues if i.task == "spec"}

    if preamble.strip():
        warning = issues["uncomposed-section"]
        assert warning.severity == "warn"
        assert warning.message == uncomposed_sections_warning(repo / "tasks" / "spec" / "ticket.md")
        assert "preamble before the first `##` heading" in warning.message
        assert "`## Description` or `## Context`" in warning.message
        assert "empty-description" not in issues
    else:
        assert "uncomposed-section" not in issues
        assert ("empty-description" in issues) == (not sections)


@pytest.mark.parametrize("status", ["done", "canceled"])
def test_uncomposed_preamble_is_silent_on_terminal_tickets(repo: Path, status: str) -> None:
    cfg = load_config(repo)
    _write_spec_ticket(repo, "Old prose.\n<!-- coga:blackboard -->\n", status=status)

    assert not [i for i in run(cfg).issues if i.kind in {"uncomposed-section", "empty-description"}]


class _FakeResponse:
    def __init__(self, status_code: int, text: str = "") -> None:
        self.status_code = status_code
        self.text = text


def _fake_post_factory(response: _FakeResponse | Exception):
    def fake_post(*args, **kwargs):  # type: ignore[no-untyped-def]
        if isinstance(response, Exception):
            raise response
        return response

    return fake_post


def test_probe_slack_live(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "requests.post",
        _fake_post_factory(_FakeResponse(400, "no_text")),
    )
    status, detail = probe_slack("https://hooks.slack.com/services/x")
    assert status == "live"
    assert "400" in detail


def test_probe_slack_revoked_by_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "requests.post",
        _fake_post_factory(_FakeResponse(404, "no_service")),
    )
    status, _ = probe_slack("https://hooks.slack.com/services/x")
    assert status == "revoked"


@pytest.mark.parametrize(
    "failure",
    [
        requests.ConnectionError("dns fail"),
        # `requests` raises a plain `OSError` for an invalid CA bundle path.
        OSError("Could not find a suitable TLS CA certificate bundle"),
        ValueError("adapter refused the request"),
    ],
)
def test_probe_slack_unreachable(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    monkeypatch.setattr("requests.post", _fake_post_factory(failure))
    status, detail = probe_slack("https://hooks.slack.com/services/x")
    assert status == "unreachable"
    assert type(failure).__name__ in detail


@pytest.mark.parametrize("argv", [["--check-slack"], ["--check-slack", "--json"]])
def test_check_slack_redacts_relative_webhook_path_from_validation_output(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    fake_secret = "C0GA_FAKE_PROBE_TOKEN_42F1D8"
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[notification]\nchannels = ["slack"]\n'
        '[notification.slack]\nwebhook = "env:SLACK_WEBHOOK_URL"\n',
        encoding="utf-8", newline="\n",
    )
    monkeypatch.setenv(
        "SLACK_WEBHOOK_URL",
        f"https://hooks.slack.com/services/TFAKE/BFAKE/{fake_secret}",
    )
    monkeypatch.setattr(
        "requests.post",
        _fake_post_factory(
            requests.exceptions.ProxyError(
                "HTTPSConnectionPool(host='hooks.slack.com', port=443): "
                "Max retries exceeded with url: /services/TFAKE/BFAKE/"
                f"{fake_secret} (Caused by ProxyError('proxy unavailable'))"
            )
        ),
    )
    monkeypatch.chdir(repo)

    assert _main(argv) == 1
    captured = capsys.readouterr()
    for diagnostic in (captured.out, captured.err):
        assert fake_secret not in diagnostic
        assert "/services/" not in diagnostic
    assert "ProxyError" in captured.out
    assert "proxy connection failure" in captured.out


def test_run_check_slack_emits_issue_for_revoked(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Add slack webhook to the repo's config.
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[notification.slack]\nwebhook = "https://hooks.slack.com/services/dead"\n',
        encoding="utf-8", newline="\n",
    )
    monkeypatch.setattr(
        "requests.post",
        _fake_post_factory(_FakeResponse(404, "no_service")),
    )
    cfg = load_config(repo)
    report = run(cfg, check_slack=True)
    kinds = [i.kind for i in report.issues]
    assert "slack-revoked" in kinds


def test_run_check_slack_misconfigured_when_selected_without_webhook(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Selecting Slack but leaving the webhook unset still fails loud."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[notification]\nchannels = ["slack"]\n'
        '[notification.slack]\nwebhook = "env:UNSET_SLACK_WEBHOOK"\n',
        encoding="utf-8", newline="\n",
    )
    monkeypatch.delenv("UNSET_SLACK_WEBHOOK", raising=False)

    def boom(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("must not probe the network with no webhook")

    monkeypatch.setattr("requests.post", boom)
    cfg = load_config(repo)
    report = run(cfg, check_slack=True)
    misconfigured = [i for i in report.issues if i.kind == "slack-misconfigured"]
    assert misconfigured
    assert misconfigured[0].severity == "error"


def test_validate_warns_when_selected_slack_lacks_important_webhook(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[notification]\nchannels = ["slack"]\n'
        '[notification.slack]\nwebhook = "https://hooks.slack.com/services/flow"\n',
        encoding="utf-8", newline="\n",
    )

    def boom(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("the setup warning must not probe the network")

    monkeypatch.setattr("requests.post", boom)
    report = run(load_config(repo))

    issue = next(
        issue for issue in report.issues
        if issue.kind == "slack-important-webhook-unresolved"
    )
    assert issue.severity == "warn"
    assert "important_webhook" in issue.message


def test_validate_skips_important_warning_when_slack_disabled(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[notification]\nchannels = ["slack"]\n'
        '[notification.slack]\nwebhook = "https://hooks.slack.com/services/flow"\n',
        encoding="utf-8", newline="\n",
    )
    (repo / "coga.local.toml").write_text(
        (repo / "coga.local.toml").read_text(encoding="utf-8")
        + "\n[notification.slack]\nenabled = false\n",
        encoding="utf-8", newline="\n",
    )

    report = run(load_config(repo))

    assert all(
        issue.kind != "slack-important-webhook-unresolved"
        for issue in report.issues
    )


def test_task_scoped_validate_includes_important_webhook_warning(
    repo: Path,
) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[notification]\nchannels = ["slack"]\n'
        '[notification.slack]\nwebhook = "https://hooks.slack.com/services/flow"\n',
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="X",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )

    report = validate_task(cfg, created["slug"])

    assert any(
        issue.kind == "slack-important-webhook-unresolved"
        for issue in report.issues
    )


def test_validate_has_no_important_warning_when_webhook_resolves(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[notification]\nchannels = ["slack"]\n'
        '[notification.slack]\n'
        'webhook = "https://hooks.slack.com/services/flow"\n'
        'important_webhook = "https://hooks.slack.com/services/important"\n',
        encoding="utf-8", newline="\n",
    )

    report = run(load_config(repo))

    assert all(
        issue.kind != "slack-important-webhook-unresolved"
        for issue in report.issues
    )


def test_run_no_slack_check_by_default(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[notification.slack]\nwebhook = "https://hooks.slack.com/services/dead"\n',
        encoding="utf-8", newline="\n",
    )

    def boom(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("network must not be called when --check-slack is off")

    monkeypatch.setattr("requests.post", boom)
    cfg = load_config(repo)
    run(cfg)  # must not raise


# --- github preflight (--check-github) --------------------------------------


class _FakeProc:
    def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _fake_subprocess_factory(responses: dict[tuple[str, ...], object]):
    """Dispatch `subprocess.run` by matching the start of its argv.

    A value may be a `_FakeProc` (returned) or an `Exception` (raised, e.g.
    `FileNotFoundError` to model a missing binary). An argv that matches no key
    fails the test — that proves probes we expect to be *skipped* are not run.
    """

    def fake_run(args, **kwargs):  # type: ignore[no-untyped-def]
        # The default script sweep may query local mode policy. It must never
        # run the network/auth probes that these tests expect to be skipped.
        if tuple(args[:2]) == ("git", "-C") and tuple(args[3:]) == (
            "config", "--local", "--bool", "--get", "core.fileMode"
        ):
            return _FakeProc(0, "true\n")
        if tuple(args[:2]) == ("git", "-C") and tuple(args[3:]) == (
            "ls-files", "--stage", "-z", "--", "."
        ):
            return _FakeProc(0, "")
        for key, resp in responses.items():
            if tuple(args[: len(key)]) == key:
                if isinstance(resp, Exception):
                    raise resp
                return resp
        raise AssertionError(f"unexpected subprocess call: {args}")

    return fake_run


def _github_kinds(report) -> list[str]:
    return [i.kind for i in report.issues if i.task == "(github)"]


# --- ticket frontmatter extensions ------------------------------------------


def test_validate_accepts_declared_extension_fields(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[ticket.fields.docket]\ndescription = "d"\n',
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Described.",
    )
    report = run(cfg)
    assert report.issues == []


def test_validate_flags_missing_declared_extension(repo: Path) -> None:
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    # Add the declaration AFTER the ticket exists — simulates declaring a new
    # extension once tickets are already on disk.
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[ticket.fields.docket]\ndescription = "d"\n',
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    report = run(cfg)
    kinds = [(i.kind, i.severity) for i in report.issues]
    assert ("missing-extension", "error") in kinds


def test_validate_warns_orphan_extension(repo: Path) -> None:
    """A field present on disk but not declared in TOML → warn, not error."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[ticket.fields.docket]\ndescription = "d"\n',
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    # Now remove the declaration.
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8").replace(
            '\n[ticket.fields.docket]\ndescription = "d"\n', ""
        ),
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    report = run(cfg)
    orphans = [i for i in report.issues if i.kind == "orphan-extension"]
    assert orphans, [i.kind for i in report.issues]
    assert all(i.severity == "warn" for i in orphans)


def test_validate_flags_enum_violation(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + (
            "\n[ticket.fields.priority]\n"
            'description = "p"\n'
            'values = ["P0", "P1", "P2"]\n'
            'default = "P2"\n'
        ),
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name=None,
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ref = list_tasks(cfg)[0]
    t = Ticket.read(ref.ticket_path)
    t.frontmatter["priority"] = "P9"
    t.write(ref.ticket_path)
    report = run(cfg)
    assert any(
        i.kind == "bad-extension-value" and i.severity == "error"
        for i in report.issues
    ), [(i.kind, i.severity) for i in report.issues]


def test_validate_allows_empty_extension_value(repo: Path) -> None:
    """Empty extension values are fine at validate time — they only block
    `coga launch` when the field is `required = true`."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + (
            "\n[ticket.fields.priority]\n"
            'description = "p"\n'
            'values = ["P0", "P1"]\n'
            "required = true\n"
        ),
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Described.",
    )
    report = run(cfg)
    assert report.issues == []


def _write_workflow_less_task(repo: Path, slug: str, status: str) -> Path:
    """Write a workflow-less, undescribed task directly to disk."""
    task_dir = repo / "tasks" / slug
    task_dir.mkdir(parents=True)
    (task_dir / "ticket.md").write_text(dedent(f"""
        ---
        title: X
        status: {status}
        owner: marc
        workflow: null
        ---

        ## Description

        <!-- coga:blackboard -->

        # Blackboard
    """).lstrip(), encoding="utf-8", newline="\n")
    return task_dir


@pytest.mark.parametrize("status", ["active", "blocked"])
def test_workflow_less_live_ticket_is_a_valid_stub(repo: Path, status: str) -> None:
    """A live ticket without a workflow is a stub: valid, refused at launch."""
    cfg = load_config(repo)
    _write_workflow_less_task(repo, "stub-x", status)
    report = run(cfg)
    assert not [i for i in report.issues if i.severity == "error"], report.issues
    assert "active-no-workflow" not in [i.kind for i in report.issues]


def test_active_bare_workflow_without_step_is_valid(repo: Path) -> None:
    """A bare-string `workflow:` is frozen, with its step, at launch."""
    cfg = load_config(repo)
    task_dir = _write_workflow_less_task(repo, "bare-x", "active")
    path = task_dir / "ticket.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "workflow: null", "workflow: code/with-review"
        ),
        encoding="utf-8", newline="\n",
    )
    report = run(cfg)
    assert not [
        i for i in report.issues if i.task == "bare-x" and i.severity == "error"
    ], report.issues


@pytest.mark.parametrize("status", ["draft", "paused"])
def test_removed_statuses_are_invalid_with_migration_hint(
    repo: Path, status: str
) -> None:
    cfg = load_config(repo)
    _write_workflow_less_task(repo, "legacy-x", status)
    issue = next(i for i in run(cfg).issues if i.kind == "invalid-status")
    assert issue.severity == "error"
    assert f"`{status}` was removed" in issue.message
    assert "bootstrap/migrate-removed-statuses -- --apply" in issue.message


def test_validate_requires_a_main_agent_once_a_step_is_seeded(repo: Path) -> None:
    """A stepped live ticket names the agent it routes to; a stepless one need not."""
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="X",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        status="active",
        description="Described.",
    )
    path = created["path"] / "ticket.md"
    ticket = Ticket.read(path)
    assert ticket.agent == "claude"
    assert not [i for i in run(cfg).issues if i.task == created["slug"]]

    # Stepless, with a bare ref: launch fills `agent:` when it seeds the step.
    ticket.frontmatter.pop("agent")
    ticket.frontmatter.pop("step")
    ticket.frontmatter["workflow"] = "code/with-review"
    ticket.write(path)
    assert not [
        i for i in run(cfg).issues
        if i.task == created["slug"] and i.severity == "error"
    ]

    # A hand-authored stepped ticket without one is an error.
    created_again = create_task(
        cfg=cfg,
        title="Y",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        status="active",
        description="Described.",
    )
    stepped = Ticket.read(created_again["path"] / "ticket.md")
    stepped.frontmatter.pop("agent")
    stepped.write(created_again["path"] / "ticket.md")
    issue = next(
        issue for issue in run(cfg).issues if issue.kind == "missing-main-agent"
    )
    assert issue.severity == "error"
    assert "has a `step:` but no `agent:`" in issue.message


def test_workflow_less_done_is_not_flagged(repo: Path) -> None:
    """A `done` workflow-less task is finished and immutable — flagging it
    would only nag history. It is left alone."""
    cfg = load_config(repo)
    _write_workflow_less_task(repo, "finished-x", "done")
    report = run(cfg)
    assert "active-no-workflow" not in [i.kind for i in report.issues]


def test_removed_in_progress_status_is_invalid_with_migration_hint(repo: Path) -> None:
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="X",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ref = list_tasks(cfg)[0]
    ticket = Ticket.read(ref.ticket_path)
    ticket.frontmatter["status"] = "in_progress"
    ticket.write(ref.ticket_path)

    report = run(cfg)

    issues = [i for i in report.issues if i.kind == "invalid-status"]
    assert len(issues) == 1
    assert issues[0].severity == "error"
    assert "`coga/lifecycle`" in issues[0].message


def _write_full_task(repo: Path, rel: str, title: str = "X") -> Path:
    """A complete, schema-clean task dir at `tasks/<rel>` (rel may be nested)."""
    task_dir = repo / "tasks" / rel
    task_dir.mkdir(parents=True)
    (task_dir / "ticket.md").write_text(dedent(f"""
        ---
        title: {title}
        status: active
        owner: marc
        agent: claude
        workflow: null
        ---

        ## Description

        <!-- coga:blackboard -->

        # Blackboard
    """).lstrip(), encoding="utf-8", newline="\n")
    return task_dir


def test_nested_task_validates_clean(repo: Path) -> None:
    cfg = load_config(repo)
    _write_full_task(repo, "auto/digest-sweep", title="Digest sweep")
    report = run(cfg)
    assert [i for i in report.issues if i.severity == "error"] == []
    assert report.ok_count == 1


def test_same_leaf_name_in_different_directories_validates_clean(repo: Path) -> None:
    # A leaf name reused across two directories is no longer a collision — the
    # path under `tasks/` disambiguates, so validate reports no duplicate.
    cfg = load_config(repo)
    _write_full_task(repo, "marketing/dup-task")
    _write_full_task(repo, "eng/dup-task")
    report = run(cfg)
    assert "duplicate-slug" not in [i.kind for i in report.issues]


def test_loose_file_form_ticket_is_one_error_naming_the_migration(repo: Path) -> None:
    """A loose `tasks/<slug>.md` is the retired file-form ticket shape: validate
    reports it as one error naming the path and the fix instead of crashing."""
    cfg = load_config(repo)
    _write_full_task(repo, "kept")
    loose = repo / "tasks" / "loose.md"
    loose.write_text(
        (repo / "tasks" / "kept" / "ticket.md").read_text(encoding="utf-8"),
        encoding="utf-8",
        newline="\n",
    )

    report = run(cfg)

    issues = [i for i in report.issues if i.kind == "file-form-ticket"]
    assert len(issues) == 1
    assert issues[0].severity == "error"
    assert "loose.md" in issues[0].message
    assert "bootstrap/migrate" in issues[0].message
    assert [i.kind for i in report.issues if i.severity == "error"] == [
        "file-form-ticket"
    ]


def test_duplicate_drain_position_in_one_directory_warns(repo: Path) -> None:
    """Two tasks numbered the same is the one ambiguous ordering case.

    The sort still produces an answer (it falls back to creation time), so
    without a warning a pipeline runs in an order nobody chose.
    """
    cfg = load_config(repo)
    _write_full_task(repo, "v2/1-schema")
    _write_full_task(repo, "v2/1-seed")
    _write_full_task(repo, "v2/2-migrate")

    report = run(cfg)

    dupes = [i for i in report.issues if i.kind == "duplicate-task-number"]
    assert len(dupes) == 1
    assert dupes[0].task == "v2"
    assert dupes[0].severity == "warn"
    assert "1-schema, 1-seed" in dupes[0].message
    assert "position 1" in dupes[0].message
    # A warning, not an error: the tasks themselves are structurally fine.
    assert [i for i in report.issues if i.severity == "error"] == []
    assert report.ok_count == 3


def test_gaps_and_unnumbered_siblings_are_not_flagged(repo: Path) -> None:
    """Both are deliberate layouts — a deleted step, and a scratch ticket."""
    cfg = load_config(repo)
    _write_full_task(repo, "v2/1-schema")
    _write_full_task(repo, "v2/2-migrate")
    _write_full_task(repo, "v2/5-cutover")
    _write_full_task(repo, "v2/spike-idea")

    report = run(cfg)

    assert [i for i in report.issues if i.kind == "duplicate-task-number"] == []


def test_same_number_in_different_directories_is_not_a_collision(repo: Path) -> None:
    """Numbering is per-directory — two pipelines each get their own `1-`."""
    cfg = load_config(repo)
    _write_full_task(repo, "v2/1-schema")
    _write_full_task(repo, "marketing/1-brief")

    report = run(cfg)

    assert [i for i in report.issues if i.kind == "duplicate-task-number"] == []


def test_top_level_numbering_is_not_checked(repo: Path) -> None:
    """`tasks/` is not a pipeline, so a top-level `1-` is just a name."""
    cfg = load_config(repo)
    _write_full_task(repo, "1-alpha")
    _write_full_task(repo, "1-beta")

    report = run(cfg)

    assert [i for i in report.issues if i.kind == "duplicate-task-number"] == []


# --- simplified format: rejected metadata and the activation invariant --------


@pytest.mark.parametrize("removed", ["slug", "human", "assignee", "watchers"])
def test_validate_rejects_removed_metadata_by_name(repo: Path, removed: str) -> None:
    """Removed metadata is an error, not a warn-level orphan extension.

    That severity is what makes every Coga writer refuse the ticket instead of
    perpetuating the old shape, so it is asserted directly.
    """
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="X",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ticket = Ticket.read(created["path"] / "ticket.md")
    ticket.frontmatter[removed] = "marc"
    ticket.write(created["path"] / "ticket.md")

    issue = next(
        issue
        for issue in run(cfg).issues
        if issue.kind == "removed-ticket-field"
    )
    assert issue.severity == "error"
    assert removed in issue.message
    assert "simplified ticket format" in issue.message


def test_validate_rejects_an_unconfigured_selected_agent(repo: Path) -> None:
    """Deleting a selected agent's config breaks a real routing input."""
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="X",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ticket = Ticket.read(created["path"] / "ticket.md")
    ticket.frontmatter["agent"] = "gone"
    ticket.write(created["path"] / "ticket.md")

    issue = next(
        issue for issue in run(cfg).issues if issue.kind == "unknown-agent"
    )
    assert issue.severity == "error"
    assert "restore its `[agents.*]` table" in issue.message


def test_validate_reports_an_underivable_operator(repo: Path) -> None:
    """A live ticket at a step with no frozen workflow is a structural error."""
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="X",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ticket = Ticket.read(created["path"] / "ticket.md")
    ticket.frontmatter["status"] = "active"
    ticket.frontmatter["workflow"] = "code/with-review"  # unfrozen, but stepped
    ticket.write(created["path"] / "ticket.md")

    issue = next(
        issue
        for issue in run(cfg).issues
        if issue.kind == "unresolvable-operator"
    )
    assert issue.severity == "error"
    assert "will not guess a routing role" in issue.message


def test_validate_reports_the_retired_human_role_in_a_frozen_snapshot(
    repo: Path,
) -> None:
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg,
        title="X",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ticket = Ticket.read(created["path"] / "ticket.md")
    assert isinstance(ticket.workflow, dict)
    ticket.workflow["steps"][0]["assignee"] = "human"
    ticket.write(created["path"] / "ticket.md")

    kinds = {issue.kind for issue in run(cfg).issues if issue.severity == "error"}
    assert "bad-shape" in kinds


def test_validate_accepts_a_ticket_with_no_optional_declarations(repo: Path) -> None:
    """The minimal stub shape passes cleanly."""
    cfg = load_config(repo)
    path = repo / "tasks" / "minimal" / "ticket.md"
    _write(
        path,
        """
        ---
        title: Minimal
        status: active
        owner: marc
        workflow: null
        ---

        ## Description

        Capture the idea.

        ## Context

        <!-- coga:blackboard -->

        Nothing yet.
        """,
    )

    assert not [issue for issue in run(cfg).issues if issue.task == "minimal"]


@pytest.mark.parametrize("module_entry", [False, True])
def test_validation_entries_fix_only_selected_ticket_without_user_or_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, module_entry: bool,
) -> None:
    import json
    import os
    import subprocess
    import sys
    root = tmp_path / "coga"
    _write(root / "coga.toml", 'version = 1\n[git]\nenabled = true\n[notification]\nchannels = []\n')
    content = '---\ntitle: Kept title\nstatus: active\nowner: tester\nworkflow: null\n---\n\n## Description\nKeep this exact body.\n'
    selected = root / "tasks" / "selected" / "ticket.md"
    unrelated = root / "tasks" / "unrelated" / "ticket.md"
    _write(selected, content)
    _write(unrelated, content)
    _write(root / "log.md", "Unpublished audit\n")
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"), TERM="dumb")
    env.pop("SLACK_WEBHOOK_URL", None)
    argv = ["-m", "coga.validate"] if module_entry else ["-m", "coga.cli", "validate"]
    result = subprocess.run([sys.executable, *argv, "--task", "selected", "--fix", "--json"],
                            cwd=root, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok_count"] == 1
    assert [f["kind"] for f in payload["fixes"]] == ["blackboard-fence"]
    assert selected.read_text().startswith(content.rstrip("\n") + "\n\n<!-- coga:blackboard -->")
    assert unrelated.read_text() == content
    assert (root / "log.md").read_text() == "Unpublished audit\n"


def test_validation_entries_do_not_mask_internal_value_errors(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    from coga.cli import app
    import coga.validate as validate_module

    def broken(*args, **kwargs):
        raise ValueError("internal; failure")

    monkeypatch.setattr(validate_module, "run", broken)
    monkeypatch.chdir(repo)

    with pytest.raises(ValueError, match="internal; failure"):
        _main(["--json"])
    result = CliRunner().invoke(app, ["validate", "--json"])
    assert isinstance(result.exception, ValueError)
    assert result.exit_code != 2


@pytest.mark.parametrize("assignee,diagnostic", [
    ("agent", "Cannot read workflow script"),
    ("owner", "an owner step cannot declare run"),
])
def test_validate_checks_run_entry_and_inherited_role(repo, assignee, diagnostic):
    _write(
        repo / "workflows" / "check-run.md",
        f"""
        ---
        name: check-run
        steps:
          - name: prepare
            assignee: {assignee}
          - name: compute
            run: fixture/compute
        ---
        ## prepare

        Prepare the check.
        """,
    )
    _write(
        repo / "tasks" / "check" / "ticket.md",
        """
        ---
        title: Check
        status: active
        owner: marc
        workflow: check-run
        ---
        ## Description

        Check script routing.

        <!-- coga:blackboard -->
        """,
    )
    report = validate_task(load_config(repo), "check")
    errors = [issue.message for issue in report.issues if issue.severity == "error"]
    assert any(diagnostic in message for message in errors), errors


@pytest.mark.parametrize("legacy_section", [True, False])
def test_renamed_step_uses_its_legacy_section(repo: Path, legacy_section: bool) -> None:
    workflow_path = _write_contextless_release_workflow(repo)
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="Release",
        workflow_name="custom/release",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    legacy = "\n## release\n\nOld step name: follow the ship script.\n" if legacy_section else ""
    _write(workflow_path, f"""
        ---
        name: custom/release
        description: Release workflow.
        steps:
          - name: ship
            assignee: agent
        ---

        ## ship

        Ship the release.
    """)
    workflow_path.write_text(workflow_path.read_text() + legacy)

    kinds = [issue.kind for issue in run(load_config(repo)).issues]

    assert ("missing-step-instructions" in kinds) is not legacy_section


def _write_frozen_ticket(
    repo: Path, slug: str, *, status: str = "active", scripts: bool = False,
    open_branch: bool = False, workflow: str = "code/design-then-implement",
) -> None:
    script_lines = (
        "  enter: git/ticket-enter\n  exit: git/ticket-exit\n" if scripts else ""
    )
    branch_step = (
        "  - name: open-branch\n    assignee: agent\n    run: git/open-branch\n"
        if open_branch else ""
    )
    (repo / "tasks" / slug).mkdir(parents=True, exist_ok=True)
    (repo / "tasks" / slug / "ticket.md").write_text(
        "---\n"
        "title: X\n"
        f"status: {status}\n"
        "owner: marc\n"
        "agent: claude\n"
        "workflow:\n"
        f"  name: {workflow}\n"
        f"{script_lines}"
        "  steps:\n"
        f"{branch_step}"
        "  - name: implement\n"
        "    assignee: agent\n"
        f"step: 1 ({'open-branch' if open_branch else 'implement'})\n"
        "---\n\n## Description\n\nWork.\n\n<!-- coga:blackboard -->\n",
        encoding="utf-8", newline="\n",
    )


def _stale_workflow(report) -> list[str]:
    return [i.task for i in report.issues if i.kind == "stale-workflow"]


def test_snapshot_missing_definition_step_scripts_warns(repo: Path) -> None:
    _write_frozen_ticket(repo, "old")
    _write_frozen_ticket(repo, "new", scripts=True)
    _write_frozen_ticket(repo, "finished", status="done")
    issues = [i for i in run(load_config(repo)).issues if i.kind == "stale-workflow"]
    assert [i.task for i in issues] == ["old"]
    assert issues[0].severity == "warn"
    assert "coga/git" in issues[0].message


def test_snapshot_with_open_branch_step_warns(repo: Path) -> None:
    # code/with-review in the fixture declares no step scripts; the
    # `open-branch` step alone marks the snapshot as pre-step-script.
    _write_frozen_ticket(repo, "branchy", open_branch=True, workflow="code/with-review")
    _write_frozen_ticket(repo, "plain", workflow="code/with-review")
    assert _stale_workflow(run(load_config(repo))) == ["branchy"]


# --- created: ---------------------------------------------------------------


def _created_issues(repo: Path, created_line: str | None) -> list:
    cfg = load_config(repo)
    made = create_task(
        cfg=cfg,
        title="Stamped",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Described.",
    )
    path = Path(made["path"]) / "ticket.md"
    lines = [
        line for line in path.read_text(encoding="utf-8").splitlines(keepends=True)
        if not line.startswith("created:")
    ]
    if created_line is not None:
        at = next(i for i, line in enumerate(lines) if line.startswith("owner:"))
        lines.insert(at + 1, created_line + "\n")
    path.write_text("".join(lines), encoding="utf-8", newline="\n")
    report = run(cfg)
    return [issue for issue in report.issues if issue.task == made["slug"]]


def test_validate_accepts_created_written_by_create(repo: Path) -> None:
    assert _created_issues(repo, "created: 2026-12-05 22:41") == []


def test_validate_accepts_an_absent_created(repo: Path) -> None:
    # Older tickets carry no `created:` until the log migration backfills it.
    assert _created_issues(repo, None) == []


@pytest.mark.parametrize(
    "line",
    [
        "created: 2026-12-5 22:41",  # not zero-padded
        "created: '2026-12-05 22:41 '",  # quoted with padding
        "created: 2026-13-05 22:41",  # string-shaped but not a real time
        "created: 2026-12-05T22:41:00Z",  # YAML loads an ISO stamp as datetime
        "created: 20261205",  # int
    ],
)
def test_validate_reports_invalid_created(repo: Path, line: str) -> None:
    issues = _created_issues(repo, line)
    assert [(i.kind, i.severity) for i in issues] == [("invalid-created", "error")]
    assert "YYYY-MM-DD HH:MM" in issues[0].message


def test_validate_reports_impossible_yaml_date_and_keeps_scanning(
    repo: Path,
) -> None:
    """`created: 2026-02-30` fails inside PyYAML's date constructor."""
    cfg = load_config(repo)
    sibling = create_task(
        cfg=cfg,
        title="Sibling",
        workflow_name="code/with-review",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        description="Described.",
    )
    sibling_path = Path(sibling["path"]) / "ticket.md"
    sibling_path.write_text(
        sibling_path.read_text(encoding="utf-8").replace(
            "status: active\n", "status: active\nbogus: 1\n"
        ),
        encoding="utf-8",
        newline="\n",
    )

    issues = _created_issues(repo, "created: 2026-02-30")

    assert [i.kind for i in issues] == ["bad-frontmatter"]
    # The scan continued past the broken ticket.
    report = run(cfg)
    assert any(
        i.task == sibling["slug"] and i.kind == "orphan-extension"
        for i in report.issues
    )
