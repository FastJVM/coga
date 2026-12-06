"""Recurring task templates under `coga/recurring/<name>/`."""

from __future__ import annotations

import re
import shutil
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import tomllib

import yaml

from coga.create import create_task
from coga.config import Config, ConfigError
from coga.delete_task import DeleteTaskError, run_delete_task
from coga.launch_script import (
    SCRIPT_ENTRY_POINT,
    resolve_step_script,
    script_entry_point as resolve_script_entry_point,
)
from coga.logfile import append_log, iter_log_messages
from coga.paths import (
    missing_skill_message,
    packaged_template_path,
    recurring_dir,
    resolve_skill_path,
    skill_unresolved,
    load_workflow,
    tasks_dir,
)
from coga.period_state import write_snapshot
from coga.recurring_state import (
    ABSENT,
    CARRIER,
    DEFINITION,
    INCOMPLETE,
    STATE_ONLY,
    RECURRING_HEADING,
    SERVICED_PERIOD_KEY,
    RecurringStateError,
    active_parent_dir,
    ensure_parent_state,
    inspect_parent_dir,
    parked_parent_dir,
    read_serviced_period,
    write_serviced_period,
)
from coga.recurring_clone import (
    SCOPE_CLONE,
    SCOPE_REPO,
    SCOPES,
    CloneLedgerEntry,
    read_clone_ledger,
)
from coga.step_scripts import exit_failure
from coga.taskfile import TaskFileError
from coga.tasks import (
    BootstrapRef,
    TaskNotFoundError,
    TaskRef,
    list_tasks,
    read_ticket,
    resolve_bootstrap,
)
from coga.ticket import REJECTED_TICKET_KEYS, Ticket, TicketError
from coga.validate import TaskValidationError
from coga.workflow import Workflow, WorkflowError, WorkflowNotFoundError


_FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)
class RecurringError(Exception):
    pass


class AgentUnavailableError(RecurringError):
    """An agent-backed period this run cannot spawn an agent for.

    Not a template fault: `scan_due` gives it a scan row instead of filing it
    with genuine template errors (see `DueScan.agent_refusals`).
    """


def _normalize_delegate(value: Any) -> str:
    """Return one canonical bootstrap delegate or fail on its declaration."""
    if not isinstance(value, str) or not value.strip():
        raise RecurringError("`delegate` must be a non-empty string")
    name = value.strip()
    suffix = name[len("bootstrap/"):] if name.startswith("bootstrap/") else ""
    if (
        not suffix.strip()
        or suffix in {".", ".."}
        or "/" in suffix
        or "\\" in suffix
    ):
        raise RecurringError(
            "`delegate` must name a stateless bootstrap command ticket as "
            "`bootstrap/<name>`"
        )
    return name


def resolve_agent_delegate(cfg: Config, delegate: str) -> BootstrapRef:
    """Resolve a recurring delegate and reject deterministic command tickets.

    Delegation exists to remove an agent wrapper around a second agent launch.
    A bootstrap ``ticket.py`` is already deterministic, so recurring work that
    needs it belongs in the recurring template's own ``ticket.py`` and remains
    in the headless admission class.
    """
    name = _normalize_delegate(delegate)
    try:
        target = resolve_bootstrap(cfg, name)
    except TaskNotFoundError as exc:
        raise RecurringError(
            f"recurring delegate {name!r} does not resolve: {exc}"
        ) from exc
    if resolve_script_entry_point(target) is not None:
        raise RecurringError(
            f"recurring delegate {name!r} is script-backed; put deterministic "
            f"recurring work in the template's own `{SCRIPT_ENTRY_POINT}` "
            "instead of delegating to a bootstrap script"
        )
    return target


# The default workflow a template without one materializes into. Its single
# step explicitly declares `assignee: agent` and carries no completion gate, so
# it already satisfies the delegated bound below.
DEFAULT_PERIOD_WORKFLOW = "recurring/body"

DELEGATED_WORKFLOW_RULE = (
    "a delegated recurring period must resolve to a workflow with exactly one "
    "step, that step explicitly declaring `assignee: agent`, and no `requires:` "
    f"completion gate (the default `{DEFAULT_PERIOD_WORKFLOW}` qualifies)"
)


def _delegated_bound_violation(
    steps: Sequence[tuple[Any, Any]] | None,
) -> str | None:
    """Why these (role, requires) pairs break the delegated bound, or None.

    A delegated period represents **one bootstrap agent job**: the runner
    launches the frozen bootstrap target and completes the whole period on that
    target's done signal, without advancing the period workflow. So the period's
    workflow is only its lifecycle envelope, and it must not promise anything
    the runner will not deliver.

    - More than one step would leave later steps — including a human gate — with
      no chance to run before whole-period completion skipped them.
    - A peer, owner, or omitted role would derive an operator that disagrees
      with the bootstrap agent actually doing the work.
    - A completion requirement would be a gate nothing evaluates. It is rejected
      even when it currently *passes*, because whether it passes is run state,
      not a property of the contract.

    Jobs that genuinely need multiple steps, peer review, or a gate run through
    ordinary recurring execution, without `delegate`.
    """
    if steps is None:
        return (
            "its workflow is missing or malformed, so the delegated bound "
            f"cannot be verified: {DELEGATED_WORKFLOW_RULE}"
        )
    if len(steps) != 1:
        return (
            f"its workflow has {len(steps)} steps; {DELEGATED_WORKFLOW_RULE}"
        )
    role, requires = steps[0]
    if role != "agent":
        shown = "omitted" if role in (None, "") else repr(role)
        return (
            f"its only step declares assignee={shown}; {DELEGATED_WORKFLOW_RULE}"
        )
    if requires:
        return (
            f"its only step declares requires={requires!r}, a completion gate "
            f"nothing evaluates for a delegated period; {DELEGATED_WORKFLOW_RULE}"
        )
    return None


def delegated_workflow_violation(workflow: Workflow) -> str | None:
    """Check a loaded workflow definition against the delegated bound."""
    return _delegated_bound_violation(
        [(step.assignee, step.requires) for step in workflow.steps]
    )


def delegated_frozen_workflow_violation(
    ticket: Ticket, *, require_step: bool = True
) -> str | None:
    """Check a materialized period's frozen snapshot against the bound.

    `require_step` also requires the period to be at step 1: with one step there
    is nowhere else to be, so any other position means the snapshot and the
    position disagree. A direct launch of a draft/paused period checks the shape
    before its prospective activation has seeded a position, and checks the
    position again afterwards.
    """
    wf = ticket.workflow
    steps = wf.get("steps") if isinstance(wf, dict) else None
    if not isinstance(steps, list) or not all(
        isinstance(step, Mapping) for step in steps
    ):
        return _delegated_bound_violation(None)
    violation = _delegated_bound_violation(
        [(step.get("assignee"), step.get("requires")) for step in steps]
    )
    if violation is not None:
        return violation
    if require_step and ticket.step_index() != 1:
        return (
            f"its current step is {ticket.step!r}, but a delegated period's "
            "one-step workflow must be at step 1"
        )
    return None


def assert_template_delegation(cfg: Config, template: "Template") -> BootstrapRef:
    """Gate a delegating template before any period is materialized.

    Resolves the bootstrap target and checks the workflow the period *would*
    freeze, so an ineligible template is refused while it still has no task on
    disk to roll back.
    """
    target = resolve_agent_delegate(cfg, template.delegate or "")
    name = template.frontmatter.get("workflow") or DEFAULT_PERIOD_WORKFLOW
    try:
        workflow = load_workflow(cfg, name)
    except WorkflowError as exc:
        raise RecurringError(
            f"delegating template declares workflow {name!r}, which does not "
            f"load: {exc}"
        ) from exc
    violation = delegated_workflow_violation(workflow)
    if violation is not None:
        raise RecurringError(
            f"delegating template cannot use workflow {name!r}: {violation}"
        )
    return target


def _has_template_script(cfg: Config, template: "Template") -> bool:
    if template.script_entry_point is not None:
        return True
    name = template.frontmatter.get("workflow") or DEFAULT_PERIOD_WORKFLOW
    try:
        workflow = load_workflow(cfg, name)
        run = workflow.steps[0].run
        return run is not None and resolve_step_script(cfg, run).is_file()
    except (WorkflowError, ConfigError, OSError, ValueError) as exc:
        raise RecurringError(f"template {template.name!r}: {exc}") from exc


# The branch pair switches the invoking checkout between a ticket branch and
# its base; a recurring run works in a disposable checkout and uses
# `git/recurring-enter` / `git/recurring-exit` instead.
BRANCH_STEP_SCRIPTS = frozenset({"git/ticket-enter", "git/ticket-exit"})


