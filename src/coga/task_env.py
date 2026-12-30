"""Task metadata shared by agent, ticket-script, and recipe execution."""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import sys
from pathlib import Path
from typing import Callable, MutableMapping

from coga.config import Config, ConfigError, find_repo_root
from coga.tasks import BootstrapRef, TargetRef
from coga.ticket import Ticket

# Attribution for the deterministic phase only; never an ownership witness or
# a publication capability. Its value is the launched target's absolute path.
SCRIPT_TASK_ENV = "COGA_SCRIPT_TASK"
SCRIPT_READ_ONLY_ENV = "COGA_SCRIPT_READ_ONLY"
# The directory a stateless command was invoked from. Its script runs from the
# host repo root, so a relative path operand resolves against this instead.
INVOCATION_CWD_ENV = "COGA_INVOCATION_CWD"
# The agent whose supervised session invoked a stateless command. Attribution
# only: the script child loses the session's own supervision variables.
INVOKING_AGENT_ENV = "COGA_INVOKING_AGENT"

# Every task-scoped variable `apply_task_env` owns. The metadata members are
# rebuilt by `build_task_env`; script attribution and narrower launch
# capabilities are cleared here and re-minted only at the appropriate launch
# boundary. No member can survive by inheritance.
TASK_ENV_KEYS = (
    "COGA_TASK_SLUG",
    "COGA_TASK_DIR",
    "COGA_TASK_TICKET",
    "COGA_TASK_BLACKBOARD",
    "COGA_TASK_STEP",
    "COGA_COGA_OS_ROOT",
    "COGA_REPO_ROOT",
    SCRIPT_TASK_ENV,
    "COGA_SCRIPT_HELP",
    SCRIPT_READ_ONLY_ENV,
    INVOCATION_CWD_ENV,
    INVOKING_AGENT_ENV,
    "COGA_ASSIST_AGENT",
)

SUPERVISED_ENV = "COGA_SUPERVISED"
# The sentinel-file path a supervisor polls for completion. Empty means that
# nobody is waiting for the signal, which is not the same as unset
# (`repl_supervisor.emit_done_marker`).
SENTINEL_ENV = "COGA_DONE_SENTINEL"

# Env vars scoped to a supervised launch step, naming the task/step that
# composed the session. This is a launch-wide contract rather than a
# bump-private one — do not narrow it. `coga bump` uses both as a
# compare-and-swap guard: it may only bump the ticket/step that composed the
# session it is finishing; other lifecycle commands and the recorded PR assist
# read `EXPECTED_TASK_ENV` to scope their authority the same way. They cannot
# use the `COGA_TASK_*` contract for that: those name whatever the
# environment last described, and a nested launch rewrites them. This pair
# survives because nothing downstream reassigns it — which is precisely why it
# must keep naming the session's own task.
EXPECTED_TASK_ENV = "COGA_EXPECTED_TASK"
EXPECTED_STEP_ENV = "COGA_EXPECTED_STEP"
# The agent nickname the supervisor actually spawned for that step. Routing
# derives the step's *assigned* operator from the ticket; an ephemeral
# `--agent` override (or a role resolved differently at spawn) can run someone
# else, and completion attribution must name who ran, not who was assigned.
EXPECTED_AGENT_ENV = "COGA_EXPECTED_AGENT"

# Every variable that ties a process to the supervisor of an agent session.
SUPERVISOR_ENV_KEYS = (
    SUPERVISED_ENV,
    SENTINEL_ENV,
    EXPECTED_TASK_ENV,
    EXPECTED_STEP_ENV,
    EXPECTED_AGENT_ENV,
)


def clear_task_env(env: MutableMapping[str, str]) -> None:
    """Remove the task namespace in place, keeping supervisor witnesses."""
    for key in TASK_ENV_KEYS:
        env.pop(key, None)


def clear_launch_env(env: MutableMapping[str, str]) -> None:
    """Remove every variable of the launch this process runs in, in place.

    `COGA_SESSION_*` stays: it tells a nested `coga` command it is nested.
    """
    clear_task_env(env)
    for key in SUPERVISOR_ENV_KEYS:
        env.pop(key, None)


def is_script_task(ref: TargetRef) -> bool:
    """Whether this target is the deterministic child named by the launcher."""
    script_task = os.environ.get(SCRIPT_TASK_ENV, "").strip()
    return bool(script_task) and Path(script_task).resolve() == ref.path.resolve()


def host_repo_root(cfg: Config) -> Path:
    """Return the host repository containing the configured Coga OS root."""
    return cfg.repo_root.parent if cfg.repo_root.name == "coga" else cfg.repo_root


