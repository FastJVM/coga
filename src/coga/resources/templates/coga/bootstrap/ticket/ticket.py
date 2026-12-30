"""`coga ticket [target]` — run guided ticket authoring."""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import typer

from coga import run_state
from coga.authoring import AUTHORING_AGENT_ENV, resolve_authoring_agent
from coga.compose import ComposeError
from coga.config import Config, ConfigError, load_config, step_script_env
from coga.create import create_stub, is_parked_dir, split_create_path
from coga.dependencies import agent_cli_missing_message
from coga.lifecycle import TERMINAL_STATUSES
from coga.launch import (
    LaunchBail,
    interactive_stdio_has_tty,
    missing_launch_file_message,
    require_representable_agent_command,
    spawn_agent_session,
)
from coga.oscompat import process_exit_status
from coga.paths import symlink_component
from coga.repl_supervisor import AgentCliNotFound
from coga.task_env import SCRIPT_READ_ONLY_ENV, SCRIPT_TASK_ENV
from coga.tasks import (
    BootstrapRef,
    TaskLayoutError,
    TaskNotFoundError,
    TaskRef,
    list_tasks,
    read_ticket,
    resolve_bootstrap,
    resolve_task,
)
from coga.ticket import Ticket
from coga.validate import TaskValidationError, assert_task_valid
from coga.workflow import WorkflowError


AUTHORING_IDENTITY = "bootstrap/ticket"
"""The stateless identity of this command ticket."""
AUTHORING_INTERVIEW = "coga/tickets/authoring/interview"
"""The context holding the interview procedure."""
EXISTING_TARGET_ENV = "COGA_AUTHORING_EXISTING_TARGET"

# Kickoff tokens — the authoring session's first user turn, which the
# interview context reads to greet the human as the right launch shape.
# `coga ticket` already knows create-vs-edit definitively (it just resolved or
# created the target), so it tells the interview via this token rather than
# letting it guess from body-emptiness — which misfires on `coga create`d empty
# stubs. Bare `Begin` is the no-target empty interview (the interview also detects
# that structurally from the `bootstrap/ticket` header).
AUTHORING_KICKOFF = "Begin"
AUTHORING_KICKOFF_NEW = "Begin (new ticket)"
AUTHORING_KICKOFF_EDIT = "Begin (editing existing ticket)"

TTY_REQUIRED_MESSAGE = (
    "Cannot launch guided ticket authoring: it requires "
    "a TTY (stdin and stdout must both be terminals)."
)


