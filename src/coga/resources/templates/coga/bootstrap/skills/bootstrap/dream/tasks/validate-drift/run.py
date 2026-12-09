"""Dream's validate-drift worker: classify validator drift and report it.

Dream's Phase 1 runs this skill's ``run.py`` from the effective skill
directory, so a local ``coga/skills/bootstrap/dream/tasks/validate-drift/``
override replaces it. It imports only the standard library and shared ``coga`` infrastructure.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from coga.blackboard import append_blackboard_report
from coga.config import Config, ConfigError, find_repo_root, load_config
from coga.notification import post
from coga.runner import run_entry
from coga.task_env import blackboard_from_env, cwd_option_root, discover_coga_os_root
from coga.tasks import TaskNotFoundError, read_ticket, resolve_task


ACTION_DIRECT_FIX = "direct-fix"
ACTION_PR_PROPOSAL = "pr-proposal"
ACTION_HUMAN_NEEDED = "human-needed"

# `coga validate --fix` repairs that touch only machine-local state.
MACHINE_LOCAL_FIX_KINDS = frozenset({"orphan-tmp"})

ACTION_LABELS = {
    ACTION_DIRECT_FIX: "Direct Fix",
    ACTION_PR_PROPOSAL: "PR Proposal",
    ACTION_HUMAN_NEEDED: "Human Needed",
}


@dataclass(frozen=True)
class ValidationIssue:
    kind: str
    task: str
    message: str
    severity: str


@dataclass(frozen=True)
class ValidationFix:
    kind: str
    task: str
    message: str
    path: str


@dataclass(frozen=True)
class ClassifiedIssue:
    issue: ValidationIssue
    action: str
    remediation: str


def build_validate_command(
    *,
    fix: bool = True,
    max_blackboard_kb: float | None = None,
) -> list[str]:
    """Return the exact deterministic validation command this skill runs."""
    cmd = [sys.executable, "-m", "coga.validate", "--json"]
    if fix:
        cmd.append("--fix")
    if max_blackboard_kb is not None:
        cmd.extend(["--max-blackboard-kb", str(max_blackboard_kb)])
    return cmd


def run_validate_json(
    *,
    cwd: Path | None = None,
    fix: bool = True,
    max_blackboard_kb: float | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Run `coga validate --json` and return `(payload, command)`.

    `coga validate` exits 1 when validation errors exist, so 0 and 1 are both
    successful skill inputs. Exit 2 means the validator itself failed.
    """
    cmd = build_validate_command(
        fix=fix,
        max_blackboard_kb=max_blackboard_kb,
    )
    result = subprocess.run(
        cmd,
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True, encoding="utf-8",
    )
    if result.returncode not in (0, 1):
        detail = result.stderr.strip() or result.stdout.strip() or "no output"
        raise RuntimeError(
            f"`{shlex.join(cmd)}` failed with exit {result.returncode}: {detail}"
        )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"`{shlex.join(cmd)}` did not emit valid JSON: {exc}"
        ) from exc
    return payload, cmd


def parse_fixes(payload: dict[str, Any]) -> list[ValidationFix]:
    fixes: list[ValidationFix] = []
    for raw in payload.get("fixes", []):
        if not isinstance(raw, dict):
            continue
        fixes.append(
            ValidationFix(
                kind=str(raw.get("kind", "unknown")),
                task=str(raw.get("task", "(unknown)")),
                message=str(raw.get("message", "")),
                path=str(raw.get("path", "")),
            )
        )
    return fixes