def branch_step_script_violation(workflow: Workflow, name: str) -> str | None:
    """Why a recurring template may not use `workflow`'s step scripts, if so."""
    used = [ref for ref in (workflow.enter, workflow.exit) if ref in BRANCH_STEP_SCRIPTS]
    if not used:
        return None
    return (
        f"workflow {name!r} declares the branch step scripts "
        f"{' and '.join(f'`{ref}`' for ref in used)}; recurring work uses "
        "`git/recurring-enter` / `git/recurring-exit`"
    )


def assert_template_step_scripts(cfg: Config, template: "Template") -> None:
    """Refuse a template whose workflow declares the branch step scripts.

    Runs before any period is created, reused, reactivated or prepared, so a
    refusal leaves the period and its serviced record untouched. Recurring
    work runs in a disposable checkout and never moves it to a ticket branch;
    any other `enter`/`exit` script is the workflow's own business.
    """
    name = template.frontmatter.get("workflow") or DEFAULT_PERIOD_WORKFLOW
    if not isinstance(name, str):
        return
    try:
        workflow = load_workflow(cfg, name)
    except WorkflowError:
        return  # assert_template_workflow reports an unloadable workflow
    violation = branch_step_script_violation(workflow, name)
    if violation is not None:
        raise RecurringError(f"template {template.name!r}: {violation}")


def assert_template_workflow(cfg: Config, template: "Template") -> None:
    """Refuse a template whose period workflow cannot be frozen.

    `create_task` performs the same resolution, but only after the replace-done
    path has already deleted the prior period's task — so a template pointing
    at a removed workflow (or a workflow naming a removed step skill) must be
    refused here, while there is still nothing to roll back.
    """
    name = template.frontmatter.get("workflow") or DEFAULT_PERIOD_WORKFLOW
    try:
        workflow = load_workflow(cfg, name)
    except WorkflowError as exc:
        raise RecurringError(
            f"template declares workflow {name!r}, which does not load: {exc}"
        ) from exc
    missing = [
        ref
        for step in workflow.steps
        for ref in step.skills
        if skill_unresolved(cfg, ref)
    ]
    if missing:
        raise RecurringError(
            "\n".join(
                missing_skill_message(cfg, ref, source=f"Workflow {name!r}")
                for ref in missing
            )
        )


def assert_frozen_delegation(
    ref: TaskRef, ticket: Ticket, *, require_step: bool = True
) -> None:
    """Gate a materialized delegated period before dispatch or completion.

    Re-checked after every ticket/config reload — before spawning the target and
    again before the sentinel completes the period — so a workflow edited while
    a child runs cannot slip a gate past whole-period completion. A refusal must
    leave the period untouched: no target spawned, no advance, no completion.
    """
    violation = delegated_frozen_workflow_violation(
        ticket, require_step=require_step
    )
    if violation is not None:
        raise RecurringError(
            f"delegated period {ref.id_slug} cannot run: {violation}"
        )


def frozen_task_delegate(ref: TaskRef, ticket: Ticket) -> str | None:
    """Read the immutable delegate snapshot from a materialized period task."""
    if "delegate" not in ticket.frontmatter:
        return None
    if ref.directory != "recurring":
        raise RecurringError(
            f"task {ref.id_slug} declares `delegate`, but that field is "
            "reserved for materialized recurring period tasks"
        )
    if resolve_script_entry_point(ref) is not None:
        raise RecurringError(
            f"delegating recurring task {ref.id_slug} also carries a reserved "
            f"`{SCRIPT_ENTRY_POINT}`; `delegate` and `{SCRIPT_ENTRY_POINT}` "
            "are mutually exclusive"
        )
    return _normalize_delegate(ticket.frontmatter["delegate"])


@dataclass
class Template:
    """A recurring task — a ticket-format directory under `recurring/<name>/`.

    `ticket.md` carries the schedule and run body; its blackboard region
    (below the fence) persists across runs for task-specific forward state,
    including the sweep-owned `## Recurring` / `serviced_period:` section
    (`recurring_state`).
    """

    path: Path  # the selected *definition* directory (local or packaged)
    name: str
    frontmatter: dict[str, Any]
    body: str
    # The repo-local parent directory holding cross-run state. Equal to `path`
    # for a local definition; the repo's `recurring/<name>/` (a state-only
    # carrier) for a package-backed one. Never a package path.
    state_dir: Path | None = None
    origin: str = "local"

    @classmethod
    def load(
        cls,
        path: Path,
        *,
        now: datetime | None = None,
        state_dir: Path | None = None,
        origin: str = "local",
    ) -> "Template":
        fm, body = _read_template_source(path)
        rejected = sorted(set(fm) & REJECTED_TICKET_KEYS)
        if rejected:
            raise RecurringError(
                "recurring template carries metadata the simplified ticket "
                f"format removed: {rejected}. Delete these keys; use owner "
                "for the human of record and optional agent for the main "
                "agent choice. Workflow step roles derive the operator."
            )
        if "schedule" not in fm:
            raise RecurringError("`schedule` is required")
        validate_schedule(fm["schedule"], now or datetime.now())
        if not isinstance(fm.get("run_when_inactive", False), bool):
            raise RecurringError("`run_when_inactive` must be a bool")
        scope = fm.get("scope", SCOPE_REPO)
        if scope not in SCOPES:
            raise RecurringError(
                f"`scope` must be one of {', '.join(SCOPES)}; got {scope!r}"
            )
        if scope == SCOPE_CLONE:
            # A clone-scoped run has no period task, so nothing can host an
            # agent phase, a delegated launch, or cross-run task state.
            if not (path / SCRIPT_ENTRY_POINT).is_file():
                raise RecurringError(
                    f"`scope: clone` requires a reserved `{SCRIPT_ENTRY_POINT}`: "
                    "a clone-scoped run has no period task for an agent to work"
                )
            for key in ("delegate", "state_keys", "workflow"):
                if key in fm:
                    raise RecurringError(
                        f"`{key}` needs a period task; `scope: clone` creates none"
                    )
        if "state_keys" in fm:
            state_keys = fm["state_keys"]
            if not isinstance(state_keys, list) or not all(
                isinstance(key, str) and key.strip() for key in state_keys
            ):
                raise RecurringError(
                    "`state_keys` must be a list of non-empty strings"
                )
        if "delegate" in fm:
            _normalize_delegate(fm["delegate"])
            if (path / SCRIPT_ENTRY_POINT).is_file():
                raise RecurringError(
                    "`delegate` and a reserved `ticket.py` are mutually "
                    "exclusive — a template either runs its own deterministic "
                    "phase or delegates its whole period to one bootstrap "
                    "launch"
                )
        return cls(
            path=path,
            name=path.name,
            frontmatter=fm,
            body=body,
            state_dir=state_dir if state_dir is not None else path,
            origin=origin,
        )

    @property
    def scope(self) -> str:
        return self.frontmatter.get("scope", SCOPE_REPO)

    @property
    def clone_scoped(self) -> bool:
        return self.scope == SCOPE_CLONE

    @property
    def runs_when_inactive(self) -> bool:
        return self.frontmatter.get("run_when_inactive", False)

    @property
    def schedule(self) -> str:
        return self.frontmatter["schedule"]

    @property
    def script_entry_point(self) -> Path | None:
        """The template's reserved `ticket.py`, copied into every period task.

        The same fixed-name classifier `coga launch` applies to a task
        directory, asked one step earlier: a template that carries the entry
        point produces period tasks that run deterministically, with no agent
        and no TTY. There is no declaration field — the file's presence is the
        whole signal.
        """
        candidate = self.path / SCRIPT_ENTRY_POINT
        return candidate if candidate.is_file() else None

    @property
    def delegate(self) -> str | None:
        """The `bootstrap/<name>` target this template's period delegates to.

        A delegating template stays agent-backed for admission (the delegated
        run is an agent launch, so a headless sweep refuses it before the
        period task exists), but the sweep launches this target in-process —
        in the operator's own terminal — instead of launching an agent session
        on the period task itself. See `_run_delegated_task`.
        """
        value = self.frontmatter.get("delegate")
        return value.strip() if isinstance(value, str) else None

    @property
    def ticket_path(self) -> Path:
        """The template's single-file `ticket.md`.

        Its blackboard region (below the `<!-- coga:blackboard -->` fence)
        holds task-specific working state composed into each run's prompt.
        For a package-backed template the repo state lives in `state_path`.
        """
        return self.path / "ticket.md"

    @property
    def state_path(self) -> Path:
        """The repo-local parent ticket whose blackboard holds cross-run state.

        The definition's own ticket for a local template; the repo carrier at
        `recurring/<name>/ticket.md` (or a uniquely parked one) for a
        package-backed template. It may not exist before first use.
        """
        return (self.state_dir or self.path) / "ticket.md"

    @property
    def packaged(self) -> bool:
        return self.origin == ORIGIN_PACKAGE