def ticket(
    target: str | None = typer.Argument(
        None,
        help=(
            "Existing task slug to edit (any status), or a new title to draft "
            "— prefix the title with a sub-directory path (e.g. "
            "'v2/Build the flow') to draft it there. Omit to start an empty "
            "interview."
        ),
    ),
    agent_override: str | None = typer.Option(
        None,
        "--agent",
        help="Agent nickname to use for the authoring interview.",
    ),
    pick_agent: bool = typer.Option(
        False,
        "--pick-agent",
        help=(
            "Choose the authoring interview's agent from the configured types "
            "for this run. Nothing is saved."
        ),
    ),
) -> None:
    """Run the bootstrap/ticket authoring interview."""
    if os.environ.get("COGA_SCRIPT_HELP") == "1":
        _bail("--help must be passed as an option, not as an option value.")
    if os.environ.get(SCRIPT_READ_ONLY_ENV) == "1":
        _bail("Guided ticket authoring is unavailable under --read-only.")
    exact_pick = os.environ.pop(EXISTING_TARGET_ENV, None) == "1"
    if pick_agent and agent_override:
        _bail("Pass --agent or --pick-agent, not both.")
    # Checked before any target is scaffolded, so a non-TTY `--pick-agent`
    # never leaves a fresh stub behind or blocks on a prompt.
    if pick_agent and not interactive_stdio_has_tty():
        _bail(TTY_REQUIRED_MESSAGE)
    # Script dispatch starts from the host root, which may have its own
    # coga.toml. Use the workspace selected before the directory change.
    workspace = None
    if (
        os.environ.get(SCRIPT_TASK_ENV)
        and os.environ.get("COGA_TASK_SLUG") == AUTHORING_IDENTITY
    ):
        workspace = os.environ.get("COGA_COGA_OS_ROOT")
    try:
        cfg = load_config(Path(workspace) if workspace else None)
        run_state.preflight_work_dir(cfg)
    except (ConfigError, run_state.RunStateError) as exc:
        _bail(str(exc))

    try:
        bootstrap_ref = resolve_bootstrap(cfg, "ticket")
    except TaskNotFoundError as exc:
        _bail(str(exc))
    bootstrap_ticket = read_ticket(bootstrap_ref)

    ref: TaskRef | BootstrapRef
    source_ticket: Ticket

    picked = False

    def before_create() -> None:
        """Pick and preflight the interviewer before a new ticket exists.

        A fresh stub has no `agent:`, so its interviewer resolves exactly as
        the bootstrap ticket's would. A refusal leaves no stub behind.
        """
        nonlocal agent_override, picked
        if pick_agent:
            agent_override = _pick_authoring_agent(
                cfg, source_ticket=bootstrap_ticket, bootstrap_ticket=bootstrap_ticket
            )
            picked = True
        try:
            agent_name = resolve_authoring_agent(
                cfg,
                source_ticket=bootstrap_ticket,
                bootstrap_ticket=bootstrap_ticket,
                agent_override=agent_override,
            )
        except ConfigError:
            return  # reported with its remedy after resolution below
        _preflight_authoring_command(
            cfg, bootstrap_ref, agent_name, kickoff=AUTHORING_KICKOFF_NEW
        )

    created = False
    if target is None:
        ref = bootstrap_ref
        source_ticket = bootstrap_ticket
        kickoff = AUTHORING_KICKOFF
    else:
        ref, source_ticket, created = _resolve_or_create_target(
            cfg, target, before_create=before_create, exact_pick=exact_pick
        )
        kickoff = AUTHORING_KICKOFF_NEW if created else AUTHORING_KICKOFF_EDIT

    # Interviewer selection is `resolve_authoring_agent`'s precedence chain,
    # shared with megalaunch's picked-stub pass. It selects the *interviewer*
    # only — the interview never writes an agent onto the ticket it is editing;
    # the human chooses that through the authoring allowlist.
    if pick_agent and not picked:
        agent_override = _pick_authoring_agent(
            cfg, source_ticket=source_ticket, bootstrap_ticket=bootstrap_ticket
        )
    try:
        launch_agent = resolve_authoring_agent(
            cfg,
            source_ticket=source_ticket,
            bootstrap_ticket=bootstrap_ticket,
            agent_override=agent_override,
        )
    except ConfigError as exc:
        _bail(f"No authoring agent available: {exc}")
        return

    _run_authoring_session(
        cfg=cfg,
        ref=ref,
        ticket=_authoring_ticket(source_ticket),
        launch_agent=launch_agent,
        kickoff=kickoff,
        bootstrap_title=bootstrap_ticket.title or "",
        created=created,
    )


def _preflight_authoring_command(
    cfg: Config, ref: TaskRef | BootstrapRef, launch_agent: str, *, kickoff: str
) -> None:
    """Refuse an unrepresentable Windows agent command (exit 2)."""
    try:
        agent = cfg.agent_type(launch_agent)
    except ConfigError:
        return  # `_run_authoring_session` reports it
    try:
        require_representable_agent_command(
            agent,
            env=step_script_env(None),
            ref=ref,
            discussion=True,
            kickoff=kickoff,
        )
    except LaunchBail as exc:
        _bail(exc.reason)


def _pick_authoring_agent(
    cfg: Config, *, source_ticket: Ticket, bootstrap_ticket: Ticket
) -> str:
    """Ask which configured agent type runs this authoring interview.

    Lives in the command module, not `coga.authoring`, so megalaunch's batched
    authoring pass can never reach a prompt. Always returns a configured name:
    zero agents fail loud, a single agent is selected without asking, and with
    no valid default an empty answer re-prompts instead of guessing.
    """
    names = list(cfg.agents)
    if not names:
        _bail(
            "No agent types are configured; declare at least one `[agents.*]` "
            "table in coga.toml or coga.local.toml (e.g. `[agents.claude]`)."
        )
    if len(names) == 1:
        typer.echo(f"Only one agent type is configured; using {names[0]}.")
        return names[0]
    try:
        current: str | None = resolve_authoring_agent(
            cfg, source_ticket=source_ticket, bootstrap_ticket=bootstrap_ticket
        )
    except ConfigError as exc:
        typer.secho(f"No default agent: {exc}", fg=typer.colors.YELLOW, err=True)
        current = None
    typer.echo("Authoring agent:")
    for index, name in enumerate(names, start=1):
        marker = "  (default)" if name == current else ""
        typer.echo(f"  {index}. {name}{marker}")
    while True:
        answer = typer.prompt(
            "Pick a number or name",
            default=current or "",
            show_default=bool(current),
        ).strip()
        if answer.isdigit() and 1 <= int(answer) <= len(names):
            choice = names[int(answer) - 1]
            break
        if answer in cfg.agents:
            choice = answer
            break
        typer.secho(
            f"Enter 1-{len(names)} or one of: {', '.join(names)}.",
            fg=typer.colors.YELLOW,
            err=True,
        )
    typer.echo(
        f'To keep {choice} for authoring, set `[authoring] agent = "{choice}"` '
        f"in coga.local.toml or `export {AUTHORING_AGENT_ENV}={choice}`."
    )
    return choice


