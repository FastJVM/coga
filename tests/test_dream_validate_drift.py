from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest

from packaged import validate_drift

VALIDATE_DRIFT = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "coga"
    / "resources"
    / "templates"
    / "coga"
    / "bootstrap"
    / "skills"
    / "bootstrap"
    / "dream"
    / "tasks"
    / "validate-drift"
)
VALIDATE_SOURCE = (
    Path(__file__).resolve().parents[1] / "src" / "coga" / "validate.py"
)

from packaged_code import packaged_path

VALIDATE_DRIFT_RUN = packaged_path("bootstrap", "skills", "bootstrap", "dream", "tasks", "validate-drift", "run.py")


def _source_pythonpath() -> str:
    src_path = str(Path(__file__).resolve().parents[1] / "src")
    existing_pythonpath = os.environ.get("PYTHONPATH")
    if not existing_pythonpath:
        return src_path
    return src_path + os.pathsep + existing_pythonpath


def _emitted_validator_kind_samples() -> set[str]:
    """Derive literal kinds and one sample for every dynamic kind family."""
    tree = ast.parse(VALIDATE_SOURCE.read_text(encoding="utf-8"))
    kinds: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.keyword) or node.arg != "kind":
            continue
        value = node.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            kinds.add(value.value)
            continue
        if isinstance(value, ast.JoinedStr):
            parts: list[str] = []
            for part in value.values:
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    parts.append(part.value)
                elif isinstance(part, ast.FormattedValue):
                    parts.append("dynamic-kind")
                else:
                    raise AssertionError(
                        f"unsupported validator kind f-string part: {ast.dump(part)}"
                    )
            kinds.add("".join(parts))
            continue
        raise AssertionError(
            "unsupported validator kind expression; extend the coverage "
            f"derivation for {ast.dump(value)}"
        )
    return kinds


ACTION_DIRECT_FIX = validate_drift.ACTION_DIRECT_FIX
ACTION_HUMAN_NEEDED = validate_drift.ACTION_HUMAN_NEEDED
ACTION_PR_PROPOSAL = validate_drift.ACTION_PR_PROPOSAL
ValidationFix = validate_drift.ValidationFix
ValidationIssue = validate_drift.ValidationIssue
build_validate_command = validate_drift.build_validate_command
classify_issue = validate_drift.classify_issue
commit_and_push_fixes = validate_drift.commit_and_push_fixes


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


def _seed_repo(root: Path) -> Path:
    coga_os = root / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        default_status = "draft"

        [notification.slack]
        enabled = false

        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"

        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    task = coga_os / "tasks" / "broken-context"
    _write(
        task / "ticket.md",
        """
        ---
        title: Broken Context
        status: active
        owner: marc
        contexts:
          - missing/context
        ---

        ## Description

        Exercise validate-drift.
        """,
    )
    _write(task / "blackboard.md", "Initial blackboard.\n")
    _write(task / "log.md", "")
    return coga_os


def test_build_validate_command_uses_deterministic_json_surface() -> None:
    cmd = build_validate_command(fix=True)
    assert cmd[:4] == [sys.executable, "-m", "coga.validate", "--json"]
    assert "--fix" in cmd
    assert "--check-slack" not in cmd


def test_classifies_blackboard_fence_as_direct_fix() -> None:
    # v2 single-file: the auto-fixable issue is a missing blackboard fence,
    # which `coga validate --fix` appends to ticket.md. (There is no per-task
    # log.md / blackboard.md to recreate anymore.)
    classified = classify_issue(
        ValidationIssue(
            kind="blackboard-fence",
            task="broken-task",
            message="ticket.md must contain exactly one blackboard fence",
            severity="error",
        )
    )

    assert classified.action == ACTION_DIRECT_FIX
    assert "coga validate --fix" in classified.remediation


