"""Tests for the PTY watcher that releases an interactive REPL on a
sentinel-file done signal."""

from __future__ import annotations

import errno
import os
import signal
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

from conftest import windows_skip
from coga.repl_supervisor import (
    SENTINEL_ENV,
    _TIMEOUT_EXIT_CODE,
    _TTY_SANITIZE,
    AgentCliNotFound,
    OutputTail,
    _forward_input,
    _classify_exit,
    _sentinel_signals_done,
    ReplOutcome,
    emit_done_marker,
    run_with_done_marker,
    unsignalled_advance_warning,
)


posix_pty_only = windows_skip(
    "POSIX PTY/fork mechanics; the Windows equivalent is in "
    "tests/test_repl_supervisor_nt.py"
)


def _signaled(sig: int) -> int:
    """A raw waitpid status for a child killed by `sig` (no core dump bit)."""
    return sig


def _exited(code: int) -> int:
    """A raw waitpid status for a child that exited with `code`."""
    return code << 8


@posix_pty_only
def test_classify_exit_passthrough_when_not_signalled() -> None:
    """No watcher stop → the child's own status passes straight through."""
    assert _classify_exit(_exited(0), term_kind=None) == (0, "natural", [])
    assert _classify_exit(_exited(7), term_kind=None) == (7, "natural", [])
    assert _classify_exit(_signaled(signal.SIGSEGV), term_kind=None) == (
        128 + signal.SIGSEGV,
        "crash",
        [],
    )


@posix_pty_only
def test_classify_exit_our_signal_is_clean_done() -> None:
    """Death from our own SIGTERM/SIGKILL after a done stop reports a clean 0."""
    code, kind, notes = _classify_exit(_signaled(signal.SIGTERM), term_kind="done")
    assert (code, kind) == (0, "done")
    assert any("exit 0" in n for n in notes)

    code, kind, _ = _classify_exit(_signaled(signal.SIGKILL), term_kind="done")
    assert (code, kind) == (0, "done")


@posix_pty_only
def test_classify_exit_timeout_teardown_is_non_zero() -> None:
    """Death from our own signal after a *timeout* stop reports the timeout exit
    code and kind — a wedge must not masquerade as a clean done."""
    code, kind, notes = _classify_exit(
        _signaled(signal.SIGTERM), term_kind="timeout"
    )
    assert (code, kind) == (_TIMEOUT_EXIT_CODE, "timeout")
    assert any("timeout" in n for n in notes)

    # A child that self-exits after we sent the timeout SIGTERM is still a
    # timeout teardown, not a clean done.
    code, kind, _ = _classify_exit(_exited(0), term_kind="timeout")
    assert (code, kind) == (_TIMEOUT_EXIT_CODE, "timeout")


@posix_pty_only
def test_classify_exit_surfaces_real_crash_after_stop() -> None:
    """A crash by a non-our signal during teardown is surfaced as a crash, not
    masked — regardless of whether we were tearing down for done or timeout."""
    code, kind, notes = _classify_exit(_signaled(signal.SIGSEGV), term_kind="done")
    assert (code, kind) == (128 + signal.SIGSEGV, "crash")
    assert any("real crash" in n for n in notes)

    code, kind, _ = _classify_exit(_signaled(signal.SIGSEGV), term_kind="timeout")
    assert (code, kind) == (128 + signal.SIGSEGV, "crash")


@posix_pty_only
def test_no_tty_falls_back_to_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    """No-TTY callers (pytest, CI) skip the PTY path and just shell out."""
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)
    outcome = run_with_done_marker(["true"], env={})
    assert (outcome.exit_code, outcome.kind) == (0, "natural")

    outcome = run_with_done_marker(["false"], env={})
    assert outcome.exit_code != 0


@posix_pty_only
def test_no_tty_fallback_exports_explicit_empty_sentinel(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """No PTY loop polls here, so lifecycle writers get the explicit empty
    channel instead of reading a supervised session's missing variable as a
    lost signal."""
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)
    out = tmp_path / "env"
    outcome = run_with_done_marker(
        ["bash", "-c", f'printf "%s" "${{{SENTINEL_ENV}-unset}}" > "{out}"'],
        env={"PATH": os.environ["PATH"], SENTINEL_ENV: "/stale/sentinel"},
    )
    assert outcome.exit_code == 0
    assert out.read_text(encoding="utf-8") == ""