def build_task_env(
    cfg: Config,
    ref: TargetRef,
    ticket: Ticket | None = None,
) -> dict[str, str]:
    """Build the task metadata environment contract.

    `COGA_TASK_STEP` is emitted only when a stateful ticket has a current
    workflow step. `COGA_TASK_BLACKBOARD` is emitted only for a task under
    `coga/tasks/`.
    A bootstrap ticket is stateless — no status, no workflow, no blackboard —
    and its `ticket.md` is normally a *packaged* resource, so handing that path
    to a report writer makes it append run reports into a file that ships in
    the wheel (a repo-local `coga/bootstrap/<name>/ticket.md` override is
    corrupted the same way). Stateless targets get no blackboard; recipes
    already fall back to stdout when the variable is absent.
    """
    env = {
        "COGA_TASK_SLUG": ref.id_slug,
        "COGA_TASK_DIR": str(ref.task_dir.resolve()),
        "COGA_TASK_TICKET": str(ref.ticket_path.resolve()),
        "COGA_COGA_OS_ROOT": str(cfg.repo_root.resolve()),
        "COGA_REPO_ROOT": str(host_repo_root(cfg).resolve()),
    }
    if not isinstance(ref, BootstrapRef):
        # The blackboard is the final region of the single ticket file, so this
        # equals COGA_TASK_TICKET. It is not redundant with it: the *presence*
        # of this variable is the signal that there is a blackboard to append a
        # report to, and its absence is what makes a recipe fall back to
        # stdout. COGA_TASK_TICKET is always set; this one is not.
        env["COGA_TASK_BLACKBOARD"] = str(ref.ticket_path.resolve())
        current = ticket.current_step() if ticket is not None else None
        step_index = ticket.step_index() if ticket is not None else None
        if current is not None and step_index is not None:
            env["COGA_TASK_STEP"] = f"{step_index} ({current['name']})"
    return env


def apply_task_env(
    env: dict[str, str],
    cfg: Config,
    ref: TargetRef,
    ticket: Ticket | None = None,
) -> dict[str, str]:
    """Return a copy of `env` with the task metadata namespace rewritten for `ref`.

    Clearing the namespace first is what makes the contract absolute: a
    stateless bootstrap target emits no `COGA_TASK_BLACKBOARD`, and a plain
    `update` would leave an outer session's inherited value in place — which is
    exactly the packaged-resource path this refuses to hand out.
    """
    updated = dict(env)
    clear_task_env(updated)
    updated.update(build_task_env(cfg, ref, ticket))
    return updated


def invocation_path(given: Path) -> Path:
    """Resolve a command-ticket path operand against the caller's directory.

    Launch runs a stateless command's script from the host repo root and
    exports the invocation directory as `COGA_INVOCATION_CWD`. An absolute or
    `~` path is used as given; without the variable a relative path stays
    relative to the process directory.
    """
    path = given.expanduser()
    caller = os.environ.get(INVOCATION_CWD_ENV)
    if not path.is_absolute() and caller:
        path = Path(caller) / path
    return path


def discover_coga_os_root(cwd: Path | None) -> Path | None:
    """The Coga OS root a recipe run from `cwd` operates on, or `None`.

    `None` means "cannot tell" — there is no `coga.toml` to discover, as in a
    unit test driving a recipe against a bare tmp dir. Callers hand the result
    to `blackboard_from_env`, which fails closed rather than guessing that an
    inherited blackboard belongs to the target.
    """
    try:
        return find_repo_root(cwd)
    except ConfigError:
        return None


RootResolver = Callable[[Config, list[str]], Path | None]
"""Select the Coga OS root a worker invoked with `argv` operates on.

`None` means the target is unknown: report and publication then write
nothing rather than falling back to the invoking repository.
"""


def cwd_option_root(parser: Callable[[], argparse.ArgumentParser]) -> RootResolver:
    """A resolver that reads a worker's own `--cwd` option.

    Reuses the worker's actual parser, so abbreviations, `--cwd=` and argv
    the worker refused behave as they did for the worker. Unknown arguments
    can still leave a known target. This second parse is silent: the worker
    already emitted its help or errors.
    """

    def resolve(cfg: Config, argv: list[str]) -> Path | None:
        with (
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            try:
                args, _ = parser().parse_known_args(argv)
            except SystemExit:
                return None
        return discover_coga_os_root(args.cwd)

    return resolve


def blackboard_from_env(coga_os_root: Path | None) -> Path | None:
    """The blackboard a recipe should append its report to, or `None`.

    `None` means "write the report to stdout" — the caller's existing
    no-blackboard path. Beyond the variable simply being unset, two shapes are
    refused, because a recipe can inherit a stale value from an outer process
    (a bootstrap session predating this contract, a test harness):

    - A path outside a `tasks/` tree: there the inherited ticket path is a
      packaged resource rather than a task blackboard.
    - A path outside the discovered root's `tasks/` tree: the report belongs to
      the repo the recipe is *operating on*, and a blackboard in another
      checkout is by definition not this run's. That is the shape a `pytest`
      run inside `coga launch` produces — the recipe validates a fixture repo
      under `/tmp` while the inherited blackboard points at the live outer
      ticket, which satisfies the `tasks/` check on its own.
    - A path whose target root cannot be discovered: without a root there is no
      safe containment judgment, so the report falls back to stdout.

    Defence in depth for the same class as `build_task_env`'s bootstrap
    carve-out, on the reading side. The autouse env guard in
    `tests/conftest.py` is the other half; neither is meant to be the only one.
    """
    value = os.environ.get("COGA_TASK_BLACKBOARD")
    if not value:
        return None
    path = Path(value)
    resolved = path.resolve()
    if "tasks" not in resolved.parts[:-1]:
        _refuse_blackboard(path, "outside a tasks/ tree")
        return None
    if coga_os_root is None:
        _refuse_blackboard(
            path, "because the target Coga root could not be discovered"
        )
        return None
    tasks_root = (coga_os_root / "tasks").resolve()
    if not resolved.is_relative_to(tasks_root):
        _refuse_blackboard(path, f"outside {tasks_root}")
        return None
    return path


def _refuse_blackboard(path: Path, reason: str) -> None:
    print(
        f"Warning: ignoring COGA_TASK_BLACKBOARD {reason}: "
        f"{path} — writing the report to stdout instead.",
        file=sys.stderr,
    )