def test_classifies_recurring_template_fence_as_pr_proposal_not_direct_fix() -> None:
    # A template usually loses its fence because a firing overwrote it, so the
    # `blackboard-fence` direct fix — append a fence to the end — would freeze
    # that run's notes in place as the template's instructions.
    classified = classify_issue(
        ValidationIssue(
            kind="recurring-template-fence",
            task="recurring/rebase-stale-worktrees",
            message="must contain exactly one blackboard fence; found 0",
            severity="error",
        )
    )

    assert classified.action == ACTION_PR_PROPOSAL
    assert "git history" in classified.remediation
    assert "Do not run `coga validate --fix`" in classified.remediation


def test_classifies_missing_ticket_as_human_needed() -> None:
    # The only required per-task file is ticket.md — never recreated from
    # inference, so a missing one is human-needed.
    classified = classify_issue(
        ValidationIssue(
            kind="missing-file",
            task="broken-task",
            message="missing ticket.md",
            severity="error",
        )
    )

    assert classified.action == validate_drift.ACTION_HUMAN_NEEDED
    assert "`ticket.md` is the source of truth" in classified.remediation


def test_classifies_broken_refs_as_pr_proposal() -> None:
    classified = classify_issue(
        ValidationIssue(
            kind="broken-context",
            task="broken-task",
            message="context 'missing/context' does not exist",
            severity="error",
        )
    )

    assert classified.action == ACTION_PR_PROPOSAL
    assert "Open a small PR" in classified.remediation


def test_classifies_uncomposed_section_as_pr_proposal() -> None:
    classified = classify_issue(
        ValidationIssue(
            kind="uncomposed-section",
            task="autofix/sweep-crash",
            message="ticket body has sections no launch prompt carries: `## What broke`",
            severity="warn",
        )
    )

    assert classified.action == ACTION_PR_PROPOSAL
    assert "demoting each named `##` heading to `###`" in classified.remediation


def test_packaged_script_mode_failure_needs_package_remediation() -> None:
    classified = classify_issue(
        ValidationIssue(
            kind="non-executable-script",
            task="bootstrap/skills/coga/gmail/gmail.py",
            message="installed package script is not executable",
            severity="error",
        )
    )

    assert classified.action == ACTION_HUMAN_NEEDED
    assert "upgrade" in classified.remediation.lower()
    assert "upstream Coga" in classified.remediation


def test_classifies_large_blackboard_as_owner_state_edit() -> None:
    classified = classify_issue(
        ValidationIssue(
            kind="large-blackboard",
            task="marketing/phase-0-audit",
            message="blackboard region is 58 KiB (warn above 32 KiB)",
            severity="warn",
        )
    )

    assert classified.action == ACTION_HUMAN_NEEDED
    assert "coga/blackboard" in classified.remediation
    assert "owner" in classified.remediation.lower()
    assert "coga/state-publication" in classified.remediation
    assert "no branch or PR" in classified.remediation
    assert "done" in classified.remediation
    assert "retirement" in classified.remediation
    # Every task already is `<slug>/ticket.md`; the remedy must not tell Dream
    # to promote one into a directory.
    assert "file-form" not in classified.remediation
    assert "promote" not in classified.remediation
    assert "sibling attachments" in classified.remediation
    assert "unattached context" in classified.remediation
    assert "## Superseded designs" in classified.remediation
    assert "do not delete" in classified.remediation.lower()


def test_classifies_unsynthesized_draft_blackboard_as_owner_state_edit() -> None:
    classified = classify_issue(
        ValidationIssue(
            kind="unsynthesized-draft-blackboard",
            task="draft-task",
            message="draft blackboard still contains ## Evaluator review",
            severity="error",
        )
    )

    assert classified.action == ACTION_HUMAN_NEEDED
    assert "owner" in classified.remediation.lower()
    assert "ticket body" in classified.remediation
    assert "## Production notes" in classified.remediation
    assert "do not discard ambiguous content" in classified.remediation
    assert "coga/state-publication" in classified.remediation
    assert "no branch or PR" in classified.remediation


