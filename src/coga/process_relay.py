"""The one runner for foreground child processes."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from pathlib import Path
from typing import IO


def run_foreground_child(
    argv: Sequence[str], *, cwd: Path, env: Mapping[str, str],
    on_stderr: Callable[[str], None] | None = None, defer_interrupt: bool = False,
) -> int:
    """Run `argv` to completion; return its exit code, `128 + N` for a signal.

    With `on_stderr`, stderr still reaches the terminal live and each whole
    line is also passed to the callback; otherwise the child inherits stderr.

    With `defer_interrupt` the child handles Ctrl-C, which already reaches it:
    the parent ignores it, waits, and forwards SIGTERM once. Without it the
    parent installs no handlers, and any exception kills the child and
    propagates, so an interrupted launch stops.
    """
    process: subprocess.Popen[bytes] | None = None
    terminated = forwarded = False

    def forward_termination(signum: int, _frame: object) -> None:
        nonlocal terminated, forwarded
        terminated = True
        if process is not None and not forwarded:
            forwarded = True
            try:
                process.send_signal(signum)
            except ProcessLookupError:
                pass

    previous = {}
    if defer_interrupt:
        previous[signal.SIGTERM] = signal.signal(signal.SIGTERM, forward_termination)
        for name in ("SIGINT", "SIGBREAK"):
            signum = getattr(signal, name, None)
            if signum is not None:
                # A Python no-op resets to default at exec, unlike SIG_IGN.
                previous[signum] = signal.signal(signum, lambda *_: None)
    try:
        process = subprocess.Popen(
            list(argv), cwd=cwd, env=env,
            stderr=subprocess.PIPE if on_stderr is not None else None,
        )
        if terminated:
            forward_termination(signal.SIGTERM, None)
        if on_stderr is not None:
            try:
                _relay_lines(process.stderr, on_stderr)
            except KeyboardInterrupt:
                # Popen.wait gives a child 0.25 s on Ctrl-C. Only an interrupt
                # during relay needs that grace here, inside the cleanup guard.
                with suppress(subprocess.TimeoutExpired):
                    process.wait(timeout=0.25)
                raise
        code = process.wait()
    except BaseException:
        if process is not None and not defer_interrupt:
            process.kill()
            process.wait()
        raise
    finally:
        if process is not None and on_stderr is not None:
            process.stderr.close()
        for signum, handler in previous.items():
            signal.signal(signum, handler)
    return 128 - code if code < 0 else code


def _relay_lines(stream: IO[bytes], on_line: Callable[[str], None]) -> None:
    # Relay to fd 2, the stream the child would have inherited, not to a
    # possibly swapped `sys.stderr`.
    try:
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    # A flushed prompt may wait for input before its newline. Relay bytes
    # immediately, but keep whole lines for decoding and redaction.
    pending = bytearray()
    while raw := stream.read1(8192):
        view = memoryview(raw)
        while view:
            view = view[os.write(2, view):]
        for part in raw.splitlines(keepends=True):
            pending.extend(part)
            if part.endswith(b"\n"):
                on_line(pending.decode("utf-8", "replace"))
                pending.clear()
    if pending:
        on_line(pending.decode("utf-8", "replace"))