# --- effective recurring catalog ----------------------------------------------

JOBS_FILE = "jobs.toml"
ORIGIN_LOCAL = "local"
ORIGIN_PACKAGE = "package"

SELECTION_ENABLED = "enabled"
SELECTION_DISABLED = "disabled"
SELECTION_PARKED = "parked"
SELECTION_UNSELECTED = "unselected"
SELECTION_ERROR = "error"


@dataclass(frozen=True)
class TemplateSource:
    """One logical recurring job: its selected definition and its repo state.

    `definition_dir` is where the job's definition (ticket, `ticket.py`,
    runbooks) is read from — a repo override or the installed package — and
    is never written. `state_dir` is the repo-local parent directory whose
    `ticket.md` holds cross-run state; it may not exist yet.
    """

    name: str
    definition_dir: Path | None
    origin: str | None
    state_dir: Path
    selection: str
    reason: str | None = None
    error: str | None = None

    @property
    def enabled(self) -> bool:
        return self.selection == SELECTION_ENABLED and self.error is None

    @property
    def ticket_path(self) -> Path | None:
        return None if self.definition_dir is None else self.definition_dir / "ticket.md"

    def load(self, *, now: datetime | None = None) -> Template:
        """Load the selected definition, failing on configuration errors."""
        if self.error is not None:
            raise RecurringError(self.error)
        if self.definition_dir is None:
            raise RecurringError(self.reason or f"recurring/{self.name} has no definition")
        return Template.load(
            self.definition_dir,
            now=now,
            state_dir=self.state_dir,
            origin=self.origin or ORIGIN_LOCAL,
        )

    def refusal(self) -> str:
        """Why a named launch or force run must not run this job, with remedy."""
        if self.error is not None:
            return self.error
        return self.reason or f"recurring/{self.name} is not enabled"


def packaged_recurring_dir() -> Path:
    """The installed package's recurring definitions (read-only)."""
    return packaged_template_path("recurring")


def jobs_file_path(cfg: Config) -> Path:
    return recurring_dir(cfg) / JOBS_FILE


def read_job_selection(cfg: Config) -> dict[str, bool]:
    """Parse `coga/recurring/jobs.toml`'s `[jobs]` table; {} when absent.

    Invalid TOML, unknown keys, invalid names or non-boolean values raise
    `RecurringError`: selection is configuration and must not be guessed.
    """
    path = jobs_file_path(cfg)
    try:
        raw = path.read_bytes()
    except FileNotFoundError as exc:
        if path.is_symlink():
            raise RecurringError(
                f"{path} is unreadable: its symlink target is missing; repair "
                "the selection file before running recurring jobs"
            ) from exc
        return {}
    except OSError as exc:
        raise RecurringError(f"{path} is unreadable: {exc}") from exc
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise RecurringError(f"{path} is not valid TOML: {exc}") from exc
    unknown = sorted(set(data) - {"jobs"})
    if unknown:
        raise RecurringError(
            f"{path} has unknown top-level keys {unknown}; only `[jobs]` is allowed"
        )
    jobs = data.get("jobs", {})
    if not isinstance(jobs, dict):
        raise RecurringError(f"{path}: `jobs` must be a table of name = true/false")
    out: dict[str, bool] = {}
    for name, value in jobs.items():
        if not valid_template_name(name):
            raise RecurringError(
                f"{path}: {name!r} is not a recurring job name (parked `_name` "
                "directories are not selected through jobs.toml)"
            )
        if not isinstance(value, bool):
            raise RecurringError(
                f"{path}: jobs.{name} must be true or false, got {value!r}"
            )
        out[name] = value
    return out


def render_job_selection(jobs: Mapping[str, bool]) -> str:
    """A fresh `jobs.toml` body with explicit entries, in name order."""
    lines = [
        "# Recurring job selection: `name = true` enables a local definition, or",
        "# the bundled one when no local definition exists; `false` disables",
        "# either. A job with no entry keeps local-only activation, and a newly",
        "# bundled job stays disabled until selected here. See coga/recurring.",
        "[jobs]",
    ]
    lines += [f"{name} = {'true' if value else 'false'}" for name, value in sorted(jobs.items())]
    return "\n".join(lines) + "\n"


def planned_job_selection(cfg: Config, name: str, value: bool) -> bytes | None:
    """`jobs.toml` bytes with `name` set to `value`, or None when unchanged.

    Edits preserve every other entry, comment and formatting (tomlkit). The
    current file must already be valid selection data.
    """
    import tomlkit

    current = read_job_selection(cfg)
    if current.get(name) is value:
        return None
    path = jobs_file_path(cfg)
    if not path.exists():
        return render_job_selection({name: value}).encode("utf-8")
    doc = tomlkit.parse(path.read_text(encoding="utf-8"))
    if "jobs" not in doc:
        doc["jobs"] = tomlkit.table()
    doc["jobs"][name] = value
    return tomlkit.dumps(doc).encode("utf-8")


def _job_names(cfg: Config, selection: Mapping[str, bool]) -> list[str]:
    names: set[str] = set(selection)
    root = recurring_dir(cfg)
    if root.is_dir():
        for child in root.iterdir():
            if not child.is_dir():
                continue
            name = child.name[1:] if child.name.startswith("_") else child.name
            if name and valid_template_name(name):
                names.add(name)
    packaged = packaged_recurring_dir()
    if packaged.is_dir():
        for child in packaged.iterdir():
            if (child / "ticket.md").is_file() and not child.name.startswith("_"):
                names.add(child.name)
    return sorted(names)


def template_source_for_selection(
    cfg: Config, name: str, selection: Mapping[str, bool]
) -> TemplateSource:
    """Resolve a job against the supplied selection without reading jobs.toml."""
    active = inspect_parent_dir(active_parent_dir(cfg, name))
    parked = inspect_parent_dir(parked_parent_dir(cfg, name))
    packaged = packaged_recurring_dir() / name
    package_def = packaged if (packaged / "ticket.md").is_file() else None
    chosen = selection.get(name)
    jobs = jobs_file_path(cfg)

    def source(**kw: Any) -> TemplateSource:
        kw.setdefault("state_dir", active.path)
        return TemplateSource(name=name, **kw)

    if active.kind == INCOMPLETE:
        return source(
            definition_dir=active.path, origin=ORIGIN_LOCAL,
            selection=SELECTION_ERROR, error=active.problem,
        )
    if parked.kind != ABSENT:
        if active.kind == DEFINITION:
            return source(
                definition_dir=active.path, origin=ORIGIN_LOCAL,
                selection=SELECTION_ERROR,
                error=(
                    f"recurring/{name} has both an active local definition and "
                    f"a parked `_{name}/`; keep one of them"
                ),
            )
        if active.kind in {CARRIER, STATE_ONLY}:
            return source(
                definition_dir=None, origin=None, selection=SELECTION_ERROR,
                error=(
                    f"recurring/{name} has state in both `{name}/` and parked "
                    f"`_{name}/`; reconcile their cursors before running it"
                ),
            )
        if parked.kind == INCOMPLETE:
            definition, origin = parked.path, ORIGIN_LOCAL
        elif parked.kind == DEFINITION:
            definition, origin = parked.path, ORIGIN_LOCAL
        else:
            definition, origin = package_def, ORIGIN_PACKAGE if package_def else None
        return source(
            definition_dir=definition, origin=origin, state_dir=parked.path,
            selection=SELECTION_PARKED,
            reason=(
                f"recurring/{name} is parked at {parked.path}; rename it to "
                f"`{name}/` to resume it (its state moves with it)"
            ),
        )
    local_def = active.path if active.kind == DEFINITION else None
    definition = local_def or package_def
    origin = ORIGIN_LOCAL if local_def else (ORIGIN_PACKAGE if package_def else None)
    if chosen is False:
        return source(
            definition_dir=definition, origin=origin, selection=SELECTION_DISABLED,
            reason=(
                f"recurring/{name} is disabled by `{name} = false` in {jobs}; "
                f"set it to true to run it"
            ),
        )
    if chosen is True:
        if definition is None:
            return source(
                definition_dir=None, origin=None, selection=SELECTION_ERROR,
                error=(
                    f"{jobs} enables {name!r}, but neither a local "
                    f"recurring/{name}/ticket.md nor a bundled definition exists. "
                    "Remove the stale entry or provide a local definition."
                ),
            )
        return source(definition_dir=definition, origin=origin, selection=SELECTION_ENABLED)
    if local_def is not None:
        return source(definition_dir=local_def, origin=ORIGIN_LOCAL, selection=SELECTION_ENABLED)
    if package_def is not None:
        return source(
            definition_dir=package_def, origin=ORIGIN_PACKAGE,
            selection=SELECTION_UNSELECTED,
            reason=(
                f"bundled recurring/{name} is available but not selected; add "
                f"`{name} = true` under [jobs] in {jobs} to enable it"
            ),
        )
    return source(
        definition_dir=None, origin=None, selection=SELECTION_UNSELECTED,
        reason=(
            None if active.kind == ABSENT
            else f"recurring/{name} holds state but no definition"
        ),
    )