def test_blackboard_state_edits_stay_out_of_pr_report_bucket() -> None:
    classified = validate_drift.classify_issues(
        [
            ValidationIssue(kind, "draft-task", "needs cleanup", "warn")
            for kind in ("large-blackboard", "unsynthesized-draft-blackboard")
        ]
        + [ValidationIssue("broken-context", "other-task", "missing context", "error")]
    )

    report = validate_drift.render_blackboard_report(
        classified,
        generated_at="2026-10-27T00:00:00Z",
        command=build_validate_command(fix=False),
    )
    proposal_bucket, human_bucket = report.split("### PR Proposal\n", 1)[1].split(
        "### Human Needed\n", 1
    )

    assert "0 direct fix, 1 PR proposal, 2 human-needed" in report
    assert "`broken-context`" in proposal_bucket
    for kind in ("large-blackboard", "unsynthesized-draft-blackboard"):
        assert f"`{kind}`" not in proposal_bucket
        assert f"`{kind}`" in human_bucket


def test_classifies_recurring_state_stuck_as_human_needed() -> None:
    classified = classify_issue(
        ValidationIssue(
            kind="recurring-state-stuck",
            task="dev-update-2026-06-07",
            message="finished without advancing declared state key(s) last_commit",
            severity="warn",
        )
    )

    assert classified.action == ACTION_HUMAN_NEEDED
    assert "parent recurring blackboard" in classified.remediation


@pytest.mark.parametrize(
    "kind",
    [
        "bad-recurring-template",
        "broken-recurring-template-skill",
        "broken-workflow",
        "conflicting-delegate-script",
        "duplicate-slug",
        "duplicate-task-number",
        "invalid-recurring-schedule",
        "invalid-delegate-owner",
        "invalid-period-generation-owner",
        "missing-step-instructions",
        "non-executable-script",
        "script-backed-delegate-target",
        "unrunnable-script-entry-point",
    ],
)
def test_classifies_file_backed_validator_drift_as_pr_proposal(kind: str) -> None:
    classified = classify_issue(
        ValidationIssue(
            kind=kind,
            task="broken-task",
            message="drift",
            severity="error",
        )
    )

    assert classified.action == ACTION_PR_PROPOSAL
    assert "Unknown validator issue kind" not in classified.remediation


@pytest.mark.parametrize(
    "kind",
    [
        "empty-description",
        "github-gh-auth",
        "github-gh-installed",
        "github-git-auth",
        "github-git-branch-current",
        "github-git-branch-state-only-drift",
        "github-git-remote",
        "missing-user",
        "unresolvable-step-assignee",
        "unset-secret-env",
    ],
)
def test_classifies_operator_environment_drift_as_human_needed(kind: str) -> None:
    classified = classify_issue(
        ValidationIssue(
            kind=kind,
            task="(config)",
            message="drift",
            severity="error",
        )
    )

    assert classified.action == ACTION_HUMAN_NEEDED
    assert "Unknown validator issue kind" not in classified.remediation


def test_classifier_explicitly_covers_every_emitted_validator_kind() -> None:
    kinds = _emitted_validator_kind_samples()

    unknown = [
        kind
        for kind in sorted(kinds)
        if "Unknown validator issue kind"
        in classify_issue(
            ValidationIssue(kind=kind, task="task", message="drift", severity="error")
        ).remediation
    ]

    assert unknown == []