def _resolve_or_create_target(
    cfg: Config,
    target: str,
    *,
    before_create: Callable[[], None] | None = None,
    exact_pick: bool = False,
) -> tuple[TaskRef, Ticket, bool]:
    """Resolve `target` to an existing task to edit, or scaffold a new stub.

    Returns `(ref, ticket, created)` — `created` is True only when a brand-new
    stub was scaffolded here, False when an existing task was resolved. The
    boolean is the authoritative create-vs-edit signal `coga ticket` already
    knows; it flows into the authoring kickoff token so the interview greets off it
    instead of guessing from body-emptiness.
    """
    if exact_pick:
        for picked in list_tasks(cfg):
            if picked.id_slug == target:
                return _resolve_existing(picked)
        _bail(f"No exact match for picked ticket {target!r}.")

    try:
        ref = resolve_task(cfg, target)
    except TaskNotFoundError as exc:
        msg = str(exc)
        if msg.startswith("Ambiguous task ref"):
            _bail(msg)
        # `resolve_task` matches a nested task only by its full `<dir>/<slug>`
        # path, so `coga ticket <bare-leaf>` for a nested ticket lands here even
        # though the ticket exists. Scan the leaf names before scaffolding a
        # duplicate top-level stub: exactly one leaf match *is* that existing
        # ticket (edit it); several are ambiguous (re-run with the qualified
        # slug); none is genuinely new. This leaves `resolve_task`'s global
        # semantics — and `coga launch` / `coga status` — untouched.
        leaf_matches = [t for t in list_tasks(cfg) if t.slug == target]
        if len(leaf_matches) == 1:
            return _resolve_existing(leaf_matches[0])
        if len(leaf_matches) > 1:
            slugs = ", ".join(t.id_slug for t in leaf_matches)
            _bail(
                f"Ambiguous task ref {target!r}: matches {slugs}. "
                "Re-run with the qualified `<dir>/<slug>` to disambiguate."
            )
        directory, _ = split_create_path(target)
        if is_parked_dir(directory):
            # Discovery skips parked directories, so the stub could not be
            # resolved back for the interview. Capture with `coga create`.
            _bail(
                f"{directory!r} is a parked directory: guided authoring works "
                f"on live tickets only. Capture there with `coga create "
                f"{target!r}`, or author the ticket outside the parked tree."
            )
        if before_create is not None:
            before_create()
        try:
            result = create_stub(cfg=cfg, title=target)
        except (TaskValidationError, ValueError, WorkflowError) as exc:
            _bail(str(exc))
        typer.echo(f"{result['slug']}: created (active)")
        ref = resolve_task(cfg, str(result["slug"]))
        typer.echo(f"{ref.id_slug}: launching guided ticket authoring")
        return ref, read_ticket(ref), True

    return _resolve_existing(ref)


def _resolve_existing(ref: TaskRef) -> tuple[TaskRef, Ticket, bool]:
    """Read an existing task for guided editing.

    Shared by the normal `resolve_task` hit and the nested bare-leaf scan, so
    both edit paths behave identically. `created` is always False — an existing
    ticket is never a fresh stub.
    """
    ticket = read_ticket(ref)
    return ref, ticket, False


def _authoring_ticket(ticket: Ticket) -> Ticket:
    """Project a ticket into an authoring-only prompt without mutating it.

    The real ticket's workflow and step remain on disk for the interviewer to
    preserve. Removing ``step`` only from this ephemeral copy prevents prompt
    composition from mixing the current step's procedure into the authoring
    interview, which this copy attaches as a context instead.
    """
    fm = dict(ticket.frontmatter)
    contexts = [ref for ref in (fm.get("contexts") or []) if ref != AUTHORING_INTERVIEW]
    fm["contexts"] = [*contexts, AUTHORING_INTERVIEW]
    fm.pop("step", None)
    return Ticket(frontmatter=fm, body=ticket.body)