def iter_template_sources(cfg: Config) -> list[TemplateSource]:
    """Every logical recurring job, with its selection and definition origin.

    Read-only: creates no state. A broken `jobs.toml` marks every job as a
    configuration error (no job can be selected safely).
    """
    try:
        selection = read_job_selection(cfg)
    except RecurringError as exc:
        return [
            TemplateSource(
                name=name, definition_dir=None, origin=None,
                state_dir=active_parent_dir(cfg, name),
                selection=SELECTION_ERROR, error=str(exc),
            )
            for name in _job_names(cfg, {})
        ] or [
            TemplateSource(
                name=JOBS_FILE, definition_dir=None, origin=None,
                state_dir=recurring_dir(cfg), selection=SELECTION_ERROR,
                error=str(exc),
            )
        ]
    return [
        template_source_for_selection(cfg, name, selection)
        for name in _job_names(cfg, selection)
    ]


def resolve_template_source(cfg: Config, name: str) -> TemplateSource:
    """The effective source of one named job (also when it is not enabled)."""
    try:
        selection = read_job_selection(cfg)
    except RecurringError as exc:
        return TemplateSource(
            name=name, definition_dir=None, origin=None,
            state_dir=active_parent_dir(cfg, name),
            selection=SELECTION_ERROR, error=str(exc),
        )
    return template_source_for_selection(cfg, name, selection)


def load_effective_template(
    cfg: Config, name: str, *, now: datetime | None = None
) -> Template:
    """Load `name`'s selected definition regardless of selection status.

    For callers acting on an already materialized period (state keys, damage
    checks): they need the definition metadata, not a new admission.
    """
    src = resolve_template_source(cfg, name)
    if src.error is not None or src.definition_dir is None:
        raise RecurringError(src.refusal())
    return src.load(now=now)


@dataclass
class CreateOutcome:
    """Result of asking for one template's run ticket.

    `created` is True when this call created the run ticket and recorded its
    period as serviced. Otherwise `ref` is a run ticket that already exists —
    an open run — and `status` is its status (`unknown` when unreadable):
    nothing was created, resumed, replaced or recorded.
    """

    ref: TaskRef
    created: bool
    period_key: str
    status: str = "active"


@dataclass
class DueTask:
    """One recurring template's run for this sweep.

    `ref` is None when the template already serviced the current period (its
    `## Recurring` / `serviced_period:` covers it). `open_run` marks a run
    ticket that already existed: the template is skipped and its owner
    notified until a human finishes or deletes that run. `detail` explains an
    open run that needs more than its status (a pending exit handoff).
    """

    template: str
    ref: TaskRef | None
    last_fire: datetime
    created: bool
    status: str
    delegate: str | None = None
    period_key: str = ""
    open_run: bool = False
    detail: str = ""

    @property
    def launchable(self) -> bool:
        """A run this sweep created and has not yet launched."""
        return self.created and self.status == "active"


@dataclass
class DueScan:
    """Outcome of scanning every recurring template for the current period."""

    tasks: list[DueTask]
    errors: list[tuple[str, str]]  # (template_filename, error_message)
    # The period an errored template was deciding, when it loaded far enough
    # to have one; outcome lines use `-` otherwise.
    error_periods: dict[str, str] = field(default_factory=dict)
    # `done` runs this scan deleted (a completion whose deletion did not
    # happen). The runner publishes their removal with its state commit.
    removed_runs: list[TaskRef] = field(default_factory=list)

    # No DueTask exists for these skips: no creation, recovery or escalation.
    # The firing is None when the unvalidated schedule yields none.
    inactivity_skips: list[tuple[str, datetime | None]] = field(default_factory=list)
    inactive_since: str | None = None
    # `(template, last_fire, reason)` for each due agent-backed template this
    # run could not spawn an agent for. Not a template error: each gets a scan
    # row reading `skip (<agent_refusal_label>)`.
    agent_refusals: list[tuple[str, datetime, str]] = field(default_factory=list)
    agent_refusal_label: str = ""
    unknown_workflow: bool = False

    @property
    def inactivity_reason(self) -> str:
        return f"repo inactive since {self.inactive_since}"

    @property
    def due(self) -> list[DueTask]:
        """Runs this scan created, most-overdue first."""
        return sorted(
            (t for t in self.tasks if t.launchable), key=lambda t: t.last_fire
        )

    @property
    def open_runs(self) -> list[DueTask]:
        """Templates skipped because a run ticket already exists."""
        return [t for t in self.tasks if t.open_run]


_AGENT_NEEDS_TTY = (
    "an agent run requires a TTY (stdin and stdout must both be terminals). "
    "Run `coga recurring --interactive` from a real shell. New unattended "
    f"runs require a `{SCRIPT_ENTRY_POINT}` deterministic half in the "
    "template."
)
_AGENT_NEEDS_TTY_LABEL = "agent needs a TTY"

SWEEP_ACTOR = "system:recurring"
"""Audit actor for the sweep's outcome lines and the blocks it writes."""


