"""Run an agent REPL through a PTY and watch for an "I'm done" signal.

An AI agent REPL doesn't exit on its own — the human types `/exit`.
For `coga recurring --interactive` (and any other unattended caller of an
agent launch) we want the agent itself to be able to
signal completion so the next task can start without manual intervention.

The explicit signal travels over a **sentinel file**. The supervisor creates a
tempfile path and exports it as `COGA_DONE_SENTINEL` in the child's env;
`emit_done_marker` writes the launched session's id into it and the supervisor
polls for that match. The file channel is robust against TUI agents (Claude
Code, Codex) that capture bash subprocess stdout into a private pipe rather
than echoing it to the PTY, and — because its content names the session — it
never tears down a *different* session that merely inherited the env var.
Ticket launches can also supply a terminal-status probe as a backstop when
the explicit signal is lost.
"""

from __future__ import annotations

import errno
import os

if os.name == "posix":
    import fcntl
    import pty
    import select
    import termios
    import tty

import re
import signal
import struct
import sys
import tempfile
import time
from contextlib import AbstractContextManager, contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator, Mapping

from coga import oscompat
from coga.atomicio import atomic_write_text


# Env var name the supervisor uses to advertise the sentinel-file path to
# the child. `emit_done_marker` reads this. Stable name = stable contract.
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

def build_supervised_step_env(
    env: Mapping[str, str],
    *,
    task_path: Path,
    step: str | None,
    agent: str | None = None,
) -> dict[str, str]:
    """Copy ``env`` and pin the ownership witnesses for one composed step.

    Both interactive launch supervisors must mint this exact contract before
    handing an environment to ``spawn_agent_session``. The spawn boundary may
    re-derive ``COGA_TASK_*`` for nested work, but it deliberately leaves this
    outer session's task/step/agent witnesses untouched. ``agent`` is the
    nickname actually being spawned; without one, no inherited value survives.
    """
    step_env = dict(env)
    step_env["COGA_SUPERVISED"] = "1"
    step_env[EXPECTED_TASK_ENV] = str(task_path.resolve())
    step_env[EXPECTED_STEP_ENV] = step or ""
    if agent:
        step_env[EXPECTED_AGENT_ENV] = agent
    else:
        step_env.pop(EXPECTED_AGENT_ENV, None)
    return step_env


def unsignalled_advance_warning(
    task: str,
    before: tuple[str | None, str | None],
    after: tuple[str | None, str | None] | None,
    *,
    done_signalled: bool,
) -> str | None:
    """Warning text when a supervised session moved its ticket silently.

    Shared by both interactive launch supervisors. ``before`` is the
    ``(status, step)`` frozen immediately before spawn; ``after`` the same
    pair read from post-session state, or None when that state is
    unavailable (the caller skips diagnosis rather than guessing). Warns only
    when the pair changed *and* no matching done signal was observed: the
    lifecycle commands that move a ticket also signal done, so a change with
    no signal suggests the session's shell never saw ``COGA_*``. The change
    alone does not say who made it — a human or a concurrent session may
    have — so the wording stays conditional. Callers own the ticket IO and
    printing; this stays pure.
    """
    if after is None or done_signalled or after == before:
        return None
    return (
        f"Warning: {task} changed from {_state_label(before)} to "
        f"{_state_label(after)} during this session, but the supervisor saw "
        "no done signal. The agent's shell may have run without the COGA_* "
        "launch environment, which could credit its lifecycle commands to a "
        "human and skip the stale-step guard; a human or another session may "
        "also have made the change. For Codex, set launch_args = "
        '"--no-daemon" under [agents.codex] in coga.toml.'
    )


def _state_label(state: tuple[str | None, str | None]) -> str:
    status, step = state
    if step:
        return f"{status or '?'} @ {step}"
    return status or "?"