@posix_pty_only
def test_no_tty_missing_binary_raises_agent_cli_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing binary is typed, so callers don't have to guess which of the
    many `FileNotFoundError`s a launch can raise actually meant the CLI."""
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)
    with pytest.raises(AgentCliNotFound) as excinfo:
        run_with_done_marker(["coga-no-such-agent-cli"], env={})
    assert excinfo.value.cli == "coga-no-such-agent-cli"
    # Subclassing keeps existing `except FileNotFoundError` callers working.
    assert isinstance(excinfo.value, FileNotFoundError)




def _run_through_pty(
    monkeypatch: pytest.MonkeyPatch,
    cmd: list[str],
    *,
    session_id: str | None = None,
    terminal_status=None,  # type: ignore[no-untyped-def]
) -> ReplOutcome:
    """Force the PTY path with /dev/null fds for output and input."""
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    devnull_out = os.open(os.devnull, os.O_WRONLY)
    devnull_in = os.open(os.devnull, os.O_RDONLY)
    try:
        return run_with_done_marker(
            cmd,
            env={"PATH": os.environ.get("PATH", "")},
            session_id=session_id,
            terminal_status=terminal_status,
            output_fd=devnull_out,
            input_fd=devnull_in,
        )
    finally:
        os.close(devnull_out)
        os.close(devnull_in)


@posix_pty_only
def test_natural_exit_passes_through_exit_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Child that exits on its own without signalling done → exit code is
    forwarded."""
    outcome = _run_through_pty(monkeypatch, ["bash", "-c", "exit 7"])
    assert (outcome.exit_code, outcome.kind) == (7, "natural")


@posix_pty_only
def test_pty_child_replaces_inherited_environment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The PTY child receives the supplied env exactly, not a parent overlay."""
    observed = tmp_path / "observed"
    monkeypatch.setenv("OP_SERVICE_ACCOUNT_TOKEN", "must-not-survive")
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    devnull_out = os.open(os.devnull, os.O_WRONLY)
    devnull_in = os.open(os.devnull, os.O_RDONLY)
    try:
        outcome = run_with_done_marker(
            [
                sys.executable,
                "-c",
                (
                    "import os, pathlib; "
                    f"pathlib.Path({str(observed)!r}).write_text("
                    "repr((os.environ.get('OP_SERVICE_ACCOUNT_TOKEN'), "
                    "os.environ.get('EXPECTED'))))"
                ),
            ],
            env={"PATH": os.environ.get("PATH", ""), "EXPECTED": "kept"},
            output_fd=devnull_out,
            input_fd=devnull_in,
        )
    finally:
        os.close(devnull_out)
        os.close(devnull_in)

    assert (outcome.exit_code, outcome.kind) == (0, "natural")
    assert observed.read_text(encoding="utf-8") == "(None, 'kept')"






def _run_through_pty_limits(
    monkeypatch: pytest.MonkeyPatch,
    cmd: list[str],
    *,
    liveness_interval: float | None = None,
    session_limit: float | None = None,
    terminal_status=None,
) -> ReplOutcome:
    """Force the PTY path with a liveness backstop and /dev/null fds."""
    monkeypatch.setattr("coga.repl_checks.ESC_DELAY", 0.03)
    monkeypatch.setattr("coga.repl_checks.PASTE_DELAY", 0.02)
    monkeypatch.setattr("coga.repl_checks.RETRY", 0.08)
    monkeypatch.setattr("coga.repl_checks.GRACE", 0.25)
    monkeypatch.setattr("coga.repl_supervisor._SENTINEL_POLL_INTERVAL", 0.01)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    devnull_out = os.open(os.devnull, os.O_WRONLY)
    devnull_in = os.open(os.devnull, os.O_RDONLY)
    try:
        return run_with_done_marker(
            cmd,
            env={"PATH": os.environ.get("PATH", "")},
            liveness_interval=liveness_interval,
            secret_values=(),
            terminal_status=terminal_status,
            session_limit=session_limit,
            output_fd=devnull_out,
            input_fd=devnull_in,
        )
    finally:
        os.close(devnull_out)
        os.close(devnull_in)


@posix_pty_only
def test_liveness_interval_terminates_silent_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A REPL that never signals done and goes silent is torn down by the
    liveness-interval backstop and reported as a *timeout* — non-zero exit, kind
    `timeout` — NOT a clean done.

    This is the stuck-agent case — an agent that stalls or crashes before
    reaching `coga bump` / `mark done` / `block` — that would otherwise block
    a `coga recurring` sweep forever. Without the timeout the `sleep 30` here
    would hang the test; we assert it returns promptly instead. The non-zero
    classification is what lets the sweep record the wedge instead of pausing it
    as a deliberate human park.
    """
    start = time.monotonic()
    outcome = _run_through_pty_limits(
        monkeypatch, ["bash", "-c", "sleep 30"], liveness_interval=0.5
    )
    elapsed = time.monotonic() - start
    assert (outcome.exit_code, outcome.kind) == (_TIMEOUT_EXIT_CODE, "timeout")
    assert outcome.reason == "no answer to liveness check (quiet 0.5s, grace 0.25s, reported denials 0)"
    assert elapsed < 10  # torn down on idle, not after the full sleep