def scan_due(
    cfg: Config,
    now: datetime | None = None,
    *,
    allow_interactive: bool = True,
    force: bool = False,
    agent_unavailable_reason: str | None = None,
    agent_unavailable_label: str = _AGENT_NEEDS_TTY_LABEL,
    inactive_since: str | None = None,
) -> DueScan:
    """Scan every recurring template and create the run tickets that are due.

    For each enabled template (skipping `_`-prefixed directories) this
    resolves the latest scheduled firing and its period key, then:

    - an existing run ticket at `recurring/<name>` is an **open run**: nothing
      is created, resumed or replaced, and the caller skips and notifies. A
      `done` leftover (a completion whose deletion did not happen) is deleted
      first and treated as absent, unless it carries a pending exit handoff;
    - a template whose `## Recurring` / `serviced_period:` already covers the
      period is skipped as serviced;
    - otherwise the run ticket is created `active` and the period recorded.

    `force` (the `coga recurring --force` knob) ignores the schedule and the
    serviced period, never an open run.

    `agent_unavailable_reason` replaces the default "requires a TTY" text on
    every template dropped by `allow_interactive=False`.
    `agent_unavailable_label` sets the short scan-row text. Each refusal goes
    into `DueScan.agent_refusals` for display in the scan table.
    """
    now = now or datetime.now()
    root = recurring_dir(cfg)
    sources = iter_template_sources(cfg)
    scan = DueScan(
        tasks=[],
        errors=[],
        inactive_since=inactive_since,
        agent_refusal_label=agent_unavailable_label,
    )
    if not root.is_dir() and not any(src.enabled for src in sources):
        return scan

    legacy = LegacyLedger(cfg)
    for legacy_file in _legacy_single_file_templates(root):
        # A recurring task is now a ticket-format directory, not a single
        # file. Flag a leftover `<name>.md` loudly so the migration to
        # `<name>/ticket.md` is not silently skipped.
        msg = (
            "legacy single-file recurring template — recurring tasks "
            "are now directories (recurring/<name>/ticket.md)"
        )
        sys.stderr.write(f"[recurring] skipping {legacy_file.name}: {msg}\n")
        scan.errors.append((legacy_file.name, msg))
    for src in sources:
        if src.error is not None:
            sys.stderr.write(f"[recurring] skipping {src.name}: {src.error}\n")
            scan.errors.append((src.name, src.error))
            continue
        if not src.enabled:
            # Disabled, parked, and unselected bundled jobs are not scheduled
            # (and `--force` does not enable them). Read-only views report why.
            continue
        path = src.definition_dir
        assert path is not None
        if _declares_clone_scope(path):
            # Serviced per clone by `scan_clone_due`, never as a shared period.
            continue
        try:
            if inactive_since is not None and not force:
                # A dormant repo's non-exempt template is skipped without
                # strict validation, so a stale key cannot alert for a repo
                # nobody works on; it surfaces when the repo wakes.
                exempt, skipped_fire = _read_inactivity_fields(path, now)
                if not exempt:
                    scan.inactivity_skips.append((src.name, skipped_fire))
                    continue
            template = src.load(now=now)
        except RecurringError as exc:
            sys.stderr.write(f"[recurring] skipping {src.name}: {exc}\n")
            scan.errors.append((src.name, str(exc)))
            continue

        last_fire = _last_firing(template.schedule, now)
        period_key = _period_key(template.schedule, last_fire)
        try:
            serviced = serviced_period(cfg, template.name, legacy)
            run, removed = existing_run(cfg, template.name)
            if removed is not None:
                scan.removed_runs.append(removed)
            if run is not None:
                status, detail = run_status(cfg, run)
                scan.tasks.append(
                    DueTask(
                        template=template.name,
                        ref=run,
                        last_fire=last_fire,
                        period_key=period_key,
                        created=False,
                        status=status,
                        open_run=True,
                        detail=detail,
                    )
                )
                continue
            if (
                not force
                and serviced is not None
                and period_key_at_least(serviced, period_key)
            ):
                scan.tasks.append(
                    DueTask(
                        template=template.name,
                        ref=None,
                        last_fire=last_fire,
                        period_key=period_key,
                        created=False,
                        status="done",
                    )
                )
                continue
            outcome = create_template(
                cfg,
                template,
                now,
                allow_agent=allow_interactive,
                agent_unavailable_reason=agent_unavailable_reason,
            )
            if not outcome.created:
                status, detail = run_status(cfg, outcome.ref)
                scan.tasks.append(
                    DueTask(
                        template=template.name,
                        ref=outcome.ref,
                        last_fire=last_fire,
                        period_key=period_key,
                        created=False,
                        status=status,
                        open_run=True,
                        detail=detail,
                    )
                )
                continue
            ticket = read_ticket(outcome.ref)
            delegate = frozen_task_delegate(outcome.ref, ticket)
        except AgentUnavailableError as exc:
            sys.stderr.write(f"[recurring] skipping {template.name}: {exc}\n")
            scan.agent_refusals.append((template.name, last_fire, str(exc)))
            scan.error_periods[template.name] = period_key
            continue
        except (RecurringError, WorkflowNotFoundError) as exc:
            # Don't let one bad template block the rest. Stderr keeps an
            # interactive `coga recurring` honest; the command also posts a
            # notification so the failure is never silent.
            sys.stderr.write(f"[recurring] skipping {template.name}: {exc}\n")
            scan.errors.append((template.name, str(exc)))
            scan.error_periods[template.name] = period_key
            if isinstance(exc, WorkflowNotFoundError) or isinstance(
                exc.__cause__, WorkflowNotFoundError
            ):
                scan.unknown_workflow = True
            continue

        scan.tasks.append(
            DueTask(
                template=template.name,
                ref=outcome.ref,
                last_fire=last_fire,
                delegate=delegate,
                period_key=period_key,
                created=True,
                status=ticket.status,
            )
        )
    return scan


# --- legacy serviced-period ledger --------------------------------------------
#
# Before `## Recurring`, the serviced period lived in `coga/log.md` as
# `created|reused <ref> for <period>` lines. Those lines are now plain
# history. A template that still has them but no `## Recurring` section has
# not been migrated: treating it as "never serviced" would re-run a period
# that already ran, so the sweep, a named launch, validation and trim-log
# refuse it until the one-shot migration has run. The operator runs the migration explicitly.
MIGRATION_HINT = "run `python -m coga_edge.migrate_recurring_state --apply`"
_LEGACY_LEDGER_RE = re.compile(r"^(?:created|reused)\s+\S+\s+for(?:\s|$)")


class LegacyLedger:
    """Which `recurring/<name>` refs still have old ledger records.

    The log is read once, lazily: only a template with no `## Recurring`
    section needs the answer.
    """

    def __init__(self, cfg: Config) -> None:
        self._cfg = cfg
        self._refs: frozenset[str] | None = None

    @property
    def refs(self) -> frozenset[str]:
        if self._refs is None:
            self._refs = frozenset(
                ref
                for ref, message in iter_log_messages(self._cfg)
                if ref.startswith("recurring/") and _LEGACY_LEDGER_RE.match(message)
            )
        return self._refs

    def has(self, name: str) -> bool:
        return _recurring_slug(name) in self.refs


def unmigrated_message(name: str, path: Path) -> str:
    return (
        f"coga/log.md still holds serviced-period ledger records for "
        f"recurring/{name}, but {path} has no `## Recurring` section; "
        f"{MIGRATION_HINT} before the next sweep or trim-log"
    )


def unmigrated_templates(cfg: Config) -> list[tuple[str, str]]:
    """`(name, message)` for each active template or state file the migration has not reached.

    A parked template that keeps its state ticket is included: its old ledger
    lines are still the only serviced-period record until it is migrated.
    """
    legacy = LegacyLedger(cfg)
    out: list[tuple[str, str]] = []
    for src in iter_template_sources(cfg):
        if src.definition_dir is None:
            continue
        if not src.enabled and not (src.state_dir / "ticket.md").is_file():
            continue
        try:
            state = read_serviced_period(cfg, src.name)
        except RecurringStateError as exc:
            if legacy.has(src.name):
                out.append((src.name, f"cannot verify migration for recurring/{src.name}: {exc}"))
            continue
        if not state.section and legacy.has(src.name):
            out.append((src.name, unmigrated_message(src.name, state.path)))
    return out


def serviced_period(
    cfg: Config, name: str, legacy: LegacyLedger | None = None
) -> str | None:
    """The latest period `name` serviced, or None when it never ran.

    Read from the template's `## Recurring` / `serviced_period:` (local
    definition or package-backed carrier). A malformed value, or an unmigrated
    legacy ledger, is a template error — never "serviced".
    """
    try:
        state = read_serviced_period(cfg, name)
    except RecurringStateError as exc:
        raise RecurringError(str(exc)) from exc
    if not state.section:
        if (legacy or LegacyLedger(cfg)).has(name):
            raise RecurringError(unmigrated_message(name, state.path))
        return None
    if state.period is None:
        raise RecurringError(
            f"`## {RECURRING_HEADING}` in {state.path} has no "
            f"`{SERVICED_PERIOD_KEY}:` value; restore it from git history or "
            "delete the section to treat the template as never serviced"
        )
    try:
        _period_key_position(state.period)
    except ValueError:
        raise RecurringError(
            f"invalid {SERVICED_PERIOD_KEY} {state.period!r} for recurring/{name} "
            f"in {state.path}; {_PERIOD_KEY_EXPECTATION}"
        ) from None
    return state.period


# --- run tickets ---------------------------------------------------------------


def run_status(cfg: Config, ref: TaskRef) -> tuple[str, str]:
    """`(status, detail)` of an existing run ticket, for the open-run row.

    `detail` names a pending exit handoff; an unreadable ticket is `unknown`.
    """
    try:
        status = read_ticket(ref).status
    except (TicketError, TaskFileError, OSError, UnicodeError) as exc:
        return "unknown", f"unreadable ticket: {exc}"
    if not isinstance(status, str) or not status:
        status = "unknown"
    failure = exit_failure(cfg, ref)
    return status, failure or ""


def existing_run(
    cfg: Config, name: str
) -> tuple[TaskRef | None, TaskRef | None]:
    """`(open run, removed leftover)` for template `name`.

    A `done` run at `recurring/<name>` is a completion whose deletion did not
    happen (for example a workflow with no `exit` script). It is deleted here
    and reported as the removed leftover, unless it carries a pending exit
    handoff (`## Step exit failure`, legacy marker included): that run is
    still open. Any other existing run, `canceled` included, is open.
    """
    ref = _task_with_slug(cfg, _recurring_slug(name))
    if ref is None:
        return None, None
    try:
        status = read_ticket(ref).status
    except (TicketError, TaskFileError, OSError, UnicodeError):
        return ref, None
    if status != "done" or exit_failure(cfg, ref) is not None:
        return ref, None
    try:
        run_delete_task(cfg, ref)
    except DeleteTaskError as exc:
        raise RecurringError(
            f"could not delete finished run {ref.id_slug}: {exc}"
        ) from exc
    append_log(
        cfg, ref.id_slug, SWEEP_ACTOR,
        "deleted finished run left by an earlier completion",
    )
    return None, ref