def parse_issues(payload: dict[str, Any]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for raw in payload.get("issues", []):
        if not isinstance(raw, dict):
            continue
        issues.append(
            ValidationIssue(
                kind=str(raw.get("kind", "unknown")),
                task=str(raw.get("task", "(unknown)")),
                message=str(raw.get("message", "")),
                severity=str(raw.get("severity", "warn")),
            )
        )
    return issues


def classify_issue(issue: ValidationIssue) -> ClassifiedIssue:
    """Classify one validator issue into Dream's remediation buckets."""
    kind = issue.kind
    message = issue.message

    if kind == "obsolete-key":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation="Review obsolete configuration locally. Leave frozen workflow snapshots intact.",
        )

    if kind in {"bad-alias", "broken-recurring-alias", "stale-recurring-selection"}:
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=f"Review the repository configuration: {message}",
        )

    if kind == "bad-recurring-state":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "Ask the owner to run the recurring-state migration or set "
                "`serviced_period:` under `## Recurring` by hand. The serviced "
                f"period is sweep-owned state; do not guess one: {message}"
            ),
        )

    if kind == "ticket-log":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "A ticket's `events.log` is a link or not a regular file, so Coga "
                "refuses to write it. Ask the owner to replace it with the regular "
                f"file it should hold; do not rewrite a log: {message}"
            ),
        )

    if kind == "invalid-created":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "`created:` is written once by `coga create` and only the "
                "original value is right. Ask the owner to restore it from git "
                "history (or the ticket's first `coga/log.md` line) in the "
                f"`YYYY-MM-DD HH:MM` form; do not guess one: {message}"
            ),
        )

    if kind == "stale-workflow":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "A live ticket's frozen workflow predates step scripts, so its "
                "state is never published. Ask the owner to review "
                "`coga launch bootstrap/migrate-step-scripts` and rerun it "
                "with `-- --apply`; the migration pushes to the base and can rewrite "
                "a code branch, so Dream does not run it."
            ),
        )

    if kind == "blackboard-fence":
        # v2 single-file: `coga validate --fix` appends a missing
        # `<!-- coga:blackboard -->` fence + a fresh blackboard region.
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_DIRECT_FIX,
            remediation=(
                "Run `coga validate --fix` (or add the "
                "`<!-- coga:blackboard -->` fence + a blackboard region) in a "
                "small Dream PR. This restores the blackboard region without "
                "changing task state."
            ),
        )

    if kind == "recurring-template-fence":
        # Deliberately *not* the `blackboard-fence` direct fix above. That one
        # appends a fence to a task ticket whose body is all Description by
        # construction. A recurring template usually loses its fence because a
        # firing overwrote it, so appending one would freeze that run's notes in
        # place as the template's instructions — the original failure, made
        # permanent. `coga validate --fix` does not touch templates for the same
        # reason; the repair needs the file's history read first.
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_PR_PROPOSAL,
            remediation=(
                "Open a small PR after reading the template's git history. If a "
                "firing overwrote it, restore the original Description above the "
                "fence and move the run's notes below it. Only append a fence "
                "outright when the history shows the template never had one. Do "
                "not run `coga validate --fix` for this."
            ),
        )

    if kind == "missing-file":
        # v2: the only required per-task file is `ticket.md` — the source of
        # truth, never recreated from inference. (The append-only history lives
        # in the repo-global `coga/log.md`, not a per-task file.)
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "`ticket.md` is the source of truth. Do not recreate it from "
                "inference; ask the owner whether to restore from git history "
                "or delete the task dir."
            ),
        )

    if kind in {"broken-context", "broken-skill"}:
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_PR_PROPOSAL,
            remediation=(
                "Open a small PR after reading the task: either fix the typo in "
                "the reference or add the missing context/skill with reviewable "
                "content."
            ),
        )

    if kind in {
        "bad-recurring-template",
        "broken-recurring-template-skill",
        "conflicting-delegate-script",
        "invalid-delegate-owner",
        "invalid-period-generation-owner",
        "invalid-recurring-schedule",
        "script-backed-delegate-target",
        "unknown-delegate-target",
    }:
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_PR_PROPOSAL,
            remediation=(
                "Open a small PR after reading the recurring template and its "
                "referenced workflow. Repair the schedule, execution shape, or "
                "skill reference without inventing a cadence or behavior the "
                "template does not establish."
            ),
        )

    if kind in {"broken-workflow", "missing-step-instructions"}:
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_PR_PROPOSAL,
            remediation=(
                "Open a small PR repairing the workflow definition after "
                "reading its affected tickets. Preserve the frozen steps' "
                "intended behavior rather than silently changing their routing."
            ),
        )

    if kind == "removed-ticket-field":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_PR_PROPOSAL,
            remediation=(
                "Delete the named keys from the ticket's frontmatter. They are "
                "metadata the simplified format removed and nothing reads them: "
                "identity is the task's path, the human of record is `owner:`, "
                "and the operator is derived from the current workflow step's "
                "role. Do not translate a stale value into a new field."
            ),
        )

    if kind == "unresolvable-step-assignee":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "Ask the owner to configure an explicit `peer` for the ticket's "
                "agent on this machine, or correct the ticket's agent/config. "
                "Do not guess a reviewer or rewrite the frozen workflow."
            ),
        )

    if kind == "unrunnable-script-entry-point":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_PR_PROPOSAL,
            remediation=(
                "Open a small PR after reading the ticket and its reserved "
                "`ticket.py`. Repair or remove the deterministic entry point "
                "without converting its behavior into agent judgment."
            ),
        )

    if kind == "non-executable-script":
        if issue.task.startswith("bootstrap/skills/"):
            return ClassifiedIssue(
                issue=issue,
                action=ACTION_HUMAN_NEEDED,
                remediation=(
                    "Upgrade or reinstall Coga with the installer that owns the "
                    "package, or report/fix the executable mode in upstream Coga. "
                    "This script belongs to the installed distribution, so its "
                    "mode cannot be repaired by a PR in the repository Dream "
                    "is maintaining."
                ),
            )
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_PR_PROPOSAL,
            remediation=(
                "Open a small PR that `chmod +x`es the named skill script and "
                "commits the mode change (git tracks it as 100755); use "
                "`git add --chmod=+x` when Git ignores filesystem modes. The shebang "
                "is the author's declaration that it is run directly; do not "
                "strip the shebang or rewrite the skill's instructions instead."
            ),
        )

    if kind == "duplicate-slug":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_PR_PROPOSAL,
            remediation=(
                "Open a small PR renaming one colliding task path and updating "
                "its explicit references after determining which name matches "
                "each task."
            ),
        )

    if kind == "file-form-ticket":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "Ask the owner to convert the listed loose `<slug>.md` tickets "
                "on the base branch with `coga launch bootstrap/migrate -- "
                "--apply` and commit the renames; on a stale `coga/*` ticket "
                "branch, bring the converted base into the branch instead."
            ),
        )

    if kind == "duplicate-task-number":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_PR_PROPOSAL,
            remediation=(
                "Open a small PR renumbering one colliding task after reading "
                "the directory's intended megalaunch order."
            ),
        )

    if kind == "large-blackboard":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "Ask the owner to choose the `coga/blackboard` remedy. "
                "For done tickets, use Dream's Retro/retirement route instead "
                "of slimming; recurring writer state needs its owner's "
                "decision. For live tickets, move "
                "dated evidence into sibling attachments, move abandoned "
                "designs into the single `## Superseded designs` section "
                "(it does not count toward the size), move material several "
                "tickets cite into an unattached context, and leave the "
                "current handoff, worklist and verification on the "
                "blackboard with a pointer to each. Keep `## Dev` and "
                "`## Blockers` in place under the `coga/blackboard` contract; "
                "CLI readers do not follow attachment links for that state. "
                "Move, do not delete. Publish ticket and attachment edits "
                "through `coga/state-publication`; use direct owner editing "
                "or a `brief-for-human` draft with no branch or PR requirement."
            ),
        )

    if kind == "unsynthesized-draft-blackboard":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "Ask the owner to synthesize durable authoring decisions "
                "into the ticket body under `coga/blackboard`. Preserve "
                "intentional launch-only notes under `## Production notes`; "
                "do not discard ambiguous content. Publish the state edit "
                "through `coga/state-publication`; use direct owner editing "
                "or a `brief-for-human` draft with no branch or PR requirement."
            ),
        )

    if kind == "uncomposed-section":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_PR_PROPOSAL,
            remediation=(
                "Propose demoting each named `##` heading to `###` under "
                "`## Description` (intent, acceptance, shape) or "
                "`## Context` (background), keeping its text verbatim; move "
                "working notes below the blackboard fence instead. Do not "
                "delete or summarize the section."
            ),
        )

    if kind == "empty-description":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "A title-only ticket (validate reports `uncomposed-section` "
                "instead when the write-up sits under extra `##` headings): "
                "only its author can say what the title "
                "meant. Ask the owner to write the description in their own "
                "words, or to cancel it with a recorded reason when the intent "
                "is lost. Do not infer a description from the slug, and never "
                "cancel a draft merely to clear this warning — a green "
                "validate is a consequence of a correct verdict, not a reason "
                "for one."
            ),
        )

    if kind == "recurring-state-stuck":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "A recurring period finished without advancing its declared "
                "state. Ask the owner to inspect the run and update the parent "
                "recurring blackboard's cursor, or rerun the period if the "
                "output cannot be trusted."
            ),
        )

    if kind in {
        "invalid-status",
        "unfrozen-workflow",
        # Routing inputs: the main-agent choice, and whether an operator can be
        # derived from the frozen step at all.
        "missing-main-agent",
        "unknown-agent",
        "unresolvable-operator",
        "unbounded-delegated-workflow",
    }:
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "Needs an owner decision because the correction changes task "
                "routing, workflow state, or who is expected to act next."
            ),
        )

    if kind == "retired-resource-overrides":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "Coga no longer reads the repo `resources/` overrides. Ask the "
                "owner where any wording they still need belongs (context.md, "
                "a context, or a skill) before the directory is deleted; Dream "
                "does not move or delete it."
            ),
        )

    if kind == "orphan-tmp":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "A tmp area under the checkout's configured work root outlived "
                "its launch. It is machine-local: the next launch or a local "
                "`coga validate --fix` removes it. Nothing to commit."
            ),
        )

    if kind == "launch-work-dir":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "Ask the operator to verify the work directory and its checkout "
                "record. Coga leaves an unverified area untouched."
            ),
        )

    if kind in {"missing-user", "unset-secret-env"}:
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "Machine-local identity or environment setup is missing. Ask "
                "the operator to follow the validator's setup hint; do not "
                "commit machine-local config or secret values from Dream."
            ),
        )

    if kind.startswith("slack-"):
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "Slack configuration or network state needs a human with "
                "environment access; do not edit secrets or machine-local config "
                "from Dream."
            ),
        )

    if kind.startswith("github-"):
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "Git/GitHub preflight depends on the operator's tools, auth, "
                "network, remote, or branch state. Follow the validator's hint; "
                "Dream must not alter credentials or rewrite branch history."
            ),
        )

    if kind == "active-no-workflow":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "An activated ticket with no workflow can never be bumped — it "
                "is structurally stuck. This is a lifecycle decision, not "
                "mechanical drift: ask the owner to give it a workflow (e.g. "
                "`direct/body` to run the body directly) or rewind it to "
                "`draft`. Dream does not pick workflows for humans."
            ),
        )

    if kind == "missing-step":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "The ticket's current `step:` is not in its frozen workflow. "
                "Lifecycle correction is human-only; ask the owner to relaunch, "
                "rewind, or hand-edit the step."
            ),
        )

    if kind == "legacy-step-skill":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_PR_PROPOSAL,
            remediation=(
                "Open a small PR migrating the legacy `step.skill` field to the "
                "current `step.skills` list shape after reading the workflow."
            ),
        )

    if kind == "unknown-task":
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "The task referenced by the validator has no directory on disk. "
                "Ask the owner whether to restore from git history or drop the "
                "reference."
            ),
        )

    if kind in {
        "bad-frontmatter",
        "missing-key",
        "bad-shape",
        "bad-extension-value",
        "orphan-extension",
        "missing-extension",
    }:
        return ClassifiedIssue(
            issue=issue,
            action=ACTION_HUMAN_NEEDED,
            remediation=(
                "Ticket frontmatter shape is the source of truth. Ask the owner "
                "to repair the file rather than synthesizing values from "
                "inference."
            ),
        )

    return ClassifiedIssue(
        issue=issue,
        action=ACTION_HUMAN_NEEDED,
        remediation="Unknown validator issue kind. Ask a human before changing repo state.",
    )