def _run_authoring_session(
    *,
    cfg: Config,
    ref: TaskRef | BootstrapRef,
    ticket: Ticket,
    launch_agent: str,
    kickoff: str = AUTHORING_KICKOFF,
    bootstrap_title: str,
    created: bool = False,
) -> None:
    if not interactive_stdio_has_tty():
        _bail(TTY_REQUIRED_MESSAGE)

    try:
        agent = cfg.agent_type(launch_agent)
    except ConfigError as exc:
        _bail(str(exc))

    agent_path = shutil.which(agent.cli)
    if agent_path is None:
        _bail(agent_cli_missing_message(agent.name, agent.cli, agent.cli_source))
    _preflight_authoring_command(cfg, ref, launch_agent, kickoff=kickoff)

    typer.echo(
        f"Ticket: authoring {ref.id_slug} with {launch_agent} -> {agent.name}"
    )
    before_authoring = snapshot_authoring_state(cfg)

    # Ticket authoring routes through the shared single-shot spawn without the
    # launch supervisor chain. It runs no task work, so it receives no Coga
    # secret injection. Scrub ambient 1Password auth and inherited scoped
    # aliases without inspecting the target's declarations.
    try:
        with run_state.launch_tmp_scope(cfg) as scope:
            env = run_state.apply_tmp_env(step_script_env(None), scope)
            session = spawn_agent_session(
                cfg,
                ref,
                ticket,
                agent,
                env=env,
                actor=f"human:{cfg.current_user}",
                log_message=(
                    "ticket authoring launched "
                    f"(interviewer={launch_agent}, agent={agent.name})"
                ),
                discussion=True,
                kickoff=kickoff,
                label="Ticket",
                secrets_are_scoped=False,
                stateless_identity=(AUTHORING_IDENTITY, bootstrap_title),
                include_blocker_preamble=False,
            )
    except ComposeError as exc:
        _bail(str(exc))
    except AgentCliNotFound:
        _bail(f"Failed to spawn agent: {agent.cli!r} not found.")
    except FileNotFoundError as exc:
        _bail(missing_launch_file_message(exc))
    except OSError as exc:
        _bail(str(exc))

    if session.exit_code != 0:
        typer.secho(
            f"Agent exited with code {session.exit_code}.",
            fg=typer.colors.YELLOW,
            err=True,
        )
        sys.exit(process_exit_status(session.exit_code))

    try:
        finalize_authored(
            cfg, before_snapshot=before_authoring, ref=ref, created=created,
        )
    except (AuthoringError, TaskValidationError) as exc:
        _bail(f"{exc}\nAuthoring edits are retained on disk for inspection.")


def _bail(msg: str) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    sys.exit(2)


def _authoring_roots(cfg: Config) -> tuple[Path, ...]:
    """The workspace and any external contexts it owns."""
    root = cfg.repo_root.resolve()
    contexts = cfg.contexts_root.resolve()
    return (root,) if contexts.is_relative_to(root) else (root, contexts)


class AuthoringError(Exception):
    """Raised when post-interview validation fails."""


@dataclass(frozen=True)
class AuthoringSnapshot:
    """The pre-session state needed to finalize a guided authoring run."""

    tasks: frozenset[str]
    files: Mapping[Path, str]


def snapshot_authoring_state(cfg: Config) -> AuthoringSnapshot:
    """Capture task ids and authoring-owned file digests before the session."""
    return AuthoringSnapshot(
        tasks=frozenset(task_ref.id_slug for task_ref in list_tasks(cfg)),
        files=snapshot_authoring_files(cfg),
    )


def snapshot_authoring_files(cfg: Config) -> dict[Path, str]:
    """Fingerprint files the authoring interview is allowed to create or modify.

    Each entry includes the Git file mode and a content hash so mode-only
    edits are detected too.
    """
    snapshot: dict[Path, str] = {}
    for path in _authoring_files(cfg):
        # Avoid reading files outside the authoring roots through links.
        if symlink_component(path) is None and path.is_file():
            mode = "100755" if path.stat().st_mode & 0o111 else "100644"
            digest = sha256(path.read_bytes()).hexdigest()
            snapshot[path.absolute()] = f"{mode}:{digest}"
    return snapshot


def _authoring_files(cfg: Config) -> list[Path]:
    """Walk user-authored files under the configured roots."""
    paths: list[Path] = []
    for root in _authoring_roots(cfg):
        for parent, dirs, names in os.walk(root):
            dirs[:] = sorted(name for name in dirs if not name.startswith(".") and name != "__pycache__")
            paths.extend(Path(parent) / name for name in sorted(names) if name != "coga.local.toml")
    return paths