@dataclass
class CloneDue:
    """One clone-scoped template a sweep of this clone should run now."""

    template: Template
    last_fire: datetime
    period_key: str
    last_serviced: str | None


@dataclass
class CloneScan:
    due: list[CloneDue] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)
    inactivity_skips: list[str] = field(default_factory=list)
    serviced: list[str] = field(default_factory=list)


def _clone_period_serviced(entry: CloneLedgerEntry | None, period_key: str) -> bool:
    if entry is None:
        return False
    try:
        return period_key_at_least(entry.period, period_key)
    except (RecurringError, ValueError):
        # An unreadable period re-runs the idempotent per-clone job rather
        # than skipping it indefinitely.
        return False


def scan_clone_due(
    cfg: Config,
    now: datetime | None = None,
    *,
    force: bool = False,
    inactive_since: str | None = None,
    only: str | None = None,
) -> CloneScan:
    """Find the `scope: clone` templates this clone has not serviced yet.

    Read-only: nothing is created or committed. A template is due when this
    clone's ledger (`recurring_clone.read_clone_ledger`) does not cover the
    schedule's latest firing. `force` ignores the ledger and the inactivity
    gate; `only` restricts the scan to one template name (and implies the
    ledger is ignored, as `coga recurring launch <name>` does).
    """
    now = now or datetime.now()
    scan = CloneScan()
    for src in iter_template_sources(cfg):
        if only is not None and src.name != only:
            continue
        if src.definition_dir is None or not _declares_clone_scope(src.definition_dir):
            continue
        if not src.enabled:
            if src.error is not None or only is not None:
                # A named clone launch of a disabled/parked job is refused
                # with its remedy; a sweep just does not schedule it.
                sys.stderr.write(f"[recurring] skipping {src.name}: {src.refusal()}\n")
                scan.errors.append((src.name, src.refusal()))
            continue
        path = src.definition_dir
        try:
            if inactive_since is not None and not force and only is None:
                if not _read_inactivity_fields(path, now)[0]:
                    scan.inactivity_skips.append(src.name)
                    continue
            template = src.load(now=now)
        except RecurringError as exc:
            sys.stderr.write(f"[recurring] skipping {src.name}: {exc}\n")
            scan.errors.append((src.name, str(exc)))
            continue
        last_fire = _last_firing(template.schedule, now)
        period_key = _period_key(template.schedule, last_fire)
        entry = read_clone_ledger(cfg, template.name)
        if (
            not force
            and only is None
            and _clone_period_serviced(entry, period_key)
        ):
            scan.serviced.append(template.name)
            continue
        scan.due.append(
            CloneDue(
                template=template,
                last_fire=last_fire,
                period_key=period_key,
                last_serviced=entry.period if entry else None,
            )
        )
    return scan


def create_named(
    cfg: Config, name: str, now: datetime | None = None, *,
    removed_runs: list[TaskRef] | None = None,
) -> CreateOutcome:
    """Create the named template's run ticket now, ignoring its schedule.

    `name` is the directory name under `coga/recurring/`. A named launch is an
    explicit request: it runs the template's current period whatever
    `serviced_period` says and records that period as serviced. Only an open
    run refuses it; the outcome then describes that run.
    Report any deleted leftover before attempting to create its replacement.
    """
    now = now or datetime.now()
    src = resolve_template_source(cfg, name)
    if src.definition_dir is None and src.error is None and src.reason is None:
        raise RecurringError(f"no recurring task `recurring/{name}/`")
    if not src.enabled:
        # Named launch never silently enables a disabled, parked, or
        # unselected job; the refusal names the path and the remedy.
        raise RecurringError(src.refusal())
    template = src.load(now=now)
    if template.clone_scoped:
        raise RecurringError(
            f"recurring/{name} is `scope: clone`; it runs per clone with no "
            "period task"
        )
    serviced_period(cfg, template.name)
    _, removed = existing_run(cfg, template.name)
    if removed is not None and removed_runs is not None:
        removed_runs.append(removed)
    return create_template(cfg, template, now)


def create_template(
    cfg: Config,
    template: Template,
    now: datetime,
    *,
    allow_agent: bool = True,
    agent_unavailable_reason: str | None = None,
) -> CreateOutcome:
    """Create one template's run ticket for `now`'s firing.

    Refuses (returns the open run, `created=False`) when any ticket exists at
    `recurring/<name>`. Otherwise validates, creates the run `active` through
    `create_task`, copies `ticket.py` and the `state_keys` snapshot, and only
    then records the period in the template's `## Recurring` section. Any
    failure on the way deletes the partial run directory and records nothing,
    so the next sweep retries the period.

    `agent_unavailable_reason` overrides the refusal text raised when
    `allow_agent` is false; None keeps the default no-TTY explanation.
    """
    assert_template_step_scripts(cfg, template)
    last_fire = _last_firing(template.schedule, now)
    period_key = _period_key(template.schedule, last_fire)
    target_slug = _recurring_slug(template.name)

    existing = _task_with_slug(cfg, target_slug)
    if existing is not None:
        status, _ = run_status(cfg, existing)
        return CreateOutcome(
            ref=existing, created=False, period_key=period_key, status=status
        )

    if template.delegate is not None:
        assert_template_delegation(cfg, template)
    if not allow_agent and not _has_template_script(cfg, template):
        raise AgentUnavailableError(agent_unavailable_reason or _AGENT_NEEDS_TTY)
    outcome = _create_at_slug(
        cfg,
        template,
        target_slug=target_slug,
        title=_extract_title(template),
        period_key=period_key,
    )
    try:
        write_serviced_period(cfg, template.name, period_key)
    except RecurringStateError as exc:
        _discard_partial_run(cfg, target_slug)
        raise RecurringError(str(exc)) from exc
    return outcome


@dataclass
class TemplateStatus:
    """Read-only view of one recurring template and its run ticket.

    Produced by `list_templates`. Unlike `scan_due` it creates and deletes
    nothing and never touches git, so it is safe behind a pure `coga
    recurring list`. `instance` is the run ticket at `recurring/<name>` if one
    exists, else `None`. `stale_done` marks an `instance` that is a `done`
    run whose deletion did not happen: the next sweep deletes it and treats
    the template as having no run. `serviced` marks a template whose
    `## Recurring` / `serviced_period:` already covers the current period.
    `error` is set for a template that failed to load (e.g. missing
    `schedule`) or whose serviced state is malformed or unmigrated, with the
    other fields left `None`.
    """

    name: str
    schedule: str | None
    last_fire: datetime | None
    next_fire: datetime | None
    period_key: str | None
    target_slug: str | None
    instance: TaskRef | None
    instance_status: str | None
    error: str | None = None
    stale_done: bool = False
    serviced: bool = False
    scope: str = SCOPE_REPO
    # For `scope: clone`: this clone's last serviced period, if any.
    clone_ledger: CloneLedgerEntry | None = None
    # Where the selected definition comes from (`local` or `package`) and
    # whether it is scheduled. A non-enabled row carries `reason`.
    origin: str | None = ORIGIN_LOCAL
    selection: str = SELECTION_ENABLED
    reason: str | None = None

    @property
    def open_run(self) -> bool:
        """A run ticket the next sweep would skip the template for."""
        return self.instance is not None and not self.stale_done

    @property
    def due(self) -> bool:
        """A bare `coga recurring` would create and launch this template now:
        no open run, and the current period is not yet serviced."""
        return (
            self.error is None
            and self.selection == SELECTION_ENABLED
            and not self.open_run
            and not self.serviced
        )