def classify_issues(issues: list[ValidationIssue]) -> list[ClassifiedIssue]:
    return [classify_issue(issue) for issue in issues]


def render_blackboard_report(
    classified: list[ClassifiedIssue],
    *,
    fixes: list[ValidationFix] | None = None,
    generated_at: str,
    command: list[str],
    task_slug: str | None = None,
    git_result: str | None = None,
) -> str:
    fixes = fixes or []
    counts = {
        action: sum(1 for item in classified if item.action == action)
        for action in ACTION_LABELS
    }
    total = len(classified)

    lines = [
        "## Dream Skill: validate-drift",
        "",
        f"Generated: {generated_at}",
        f"Command: `{shlex.join(command)}`",
    ]
    if task_slug:
        lines.append(f"Task: `{task_slug}`")
    lines.append("")

    if fixes:
        lines.append(f"Applied fixes: {len(fixes)}.")
        lines.append("")
        for fix_item in fixes:
            lines.append(
                f"- `{fix_item.task}`: `{fix_item.kind}` - {fix_item.message} "
                f"(`{fix_item.path}`)"
            )
        lines.append("")
    if git_result:
        lines.append(f"Git: {git_result}")
        lines.append("")
    if total == 0:
        lines.append("Result: no remaining validation drift found.")
        return "\n".join(lines) + "\n"

    lines.append(
        "Result: "
        f"{total} issue(s): "
        f"{counts[ACTION_DIRECT_FIX]} direct fix, "
        f"{counts[ACTION_PR_PROPOSAL]} PR proposal, "
        f"{counts[ACTION_HUMAN_NEEDED]} human-needed."
    )
    lines.append("")

    for action, label in ACTION_LABELS.items():
        bucket = [item for item in classified if item.action == action]
        if not bucket:
            continue
        lines.append(f"### {label}")
        lines.append("")
        for item in bucket:
            issue = item.issue
            lines.append(
                f"- `{issue.task}`: `{issue.kind}` ({issue.severity}) - {issue.message}"
            )
            lines.append(f"  Remediation: {item.remediation}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def build_slack_summary(
    fixes: list[ValidationFix],
    classified: list[ClassifiedIssue],
    *,
    git_result: str | None = None,
) -> str:
    direct = sum(1 for item in classified if item.action == ACTION_DIRECT_FIX)
    proposals = sum(1 for item in classified if item.action == ACTION_PR_PROPOSAL)
    human = sum(1 for item in classified if item.action == ACTION_HUMAN_NEEDED)
    parts: list[str] = []
    if fixes:
        parts.append(f"fixed {len(fixes)}")
    if classified:
        parts.append(
            f"{len(classified)} remaining "
            f"({direct} direct, {proposals} proposal, {human} human-needed)"
        )
    else:
        parts.append("no remaining validation drift")
    if git_result:
        parts.append(git_result)
    return "Dream validate-drift: " + "; ".join(parts)