@posix_pty_only
def test_liveness_interval_terminates_spinner_only_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A spinner behind an unanswered question does not hold off the check."""
    spin = r"stty -echo; while true; do printf '\033[9;6H\033[38;2;245;167;66m⠦\033[0m'; sleep 0.05; done"
    outcome = _run_through_pty_limits(
        monkeypatch, ["bash", "-c", spin], liveness_interval=0.5, session_limit=8
    )
    assert (outcome.exit_code, outcome.kind) == (_TIMEOUT_EXIT_CODE, "timeout")
    assert outcome.reason.startswith("no answer to liveness check (quiet 0.5s")


@posix_pty_only
def test_liveness_interval_does_not_fire_on_self_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A child that exits within the idle window is left alone — the backstop
    must not pre-empt a REPL that finishes on its own, so its real exit code
    still passes through as a natural exit."""
    outcome = _run_through_pty_limits(
        monkeypatch, ["bash", "-c", "exit 7"], liveness_interval=30
    )
    assert (outcome.exit_code, outcome.kind) == (7, "natural")


@posix_pty_only
def test_session_limit_terminates_output_producing_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A REPL stuck in an *output-producing* loop never goes idle, so only the
    wall-clock session-limit cap can catch it. With liveness-interval off and a short
    session-limit, a child that streams forever is torn down as a timeout.

    This is the gap liveness-interval misses: the busy loop keeps the PTY active, so
    `last_activity` keeps refreshing and the idle backstop never fires."""
    start = time.monotonic()
    outcome = _run_through_pty_limits(
        monkeypatch,
        ["bash", "-c", "while true; do echo busy; sleep 0.05; done"],
        liveness_interval=None,
        session_limit=0.5,
    )
    elapsed = time.monotonic() - start
    assert (outcome.exit_code, outcome.kind) == (_TIMEOUT_EXIT_CODE, "timeout")
    assert outcome.reason == "session limit reached (0.5s, reported denials 0)"
    assert elapsed < 10  # torn down on the wall-clock cap, not left to spin


@posix_pty_only
def test_sentinel_file_terminates_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Child that writes $COGA_DONE_SENTINEL → supervisor SIGTERMs it.

    This is the only done channel, and it survives TUI agents (Claude Code,
    Codex) which capture bash subprocess stdout into a private pipe rather
    than echoing it to the PTY: the supervisor reads the file regardless of
    where the child's stdout goes.
    """
    outcome = _run_through_pty(
        monkeypatch,
        ["bash", "-c", f'printf done > "${SENTINEL_ENV}"; sleep 30'],
    )
    assert (outcome.exit_code, outcome.kind) == (0, "done")


@posix_pty_only
def test_session_id_match_terminates_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sentinel content naming *this* session → supervisor SIGTERMs it."""
    outcome = _run_through_pty(
        monkeypatch,
        ["bash", "-c", f'printf "/repo/tasks/mine" > "${SENTINEL_ENV}"; sleep 30'],
        session_id="/repo/tasks/mine",
    )
    assert (outcome.exit_code, outcome.kind) == (0, "done")


@posix_pty_only
def test_session_id_mismatch_is_ignored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sentinel content naming a *different* ticket → no teardown.

    This is the leak that killed sessions: a nested `coga bump`/`mark done`
    (e.g. a test fixture in a tempdir) inherited `COGA_DONE_SENTINEL` and
    wrote it. With session scoping the supervisor ignores the stray write and
    the child runs to its own exit — here exit 5, proving we did NOT SIGTERM.
    """
    outcome = _run_through_pty(
        monkeypatch,
        ["bash", "-c", f'printf "/tmp/fixture/other" > "${SENTINEL_ENV}"; exit 5'],
        session_id="/repo/tasks/mine",
    )
    assert (outcome.exit_code, outcome.kind) == (5, "natural")