def test_worker_appends_validate_result_to_blackboard(tmp_path: Path) -> None:
    coga_os = _seed_repo(tmp_path)
    blackboard = coga_os / "tasks" / "broken-context" / "blackboard.md"
    env = os.environ.copy()
    env.update(
        {
            "COGA_TASK_SLUG": "validate-drift-child",
            "COGA_TASK_DIR": str((coga_os / "tasks" / "broken-context").resolve()),
            "COGA_TASK_BLACKBOARD": str(blackboard.resolve()),
            "COGA_COGA_OS_ROOT": str(coga_os.resolve()),
            "COGA_REPO_ROOT": str(tmp_path.resolve()),
            "PYTHONPATH": _source_pythonpath(),
        }
    )

    result = subprocess.run(
        [
            sys.executable,
            str(VALIDATE_DRIFT_RUN),
            "--cwd",
            str(tmp_path),
            "--no-fix",
        ],
        check=False,
        capture_output=True,
        text=True, encoding="utf-8",
        env=env,
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    text = blackboard.read_text(encoding="utf-8")
    assert "## Dream Skill: validate-drift" in text
    assert "Task: `validate-drift-child`" in text
    assert "`broken-context`: `broken-context` (error)" in text
    assert "PR Proposal" in text
    assert "Command: `" in text


def test_worker_refuses_blackboard_outside_tasks_tree(tmp_path: Path) -> None:
    """An inherited blackboard path outside `tasks/` falls back to stdout.

    A worker run from a stateless bootstrap session used to inherit that
    session's ticket path — a *packaged* resource under
    `src/coga/resources/templates/` — and append its run report to it, dirtying
    a file that ships in the wheel. `build_task_env` no longer hands a bootstrap
    target a blackboard at all; this is the reading half of the same boundary,
    for a value inherited from a process that predates it.
    """
    coga_os = _seed_repo(tmp_path)
    packaged = (
        tmp_path
        / "src"
        / "coga"
        / "resources"
        / "templates"
        / "coga"
        / "bootstrap"
        / "orient"
        / "ticket.md"
    )
    _write(packaged, "---\ntitle: Orient\n---\n\nbody\n")
    before = packaged.read_text(encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "COGA_TASK_SLUG": "bootstrap/orient",
            "COGA_TASK_DIR": str(packaged.parent.resolve()),
            "COGA_TASK_BLACKBOARD": str(packaged.resolve()),
            "COGA_COGA_OS_ROOT": str(coga_os.resolve()),
            "COGA_REPO_ROOT": str(tmp_path.resolve()),
            "PYTHONPATH": _source_pythonpath(),
        }
    )

    result = subprocess.run(
        [
            sys.executable,
            str(VALIDATE_DRIFT_RUN),
            "--cwd",
            str(tmp_path),
            "--no-fix",
        ],
        check=False,
        capture_output=True,
        text=True, encoding="utf-8",
        env=env,
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    assert packaged.read_text(encoding="utf-8") == before
    assert "## Dream Skill: validate-drift" in result.stdout
    assert "COGA_TASK_BLACKBOARD" in result.stderr


def test_worker_refuses_blackboard_from_another_checkout(tmp_path: Path) -> None:
    """A blackboard in a *different* repo's `tasks/` tree falls back to stdout.

    This is the shape a `pytest` run inside `coga launch` produces: the worker
    validates a fixture repo under `/tmp` while the inherited
    `COGA_TASK_BLACKBOARD` still points at the live outer ticket. That path sits
    inside a `tasks/` tree, so the tasks-tree check alone waves it through —
    which is how twenty-plus fixture reports reached live tickets. The report
    belongs to the repo the worker is operating on.
    """
    coga_os = _seed_repo(tmp_path)
    outer = tmp_path / "outer-repo" / "coga" / "tasks" / "live-ticket.md"
    _write(outer, "---\ntitle: Live\n---\n\n<!-- coga:blackboard -->\n")
    before = outer.read_text(encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "COGA_TASK_SLUG": "live-ticket",
            "COGA_TASK_DIR": str(outer.parent.resolve()),
            "COGA_TASK_BLACKBOARD": str(outer.resolve()),
            "COGA_COGA_OS_ROOT": str((tmp_path / "outer-repo" / "coga").resolve()),
            "COGA_REPO_ROOT": str((tmp_path / "outer-repo").resolve()),
            "PYTHONPATH": _source_pythonpath(),
        }
    )

    result = subprocess.run(
        [
            sys.executable,
            str(VALIDATE_DRIFT_RUN),
            "--cwd",
            str(tmp_path),
            "--no-fix",
        ],
        check=False,
        capture_output=True,
        text=True, encoding="utf-8",
        env=env,
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    assert outer.read_text(encoding="utf-8") == before
    assert "## Dream Skill: validate-drift" in result.stdout
    assert "COGA_TASK_BLACKBOARD" in result.stderr
    assert str((coga_os / "tasks").resolve()) in result.stderr


def test_worker_refuses_blackboard_when_target_root_is_unknown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The reading-side guard fails closed for the original direct-test shape.

    The leaking test drove the worker in-process against a bare temp directory,
    with the validator itself mocked. There is no `coga.toml` from which to
    discover the target checkout, so an inherited outer blackboard must be
    refused rather than escaping the containment check.
    """
    fixture_cwd = tmp_path / "fixture"
    fixture_cwd.mkdir()
    outer = tmp_path / "outer-repo" / "coga" / "tasks" / "live-ticket.md"
    _write(outer, "---\ntitle: Live\n---\n\n<!-- coga:blackboard -->\n")
    before = outer.read_text(encoding="utf-8")
    monkeypatch.setenv("COGA_TASK_BLACKBOARD", str(outer.resolve()))
    monkeypatch.setenv("COGA_TASK_SLUG", "live-ticket")
    monkeypatch.setattr(
        validate_drift,
        "run_validate_json",
        lambda **kwargs: (
            {"fixes": [], "issues": []},
            ["coga", "validate", "--json"],
        ),
    )

    result = validate_drift.run_validate_drift_recipe(
        None,  # type: ignore[arg-type]
        ["--cwd", str(fixture_cwd), "--no-fix"],
    )

    captured = capsys.readouterr()
    assert result == 0
    assert outer.read_text(encoding="utf-8") == before
    assert "## Dream Skill: validate-drift" in captured.out
    assert "target Coga root could not be discovered" in captured.err


def test_worker_fix_repairs_missing_files_and_posts_summary(tmp_path: Path) -> None:
    from coga.taskfile import fence_count

    coga_os = _seed_repo(tmp_path)
    task = coga_os / "tasks" / "broken-context"
    # Single-file format: the deterministic drift `--fix` repairs is a ticket.md
    # missing its blackboard fence (there is no separate blackboard.md/log.md to
    # recreate). `_seed_repo` writes the body with no fence, so the fix adds one.
    assert fence_count((task / "ticket.md").read_text(encoding="utf-8")) == 0
    report = task / "report.md"
    report.write_text("", encoding="utf-8", newline="\n")
    env = os.environ.copy()
    env.update(
        {
            "COGA_TASK_SLUG": "validate-drift-child",
            "COGA_TASK_DIR": str(task.resolve()),
            "COGA_TASK_BLACKBOARD": str(report.resolve()),
            "COGA_COGA_OS_ROOT": str(coga_os.resolve()),
            "COGA_REPO_ROOT": str(tmp_path.resolve()),
            "PYTHONPATH": _source_pythonpath(),
        }
    )

    result = subprocess.run(
        [
            sys.executable,
            str(VALIDATE_DRIFT_RUN),
            "--cwd",
            str(tmp_path),
        ],
        check=False,
        capture_output=True,
        text=True, encoding="utf-8",
        env=env,
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    # The fix landed in the repo: ticket.md now carries exactly one fence.
    assert fence_count((task / "ticket.md").read_text(encoding="utf-8")) == 1
    text = report.read_text(encoding="utf-8")
    assert "Applied fixes: 1." in text
    assert "added blackboard fence + region" in text
    assert "PR Proposal" in text


def test_commit_and_push_refuses_main_branch(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
    fixed = tmp_path / "coga" / "tasks" / "x" / "log.md"
    fixed.parent.mkdir(parents=True)
    fixed.write_text("", encoding="utf-8", newline="\n")

    with pytest.raises(RuntimeError, match="refusing to push validation fixes directly"):
        commit_and_push_fixes(
            cwd=tmp_path,
            fixes=[
                ValidationFix(
                    kind="missing-file",
                    task="x",
                    message="created log.md",
                    path=str(fixed),
                )
            ],
            message="Dream: repair validation drift",
        )


def test_commit_and_push_uses_configured_remote_without_upstream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixed = tmp_path / "coga" / "tasks" / "x" / "log.md"
    fixed.parent.mkdir(parents=True)
    fixed.write_text("", encoding="utf-8", newline="\n")
    commands: list[list[str]] = []

    def fake_run_git(args, *, cwd):
        command = ["git", *args]
        commands.append(command)
        if args == ["rev-parse", "--show-toplevel"]:
            return f"{tmp_path}\n"
        if args == ["branch", "--show-current"]:
            return "repair-branch\n"
        return ""

    def fake_run(args, **kwargs):
        command = list(args)
        commands.append(command)
        if command == ["git", "diff", "--cached", "--quiet"]:
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if command == [
            "git",
            "rev-parse",
            "--abbrev-ref",
            "--symbolic-full-name",
            "@{u}",
        ]:
            return subprocess.CompletedProcess(
                command, 128, stdout="", stderr="no upstream"
            )
        raise AssertionError(f"unexpected command: {command}")

    monkeypatch.setattr(validate_drift, "_run_git", fake_run_git)
    monkeypatch.setattr(validate_drift.subprocess, "run", fake_run)

    result = commit_and_push_fixes(
        cwd=tmp_path,
        fixes=[
            ValidationFix(
                kind="missing-file",
                task="x",
                message="created log.md",
                path=str(fixed),
            )
        ],
        message="Dream: repair validation drift",
        remote="upstream",
    )

    assert result == "committed and pushed `repair-branch`"
    assert ["git", "push", "-u", "upstream", "HEAD"] in commands
    assert not any(
        command[:1] == ["git"] and "origin" in command for command in commands
    )


def test_commit_and_push_main_passes_configured_remote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No per-test `delenv` for the task metadata namespace: this test drives the
    # recipe in-process, and the autouse guard in conftest.py now scrubs the
    # whole namespace for every test. Opting out here was the pattern that let
    # the leak survive elsewhere in this module.
    captured: dict[str, object] = {}

    class Cfg:
        git_remote = "upstream"

    def fake_run_validate_json(**kwargs):
        return (
            {
                "fixes": [
                    {
                        "kind": "missing-file",
                        "task": "x",
                        "message": "created log.md",
                        "path": "coga/tasks/x/log.md",
                    }
                ],
                "issues": [],
            },
            ["coga", "validate", "--json", "--fix"],
        )

    def fake_commit_and_push_fixes(**kwargs):
        captured.update(kwargs)
        return "committed and pushed `repair-branch`"

    monkeypatch.setattr(validate_drift, "run_validate_json", fake_run_validate_json)
    monkeypatch.setattr(validate_drift, "load_worker_config", lambda cwd: Cfg())
    monkeypatch.setattr(
        validate_drift, "commit_and_push_fixes", fake_commit_and_push_fixes
    )

    result = validate_drift.run_validate_drift_recipe(
        None,  # type: ignore[arg-type]
        ["--cwd", str(tmp_path), "--commit-and-push", "--remote", "upstream"],
    )

    assert result == 0
    assert captured["remote"] == "upstream"


@pytest.mark.parametrize("broken", [False, True])
def test_recipe_consumes_real_module_entry_with_fix_and_thresholds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, broken: bool,
) -> None:
    from packaged.validate_drift import run_validate_json
    root = tmp_path / "coga"
    _write(root / "coga.toml", 'version = 1\n[git]\nenabled = false\n[notification]\nchannels = []\n')
    _write(root / "tasks" / "sample" / "ticket.md",
           '---\ntitle: Sample\nstatus: ' + ('invalid' if broken else 'draft') + '\nowner: tester\nworkflow: null\n---\n\n## Description\nSample.\n')
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1] / "src"))
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    payload, command = run_validate_json(cwd=root, max_blackboard_kb=12)
    assert command == build_validate_command(max_blackboard_kb=12)
    assert set(payload) == {"generated_at", "ok_count", "fixes", "issues"}
    assert payload["fixes"][0]["kind"] == "blackboard-fence"
    assert any(i["severity"] == "error" for i in payload["issues"]) == broken
    _write(root / "coga.toml", 'version = 99\n')
    with pytest.raises(RuntimeError, match="exit 2"):
        run_validate_json(cwd=root)


def test_machine_local_orphan_tmp_fixes_are_never_committed(tmp_path: Path) -> None:
    fixes = [ValidationFix(kind="orphan-tmp", task="(state)", message="removed",
                           path=str(tmp_path / "coga-repo-12345678" / "aaaaaaaa"))]
    # Returns before any git call: tmp_path is not a repository.
    assert validate_drift.commit_and_push_fixes(cwd=tmp_path, fixes=fixes, message="m") is None