# The agent assisting on a human-held step. Launch exports it for audit
# attribution only: `pr_assist.assist_session_from_env` honours it when it names
# a configured agent and EXPECTED_TASK_ENV names the ticket being changed.
# `task_env.apply_task_env` clears it at every launch's spawn boundary, and
# only an assist launch sets it again.
ASSIST_AGENT_ENV = "COGA_ASSIST_AGENT"

# Grace period after SIGTERM before we escalate to SIGKILL. Claude Code and
# Codex respect SIGTERM, but a wedged or signal-trapping REPL would otherwise
# block the recurring sweep indefinitely.
_KILL_GRACE_SECONDS = 2.0

# How often the select loop wakes to poll the sentinel file. Cheap (a single
# stat) and bounds the worst-case autoquit latency to this interval.
_SENTINEL_POLL_INTERVAL = 0.25

# Exit code reported when *we* tore the REPL down because it exceeded a liveness
# limit (idle-output or session-limit wall-clock) without ever signalling done.
# 124 is the `timeout(1)` convention — a non-zero code distinct from a clean
# done (0) so a caller can tell a wedge apart from a cooperative teardown.
_TIMEOUT_EXIT_CODE = 124


class AgentCliNotFound(FileNotFoundError):
    """The agent CLI binary itself could not be executed.

    A launch raises `FileNotFoundError` for several unrelated reasons — a
    context or resource file that vanished mid-compose, an unwritable prompt
    destination — and only *this* one means the configured `cli` could not be
    resolved. Callers that print a CLI-not-found remedy must catch this
    subclass, not bare `FileNotFoundError`, or they send the operator off to
    fix their `coga.toml` over a missing prompt layer.
    """

    def __init__(self, cli: str) -> None:
        super().__init__(f"agent CLI {cli!r} not found")
        self.cli = cli


@dataclass(frozen=True)
class ReplOutcome:
    """How a supervised REPL ended.

    `exit_code` is what the caller should propagate (0 for a clean done,
    `_TIMEOUT_EXIT_CODE` for a liveness teardown, `128 + signal` for a crash,
    or the child's own code when it exited on its own). `kind` names *why* it
    ended so a caller can branch without re-deriving it from the number:

    - `"natural"` — the child exited on its own; we never signalled it.
    - `"done"` — we tore it down after a sentinel-file done signal or a
      terminal-ticket backstop (distinguished by `reason`).
    - `"timeout"` — we tore it down on a liveness limit (liveness or session limit)
      before any done signal. This is the wedge the watchdog catches; a
      signal arriving during that teardown is reported by `done_signalled`
      and does not change the kind.
    - `"crash"` — a death by a signal we did **not** send, surfaced rather than
      masked even when it raced our own teardown.

    `reason` carries the concrete watcher trigger when the watcher stopped the
    child (for example, `liveness-interval (no REPL activity for 900s)`). It stays
    `None` for natural exits and real crashes, so callers can report the exact
    liveness limit without re-deriving it from configuration or elapsed time.

    `done_signalled` records, independently of `kind`, whether a matching
    done signal was ever observed on the sentinel channel — while polling,
    during a teardown already under way, or in one last check after the child
    exited. It never changes `kind`, `exit_code`, or `reason`: a done signal
    followed by a real crash stays a `crash`, and a timeout teardown whose
    child signalled done late stays a `timeout`. Paths without a sentinel
    channel (the non-TTY fallback) report False — no observation, not proof
    that no signal was sent.
    """

    exit_code: int
    kind: str
    reason: str | None = None
    done_signalled: bool = False
    # The POSIX PTY child reported that exec itself failed.
    exec_failed: bool = False