@posix_pty_only
def test_done_signal_is_observed_independently_of_teardown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outcome = _run_through_pty(
        monkeypatch,
        ["bash", "-c", f'printf done > "${SENTINEL_ENV}"; sleep 30'],
    )
    assert (outcome.kind, outcome.done_signalled) == ("done", True)


@posix_pty_only
def test_no_done_signal_reports_no_observation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    natural = _run_through_pty(monkeypatch, ["bash", "-c", "exit 7"])
    assert (natural.kind, natural.done_signalled) == ("natural", False)

    mismatched = _run_through_pty(
        monkeypatch,
        ["bash", "-c", f'printf "/tmp/fixture/other" > "${SENTINEL_ENV}"; exit 5'],
        session_id="/repo/tasks/mine",
    )
    assert (mismatched.kind, mismatched.done_signalled) == ("natural", False)


@posix_pty_only
def test_terminal_ticket_stops_repl_without_claiming_a_sentinel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outcome = _run_through_pty(
        monkeypatch, ["bash", "-c", "sleep 30"],
        session_id="recurring/dream", terminal_status=lambda: "done",
    )
    assert (outcome.exit_code, outcome.kind) == (0, "done")
    assert outcome.done_signalled is False
    assert outcome.reason == "ticket-terminal (done; done signal not observed)"


@posix_pty_only
def test_no_tty_fallback_has_no_done_observation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)
    assert run_with_done_marker(["true"], env={}).done_signalled is False


@posix_pty_only
def test_done_signal_followed_by_crash_keeps_crash_and_observation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A matching done signal whose teardown races a real crash stays a
    `crash` (exit and kind unchanged) while still recording the signal."""
    outcome = _run_through_pty(
        monkeypatch,
        [
            "bash",
            "-c",
            "trap 'trap - USR1; kill -USR1 $$' TERM; "
            f'printf done > "${SENTINEL_ENV}"; sleep 30 & wait',
        ],
    )
    assert (outcome.exit_code, outcome.kind) == (128 + signal.SIGUSR1, "crash")
    assert outcome.done_signalled is True


@posix_pty_only
def test_done_signal_during_timeout_teardown_keeps_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A done signal that arrives only after a liveness stop is observed, but
    the teardown cause stays the timeout."""
    outcome = _run_through_pty_limits(
        monkeypatch,
        [
            "bash",
            "-c",
            f"trap 'printf done > \"${SENTINEL_ENV}\"; sleep 0.6; exit 0' TERM; "
            "sleep 30 & wait",
        ],
        liveness_interval=0.5,
    )
    assert (outcome.exit_code, outcome.kind) == (_TIMEOUT_EXIT_CODE, "timeout")
    assert outcome.done_signalled is True


@posix_pty_only
def test_late_done_signal_is_seen_after_child_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A signal the polling loop missed is still observed once the child has
    exited and before its sentinel is cleaned up — without changing the
    natural exit classification."""
    import coga.repl_supervisor as supervisor

    real_signals_done = supervisor._sentinel_signals_done
    real_waitpid = os.waitpid
    child_reaped = False

    def waitpid(pid: int, options: int):  # type: ignore[no-untyped-def]
        nonlocal child_reaped
        result = real_waitpid(pid, options)
        # WNOHANG also returns while the child is still running. Only
        # expose the sentinel to the final observation after a real reap.
        child_reaped = result[0] == pid
        return result

    def signals_done_after_exit(path: str, session_id: str | None) -> bool:
        return child_reaped and real_signals_done(path, session_id)

    monkeypatch.setattr(supervisor, "_sentinel_signals_done", signals_done_after_exit)
    monkeypatch.setattr(supervisor.os, "waitpid", waitpid)
    outcome = _run_through_pty(
        monkeypatch,
        ["bash", "-c", f'printf done > "${SENTINEL_ENV}"; exit 3'],
    )
    assert (outcome.exit_code, outcome.kind) == (3, "natural")
    assert outcome.done_signalled is True


def test_unsignalled_advance_warning_truth_table() -> None:
    before = ("active", "1 (implement)")
    advanced = ("active", "2 (review)")

    assert unsignalled_advance_warning(
        "t", before, before, done_signalled=False
    ) is None
    assert unsignalled_advance_warning(
        "t", before, advanced, done_signalled=True
    ) is None
    assert unsignalled_advance_warning(
        "t", before, None, done_signalled=False
    ) is None
    assert unsignalled_advance_warning(
        "t", before, before, done_signalled=True
    ) is None

    warning = unsignalled_advance_warning(
        "fix-retry", before, advanced, done_signalled=False
    )
    assert warning is not None
    assert "fix-retry" in warning
    assert "active @ 1 (implement)" in warning
    assert "active @ 2 (review)" in warning
    assert 'launch_args = "--no-daemon" under [agents.codex]' in warning
    assert "may have run without the COGA_*" in warning
    assert "could credit" in warning
    assert "a human or another session may" in warning

    done = unsignalled_advance_warning(
        "t", before, ("done", None), done_signalled=False
    )
    assert done is not None and "to done during" in done


def _run_through_pty_capture(
    monkeypatch: pytest.MonkeyPatch,
    cmd: list[str],
    *,
    session_id: str | None = None,
) -> tuple[ReplOutcome, bytes]:
    """Force the PTY path with a pipe for output so we can inspect what the
    watcher wrote to the terminal. Returns (outcome, captured_output)."""
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    read_fd, write_fd = os.pipe()
    devnull_in = os.open(os.devnull, os.O_RDONLY)
    try:
        outcome = run_with_done_marker(
            cmd,
            env={"PATH": os.environ.get("PATH", "")},
            session_id=session_id,
            output_fd=write_fd,
            input_fd=devnull_in,
        )
    finally:
        os.close(write_fd)  # EOF-bound the read below
        captured = os.read(read_fd, 1 << 16)
        os.close(read_fd)
        os.close(devnull_in)
    return outcome, captured


@posix_pty_only
def test_exec_failure_names_the_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failed exec must say *why* — a bare 127 reads as "command not found"
    even when the real cause is E2BIG or EACCES."""
    outcome, out = _run_through_pty_capture(
        monkeypatch, ["/nonexistent/coga-agent-cli"]
    )
    assert outcome.exit_code == 127
    assert b"coga: exec /nonexistent/coga-agent-cli failed" in out