def changed_authoring_paths(
    before: Mapping[Path, str],
    cfg: Config,
) -> set[Path]:
    """Return created, changed, and deleted authoring-owned paths."""
    after = snapshot_authoring_files(cfg)
    changed = {path for path, digest in after.items() if before.get(path) != digest}
    # Disappearing from the eligible inventory is not always a deletion: an
    # existing regular file may now be ignored or outside relocated roots.
    # Keep link replacements visible so finalization refuses their targets.
    changed.update(
        path for path in before if path not in after
        and (symlink_component(path) is not None or not path.is_file())
    )
    return changed


def authored_task_refs(
    cfg: Config,
    changed_paths: set[Path],
    before_tasks: set[str] | frozenset[str],
) -> list[TaskRef]:
    """Resolve changed/new task paths to task refs without assuming depth."""
    refs: dict[str, TaskRef] = {}
    tasks = list_tasks(cfg)
    resolved = [path.resolve(strict=False) for path in changed_paths]
    for task_ref in tasks:
        task_root = task_ref.path.resolve(strict=False)
        if any(path == task_root or task_root in path.parents for path in resolved):
            refs[task_ref.id_slug] = task_ref

    for task_ref in tasks:
        if task_ref.id_slug not in before_tasks:
            refs.setdefault(task_ref.id_slug, task_ref)
    return [refs[slug] for slug in sorted(refs)]


def validate_authored_task(cfg: Config, ref: TaskRef, *, created: bool = False) -> None:
    """Validate an authored task and gate a new ticket left without a workflow."""
    assert_task_valid(cfg, ref, action="ticket authoring")

    # A ticket this interview created must land on a workflow. A
    # workflow-less ticket can't launch (`coga launch` refuses it), so handing
    # one back would strand the human. Catch it here, at the terminal, rather
    # than later at launch. Only new tickets are gated: an existing ticket
    # edited here may be a deliberate stub or a terminal record.
    authored = read_ticket(ref)
    if created and authored.status not in TERMINAL_STATUSES and not authored.workflow:
        raise AuthoringError(
            f"Ticket authoring left {ref.id_slug} with no workflow. "
            "Every ticket needs one to launch — relaunch "
            f"`coga ticket {ref.id_slug}` and pick a workflow "
            "(see coga/workflows/)."
        )


def finalize_authored(
    cfg: Config,
    *,
    before_snapshot: AuthoringSnapshot,
    ref: TaskRef | BootstrapRef,
    created: bool = False,
) -> None:
    """Validate the local files edited during a completed interview.

    `created` says the named target was scaffolded for this interview; any
    other ticket absent from `before_snapshot` was created during it. Both
    must end with a workflow.
    """
    try:
        cfg = load_config(cfg.repo_root, require_user=False)
    except ConfigError as exc:
        raise AuthoringError(f"Authored configuration is invalid: {exc}") from exc
    changed_paths = changed_authoring_paths(before_snapshot.files, cfg)
    for path in sorted(changed_paths):
        if symlink_component(path) is not None:
            raise AuthoringError(
                f"Authored path {path} is a symlink or has a symlinked ancestor; "
                "replace it with regular files before sharing the authoring edits."
            )
    try:
        authored_refs = authored_task_refs(cfg, changed_paths, before_snapshot.tasks)
    except TaskLayoutError as exc:
        # Discovery is part of validation: an incomplete promotion must not
        # escape the command's refusal handler.
        raise AuthoringError(f"Authored ticket discovery failed: {exc}") from exc
    if isinstance(ref, TaskRef):
        # Re-resolve by id_slug so a ticket deleted during the session is
        # skipped rather than validated from a stale TaskRef.
        try:
            authored_ref = resolve_task(cfg, ref.id_slug)
        except TaskNotFoundError:
            # Deleted tickets have no body to validate.
            pass
        else:
            # Keep validating the named target even when unchanged, once only.
            authored_refs = [authored_ref, *(
                sibling for sibling in authored_refs
                if sibling.id_slug != authored_ref.id_slug
            )]

    new_slugs = {
        r.id_slug for r in authored_refs if r.id_slug not in before_snapshot.tasks
    }
    if created and isinstance(ref, TaskRef):
        new_slugs.add(ref.id_slug)
    for authored_ref in authored_refs:
        validate_authored_task(
            cfg, authored_ref, created=authored_ref.id_slug in new_slugs,
        )


app = typer.Typer(add_completion=False)
app.command()(ticket)


def main(argv: list[str]) -> int:
    try:
        app(args=argv, prog_name="coga ticket")
    except TaskLayoutError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        return 2
    except SystemExit as exc:
        return int(exc.code or 0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