# Terminal-sanitizing reset, emitted to the real terminal only when *we* tore
# the child down with a signal. A SIGTERM/SIGKILL'd TUI (Claude Code, Codex)
# never reaches its own atexit cleanup, so any output-side DEC private modes it
# enabled stay on after it dies. The `termios` restore below fixes line
# discipline (raw->cooked) but not these — left on, they make the keyboard look
# dead: input echoes to the wrong screen, arrow keys garble, pastes get
# wrapped, and the session reads as "hung" when the bump already succeeded. We
# undo the usual culprits (not a full `reset`, which would also clear
# scrollback the human may still want):
#   ?2004l bracketed paste     ?25h show cursor        ?1l normal cursor keys
#   >      normal keypad        ?1049l leave alt-screen ?1004l focus reporting
#   ?1000/1002/1003/1006/1015 l  mouse tracking (all encodings) off
# The keyboard-input protocols are a separate family: unlike the DEC private
# modes above they reshape what bytes the *keyboard* sends, so a leftover one
# turns every keypress into an escape report (e.g. `\x1b[5;1:3u`) and the shell
# beneath looks like its keys are dead. We clear both:
#   <u  + =0;1u   kitty keyboard protocol — pop the stack, then force flags to 0
#                 (covers both push/pop users and the set-flags form)
#   >4;0m         xterm modifyOtherKeys off
# Unsupported sequences are silently ignored by terminals that lack them.
# A child that exits on its own runs its own cleanup, so we skip this for it.
_TTY_SANITIZE = (
    b"\x1b[?2004l\x1b[?25h\x1b[?1l\x1b>"
    b"\x1b[?1000l\x1b[?1002l\x1b[?1003l\x1b[?1006l\x1b[?1015l"
    b"\x1b[?1004l\x1b[?1049l"
    b"\x1b[<u\x1b[=0;1u\x1b[>4;0m"
)


# Keep extra history because a TUI stream is mostly escape sequences.
_TAIL_RAW_BYTES = 16384

# CSI (`ESC [ ... final`), OSC (`ESC ] ... BEL|ST`), DCS/SOS/PM/APC strings,
# and the remaining two-byte escapes.
_ANSI_RE = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]"
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?"
    r"|\x1b[PX^_][^\x1b]*(?:\x1b\\)?"
    r"|\x1b[ -/]*[0-~]?"
)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
# The PTY writes each LF as CRLF, so a printed CRLF arrives as CRCRLF.
_NEWLINE_RE = re.compile(r"\r*\n|\r")


def terminal_text(text: str) -> str:
    """Strip escapes and controls; reduce every newline form to one LF.

    Redaction applies this to secrets too, so a value matches the captured
    output whether or not the PTY translated its line endings.
    """
    return _CONTROL_RE.sub("", _NEWLINE_RE.sub("\n", _ANSI_RE.sub("", text)))


class OutputTail:
    """A bounded tail of the child's PTY output, kept for failure diagnosis.

    The caller owns the instance, so the tail survives an exception raised by
    the supervisor itself. Leave whitespace and the final character limit
    to usage capture so neither can split a secret before redaction.
    """

    def __init__(self) -> None:
        self._raw = bytearray()
        self.truncated = False

    def feed(self, chunk: bytes) -> None:
        self._raw += chunk
        excess = len(self._raw) - _TAIL_RAW_BYTES
        if excess > 0:
            self.truncated = True
            del self._raw[:excess]

    def text(self) -> str:
        return terminal_text(self._raw.decode("utf-8", errors="replace"))


def _forward_input(master_fd: int, data: bytes) -> None:
    """A dead child's PTY can reject late keys. Let EOF and waitpid finish."""
    try:
        os.write(master_fd, data)
    except OSError as exc:
        if exc.errno != errno.EIO:
            raise


def _sentinel_signals_done(path: str, session_id: str | None) -> bool:
    """True when the sentinel file says *this* session is done.

    With no `session_id` the supervisor accepts any *non-empty* file (the
    legacy bare-touch contract, hardened): `emit_done_marker` always writes
    at least `"done\n"`, so a zero-byte file is necessarily a partial write
    rather than a finished signal and must not tear the session down. With a
    `session_id` the file's content must name this session — so an unrelated
    descendant that ran a session-ending `coga` command against a *different*
    ticket (e.g. a test fixture in a tempdir that inherited our
    `COGA_DONE_SENTINEL`) is ignored. Either way a partial/empty read just
    misses this poll; the next one (≤`_SENTINEL_POLL_INTERVAL` later) sees the
    complete write.
    """
    if not os.path.exists(path):
        return False
    try:
        with open(path) as f:
            content = f.read().strip()
    except OSError:
        return False
    if session_id is None:
        return bool(content)
    return content == session_id