def list_templates(
    cfg: Config, now: datetime | None = None, *, include_available: bool = False
) -> list[TemplateStatus]:
    """Read-only scan of every recurring template. Creates nothing.

    For each `recurring/<name>/` template (skipping `_`-prefixed entries) this
    resolves the schedule's last/next firing and the current period, reads
    the template's serviced period, and looks up its run ticket — without the
    create/delete side effects `scan_due` carries. Powers `coga recurring
    list` and the `coga status` footer, which must be inspectable without
    mutating anything.
    """
    now = now or datetime.now()
    out: list[TemplateStatus] = []
    sources = iter_template_sources(cfg)
    if not sources:
        return out
    legacy = LegacyLedger(cfg)
    # One read-only walk serves every template's lookups; the scan creates
    # nothing, so the tree cannot change underneath it.
    refs = list_tasks(cfg)

    def failed(name: str, error: str) -> TemplateStatus:
        return TemplateStatus(
            name=name,
            schedule=None,
            last_fire=None,
            next_fire=None,
            period_key=None,
            target_slug=None,
            instance=None,
            instance_status=None,
            error=error,
        )

    for src in sources:
        if src.selection == SELECTION_PARKED and not include_available:
            # The status summary stays quiet; the full list explains parking.
            continue
        if (
            src.selection == SELECTION_UNSELECTED
            and src.error is None
            and (not include_available or src.definition_dir is None)
        ):
            # Bundled jobs this repo never selected are offered only by the
            # full `coga recurring list` view.
            continue
        if src.error is None and not src.enabled:
            out.append(
                TemplateStatus(
                    name=src.name,
                    schedule=None,
                    last_fire=None,
                    next_fire=None,
                    period_key=None,
                    target_slug=None,
                    instance=None,
                    instance_status=None,
                    error=None,
                    origin=src.origin,
                    selection=src.selection,
                    reason=src.reason,
                )
            )
            continue
        try:
            template = src.load(now=now)
        except RecurringError as exc:
            out.append(failed(src.name, str(exc)))
            continue

        last_fire = _last_firing(template.schedule, now)
        period_key = _period_key(template.schedule, last_fire)
        if template.clone_scoped:
            entry = read_clone_ledger(cfg, template.name)
            out.append(
                TemplateStatus(
                    name=template.name,
                    schedule=template.schedule,
                    last_fire=last_fire,
                    next_fire=_next_firing(template.schedule, now),
                    period_key=period_key,
                    target_slug=None,
                    instance=None,
                    instance_status=None,
                    serviced=_clone_period_serviced(entry, period_key),
                    scope=SCOPE_CLONE,
                    clone_ledger=entry,
                    origin=template.origin,
                )
            )
            continue

        try:
            serviced = serviced_period(cfg, template.name, legacy)
        except RecurringError as exc:
            out.append(failed(template.name, str(exc)))
            continue
        target_slug = _recurring_slug(template.name)
        instance = _task_with_slug(cfg, target_slug, refs)
        instance_status: str | None = None
        stale_done = False
        if instance is not None:
            instance_status, _ = run_status(cfg, instance)
            stale_done = (
                instance_status == "done" and exit_failure(cfg, instance) is None
            )
        out.append(
            TemplateStatus(
                name=template.name,
                schedule=template.schedule,
                last_fire=last_fire,
                next_fire=_next_firing(template.schedule, now),
                period_key=period_key,
                target_slug=target_slug,
                instance=instance,
                instance_status=instance_status,
                error=None,
                stale_done=stale_done,
                serviced=serviced is not None
                and period_key_at_least(serviced, period_key),
                origin=template.origin,
            )
        )
    return out


# One `coga/recurring/` directory component — the same slug-ish shape a task
# directory has. The template name becomes both the directory and the period
# task's `recurring/<name>` slug, so it must not need escaping.
_TEMPLATE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

def valid_template_name(name: str) -> bool:
    """Whether a name fits one recurring template directory component."""
    return _TEMPLATE_NAME_RE.fullmatch(name) is not None


def _create_at_slug(
    cfg: Config,
    template: Template,
    *,
    target_slug: str,
    title: str,
    period_key: str,
) -> CreateOutcome:
    """Create one run ticket at an explicit slug, fully or not at all.

    Any failure after `create_task` wrote files (validation, the `ticket.py`
    copy, the carrier seed, the `state_keys` snapshot) deletes the partial
    run directory before raising, so nothing half-created is left for the
    next sweep to mistake for an open run."""
    # Every period task gets `coga/period-task` auto-attached so the run
    # learns where persistent state lives (the parent's blackboard, not
    # its own). The convention applies to every period task by definition —
    # an opt-out flag would just be a footgun — so always-append, idempotent.
    contexts = list(template.frontmatter.get("contexts") or [])
    if "coga/period-task" not in contexts:
        contexts.append("coga/period-task")

    destination = tasks_dir(cfg) / target_slug
    if destination.exists() or destination.is_symlink():
        raise RecurringError(f"Task directory already exists: {destination}")

    try:
        ref = create_task(
            cfg=cfg,
            title=title,
            # Recurring tasks create straight to `active`, and every task past
            # `draft` carries a workflow. A template that declares its own
            # keeps it; a workflow-less one (e.g. Dream, whose process is
            # its body's ordered phases) runs through the one-step `direct/body`
            # workflow so it is activatable, bumpable, and valid like any task.
            workflow_name=(
                template.frontmatter.get("workflow") or DEFAULT_PERIOD_WORKFLOW
            ),
            contexts=contexts,
            owner=template.frontmatter.get("owner"),
            # A recurring task is a machine-authored job: it creates straight to
            # `active` and is meant to run, not be triaged. Creating live selects
            # the configured default main agent when the template names none,
            # exactly as activation would — so a workflow-less template like
            # Dream is launchable from the moment it materializes.
            agent=template.frontmatter.get("agent"),
            status="active",
            slug_override=target_slug,
            secrets=template.frontmatter.get("secrets"),
            # Freeze dispatch with the materialized period. Retries and direct
            # launches must never consult a template that may have changed or
            # disappeared since this run was created.
            delegate=template.delegate,
            # Stable period paths need a bounded generation discriminator. The
            # token is creator-owned task state, never copied from the template.
            # Carry the template body verbatim so sections beyond `## Description`
            # reach the period task instead of being dropped at create time.
            body=template.body,
            # Recurring period tasks stay directory-form: they may carry a
            # `.state-snapshot.json` sibling (state-key tracking), and the sweep's
            # cross-branch sync addresses them as a directory.
            force_directory=True,
            created_by="system",
        )
    except FileExistsError as exc:
        raise RecurringError(str(exc)) from exc
    except (OSError, TaskValidationError, ValueError, WorkflowError, ConfigError) as exc:
        # create_task fails with TaskValidationError post-write, plain
        # ValueError pre-write (unknown contexts, slug collision, missing step
        # skill, ...), WorkflowError when `workflow:` itself does not load,
        # and ConfigError when a listed context's local artifact is invalid
        # (symlinked, ignored, outside the contexts root); all must become
        # RecurringError so scan_due skips and reports this template instead
        # of aborting the whole sweep.
        _discard_partial_run(cfg, target_slug)
        raise RecurringError(str(exc)) from exc
    out_ref = _task_with_slug(cfg, ref["slug"])
    if out_ref is None:
        raise RecurringError(f"created task disappeared: {ref['slug']}")

    try:
        # A template's deterministic half travels with the run it creates.
        # Only the reserved name: every other sibling (a note, a fixture)
        # belongs to the template and stays there.
        entry = template.script_entry_point
        if entry is not None:
            # `force_directory=True` above guarantees the companion directory;
            # say so loudly rather than dropping the deterministic half
            # silently, which would turn a script template into an agent launch.
            if out_ref.task_dir is None:
                raise RecurringError(
                    f"created task {out_ref.id_slug} has no directory to hold "
                    f"`{SCRIPT_ENTRY_POINT}`"
                )
            shutil.copyfile(entry, out_ref.task_dir / SCRIPT_ENTRY_POINT)

        # A package-backed parent's repo state is created on its first
        # admitted run, before its keys are snapshotted; existing state is
        # never reseeded.
        ensure_template_state(cfg, template)

        # If the template declares the blackboard keys it owns, snapshot their
        # current values into the run. `coga mark done` later diffs this
        # baseline against the live parent blackboard to catch a run that
        # finished without advancing a declared key (a stale cursor → duplicate
        # next firing).
        _write_state_snapshot(template, out_ref)
    except (RecurringError, OSError, UnicodeError, TaskFileError, ValueError) as exc:
        _discard_partial_run(cfg, target_slug)
        if isinstance(exc, RecurringError):
            raise
        raise RecurringError(
            f"could not finish creating {out_ref.id_slug}: {exc}"
        ) from exc

    return CreateOutcome(ref=out_ref, created=True, period_key=period_key)


def _discard_partial_run(cfg: Config, target_slug: str) -> None:
    """Delete a run directory this sweep started but could not finish."""
    ref = _task_with_slug(cfg, target_slug)
    if ref is not None:
        try:
            run_delete_task(cfg, ref)
        except DeleteTaskError as exc:
            sys.stderr.write(f"[recurring] could not delete partial {target_slug}: {exc}\n")
        return
    leftover = tasks_dir(cfg) / target_slug
    if leftover.is_dir() and not leftover.is_symlink():
        shutil.rmtree(leftover, ignore_errors=True)