def post_slack_summary(cfg: Config, task_slug: str, summary: str) -> None:
    try:
        ref = resolve_task(cfg, task_slug)
    except TaskNotFoundError as exc:
        raise RuntimeError(str(exc)) from exc
    ticket = read_ticket(ref)
    post(cfg, f"Dream: {summary}", task_path=ref.path, owner=ticket.owner or cfg.current_user)


def infer_task_slug_from_blackboard(cfg: Config, blackboard: Path | None) -> str | None:
    if blackboard is None:
        return None
    try:
        rel = blackboard.resolve().relative_to((cfg.repo_root / "tasks").resolve())
    except ValueError:
        return None
    parts = rel.parts
    # tasks/<slug>/ticket.md (or a legacy .../blackboard.md).
    if len(parts) == 2 and parts[1] in ("ticket.md", "blackboard.md"):
        return parts[0]
    return None


def load_worker_config(cwd: Path | None) -> Config:
    if cwd is None:
        return load_config()
    return load_config(find_repo_root(cwd))


def commit_and_push_fixes(
    *,
    cwd: Path,
    fixes: list[ValidationFix],
    message: str,
    remote: str = "origin",
    allow_main_push: bool = False,
) -> str | None:
    # Machine-local repairs (orphan launch tmp in the out-of-checkout work root)
    # have nothing to commit.
    fixes = [f for f in fixes if f.kind not in MACHINE_LOCAL_FIX_KINDS]
    if not fixes:
        return None

    git_root = Path(_run_git(["rev-parse", "--show-toplevel"], cwd=cwd).strip())
    branch = _run_git(["branch", "--show-current"], cwd=git_root).strip()
    if not branch:
        raise RuntimeError("refusing to commit validation fixes from detached HEAD")
    if branch in {"main", "master"} and not allow_main_push:
        raise RuntimeError(
            "refusing to push validation fixes directly from main; "
            "create a Dream repair branch or pass --allow-main-push"
        )

    staged = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=git_root)
    if staged.returncode not in (0, 1):
        raise RuntimeError("could not inspect staged git changes")
    if staged.returncode == 1:
        raise RuntimeError("refusing to commit with pre-existing staged changes")

    rel_paths: list[str] = []
    for fix_item in fixes:
        path = Path(fix_item.path)
        if not path.is_absolute():
            path = cwd / path
        try:
            rel_paths.append(str(path.resolve().relative_to(git_root.resolve())))
        except ValueError as exc:
            raise RuntimeError(f"fix path is outside git root: {path}") from exc

    _run_git(["add", *rel_paths], cwd=git_root)
    _run_git(["commit", "-m", message], cwd=git_root)

    upstream = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
        cwd=git_root,
        check=False,
        capture_output=True,
        text=True, encoding="utf-8",
    )
    if upstream.returncode == 0:
        _run_git(["push"], cwd=git_root)
    else:
        _run_git(["push", "-u", remote, "HEAD"], cwd=git_root)
    return f"committed and pushed `{branch}`"


