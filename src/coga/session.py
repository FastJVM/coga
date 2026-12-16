"""Coga sessions: one id per outermost `coga` process, and its exit script.

A session starts when the outermost `coga` process for a Coga root enters
`cli.main` (`begin_session`). It exports `COGA_SESSION_ROOT` and
`COGA_SESSION_ID`, so nested `coga` calls, launched scripts, step scripts and
agents' commands write one session log (`<coga root>/log/<session-id>.log`)
and never run the session exit themselves. A process that inherits a
different root (a cross-repo sweep child) starts its own session.

When the outermost process finishes, `cli.main` runs `run_session_exit`: the
`[session] exit` step script (default `git/session-exit`) publishes every
unpublished Coga state path. The kernel stays Git-free: it only copies the
script into a launch tmp scope and runs it, as it does for a workflow's
`exit:`. `coga/git` ("Session publish") owns the contract.
"""

from __future__ import annotations

import os
import re
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

from coga.config import Config

SESSION_ROOT_ENV = "COGA_SESSION_ROOT"
SESSION_ID_ENV = "COGA_SESSION_ID"
NESTED_ENV = "COGA_SESSION_NESTED"
#: A file a `recurring --all` parent hands its same-root sweep child: the
#: child creates it to suppress the parent's session exit (`suppress_session_exit`).
SUPPRESS_FILE_ENV = "COGA_SESSION_SUPPRESS_FILE"

_SESSION_ID_RE = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{12}$")

# A lazily created id for a process that never entered `cli.main` (for
# example a wheel-owned edge worker run with `python -m`), created once per
# process.
_lazy_id: str | None = None

# Whether `begin_session` made this process the session owner, and whether
# something asked the owner to skip its session exit.
_owns = False
_suppressed = False
_suppressed_why = "the format migration stopped this command"


def new_session_id() -> str:
    """`<UTC %Y%m%dT%H%M%SZ>-<12 lowercase hex>`: sorts by start, never collides."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{secrets.token_hex(6)}"


def valid_session_id(value: str | None) -> bool:
    return bool(value) and _SESSION_ID_RE.fullmatch(value or "") is not None


def _root(cfg: Config) -> str:
    return str(cfg.repo_root.resolve())


def _inherited_root_matches(cfg: Config) -> bool:
    inherited = os.environ.get(SESSION_ROOT_ENV, "")
    if not inherited:
        return False
    try:
        return str(Path(inherited).resolve()) == _root(cfg)
    except OSError:
        return False


def is_outermost(cfg: Config) -> bool:
    """No enclosing `coga` process owns a session for this Coga root."""
    return not _inherited_root_matches(cfg)


def begin_session(cfg: Config) -> bool:
    """Start a session when outermost; return whether this process owns it.

    Outermost status is computed before anything is exported. A nested
    process marks its script environment as nested and repairs a missing or
    malformed inherited id.
    """
    global _owns, _suppressed, _suppressed_why
    outermost = is_outermost(cfg)
    _owns = outermost
    _suppressed = False
    _suppressed_why = "the format migration stopped this command"
    if outermost:
        os.environ.pop(NESTED_ENV, None)
        os.environ[SESSION_ROOT_ENV] = _root(cfg)
        os.environ[SESSION_ID_ENV] = new_session_id()
    else:
        os.environ[NESTED_ENV] = "1"
        if not valid_session_id(os.environ.get(SESSION_ID_ENV)):
            os.environ[SESSION_ID_ENV] = new_session_id()
    return outermost


def owns_session() -> bool:
    """Whether `begin_session` made this process the outermost session owner."""
    return _owns


def suppress_session_exit(why: str | None = None) -> None:
    """Skip the session exit for this invocation; `why` is reported instead.

    Used by the temporary format bridge (`coga.format_bridge`) when it
    refuses or fails before admitting work, so a refusal never publishes
    unrelated pending state, and by recurring work, which publishes from its
    temporary worktree (`coga.recurring_checkout`) and never from the owner's
    checkout. A nested sweep child also creates the file its
    `recurring --all` parent named in `COGA_SESSION_SUPPRESS_FILE`.
    """
    global _suppressed, _suppressed_why
    _suppressed = True
    if why:
        _suppressed_why = why
    marker = os.environ.get(SUPPRESS_FILE_ENV)
    if marker:
        Path(marker).touch()


def session_exit_suppressed() -> bool:
    return _suppressed


def session_id(cfg: Config) -> str:
    """The id whose log this process writes.

    The inherited id when the inherited root is this Coga root and the id is
    well formed; otherwise one id created lazily for this process and
    exported as `COGA_SESSION_ID` only when no enclosing root owns the
    environment.
    """
    global _lazy_id
    inherited = os.environ.get(SESSION_ID_ENV, "")
    if _inherited_root_matches(cfg) and valid_session_id(inherited):
        return inherited
    if _lazy_id is None:
        # A child of a lazily identified worker inherits only the id: share it.
        shared = valid_session_id(inherited) and not os.environ.get(SESSION_ROOT_ENV)
        _lazy_id = inherited if shared else new_session_id()
        if not os.environ.get(SESSION_ROOT_ENV):
            os.environ[SESSION_ID_ENV] = _lazy_id
    return _lazy_id


def _report(message: str) -> None:
    print(f"session-exit: {message}; state left unpublished — run `coga sync` to retry",
          file=sys.stderr)


def run_session_exit(cfg: Config) -> int:
    """Run the `[session] exit` script now; return its exit code.

    0 when `[session] exit` is empty. A failure before the script starts
    (tmp scope, resolving or copying the script) is reported on stderr and
    returns 1, so it never hides the command's own result.
    """
    ref = cfg.session_exit
    if not ref:
        return 0
    if _suppressed:
        print(f"session-exit: skipped; {_suppressed_why}", file=sys.stderr)
        return 0
    from coga.launch_script import prepare_launch_hook, run_hook_script
    from coga.run_state import launch_tmp_scope

    try:
        with launch_tmp_scope(cfg) as tmp_scope:
            script = prepare_launch_hook(cfg, ref, tmp_scope)
            env = session_exit_env(cfg)
            return run_hook_script(cfg, script, env, tmp_scope)
    except KeyboardInterrupt:
        _report("interrupted")
        return 130
    except Exception as exc:  # noqa: BLE001 — report every preparation failure
        _report(f"could not run `{ref}`: {exc}")
        return 1


def session_exit_env(cfg: Config) -> dict[str, str]:
    """The session script's env: no task context and no launch credentials."""
    from coga.config import step_script_env
    from coga.task_env import TASK_ENV_KEYS

    env = step_script_env(None)
    for key in TASK_ENV_KEYS:
        env.pop(key, None)
    env["COGA_COGA_OS_ROOT"] = _root(cfg)
    return env


__all__ = [
    "SESSION_ID_ENV",
    "SESSION_ROOT_ENV",
    "begin_session",
    "is_outermost",
    "new_session_id",
    "owns_session",
    "run_session_exit",
    "session_exit_suppressed",
    "suppress_session_exit",
    "session_exit_env",
    "session_id",
    "valid_session_id",
]
