"""The deterministic half of `recurring/blocker-checks`: answer exact dependencies.

Scans every discoverable `blocked` ticket, all owners, for open asks. An ask
whose entire reason is `Depends on <ref>:` or `Depends on <ref>: done`, with
no continuation text, is answered as `system` when that exact ref is a live
task with `status: done`: the script runs the job's `resolve.py --dependency`
from the selected definition directory, which re-verifies the ask and writes.

Every ask still open afterwards goes to this run's blackboard under
`## Blocker check worklist` (replacing an earlier copy), with ready-to-run
helper commands, and the script exits 0 with the step open so the agent half
in `ticket.md` reviews them. With none, it completes the run itself. A missing
`resolve.py` in a local fork is an error.
"""

from __future__ import annotations

import importlib.util
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from types import ModuleType

from coga.config import Config, load_config
from coga.recurring import resolve_template_source
from coga.runner import run_reported
from coga.task_env import blackboard_from_env
from coga.taskfile import body_sections, read_blackboard, replace_blackboard

NAME = "blocker-checks"
WORKLIST = "Blocker check worklist"


def helper_path(cfg: Config) -> Path:
    """The selected definition's `resolve.py` (local override first, else package)."""
    source = resolve_template_source(cfg, NAME)
    if source.definition_dir is None:
        raise RuntimeError(f"{NAME}: no definition directory for recurring/{NAME}")
    script = source.definition_dir / "resolve.py"
    if not script.is_file():
        raise RuntimeError(f"{NAME}: missing {script}")
    return script


def load_helper(script: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"_{NAME.replace('-', '_')}_resolve", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses resolve their module
    spec.loader.exec_module(module)
    return module


def _helper_env(cfg: Config) -> dict[str, str]:
    return {**os.environ, "COGA_COGA_OS_ROOT": str(cfg.repo_root)}


def answer_dependencies(cfg: Config, script: Path, helper: ModuleType) -> int:
    """Run the helper for every exact done dependency; returns how many."""
    index = helper.task_index(cfg)
    answered = 0
    for ask in helper.scan(cfg, index):
        dependency = helper.mechanical_dependency(ask, index)
        if dependency is None:
            continue
        result = subprocess.run(
            [sys.executable, str(script), ask.ref.id_slug, ask.blocker.id,
             "--key", ask.key, "--dependency", dependency],
            cwd=cfg.repo_root, env=_helper_env(cfg), check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"{NAME}: resolve.py failed ({result.returncode}) for "
                f"{ask.ref.id_slug} ask {ask.blocker.id}"
            )
        answered += 1
    return answered


def render_worklist(script: Path, asks: list) -> str:
    base = [sys.executable, str(script)]
    tickets = {ask.ref.id_slug for ask in asks}
    lines = [
        f"## {WORKLIST}", "",
        f"{len(asks)} open ask(s) on {len(tickets)} blocked ticket(s). Follow the "
        "decision rules in this run's `## Description`; run each command from the "
        "repo root.", "",
    ]
    for ask in asks:
        blocker = ask.blocker
        asked = blocker.created_at.strftime("%Y-%m-%d %H:%M") if blocker.created_at else "?"
        command = shlex.join([*base, ask.ref.id_slug, blocker.id, "--key", ask.key])
        # The ask may quote its own fenced examples.
        fence = "~" + max(re.findall(r"~{4,}", ask.text), key=len, default="~~~")
        lines += [
            f"### `{ask.ref.id_slug}` ask `{blocker.id}`", "",
            f"- title: {ask.title}",
            f"- owner: {ask.owner or '(repo default)'}",
            f"- asked: {asked} by {blocker.actor}",
            f"- ask key: `{ask.key}`",
            "- ask:", "",
            f"  {fence}text",
            *(f"  {line}" for line in ask.text.splitlines()),
            f"  {fence}", "",
            f"- check: `{command} --checked`",
            f"- answer: `{command} --answer '<evidence>'`", "",
        ]
    return "\n".join(lines).rstrip() + "\n"


def _without_worklist(region: str) -> str:
    section = next((s for s in body_sections(region) if s.heading == WORKLIST), None)
    return region if section is None else region[:section.start] + region[section.end:]


def write_worklist(blackboard: Path, worklist: str | None) -> None:
    region = read_blackboard(blackboard)
    kept = _without_worklist(region)
    if worklist is None:
        if kept != region:
            replace_blackboard(blackboard, kept)
        return
    kept = kept.rstrip("\n")
    replace_blackboard(blackboard, (kept + "\n\n" if kept else "\n") + worklist)


def build(cfg: Config) -> bool:
    """Answer exact dependencies, then list what is left; True when an agent must review."""
    script = helper_path(cfg)
    helper = load_helper(script)
    answered = answer_dependencies(cfg, script, helper)
    remaining = helper.scan(cfg, helper.task_index(cfg))
    blackboard = blackboard_from_env(cfg.repo_root)
    if not remaining:
        if blackboard is not None:
            write_worklist(blackboard, None)
        print(f"{NAME}: {answered} dependency ask(s) answered; no open asks remain")
        return False
    if blackboard is None:
        raise RuntimeError(f"{NAME} requires COGA_TASK_BLACKBOARD and COGA_TASK_SLUG")
    write_worklist(blackboard, render_worklist(script, remaining))
    print(f"{NAME}: {answered} dependency ask(s) answered; {len(remaining)} open ask(s) for review")
    return True


def main() -> int:
    root = os.environ.get("COGA_COGA_OS_ROOT")
    cfg = load_config(Path(root) if root else None)
    review: list[bool] = []

    def worker(cfg: Config, argv: list[str]) -> int:
        if argv:
            print(f"{NAME}: unexpected arguments: {' '.join(argv)}", file=sys.stderr)
            return 2
        review.append(build(cfg))
        return 0

    code = run_reported(cfg, NAME, worker, sys.argv[1:])
    if code or review[0] or not os.environ.get("COGA_SCRIPT_TASK"):
        # Open asks: exit 0 with the step open, so the agent half runs.
        # Run by hand, there is no launched step to complete.
        return code
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", "bump", os.environ["COGA_TASK_SLUG"]],
        cwd=cfg.repo_root, check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