def run_with_done_marker(
    cmd: list[str],
    env: Mapping[str, str],
    *,
    session_id: str | None = None,
    terminal_status: Callable[[], str | None] | None = None,
    liveness_interval: float | None = None,
    session_limit: float | None = None,
    output_fd: int | None = None,
    input_fd: int | None = None,
    output_tail: OutputTail | None = None,
) -> ReplOutcome:
    """Spawn `cmd` in a PTY, proxy stdio, SIGTERM the child on done signal.

    Returns a `ReplOutcome` carrying the exit code *and* the reason it ended
    (`natural` / `done` / `timeout` / `crash`) so the caller can tell a
    cooperative teardown apart from a liveness wedge without inspecting the
    number. Falls back to a plain `subprocess.run` if stdout is not a TTY — the
    watcher is only meaningful for interactive REPLs that wouldn't otherwise
    exit on their own.

    `session_id` scopes the sentinel-file channel to one session: the child's
    `emit_done_marker` writes this string into the file and the supervisor
    only tears down on a match. Leave it None for the legacy "any touch ends
    the session" behavior.

    `terminal_status` optionally probes the launched ticket. A terminal result
    releases the REPL as `done`, without claiming a sentinel was observed.
    The caller owns IO, throttling and proof that the state belongs to this
    launch; stateless targets leave it unset.

    `liveness_interval`, when set, is a backstop for a REPL that never signals done
    — an agent that stalls or crashes before reaching `coga bump` / `mark
    done` / `block`. If no PTY output and no stdin reaches the loop for that
    many seconds, the supervisor tears the REPL down (a `timeout` outcome,
    exit `_TIMEOUT_EXIT_CODE`) instead of blocking its caller forever. Leave it
    None to wait indefinitely for the done signal — the default, so an attended
    interactive session is never killed mid-think. Unattended sweeps
    (`coga recurring`) arm it so one stuck agent can't starve later tasks.

    `session_limit`, when set, is a wall-clock cap measured from spawn. It fires
    even while the child is *still producing output* — the case liveness-interval
    misses, e.g. an agent stuck in an output-producing loop that keeps the PTY
    busy but never signals done. Also a `timeout` outcome. Leave None for no
    wall-clock cap.

    `output_fd` / `input_fd` exist for tests; production callers leave them
    None and the supervisor proxies the real stdio.

    `output_tail`, when given, receives every chunk of child PTY output so the
    caller can report what a failed session printed, even if the terminal UI
    cleared it on exit. Only the POSIX PTY path feeds it: the non-TTY
    fallback and native Windows leave the child on the inherited stdio.
    """
    if os.name == "nt":
        from coga import repl_supervisor_nt

        return repl_supervisor_nt.run(
            cmd,
            env,
            session_id=session_id,
            terminal_status=terminal_status,
            liveness_interval=liveness_interval,
            session_limit=session_limit,
            output_fd=output_fd,
            input_fd=input_fd,
        )

    if not sys.stdout.isatty():
        import subprocess

        # No PTY loop polls a sentinel here; an explicit empty channel tells
        # lifecycle writers that its absence is by design, not a lost signal.
        env = {**env, SENTINEL_ENV: ""}

        try:
            code = subprocess.run(cmd, env=dict(env), check=False).returncode
        except FileNotFoundError as exc:
            raise AgentCliNotFound(cmd[0]) from exc
        return ReplOutcome(code, "natural")

    sentinel_dir = tempfile.mkdtemp(prefix="coga-done-", dir=oscompat.system_tmpdir())
    sentinel_path = os.path.join(sentinel_dir, "sentinel")
    exec_failure_path = os.path.join(sentinel_dir, "exec-failed")
    child_env = dict(env)
    child_env[SENTINEL_ENV] = sentinel_path

    try:
        pid, master_fd = pty.fork()
    except BaseException:
        try:
            os.rmdir(sentinel_dir)
        except OSError:
            pass
        raise
    if pid == 0:  # child
        try:
            # `env` is the complete child environment, not an overlay. The
            # fork inherited the parent's `os.environ`; using `execvp` after
            # assigning only present keys would preserve every key the caller
            # deliberately omitted (including scrubbed credentials).
            os.execvpe(cmd[0], cmd, child_env)
        except OSError as exc:
            try:
                with open(exec_failure_path, "xb"):
                    pass
            except OSError:
                pass
            # E2BIG (an argv element over MAX_ARG_STRLEN), ENOENT, and EACCES
            # all land here. A bare 127 reads as "command not found" and hides
            # which — name the errno so the failure is diagnosable.
            os.write(2, f"coga: exec {cmd[0]} failed: {exc}\r\n".encode())
            os._exit(127)

    _resize_pty(master_fd)

    out_fd = output_fd if output_fd is not None else sys.stdout.fileno()
    stdin_fd = input_fd if input_fd is not None else sys.stdin.fileno()

    def _notify(line: str) -> None:
        # Make the watcher's actions visible in the agent's own console so a
        # human can tell "the watcher stopped the REPL" apart from "the REPL
        # exited on its own". Only ever called when the watcher itself acts
        # (trigger / kill / final status), so it stays quiet on a normal
        # `/exit`. The terminal is in raw mode during proxying, so emit an
        # explicit `\r\n` to avoid staircasing; harmless once restored too.
        try:
            os.write(out_fd, f"\r\n[coga watcher] {line}\r\n".encode())
        except OSError:
            pass

    old_attrs = None
    if os.isatty(stdin_fd):
        try:
            old_attrs = termios.tcgetattr(stdin_fd)
            tty.setraw(stdin_fd)
        except termios.error:
            old_attrs = None

    def _on_winch(_signum, _frame):  # type: ignore[no-untyped-def]
        _resize_pty(master_fd)

    prev_winch = signal.signal(signal.SIGWINCH, _on_winch)

    sent_term = False
    term_kind: str | None = None
    term_reason: str | None = None
    term_deadline: float | None = None
    sent_kill = False
    done_signalled = False
    session_start = time.monotonic()
    last_activity = session_start

    def _trigger_term(reason: str, *, kind: str) -> None:
        nonlocal sent_term, term_kind, term_reason, term_deadline
        sent_term = True
        term_kind = kind
        term_reason = reason
        term_deadline = time.monotonic() + _KILL_GRACE_SECONDS
        _notify(f"stopping REPL — trigger={reason}")
        _notify("SIGTERM sent to process group")
        # `pty.fork()` puts the child in its own session, so the child PID
        # equals the process group id. Signal the whole group so any
        # foreground child (e.g. a `sleep` bash is currently waiting on, or
        # a tool the REPL spawned) also exits — otherwise SIGTERM to bash
        # gets queued until the foreground command returns.
        try:
            os.killpg(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

    try:
        try:
            while True:
                # After SIGTERM, give the child a grace period to exit; if it
                # ignores SIGTERM, escalate to SIGKILL so the sweep can move on.
                if sent_term and not sent_kill:
                    timeout: float = max(0.0, (term_deadline or 0) - time.monotonic())
                else:
                    timeout = _SENTINEL_POLL_INTERVAL
                try:
                    rlist, _, _ = select.select(
                        [master_fd, stdin_fd], [], [], timeout
                    )
                except OSError as exc:
                    if exc.errno == errno.EINTR:
                        continue
                    raise

                if (
                    sent_term
                    and not sent_kill
                    and time.monotonic() >= (term_deadline or 0)
                ):
                    sent_kill = True
                    _notify(
                        f"child still alive after {_KILL_GRACE_SECONDS}s — "
                        "escalating to SIGKILL"
                    )
                    try:
                        os.killpg(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass

                # Latch the observation even mid-teardown: a liveness stop can
                # race the agent's own done signal, and that evidence is kept
                # apart from the teardown cause.
                if not done_signalled and _sentinel_signals_done(
                    sentinel_path, session_id
                ):
                    done_signalled = True
                    if not sent_term:
                        _trigger_term(
                            "sentinel-file (COGA_DONE_SENTINEL touched)",
                            kind="done",
                        )

                if (
                    not sent_term
                    and terminal_status is not None
                    and not completion_pending(sentinel_path)
                ):
                    status = terminal_status()
                    if status is not None:
                        _trigger_term(
                            f"ticket-terminal ({status}; done signal not observed)",
                            kind="done",
                        )

                if (
                    liveness_interval is not None
                    and not sent_term
                    and time.monotonic() - last_activity >= liveness_interval
                ):
                    _trigger_term(
                        f"liveness-interval (no REPL activity for {liveness_interval:g}s)",
                        kind="timeout",
                    )

                if (
                    session_limit is not None
                    and not sent_term
                    and time.monotonic() - session_start >= session_limit
                ):
                    _trigger_term(
                        f"session-limit (wall-clock exceeded {session_limit:g}s)",
                        kind="timeout",
                    )

                if master_fd in rlist:
                    try:
                        chunk = os.read(master_fd, 4096)
                    except OSError:
                        chunk = b""
                    if not chunk:
                        break
                    last_activity = time.monotonic()
                    if output_tail is not None:
                        output_tail.feed(chunk)
                    try:
                        os.write(out_fd, chunk)
                    except OSError:
                        pass
                if stdin_fd in rlist:
                    try:
                        data = os.read(stdin_fd, 4096)
                    except OSError:
                        data = b""
                    if data:
                        _forward_input(master_fd, data)
                        last_activity = time.monotonic()
        finally:
            if old_attrs is not None:
                try:
                    termios.tcsetattr(stdin_fd, termios.TCSADRAIN, old_attrs)
                except termios.error:
                    pass
            # A child we signalled never ran its own terminal cleanup, so undo the
            # output-side DEC private modes it may have left enabled (see
            # `_TTY_SANITIZE`) — otherwise the shell underneath looks hung.
            if sent_term:
                try:
                    os.write(out_fd, _TTY_SANITIZE)
                except OSError:
                    pass
            signal.signal(signal.SIGWINCH, prev_winch)

        _, status = os.waitpid(pid, 0)
        # One last look once the child is gone: a signal written just before
        # exit (or after the last poll) is still evidence the agent signalled
        # done. Observation only — it does not feed `_classify_exit`.
        if not done_signalled and _sentinel_signals_done(sentinel_path, session_id):
            done_signalled = True
        exec_failed = os.path.exists(exec_failure_path)
    finally:
        remove_sentinel_dir(sentinel_dir)

    code, kind, notes = _classify_exit(status, term_kind)
    for note in notes:
        _notify(note)
    reason = term_reason if kind == term_kind else None
    return ReplOutcome(
        code, kind, reason, done_signalled,
        exec_failed=exec_failed and kind == "natural" and code == 127,
    )


def _classify_exit(
    status: int, term_kind: str | None
) -> tuple[int, str, list[str]]:
    """Map a raw `waitpid` status into (exit_code, kind, console_notes).

    `term_kind` is why *we* tore the child down: None when we never signalled
    it (its status passes straight through as a `natural` exit), `"done"` when
    a done signal released it, `"timeout"` when a liveness limit did.

    When we did signal it, a death from our own SIGTERM/SIGKILL — or a
    self-exit after our signal — is the expected teardown: it reports 0 for a
    `done` teardown and `_TIMEOUT_EXIT_CODE` for a `timeout` one, so a wedge is
    visibly non-zero rather than masquerading as a clean done. But a death from
    some *other* signal means the watcher's stop raced a genuine crash; surface
    the real `128 + signal` code as a `crash` (and say so) regardless of why we
    were tearing down, so a watcher-adjacent crash stays visible.
    """
    if term_kind is None:
        if os.WIFEXITED(status):
            return os.WEXITSTATUS(status), "natural", []
        if os.WIFSIGNALED(status):
            return 128 + os.WTERMSIG(status), "crash", []
        return 1, "crash", []

    if term_kind == "timeout":
        teardown_code = _TIMEOUT_EXIT_CODE
        teardown_label = "timeout — liveness limit, agent never signalled done"
    else:
        teardown_code = 0
        teardown_label = "completion observed"

    if os.WIFSIGNALED(status):
        sig = os.WTERMSIG(status)
        if sig in (signal.SIGTERM, signal.SIGKILL):
            return teardown_code, term_kind, [
                f"child exited: killed by our signal {sig}",
                f"reporting exit {teardown_code} ({teardown_label})",
            ]
        return 128 + sig, "crash", [
            f"child exited: killed by signal {sig}",
            f"NOT our signal — real crash, reporting exit {128 + sig}",
        ]
    code = os.WEXITSTATUS(status) if os.WIFEXITED(status) else 0
    return teardown_code, term_kind, [
        f"child exited on its own with code {code} after our stop",
        f"reporting exit {teardown_code} ({teardown_label})",
    ]


def _resize_pty(master_fd: int) -> None:
    try:
        cols, rows = os.get_terminal_size()
    except OSError:
        return
    try:
        fcntl.ioctl(master_fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    except OSError:
        pass


def emit_done_marker(session_id: str | None = None) -> None:
    """Tell a supervising `run_with_done_marker` that this session is done.

    The signal travels over the **sentinel file** (`$COGA_DONE_SENTINEL`):
    a session-scoped, side-channel write the supervisor polls. It survives
    TUI agents (Claude Code, Codex) that capture bash subprocess stdout into
    a private pipe, and — because its content names the session — it never
    tears down a *different* session that merely inherited the env var (e.g.
    a parent orchestrator marking a child task done).

    The sentinel file is the *only* channel: there is deliberately no
    in-band stdout signal. An earlier design printed the done marker to
    stdout as a fallback, but it was unscoped to the session and actively
    harmful — a TUI captures the print into visible tool output (the human
    sees the raw teardown marker), and when a TUI renders that captured
    output back to its display the bytes can cross-talk into a *parent*
    supervisor's PTY and tear the parent down. Failed writes warn on stderr;
    the terminal-ticket and liveness and session backstops can still release the
    session. An unset variable warns only with a supervised-launch witness;
    an empty one is the explicit no-channel value and stays quiet.

    `session_id` is written as the file content so the supervisor can verify
    the signal names *its* session and ignore stray writes from unrelated
    descendants that merely inherited the env var. Session-ending commands
    pass the task's `id_slug` (see `coga.commands.{bump,mark,block}`) — the
    checkout-independent ticket identity. It is deliberately the slug rather
    than the resolved task path: the same ticket can exist at two absolute
    paths (e.g. a peer agent's separate clone or another checkout of the
    repo), so a path-scoped marker written from the "wrong" cwd never
    matched what the supervisor polled and the REPL hung. A bare call writes
    the legacy `"done"` sentinel.

    Inside `deferred_done_marker` (every command dispatched by `cli.main`)
    the request is held and written only after the command has returned, so
    the supervisor never tears down a command that is still writing.
    """
    marker = session_id or "done"
    deferred = _deferred_done.get()
    if deferred is not None:
        deferred.append(marker)
        return
    sentinel = os.environ.get(SENTINEL_ENV)
    if sentinel is None:
        if os.environ.get(EXPECTED_TASK_ENV) or os.environ.get("COGA_SUPERVISED"):
            _warn_unsignalled(marker, f"{SENTINEL_ENV} is unset")
        return
    if not sentinel:
        # An empty value is the explicit "no supervisor polls here" channel
        # (non-PTY launches, ticket scripts). Nothing to signal or warn about.
        return
    try:
        # Atomic so the supervisor's poll never observes a half-written
        # sentinel — the bare-touch path treats any non-empty file as
        # "done" (see `_sentinel_signals_done`).
        atomic_write_text(Path(sentinel), f"{marker}\n")
    except OSError as exc:
        _warn_unsignalled(marker, f"cannot write {SENTINEL_ENV}={sentinel}: {exc}")


# Session-ending requests held by `deferred_done_marker`; `None` outside it.
_deferred_done: ContextVar[list[str] | None] = ContextVar(
    "coga_deferred_done", default=None
)

# `<sentinel>.pending-<pid>`: a Coga command is running in the session.
_PENDING_INFIX = ".pending-"


@contextmanager
def deferred_done_marker() -> Iterator[None]:
    """Hold `emit_done_marker` until this block (the whole command) exits.

    `cli.main` wraps command dispatch in this, so a session-ending command
    signals the supervisor only after it has finished — on a normal return,
    `SystemExit`, or any other exception. The
    last request wins. For the block's duration it also leaves
    `<sentinel>.pending-<pid>`, which keeps the supervisor's terminal-ticket
    backstop (a `done`/`canceled` ticket on disk) from tearing the session
    down while the command is still running. A file whose process has
    exited is ignored, so a crashed command cannot disable the backstop.
    """
    requested: list[str] = []
    token = _deferred_done.set(requested)
    pending = _mark_completion_pending()
    try:
        yield
    finally:
        _deferred_done.reset(token)
        try:
            if requested:
                emit_done_marker(requested[-1])
        finally:
            if pending is not None:
                try:
                    pending.unlink()
                except OSError:
                    pass


def _mark_completion_pending() -> Path | None:
    sentinel = os.environ.get(SENTINEL_ENV)
    if not sentinel:
        return None
    path = Path(f"{sentinel}{_PENDING_INFIX}{os.getpid()}")
    try:
        path.write_text(f"{os.getpid()}\n", encoding="utf-8")
    except OSError:
        return None
    return path


def completion_pending(sentinel_path: str) -> bool:
    """Whether a live Coga command in the session still holds its done signal."""
    if not sentinel_path:
        return False
    directory, name = os.path.split(sentinel_path)
    prefix = name + _PENDING_INFIX
    try:
        entries = os.listdir(directory)
    except OSError:
        return False
    for entry in entries:
        if not entry.startswith(prefix):
            continue
        pid = entry[len(prefix):]
        if pid.isdigit() and int(pid) > 0 and oscompat.process_is_running(int(pid)):
            return True
    return False


def remove_sentinel_dir(sentinel_dir: str) -> None:
    """Remove the private sentinel directory and everything a session left in it."""
    try:
        entries = os.listdir(sentinel_dir)
    except OSError:
        entries = []
    for entry in entries:
        try:
            os.unlink(os.path.join(sentinel_dir, entry))
        except OSError:
            pass
    try:
        os.rmdir(sentinel_dir)
    except OSError:
        pass


def _warn_unsignalled(marker: str, cause: str) -> None:
    print(
        f"Warning: could not signal session completion for {marker}: {cause}. "
        "The REPL may remain open until a supervisor backstop runs.",
        file=sys.stderr,
    )

__all__ = [
    "ASSIST_AGENT_ENV",
    "SENTINEL_ENV",
    "EXPECTED_STEP_ENV",
    "EXPECTED_AGENT_ENV",
    "EXPECTED_TASK_ENV",
    "_TIMEOUT_EXIT_CODE",
    "_TTY_SANITIZE",
    "OutputTail",
    "ReplOutcome",
    "build_supervised_step_env",
    "completion_pending",
    "terminal_text",
    "deferred_done_marker",
    "emit_done_marker",
    "run_with_done_marker",
    "unsignalled_advance_warning",
]