# --- helpers ------------------------------------------------------------------


def _write_state_snapshot(template: Template, ref: TaskRef) -> None:
    state_keys = template.frontmatter.get("state_keys") or []
    if state_keys:
        write_snapshot(
            ref.path, template.name, template.state_path, list(state_keys)
        )


def ensure_template_state(cfg: Config, template: Template) -> Path:
    """Initialize a package-backed parent's repo carrier once, on first use.

    A local definition is its own state owner, so nothing is created. Called
    only for an admitted repo-scoped execution, never by list/status/validate.
    """
    try:
        return ensure_parent_state(
            cfg,
            template.name,
            seed_ticket=template.ticket_path if template.packaged else None,
        )
    except RecurringStateError as exc:
        raise RecurringError(str(exc)) from exc


def firing_stamp(when: datetime | None) -> str:
    """Compact firing label for template tables (`Mon 06-15 09:00`).

    Shared by `coga recurring list` and the `coga status` templates footer.
    """
    if when is None:
        return "-"
    return when.strftime("%a %m-%d %H:%M")


def _last_firing(cron: str, now: datetime) -> datetime:
    from croniter import croniter

    it = croniter(cron, now)
    return it.get_prev(datetime)


def validate_schedule(schedule: Any, now: datetime) -> None:
    if not isinstance(schedule, str) or not schedule.strip():
        raise RecurringError("`schedule` must be a non-empty cron expression")
    field_count = len(schedule.split())
    if field_count != 5:
        raise RecurringError(
            "`schedule` is not a valid cron expression: expected exactly "
            f"5 fields, got {field_count}"
        )
    from croniter import CroniterError, croniter

    try:
        croniter(schedule, now).get_prev(datetime)
    except CroniterError as exc:
        raise RecurringError(
            f"`schedule` is not a valid cron expression: {exc}"
        ) from exc


def _next_firing(cron: str, now: datetime) -> datetime:
    from croniter import croniter

    it = croniter(cron, now)
    return it.get_next(datetime)


def _period_key(cron: str, fire_time: datetime) -> str:
    """Heuristic bucket for a cron schedule's firing."""
    key = _period_bucket(cron, fire_time)
    if key in (fire_time.strftime("%Y-%m-%d-%H"), fire_time.strftime("%Y%m%dT%H%M")):
        return key
    # A month/week/day bucket is only safe when the schedule fires at most
    # once in it: `0 9 * * 1-5` fires five times per ISO week, and bucketing
    # by week made Tuesday..Friday look already serviced. When a neighbouring
    # firing shares the bucket, step down to the day, then the hour (never
    # finer, so sub-hourly schedules keep their once-an-hour key).
    from croniter import croniter

    near = (
        croniter(cron, fire_time).get_prev(datetime),
        croniter(cron, fire_time).get_next(datetime),
    )
    if all(_period_bucket(cron, t) != key for t in near):
        return key
    for fmt in ("%Y-%m-%d", "%Y-%m-%d-%H"):
        key = fire_time.strftime(fmt)
        if all(t.strftime(fmt) != key for t in near):
            break
    return key


def _period_bucket(cron: str, fire_time: datetime) -> str:
    parts = cron.split()
    if len(parts) != 5:
        return fire_time.strftime("%Y%m%dT%H%M")
    minute, hour, dom, month, dow = parts

    # Hourly (minute fixed, hour *) → YYYY-MM-DD-HH
    if hour == "*":
        return fire_time.strftime("%Y-%m-%d-%H")
    # Daily (dow and dom *) → YYYY-MM-DD
    if dow == "*" and dom == "*":
        return fire_time.strftime("%Y-%m-%d")
    # Weekly (dow specific, dom *) → YYYY-WW (ISO week)
    if dow != "*" and dom == "*":
        iso_year, iso_week, _ = fire_time.isocalendar()
        return f"{iso_year}-W{iso_week:02d}"
    # Monthly (dom specific, dow *) → YYYY-MM
    if dom != "*" and dow == "*":
        return fire_time.strftime("%Y-%m")
    return fire_time.strftime("%Y%m%dT%H%M")


# --- period keys -------------------------------------------------------------
_PERIOD_KEY_EXPECTATION = (
    "expected YYYY-MM, YYYY-Www, YYYY-MM-DD, YYYY-MM-DD-HH, or "
    "YYYYMMDDTHHMM with valid calendar values"
)


def _period_key_position(period_key: str) -> datetime:
    """Normalize every period-key shape emitted by `_period_key` for ordering."""
    try:
        match = re.fullmatch(r"(\d{4})-(\d{2})", period_key)
        if match is not None:
            return datetime(int(match.group(1)), int(match.group(2)), 1)

        match = re.fullmatch(r"(\d{4})-W(\d{2})", period_key)
        if match is not None:
            return datetime.fromisocalendar(
                int(match.group(1)), int(match.group(2)), 1
            )

        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", period_key):
            return datetime.strptime(period_key, "%Y-%m-%d")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}-\d{2}", period_key):
            return datetime.strptime(period_key, "%Y-%m-%d-%H")
        if re.fullmatch(r"\d{8}T\d{4}", period_key):
            return datetime.strptime(period_key, "%Y%m%dT%H%M")
    except ValueError as exc:
        raise ValueError(
            f"invalid period key {period_key!r}; {_PERIOD_KEY_EXPECTATION}"
        ) from exc
    raise ValueError(
        f"invalid period key {period_key!r}; {_PERIOD_KEY_EXPECTATION}"
    )


def period_key_at_least(period_key: str, other: str) -> bool:
    """Compare two serviced-period keys by calendar position, not spelling."""
    return _period_key_position(period_key) >= _period_key_position(other)


def _recurring_slug(template_name: str) -> str:
    return f"recurring/{template_name}"


def _read_template_source(path: Path) -> tuple[dict[str, Any], str]:
    """Read a template's mapping and body without validating its fields."""
    ticket = path / "ticket.md"
    if not ticket.is_file():
        raise RecurringError("missing ticket.md")
    try:
        text = ticket.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise RecurringError(f"cannot read {ticket}: {exc}") from exc
    match = _FM_RE.match(text)
    if not match:
        raise RecurringError("ticket.md missing YAML frontmatter")
    try:
        fm = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        raise RecurringError(f"invalid YAML frontmatter: {exc}") from exc
    if not isinstance(fm, dict):
        raise RecurringError("frontmatter must be a mapping")
    return fm, match.group(2)


def _declares_clone_scope(path: Path) -> bool:
    """Whether a template directory declares `scope: clone`.

    Read without validation so the shared scan can step aside before it loads
    the template; an unreadable template is left to the shared scan, which
    reports it.
    """
    try:
        fm, _ = _read_template_source(path)
    except RecurringError:
        return False
    return fm.get("scope") == SCOPE_CLONE


def _read_inactivity_fields(path: Path, now: datetime) -> tuple[bool, datetime | None]:
    """Read only the exemption and a best-effort firing for an inactive sweep.

    Unreadable frontmatter or a non-boolean exemption remains a template error.
    Other validation waits until the template is admitted through the gate.
    """
    fm, _ = _read_template_source(path)
    exempt = fm.get("run_when_inactive", False)
    if not isinstance(exempt, bool):
        raise RecurringError("`run_when_inactive` must be a bool")
    try:
        validate_schedule(fm.get("schedule"), now)
    except RecurringError:
        return exempt, None
    return exempt, _last_firing(fm["schedule"], now)


def _legacy_single_file_templates(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return [
        path for path in sorted(root.iterdir())
        if not path.name.startswith("_") and not path.is_dir() and path.suffix == ".md"
    ]


def _task_with_slug(
    cfg: Config, target_slug: str, refs: list[TaskRef] | None = None
) -> TaskRef | None:
    for ref in list_tasks(cfg) if refs is None else refs:
        if ref.id_slug == target_slug:
            return ref
    return None


def _extract_title(template: Template) -> str:
    if "title" in template.frontmatter:
        return template.frontmatter["title"]
    # Default to a humanized template name
    return template.name.replace("-", " ").replace("_", " ").strip().capitalize()


__all__ = [
    "Template",
    "CreateOutcome",
    "DueTask",
    "DueScan",
    "LegacyLedger",
    "MIGRATION_HINT",
    "SWEEP_ACTOR",
    "scan_due",
    "create_named",
    "create_template",
    "existing_run",
    "run_status",
    "serviced_period",
    "unmigrated_templates",
    "valid_template_name",
    "validate_schedule",
    "period_key_at_least",
    "RecurringError",
]