def _run_git(args: list[str], *, cwd: Path) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True, encoding="utf-8",
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "no output"
        raise RuntimeError(f"`git {shlex.join(args)}` failed: {detail}")
    return result.stdout


def script_task_slug_from_env() -> str | None:
    return os.environ.get("COGA_TASK_SLUG")


def recipe_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the validate-drift Dream skill.")
    parser.add_argument(
        "--cwd",
        type=Path,
        help="Run validation from this repo directory. Defaults to the current directory.",
    )
    parser.add_argument(
        "--no-fix",
        action="store_true",
        help="Disable the default conservative `coga validate --fix` repair pass.",
    )
    parser.add_argument(
        "--post-slack",
        action="store_true",
        help="Post the skill summary to Slack against COGA_TASK_SLUG.",
    )
    parser.add_argument(
        "--commit-and-push",
        action="store_true",
        help="Commit repaired files and push the current non-main branch.",
    )
    parser.add_argument(
        "--allow-main-push",
        action="store_true",
        help="Allow --commit-and-push while on main/master.",
    )
    parser.add_argument("--remote", default="origin", help="Git remote for --commit-and-push.")
    parser.add_argument(
        "--commit-message",
        default="Dream: repair validation drift",
        help="Commit subject used with --commit-and-push.",
    )
    parser.add_argument("--max-blackboard-kb", type=float)
    return parser


