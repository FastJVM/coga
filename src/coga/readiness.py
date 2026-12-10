"""Launch readiness — whether a ticket can run, checked when it is launched.

A ticket's status says whether it is live (`active`, `blocked`) or finished
(`done`, `canceled`). Whether it can *run* is not a status: it is decided here,
at launch time, from the ticket itself. A ticket with no workflow or an empty
`## Description` is a stub that cannot be launched yet; launch refuses it with
the fix. A ticket that carries a bare-string `workflow:` ref, or has no
`step:` yet, is prepared in place: the workflow is frozen, `step: 1` is
seeded and the main agent is chosen.

`prepare_launch` is pure: it mutates the in-memory ticket and returns whether
it changed anything, and writes nothing. Callers (direct launch, megalaunch,
`coga unblock`'s caller chain, recurring delegates) decide when to persist, so
a refusal later in a launch's preflight leaves the ticket bytes untouched.
Every launch runs the full check, even when nothing needs preparing, so a
required extension field left empty by `coga create --workflow` is caught
before the agent starts.
"""

from __future__ import annotations

from coga.bump import OperatorResolutionError, resolve_main_agent, resolve_operator
from coga.config import Config
from coga.lifecycle import TERMINAL_STATUSES
from coga.paths import load_workflow
from coga.taskfile import section_text, split_body, without_html_comments
from coga.tasks import TaskRef
from coga.ticket import Ticket
from coga.workflow import WorkflowError


class TicketTerminal(RuntimeError):
    """The ticket is `done` or `canceled`; a terminal ticket never relaunches."""


class WorkflowMissing(RuntimeError):
    """The ticket has no workflow, so it has no step to run or advance.

    A bare string ref (frozen at launch) and an already-frozen dict are both
    accepted; only `null`/missing/empty is refused.
    """


class DescriptionMissing(RuntimeError):
    """The ticket's `## Description` is empty, so an agent has nothing to do.

    Prose under a heading that no prompt composes (`## What broke`) does not
    count: the launched agent would never see it.
    """


class RequiredExtensionMissing(RuntimeError):
    """One or more `required = true` extension fields are absent or empty."""

    def __init__(self, fields: list[str]):
        self.fields = fields
        super().__init__(
            f"ticket missing values for required extension fields: {fields}"
        )


class MainAgentUnavailable(RuntimeError):
    """The ticket's main agent cannot be settled.

    Either the ticket names an agent that configuration no longer declares, or
    it names none and no `[agents.*]` table exists to default to. Both are
    routing inputs a human fixes; launch refuses rather than substituting a
    different agent.
    """


LAUNCH_PREP_ERRORS: tuple[type[BaseException], ...] = (
    TicketTerminal,
    WorkflowMissing,
    DescriptionMissing,
    WorkflowError,
    RequiredExtensionMissing,
    MainAgentUnavailable,
)


def has_workflow(ticket: Ticket) -> bool:
    """True when the ticket carries a non-empty workflow ref or snapshot."""
    wf = ticket.workflow
    if isinstance(wf, str):
        return bool(wf.strip())
    if isinstance(wf, dict):
        return bool(wf)
    return False


def has_description(ticket: Ticket) -> bool:
    """True when the composed `## Description` section has text."""
    above, _ = split_body(ticket.body, blackboard_required=False)
    return bool(section_text(without_html_comments(above), "Description"))


def needs_preparation(ticket: Ticket) -> bool:
    """True when launch must freeze the workflow, seed a step or fill `agent:`."""
    return (
        not ticket.step
        or isinstance(ticket.workflow, str)
        or not ticket.agent
    )


def unlaunchable_reason(ticket: Ticket) -> str | None:
    """Why a live ticket cannot be launched yet, or None when it can.

    Covers only the authoring gaps a person fills in (workflow, description);
    `prepare_launch` reports routing and configuration refusals.
    """
    if not has_workflow(ticket):
        return "it has no workflow"
    if not has_description(ticket):
        return "its `## Description` is empty"
    return None


def check_launchable(ticket: Ticket) -> None:
    """Raise when the ticket is terminal, workflow-less or undescribed."""
    if ticket.status in TERMINAL_STATUSES:
        raise TicketTerminal(f"ticket is {ticket.status}")
    if not has_workflow(ticket):
        raise WorkflowMissing()
    if not has_description(ticket):
        raise DescriptionMissing()


