"""Workflow definitions — parsed from markdown files under coga/workflows/."""

from __future__ import annotations

import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from coga.taskfile import body_sections


class WorkflowError(Exception):
    """Raised on invalid workflow definitions."""


class WorkflowNotFoundError(WorkflowError, FileNotFoundError):
    """The definition is absent, rather than invalid or unreadable."""


_FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)


# Role tokens a workflow step may declare under `assignee:`. This is the whole
# routing vocabulary: the frozen step's role, not a stored nickname, decides who
# holds a ticket (see coga.bump.resolve_operator).
#
# - `owner` is a human handoff, resolving to the ticket's `owner:`.
# - `agent` is the ticket's main-agent choice.
# - `other-agent` is that agent's configured peer, or the only other configured
#   type when exactly one candidate remains. Ambiguity fails loud rather than
#   guessing (see coga.bump.resolve_other_agent).
#
# A step may also omit `assignee:`, which inherits the nearest preceding
# declared role. The retired `human` token is rejected rather than kept as a
# second spelling of `owner`; literal nicknames were never valid.
VALID_ASSIGNEE_ROLES: frozenset[str] = frozenset(
    {"owner", "agent", "other-agent"}
)

# The removed launch Git mode field. `git: main` (the old default) is still
# accepted and means nothing; any other value names the migration.
REMOVED_GIT_FIELD_HINT = (
    "the `git:` launch mode was removed; declare `enter: git/ticket-enter` and "
    "`exit: git/ticket-exit` instead (coga/git names the migration for "
    "in-flight tickets)"
)

# Step scripts a workflow may declare at top level: `enter: <script-ref>` runs
# that script's `run.py` when a step starts (the first step of a launch and each
# step the supervisor chains); `exit: <script-ref>` runs it on every step change
# (`coga bump`, `coga mark done|canceled`, `coga block`) and when a launched
# session ends without one. The kernel stays Git-free: it only runs the named scripts. Either may be omitted.
STEP_SCRIPT_KEYS: tuple[str, ...] = ("enter", "exit")

@dataclass(frozen=True)
class WorkflowStep:
    name: str
    contexts: tuple[str, ...] = ()
    assignee: str | None = None  # role token; see VALID_ASSIGNEE_ROLES
    # Completion gate token (see coga.step_gate). When set, `coga bump` refuses
    # to advance off this step until the named artifact is recorded on the
    # blackboard — e.g. `requires: pr` on the `open-pr` step.
    requires: str | None = None
    run: str | None = None


@dataclass
class Workflow:
    name: str
    description: str
    steps: list[WorkflowStep] = field(default_factory=list)
    body: str = ""
    enter: str | None = None  # step-start script ref; see STEP_SCRIPT_KEYS
    exit: str | None = None  # step-change script ref
    # step name -> markdown section body (used when step has no contexts)
    inline_instructions: dict[str, str] = field(default_factory=dict)
    # other `## <heading>` sections; a ticket frozen before a step rename
    # finds its old step's instructions here
    other_sections: dict[str, str] = field(default_factory=dict)

    def instructions_for(self, step_name: str) -> str | None:
        """Inline instructions for a step, including a frozen step whose
        name the current definition no longer declares."""
        if any(step.name == step_name for step in self.steps):
            return self.inline_instructions.get(step_name)
        return self.other_sections.get(step_name)

    # --- io --------------------------------------------------------------------

    @classmethod
    def load(cls, path: Path) -> "Workflow":
        try:
            if not stat.S_ISREG(path.stat().st_mode):
                raise WorkflowError(f"Cannot read workflow {path}: not a regular file")
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            if path.is_symlink():
                raise WorkflowError(f"Cannot read workflow {path}: {exc}") from exc
            raise WorkflowNotFoundError(f"Workflow not found: {path}") from exc
        except (OSError, UnicodeError) as exc:
            raise WorkflowError(f"Cannot read workflow {path}: {exc}") from exc
        match = _FM_RE.match(text)
        if not match:
            raise WorkflowError(f"{path} must begin with YAML frontmatter")
        fm_text, body = match.group(1), match.group(2)
        try:
            fm = yaml.safe_load(fm_text) or {}
        except yaml.YAMLError as exc:
            raise WorkflowError(f"{path}: invalid YAML frontmatter: {exc}") from exc
        if not isinstance(fm, dict):
            raise WorkflowError(f"{path}: YAML frontmatter must be a mapping")
        if "name" not in fm:
            raise WorkflowError(f"{path}: missing `name` in frontmatter")
        if not isinstance(fm["name"], str) or not fm["name"].strip():
            raise WorkflowError(f"{path}: `name` must be a non-empty string")
        if "steps" not in fm or not isinstance(fm["steps"], list) or not fm["steps"]:
            raise WorkflowError(f"{path}: `steps` must be a non-empty list")

        if fm.get("git", "main") != "main":
            raise WorkflowError(f"{path}: `git: {fm['git']}`: {REMOVED_GIT_FIELD_HINT}")

        scripts = {
            key: _parse_step_script_ref(fm.get(key), f"{path}: `{key}`")
            for key in STEP_SCRIPT_KEYS
        }

        steps = [_parse_step(s, path) for s in fm["steps"]]
        step_names = {s.name for s in steps}
        inline = _parse_inline_sections(body, step_names)
        other = {
            section.heading: body[section.content_start:section.end].strip()
            for section in body_sections(body)
            if section.heading not in step_names
        }

        return cls(
            name=fm["name"],
            description=fm.get("description", ""),
            steps=steps,
            enter=scripts["enter"],
            exit=scripts["exit"],
            body=body,
            inline_instructions=inline,
            other_sections=other,
        )

    # --- freezing --------------------------------------------------------------

    def freeze(self) -> dict[str, Any]:
        """Snapshot suitable for ticket frontmatter."""
        out: dict[str, Any] = {
            "name": self.name,
        }
        if self.enter is not None:
            out["enter"] = self.enter
        if self.exit is not None:
            out["exit"] = self.exit
        out["steps"] = []
        for step in self.steps:
            entry: dict[str, Any] = {"name": step.name}
            if step.contexts:
                entry["contexts"] = list(step.contexts)
            if step.assignee:
                entry["assignee"] = step.assignee
            if step.requires:
                entry["requires"] = step.requires
            if step.run is not None:
                entry["run"] = step.run
            out["steps"].append(entry)
        return out