# Where this worker's failure report and exit publication belong.
target_root = cwd_option_root(recipe_parser)


def run_validate_drift_recipe(cfg: Config, argv: list[str]) -> int:
    args = recipe_parser().parse_args(argv)

    blackboard = blackboard_from_env(discover_coga_os_root(args.cwd))
    task_slug = script_task_slug_from_env()
    fix = not args.no_fix

    try:
        worker_cfg: Config | None = None
        payload, command = run_validate_json(
            cwd=args.cwd,
            fix=fix,
            max_blackboard_kb=args.max_blackboard_kb,
        )
        fixes = parse_fixes(payload)
        classified = classify_issues(parse_issues(payload))
        generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        git_result = None
        if args.commit_and_push:
            if not fix:
                raise RuntimeError("--commit-and-push requires the fix pass")
            git_result = commit_and_push_fixes(
                cwd=args.cwd or Path.cwd(),
                fixes=fixes,
                message=args.commit_message,
                remote=args.remote,
                allow_main_push=args.allow_main_push,
            )
        report = render_blackboard_report(
            classified,
            fixes=fixes,
            generated_at=generated_at,
            command=command,
            task_slug=task_slug,
            git_result=git_result,
        )
        if blackboard:
            append_blackboard_report(cfg, blackboard, report)
        else:
            sys.stdout.write(report)
        if args.post_slack:
            if worker_cfg is None:
                worker_cfg = load_worker_config(args.cwd)
            slack_task = task_slug or infer_task_slug_from_blackboard(
                worker_cfg,
                blackboard,
            )
            if slack_task:
                post_slack_summary(
                    worker_cfg,
                    slack_task,
                    build_slack_summary(fixes, classified, git_result=git_result),
                )
    except (ConfigError, RuntimeError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 2

    return 0


def main() -> int:
    # Dream invokes this worker; it never advances the Dream task.
    return run_entry(
        "validate-drift", run_validate_drift_recipe, sys.argv[1:], root=target_root,
    )


if __name__ == "__main__":
    raise SystemExit(main())
