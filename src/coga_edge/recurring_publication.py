"""Publish recurring template state and retry a failed handoff through coga sync."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from coga.blackboard import update_blackboard
from coga.config import Config, load_config
from coga.create import create_task
from coga.delete_task import run_delete_task
from coga.recurring import valid_template_name
from coga.recurring_checkout import require_base_branch
from coga.step_scripts import record_exit_failure
from coga.taskfile import body_sections, split_body
from coga.tasks import read_ticket, resolve_task
from coga_edge.ticket_git import (
    CarriedPaths, TicketGitError, branch_remote, current_branch, fast_forward_base,
    git, inside_work_tree, out, pending_log_paths, publish_recurring_state, run_paths,
)

WORKFLOW = "recurring/publish-state"


def _publish(cfg: Config, base: str, remote: str, argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="run.py publish-state")
    parser.add_argument("--state", action="append", default=[])
    parser.add_argument("--remove", action="append", default=[])
    parser.add_argument("--log-ref", action="append", default=[])
    args = parser.parse_args(argv)
    root = cfg.repo_root.resolve()
    top = Path(out("rev-parse", "--show-toplevel")).resolve()
    if current_branch() != base or branch_remote(base) != remote:
        raise TicketGitError(f"return to the publication checkout of {remote}/{base}")

    def relative(path: Path) -> str:
        if path != path.resolve():
            raise TicketGitError(f"cannot publish a linked path: {path}")
        return path.relative_to(top).as_posix()

    states: list[str] = []
    for name in args.state:
        if not valid_template_name(name):
            raise TicketGitError(f"invalid recurring state name {name!r}")
        path = root / "recurring" / name / "ticket.md"
        rel = relative(path)
        if not path.is_file():
            raise TicketGitError(f"restore missing template state {rel} before retrying")
        head = git("show", f"HEAD:{rel}", check=False)
        if head.returncode or head.stdout != path.read_text(encoding="utf-8"):
            states.append(rel)
    removals: list[str] = []
    for leaf in args.remove:
        if not valid_template_name(leaf.removesuffix(".md")):
            raise TicketGitError(f"invalid recurring run name {leaf!r}")
        path = root / "tasks" / "recurring" / leaf
        # Kept even when a later firing reuses the path: the publisher then
        # replaces the base's earlier run and publishes its archived history.
        removals.append(relative(path))
    for ref in args.log_ref:
        prefix, sep, name = ref.partition("/")
        if prefix != "recurring" or not sep or Path(name).name != name or not name:
            raise TicketGitError(f"invalid recurring log ref {ref!r}")

    log = relative(root / "log.md")
    tasks_rel, logs_rel = relative(root / "tasks"), relative(root / "log")
    commit, problems = publish_recurring_state(
        top=top, log_rel=log, state_rels=states, remove_rels=removals,
        log_refs=set(args.log_ref), remote=remote, base=base,
        tasks_rel=tasks_rel, logs_rel=logs_rel,
    )
    if commit:
        runs = [
            rel for leaf in removals
            for rel in run_paths(top, leaf, tasks_rel, log, logs_rel).carried
            if rel.startswith(leaf + "/")
        ]
        carried = tuple(dict.fromkeys(
            [r for r in states if (top / r).is_file()] + [log]
            + list(pending_log_paths(top, logs_rel)) + runs
        ))
        fast_forward_base(CarriedPaths(top, log, carried), base, commit, prefix="recurring-publish")
        print(f"recurring-publish: published recurring state on `{remote}/{base}`", file=sys.stderr)
    if problems:
        raise TicketGitError("\n".join(problems))


def publish_state(argv: list[str]) -> int:
    if not inside_work_tree():
        return 0
    cfg = load_config(Path(os.environ["COGA_COGA_OS_ROOT"]), require_user=False)
    base = current_branch()
    remote = branch_remote(base) if base else None
    require_base_branch(base, remote, cfg.repo_root)
    if remote is None:
        return 0
    try:
        _publish(cfg, base, remote, argv)
    except (TicketGitError, OSError, ValueError) as exc:
        plan = json.dumps(dict(base=base, remote=remote, args=argv), indent=2)
        created = create_task(
            cfg=cfg, title="Retry recurring publication", workflow_name=WORKFLOW,
            contexts=[], owner=cfg.current_user, status="draft", created_by="system:recurring",
            body="## Description\n\nFix the publication failure and sync this ticket "
                 "from the original checkout. Its exit script reads the destinations "
                 "below and removes the recovery ticket after success.\n\n## Context\n\n" + plan,
        )
        ref = resolve_task(cfg, created["slug"])
        hint = f"Fix the cause and run `coga sync {ref.id_slug}` in this checkout."
        update_blackboard(ref.ticket_path, lambda region: record_exit_failure(region, str(exc), hint))
        print(f"recurring-publish: {exc}. {hint}", file=sys.stderr)
        return 1
    return 0


def retry_publication() -> int:
    cfg = load_config(Path(os.environ["COGA_COGA_OS_ROOT"]), require_user=False)
    ref = resolve_task(cfg, os.environ["COGA_TASK_SLUG"])
    body, _ = split_body(read_ticket(ref).body)
    section = next((s for s in body_sections(body) if s.key == "context"), None)
    if section is None:
        raise TicketGitError("expected the recovery ticket with its publication context")
    manifest = json.loads(body[section.content_start:section.end])
    _publish(cfg, manifest["base"], manifest["remote"], manifest["args"])
    # Sync clears the failure marker before calling us and rewrites it on
    # failure. Retire the local recovery ticket only after the push succeeds.
    print(run_delete_task(cfg, ref).strip(), file=sys.stderr)
    return 0