def step_script(workflow: Any, cfg: Any, key: str) -> str | None:
    """The `enter` or `exit` step-script ref a ticket's workflow names.

    A frozen mapping carries its own refs; an unprepared string reference loads
    the definition it would freeze. A missing workflow names none. A malformed
    frozen value raises `WorkflowError`; `coga validate` reports it.
    """
    if key not in STEP_SCRIPT_KEYS:
        raise ValueError(f"unknown step script {key!r}")
    if isinstance(workflow, str):
        from coga.paths import load_workflow

        return getattr(load_workflow(cfg, workflow), key)
    if not isinstance(workflow, dict):
        return None
    return _parse_step_script_ref(workflow.get(key), f"frozen workflow `{key}`")


# --- helpers ------------------------------------------------------------------


def _parse_step_script_ref(raw: Any, where: str) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip() or raw != raw.strip():
        raise WorkflowError(f"{where} must be a script ref, got {raw!r}")
    return raw


def step_attachment_error(step: dict[str, Any]) -> str | None:
    for key in ("skill", "skills"):
        if key in step:
            return f"has unknown key `{key}:`; attach the step's procedure with `contexts: [<ref>]`"
    return None


def _parse_step(raw: Any, source: Path) -> WorkflowStep:
    if not isinstance(raw, dict) or "name" not in raw:
        raise WorkflowError(
            f"{source}: step must be a mapping with a `name` field, got {raw!r}"
        )
    name = raw["name"]
    if not isinstance(name, str) or not name.strip():
        raise WorkflowError(f"{source}: step `name` must be a non-empty string")
    if error := step_attachment_error(raw):
        raise WorkflowError(f"{source}: step {name!r} {error}")
    contexts_raw = raw.get("contexts", [])
    if not isinstance(contexts_raw, list):
        raise WorkflowError(
            f"{source}: step {name!r} `contexts:` must be a list, got {contexts_raw!r}"
        )
    for ref in contexts_raw:
        if not isinstance(ref, str) or not ref:
            raise WorkflowError(
                f"{source}: step {name!r} `contexts` entry must be a non-empty "
                f"string, got {ref!r}"
            )
    assignee = raw.get("assignee")
    if assignee is not None and (
        not isinstance(assignee, str) or assignee not in VALID_ASSIGNEE_ROLES
    ):
        hint = (
            " — `human` was renamed to `owner`"
            if assignee == "human"
            else " (role token only — literal nicknames not allowed)"
        )
        raise WorkflowError(
            f"{source}: step {name!r} assignee {assignee!r} must be one of "
            f"{sorted(VALID_ASSIGNEE_ROLES)}{hint}"
        )
    requires = raw.get("requires")
    if requires is not None:
        # Imported lazily to keep step_gate out of workflow's import graph.
        from coga.step_gate import known_gate_tokens

        if not isinstance(requires, str) or requires not in known_gate_tokens():
            raise WorkflowError(
                f"{source}: step {name!r} requires {requires!r} must be one of "
                f"{sorted(known_gate_tokens())} (a registered completion gate)"
            )
    run = raw.get("run")
    if run is not None and (not isinstance(run, str) or not run.strip()):
        raise WorkflowError(f"{source}: step {name!r} run must be a script ref")
    return WorkflowStep(
        name=name,
        contexts=tuple(contexts_raw),
        assignee=assignee,
        requires=requires,
        run=run,
    )


def _parse_inline_sections(body: str, step_names: set[str]) -> dict[str, str]:
    """Split the markdown body by `## <heading>` into sections keyed by heading text.

    Only returns sections whose heading matches a step name. Use the shared
    section parser so fenced example headings cannot split or create steps.
    """
    return {
        section.heading: body[section.content_start:section.end].strip()
        for section in body_sections(body)
        if section.heading in step_names
    }


__all__ = [
    "Workflow", "WorkflowStep", "WorkflowError", "WorkflowNotFoundError",
    "VALID_ASSIGNEE_ROLES", "REMOVED_GIT_FIELD_HINT",
    "STEP_SCRIPT_KEYS", "step_script",
]