@posix_pty_only
@pytest.mark.skipif(
    os.name == "posix" and sys.platform != "linux",
    reason="per-argument MAX_ARG_STRLEN is Linux-specific",
)
def test_oversized_argv_element_reports_e2big(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An argv element over MAX_ARG_STRLEN (128 KiB) makes execvp fail with
    E2BIG — the regression that surfaced as a silent 127 when a 142 KB
    composed prompt rode argv."""
    outcome, out = _run_through_pty_capture(monkeypatch, ["true", "x" * 200_000])
    assert outcome.exit_code == 127
    assert b"Argument list too long" in out


@posix_pty_only
def test_tty_sanitize_emitted_after_signal_teardown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A signal-killed TUI never restores its own terminal modes, so the
    watcher must emit the sanitizing reset itself — otherwise the keyboard is
    left "dead" (alt-screen / mouse / bracketed-paste still on) and the session
    reads as hung even though the bump already succeeded."""
    outcome, out = _run_through_pty_capture(
        monkeypatch,
        ["bash", "-c", f'printf "/repo/tasks/mine" > "${SENTINEL_ENV}"; exec sleep 30'],
        session_id="/repo/tasks/mine",
    )
    assert outcome.exit_code == 0
    # Re-entering while still in the alternate screen saves the wrong
    # cursor in Vim's terminal. The killed child wrote no escapes itself.
    assert b"\x1b[?1049h" not in out
    assert out.count(b"\x1b[?1049l") == 1
    assert b"\x1b[?2004l" in out
    assert b"\x1b[>4;0m" in out


@posix_pty_only
def test_tty_sanitize_preserves_banner_after_handled_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A second bare leave after the banner moves tmux's cursor back over it."""
    agent = r"""
import os, signal
from pathlib import Path

def stop(signum, frame):
    os.write(1, b"\x1b[?1049lExit banner\n")
    os._exit(0)

signal.signal(signal.SIGTERM, stop)
os.write(1, b"\x1b[?1049h")
Path(os.environ["COGA_DONE_SENTINEL"]).write_text("mine")
signal.pause()
"""
    outcome, out = _run_through_pty_capture(
        monkeypatch, [sys.executable, "-c", agent], session_id="mine"
    )
    assert outcome.kind == "done"
    assert b"\x1b[?1049lExit banner" in out
    assert _TTY_SANITIZE in out.split(b"Exit banner", 1)[1]


def test_tty_sanitize_clears_keyboard_protocols() -> None:
    """A leftover keyboard-input protocol turns every keypress into an escape
    report (e.g. `\x1b[5;1:3u`), so the sanitize payload must disable the kitty
    keyboard protocol and xterm modifyOtherKeys, not just the DEC private
    modes. Regression guard for the wedged-keyboard-after-bump bug."""
    assert b"\x1b[<u" in _TTY_SANITIZE  # kitty protocol: pop stack
    assert b"\x1b[=0;1u" in _TTY_SANITIZE  # kitty protocol: clear flags
    assert b"\x1b[>4;0m" in _TTY_SANITIZE  # xterm modifyOtherKeys off


def test_tty_sanitize_enters_alt_screen_before_leaving() -> None:
    """A bare leave after the agent's own leave moves tmux's cursor back over
    the agent's exit banner."""
    assert _TTY_SANITIZE.count(b"\x1b[?1049l") == 1
    assert b"\x1b[?1049h\x1b[?1049l" in _TTY_SANITIZE


@posix_pty_only
def test_tty_sanitize_skipped_on_self_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A child that exits on its own runs its own terminal cleanup, so the
    watcher must NOT inject the reset — doing so would clobber the modes a
    still-running parent UI legitimately set."""
    outcome, out = _run_through_pty_capture(monkeypatch, ["bash", "-c", "exit 0"])
    assert outcome.exit_code == 0
    assert b"\x1b[?1049l" not in out


def test_emit_done_marker_writes_session_id_content(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`emit_done_marker(session_id=...)` writes the id as the file content."""
    sentinel = tmp_path / "done"
    monkeypatch.setenv(SENTINEL_ENV, str(sentinel))
    emit_done_marker(session_id="/repo/tasks/mine")
    assert sentinel.read_text(encoding="utf-8").strip() == "/repo/tasks/mine"


def test_emit_done_marker_writes_sentinel(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`emit_done_marker` writes the sentinel file when env var is set, and
    prints nothing — the file is the only channel, and any in-band print
    would leak into a TUI's visible output / a parent supervisor's PTY."""
    sentinel = tmp_path / "done"
    monkeypatch.setenv(SENTINEL_ENV, str(sentinel))
    emit_done_marker()
    assert sentinel.exists()
    assert capsys.readouterr().out == ""


def test_emit_done_marker_write_failure_warns_on_stderr(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A failed atomic write is visible without emitting an in-band signal."""
    # Parent directory does not exist → the atomic write's `mkstemp` raises.
    sentinel = tmp_path / "missing-dir" / "done"
    monkeypatch.setenv(SENTINEL_ENV, str(sentinel))
    emit_done_marker()  # must not raise
    assert not sentinel.exists()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "could not signal" in captured.err
    assert str(sentinel) in captured.err


@pytest.mark.parametrize("witness", ["COGA_EXPECTED_TASK", "COGA_SUPERVISED"])
def test_emit_done_marker_missing_supervised_channel_warns(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], witness: str
) -> None:
    monkeypatch.setenv(witness, "1")
    emit_done_marker("recurring/dream")
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "COGA_DONE_SENTINEL is unset" in captured.err
    assert "recurring/dream" in captured.err


def test_emit_done_marker_explicit_empty_channel_is_silent(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An empty sentinel is the no-PTY/ticket-script value: no supervisor
    polls it, so even a supervised witness must not raise a false alarm."""
    monkeypatch.setenv(SENTINEL_ENV, "")
    monkeypatch.setenv("COGA_EXPECTED_TASK", "/repo/coga/tasks/x.md")
    monkeypatch.setenv("COGA_SUPERVISED", "1")
    emit_done_marker("recurring/dream")
    assert capsys.readouterr() == ("", "")


def test_bare_touch_ignores_empty_sentinel(tmp_path) -> None:
    """Hardened legacy path: a zero-byte sentinel (a partial write) must NOT
    read as done, even without a session_id — that was the teardown footgun."""
    sentinel = tmp_path / "done"
    sentinel.write_text("", encoding="utf-8", newline="\n")
    assert _sentinel_signals_done(str(sentinel), None) is False


def test_bare_touch_accepts_nonempty_sentinel(tmp_path) -> None:
    """Legacy contract preserved: any non-empty content ends the session when
    no session_id scopes the channel."""
    sentinel = tmp_path / "done"
    sentinel.write_text("done\n", encoding="utf-8", newline="\n")
    assert _sentinel_signals_done(str(sentinel), None) is True


def test_sentinel_missing_is_not_done(tmp_path) -> None:
    assert _sentinel_signals_done(str(tmp_path / "absent"), None) is False
    assert _sentinel_signals_done(str(tmp_path / "absent"), "/repo/x") is False


def test_emit_done_marker_no_env_is_silent(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without the env var (non-supervised terminal), there is no sentinel to
    write and no in-band channel, so emit nothing — a print would only leak an
    internal teardown string into the human's visible transcript."""
    monkeypatch.delenv(SENTINEL_ENV, raising=False)
    emit_done_marker()
    assert capsys.readouterr().out == ""


def test_supervised_step_env_pins_spawned_agent_and_drops_inherited(
    tmp_path: Path,
) -> None:
    from coga.repl_supervisor import EXPECTED_AGENT_ENV, build_supervised_step_env

    task = tmp_path / "t.md"
    env = build_supervised_step_env(
        {EXPECTED_AGENT_ENV: "claude"}, task_path=task, step="1 (a)", agent="codex"
    )
    assert env[EXPECTED_AGENT_ENV] == "codex"

    # A spawn that names no agent must not let an outer session's value leak.
    env = build_supervised_step_env(
        {EXPECTED_AGENT_ENV: "claude"}, task_path=task, step="1 (a)"
    )
    assert EXPECTED_AGENT_ENV not in env


def test_completion_pending_requires_a_live_process(tmp_path: Path) -> None:
    from coga.repl_supervisor import completion_pending

    sentinel = tmp_path / "sentinel"
    assert completion_pending(str(sentinel)) is False
    live = tmp_path / f"sentinel.pending-{os.getpid()}"
    live.write_text("", encoding="utf-8")
    assert completion_pending(str(sentinel)) is True
    live.unlink()
    # A command that died without cleaning up cannot disable the backstop.
    (tmp_path / "sentinel.pending-999999999").write_text("", encoding="utf-8")
    (tmp_path / "sentinel.pending-junk").write_text("", encoding="utf-8")
    assert completion_pending(str(sentinel)) is False
    assert completion_pending("") is False


@posix_pty_only
def test_terminal_ticket_backstop_waits_for_a_live_pending_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A final bump publishes `done` before its boundary finishes; while its
    pending witness is live the terminal probe is not consulted."""
    started = tmp_path / "started"
    released = tmp_path / "released"
    script = (
        f'p="${{{SENTINEL_ENV}}}.pending-$$"; : > "$p"; : > "{started}"; sleep 1; '
        f': > "{released}"; rm -f "$p"; sleep 30'
    )
    seen: list[bool] = []

    def terminal_status() -> str | None:
        # The ticket turns terminal only once the command is running.
        if not started.exists():
            return None
        seen.append(released.exists())
        return "done"

    outcome = _run_through_pty(
        monkeypatch, ["bash", "-c", script],
        session_id="v1/x", terminal_status=terminal_status,
    )
    assert (outcome.kind, outcome.done_signalled) == ("done", False)
    assert outcome.reason == "ticket-terminal (done; done signal not observed)"
    assert seen and all(seen)


@posix_pty_only
def test_output_tail_keeps_error_of_child_that_exits_quickly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A TUI that prints its error on the alternate screen and exits 1 within
    a second leaves nothing on the terminal; the tail still holds it."""
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    tail = OutputTail()
    devnull_out = os.open(os.devnull, os.O_WRONLY)
    devnull_in = os.open(os.devnull, os.O_RDONLY)
    script = (
        "printf '\\033[?1049h\\033[1;31mError:\\033[0m config is invalid\\r\\n';"
        "printf '\\033[?1049l'; exit 1"
    )
    started = time.monotonic()
    try:
        outcome = run_with_done_marker(
            ["bash", "-c", script],
            env={"PATH": os.environ.get("PATH", "")},
            output_fd=devnull_out,
            input_fd=devnull_in,
            output_tail=tail,
        )
    finally:
        os.close(devnull_out)
        os.close(devnull_in)
    assert time.monotonic() - started < 5
    assert (outcome.exit_code, outcome.kind) == (1, "natural")
    assert tail.text().strip() == "Error: config is invalid"
    assert not tail.truncated


def test_output_tail_is_bounded_and_stripped() -> None:
    tail = OutputTail()
    for index in range(2000):
        tail.feed(f"\x1b[2K\x1b]0;title\x07line {index}\r\n".encode())
    text = tail.text()
    assert tail.truncated
    assert len(text) <= 16384
    assert text.rstrip().endswith("line 1999")
    assert "\x1b" not in text and "\r" not in text and "title" not in text


def test_output_tail_without_printable_output_is_blank() -> None:
    tail = OutputTail()
    tail.feed(b"\x1b[?1049h\x1b[?1049l\r\n")
    assert not tail.text().strip()


def test_stdin_write_propagates_unexpected_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def write(fd: int, data: bytes) -> int:
        raise OSError(errno.EBADF, "bad descriptor")

    with monkeypatch.context() as patch:
        patch.setattr(os, "write", write)
        with pytest.raises(OSError, match="bad descriptor"):
            _forward_input(42, b"keys")


@posix_pty_only
def test_stdin_write_after_child_exit_ends_through_eof(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keystrokes that arrive after the child died fail with EIO on the
    master; the loop must drop them and end through EOF and waitpid."""
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    real_write = os.write
    failed: list[int] = []

    def write(fd: int, data: bytes) -> int:
        if data == b"keys":
            failed.append(fd)
            raise OSError(5, "Input/output error")
        return real_write(fd, data)

    monkeypatch.setattr("coga.repl_supervisor.os.write", write)
    read_fd, write_fd = os.pipe()
    real_write(write_fd, b"keys")
    os.close(write_fd)
    devnull_out = os.open(os.devnull, os.O_WRONLY)
    try:
        outcome = run_with_done_marker(
            ["bash", "-c", "sleep 0.3; exit 3"],
            env={"PATH": os.environ.get("PATH", "")},
            output_fd=devnull_out,
            input_fd=read_fd,
        )
    finally:
        os.close(devnull_out)
        os.close(read_fd)
    assert failed
    assert (outcome.exit_code, outcome.kind) == (3, "natural")


@posix_pty_only
@pytest.mark.parametrize("holder", [True, False])
def test_timeout_reaps_stubborn_child_independently_of_eof(
    monkeypatch: pytest.MonkeyPatch, holder: bool,
) -> None:
    monkeypatch.setattr("coga.repl_supervisor._KILL_GRACE_SECONDS", 0.2)
    child = """
import os, signal, subprocess, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
if %r:
    subprocess.Popen(["sleep", "3"], start_new_session=True)
else:
    for fd in (0, 1, 2):
        os.close(fd)
time.sleep(5)
""" % holder
    start = time.monotonic()
    outcome = _run_through_pty_limits(monkeypatch, [sys.executable, "-c", child], session_limit=0.4)
    assert (outcome.kind, outcome.exit_code) == ("timeout", 124)
    assert 0.59 <= outcome.elapsed_seconds <= time.monotonic() - start < 1.5


@posix_pty_only
def test_pty_rearms_after_wait_and_times_out_redraws(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    child = r"""
import os, re, sys, time, tty
tty.setraw(0)
print("waiting", flush=True)
def read():
    data = b""
    while not data.endswith(b"\r"):
        data += os.read(0, 1)
    return data
for i in range(2):
    request = read()
    code = re.search(rb"with ([A-Z]{8}) in reverse", request)[1]
    os.write(1, code[::-1] + b" waiting on sleep.")
    time.sleep(0.04)
    open(sys.argv[1], "a").write("resumed\n")
read()
while True:
    os.write(1, b"redraw")
    time.sleep(0.01)
"""
    log = tmp_path / "work"
    outcome = _run_through_pty_limits(
        monkeypatch, [sys.executable, "-c", child, str(log)],
        liveness_interval=0.12, session_limit=4,
    )
    assert log.read_text().splitlines() == ["resumed", "resumed"]
    assert outcome.kind == "timeout" and "no answer" in outcome.reason
    assert "waiting on sleep" in outcome.reason


@posix_pty_only
@pytest.mark.parametrize("stop", ["sentinel", "terminal", "pending"])
@pytest.mark.parametrize("after", range(4))
def test_release_or_pending_before_each_supervisor_key(
    monkeypatch: pytest.MonkeyPatch, after: int, stop: str,
) -> None:
    from coga import repl_supervisor as supervisor

    keys = []
    monkeypatch.setattr(supervisor, "_forward_input", lambda fd, data: keys.append(data))
    monkeypatch.setattr(supervisor, "_sentinel_signals_done",
                        lambda *args: stop == "sentinel" and len(keys) == after)
    monkeypatch.setattr(supervisor, "completion_pending",
                        lambda path: stop == "pending" and len(keys) == after)
    outcome = _run_through_pty_limits(
        monkeypatch, ["sleep", "5"], liveness_interval=0.04, session_limit=0.5,
        terminal_status=lambda: "done" if stop == "terminal" and len(keys) == after else None,
    )
    assert outcome.kind == ("timeout" if stop == "pending" else "done")
    assert len(keys) == after