def _freeze_workflow_ref(cfg: Config, ticket: Ticket) -> None:
    """Freeze a bare-string `workflow:` ref and seed `step: 1` when stepless.

    Seeding a step writes no assignment: who holds step 1 is derived from the
    frozen role every time it is read (`coga.bump.resolve_operator`). Raises
    `WorkflowError` if a string ref names no known workflow.
    """
    wf = ticket.workflow
    if isinstance(wf, str):
        ticket.frontmatter["workflow"] = load_workflow(cfg, wf).freeze()
    if not ticket.step:
        frozen = ticket.workflow or {}
        steps = frozen.get("steps") or []
        if steps:
            ticket.frontmatter["step"] = f"1 ({steps[0]['name']})"


def select_main_agent(cfg: Config, ticket: Ticket) -> None:
    """Persist the ticket's main agent, defaulting it when absent.

    Whatever seeds `step:` fills `agent:` too, so a ticket's
    `main -> peer -> main` rotation stays stable when the configured default
    changes later. An explicit choice is never replaced, only validated.
    """
    try:
        ticket.frontmatter["agent"] = resolve_main_agent(
            cfg, ticket.agent, allow_prospective_default=True
        )
    except OperatorResolutionError as exc:
        raise MainAgentUnavailable(str(exc)) from exc


def missing_required_extensions(cfg: Config, ticket: Ticket) -> list[str]:
    """Names of `required = true` extension fields absent or empty here."""
    missing: list[str] = []
    for name, spec in cfg.ticket_fields.items():
        if not spec.required:
            continue
        value = ticket.frontmatter.get(name, "")
        if not isinstance(value, str) or not value.strip():
            missing.append(name)
    return missing


def prepare_launch(cfg: Config, ref: TaskRef, ticket: Ticket) -> bool:
    """Check and prepare ``ticket`` for launch in memory; never touch `status:`.

    Refuses (raising one of `LAUNCH_PREP_ERRORS`) a terminal, workflow-less or
    undescribed ticket, a workflow ref that cannot be frozen, an unresolvable
    operator, an unavailable main agent, or an empty required extension field.
    Otherwise freezes a bare workflow ref, seeds `step: 1`, fills `agent:`, and
    returns whether any frontmatter changed. Callers write the ticket only when
    it did, and only after their own preflights pass.
    """
    check_launchable(ticket)
    before = dict(ticket.frontmatter)
    _freeze_workflow_ref(cfg, ticket)
    select_main_agent(cfg, ticket)
    try:
        resolve_operator(cfg, ref, ticket)
    except OperatorResolutionError as exc:
        raise WorkflowError(str(exc)) from exc
    missing = missing_required_extensions(cfg, ticket)
    if missing:
        raise RequiredExtensionMissing(missing)
    return ticket.frontmatter != before


def prepared_copy(cfg: Config, ref: TaskRef, ticket: Ticket) -> tuple[Ticket, bool]:
    """`prepare_launch` on a copy; the original ticket is left untouched."""
    prospective = Ticket(frontmatter=dict(ticket.frontmatter), body=ticket.body)
    changed = prepare_launch(cfg, ref, prospective)
    return prospective, changed


def refusal_message(id_slug: str, exc: BaseException, *, action: str = "launch") -> str:
    """The operator-facing refusal for one of `LAUNCH_PREP_ERRORS`."""
    if isinstance(exc, TicketTerminal):
        return (
            f"Cannot {action} {id_slug}: {exc}, a terminal status; nothing to "
            "launch."
        )
    if isinstance(exc, WorkflowMissing):
        return (
            f"Cannot {action} {id_slug}: it has no workflow, so there is no step "
            "to run. Set `workflow: <name>` in `ticket.md` or run "
            f"`coga ticket {id_slug}`, then retry."
        )
    if isinstance(exc, DescriptionMissing):
        return (
            f"Cannot {action} {id_slug}: its `## Description` is empty, so an "
            "agent has nothing to work from. Write the description in "
            f"`ticket.md` or run `coga ticket {id_slug}`, then retry."
        )
    if isinstance(exc, WorkflowError):
        return (
            f"Cannot {action} {id_slug}: its workflow could not be prepared "
            f"— {exc}"
        )
    if isinstance(exc, RequiredExtensionMissing):
        names = ", ".join(repr(f) for f in exc.fields)
        return (
            f"Cannot {action} {id_slug}: required extension field(s) empty: "
            f"{names}. Fill them in `ticket.md` then retry."
        )
    return f"Cannot {action} {id_slug}: {exc}"


__all__ = [
    "DescriptionMissing",
    "LAUNCH_PREP_ERRORS",
    "MainAgentUnavailable",
    "RequiredExtensionMissing",
    "TicketTerminal",
    "WorkflowMissing",
    "check_launchable",
    "has_description",
    "has_workflow",
    "missing_required_extensions",
    "needs_preparation",
    "prepare_launch",
    "prepared_copy",
    "refusal_message",
    "select_main_agent",
    "unlaunchable_reason",
]
