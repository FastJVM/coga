"""Timing and bounded terminal state for supervised REPL checks."""
from __future__ import annotations

import codecs
import random
import re
import time
from collections.abc import Callable

from coga.session_limits import wrap_after

ESC_DELAY = 3.0
PASTE_DELAY = 1.5
RETRY = 8.0
GRACE = 120.0
_NEVER = float("inf")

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


# Keep an unfinished suffix for the next read. A CSI or string introducer
# cannot fall through to the two-byte escape alternative on its own.
_ESCAPE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\].*?(?:\x07|\x1b\\)|[PX^_].*?\x1b\\"
    r"|(?![\[\]PX^_])[ -/]*[0-~])",
    re.S,
)
_POSITION = re.compile(r"\x1b\[(\d{0,5})(?:;(\d{0,5}))?[Hf]")
_MAX_STATUS = 512
_MAX_ESCAPE = 4096


class Text:
    """Find letters and digits in PTY output, across split escapes.

    A spinner draws only symbols, so its output is not activity. A timer or
    any words are.
    """

    def __init__(self) -> None:
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.pending = ""

    def feed(self, data: bytes) -> bool:
        text = _ESCAPE.sub("", self.pending + self.decoder.decode(data))
        text, esc, rest = text.partition("\x1b")
        self.pending = esc + rest
        if len(self.pending) > _MAX_ESCAPE:
            self.pending = ""
            return True  # not an escape Coga can read: assume activity
        return any(map(str.isalnum, text))


class Reply:
    """A rolling stream and sparse rows, private to one submitted code."""

    def __init__(self, code: str) -> None:
        self.target = code[::-1]
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.pending = ""
        self.stream = ""
        self.rows: dict[int, dict[int, str]] = {}
        self.row: int | None = None
        self.col = 1
        self.matched = False
        self.answer_row: int | None = None
        self.answer_col = 0
        self.status = ""
        self.denied = False
        self.finished = False

    def feed(self, data: bytes) -> None:
        text = self.pending + self.decoder.decode(data)
        self.pending = ""
        i = 0
        while i < len(text) and not self.finished:
            ch = text[i]
            if ch == "\x1b":
                token = _ESCAPE.match(text, i)
                if not token:
                    if len(text) - i <= _MAX_ESCAPE:
                        self.pending = text[i:]
                    else:
                        self.finished = True
                    return
                self._escape(token[0])
                i = token.end()
                continue
            i += 1
            if ch in "\r\n":
                if self.matched:
                    # The requested status is one line. A later period may
                    # belong to a tool or a different turn.
                    self.finished = True
                    self.status = ""
                    return
                self.row = None
                self.col = 1
            if ch.isprintable() or ch.isspace():
                self._write(ch)

    def _escape(self, seq: str) -> None:
        if pos := _POSITION.fullmatch(seq):
            # Absolute repaints can overwrite a code prefix. Do not join
            # writes across an address change in the flat stream.
            self.stream = ""
            self.row = int(pos[1] or 0) or 1
            self.col = int(pos[2] or 0) or 1
            if self.row not in self.rows and len(self.rows) >= 64:
                del self.rows[next(iter(self.rows))]
        elif move := re.fullmatch(r"\x1b\[(\d{0,5})([CG])", seq):
            # Claude moves to the next word's column instead of printing
            # spaces. Preserve those gaps for redaction and DENIED detection.
            distance = int(move[1] or 0) or 1
            if move[2] == "G" and distance < self.col:
                self.stream = ""
            self.col = self.col + distance if move[2] == "C" else distance
        elif seq.startswith("\x1b[") and seq[-1] in "KJ":
            self.stream = ""
            mode = seq[2:-1] or "0"
            if seq[-1] == "J":
                for row in list(self.rows):
                    if self.row is None or mode == "2" or (
                        mode == "0" and row > self.row
                    ) or (mode == "1" and row < self.row):
                        del self.rows[row]
            if self.row is not None:
                cells = self.rows.get(self.row, {})
                for col in list(cells):
                    if mode == "2" or (mode == "0" and col >= self.col) or (
                        mode == "1" and col <= self.col
                    ):
                        del cells[col]
            if self.matched and (
                self.row == self.answer_row or self.answer_row not in self.rows
            ):
                self.finished = True
                self.status = ""

    def _write(self, ch: str) -> None:
        if self.matched:
            if self.row != self.answer_row:
                return
            if self.row is not None or self.col != 1:
                if self.col < self.answer_col or self.col > self.answer_col + 1:
                    self.finished = True
                    self.status = ""
                    return
                if self.col > self.answer_col:
                    self.status += " "
            self.col += 1
            self.answer_col = self.col
            if len(self.status) >= _MAX_STATUS:
                self.finished = True
                self.status = ""
            else:
                self.status += ch
                if not self.denied and re.match(r"\s*DENIED\W", self.status):
                    self.denied = True
                self.finished = ch == "."
            return
        if not ch.isspace():
            self.stream = (self.stream + ch)[-8:]
        if self.row is not None:
            cells = self.rows.setdefault(self.row, {})
            if self.col <= 1024:
                cells[self.col] = ch
            if ch in self.target:
                row = "".join(cells[k] for k in sorted(cells))
                self.matched = self.target in "".join(row.split())
        self.col += 1
        if self.matched or self.stream == self.target:
            self.matched = True
            self.answer_row = self.row
            self.answer_col = self.col


def safe_status(raw: str, secrets: tuple[str, ...] | None) -> str:
    if secrets is None or not raw.endswith(".") or "\ufffd" in raw:
        return ""
    text = terminal_text(raw)
    for value in sorted(map(terminal_text, secrets), key=len, reverse=True):
        if not value:
            continue
        text = text.replace(value, " REDACTED ")
        compact = "".join(value.split())
        displayed = "".join(text.split())
        if compact and compact in displayed:
            return ""  # A TUI changed spacing within the value.
        # A period inside a reflowed secret can end the capture early.
        if any(displayed.endswith(compact[:n])
               for n in range(1, min(len(displayed) + 1, len(compact)))):
            return ""
    if not text.endswith("."):
        return ""
    text = " ".join(text[:-1].split()).replace("_", " ")
    text = re.sub(r"[^\w /,.:+-]", " ", text)
    return " ".join(text.split())


def challenge(code: str, bootstrap: bool) -> str:
    finish = ("follow the target's declared completion action" if bootstrap
              else "run coga bump, mark or block as appropriate")
    return (
        f"Coga liveness check. Reply now on one line with {code} in reverse order, "
        "then a few words about your work or wait, ending with a period. Start the "
        "status with DENIED if a permission request was just denied. No tools for "
        f"this reply. Then continue, including any wait. If finished, {finish}."
    )


# Terminal queries answered by the terminal itself: CSI reports (cursor, device,
# mode, focus, keyboard protocol), OSC colours, DCS strings (version, capability,
# setting) and APC graphics. Other input can be a real keystroke, so DCS and APC
# need their reply introducer and a printable body: a bare `ESC P` is Alt+P, and
# `ESC _ G` can be Alt+_ and typing. A graphics reply always leads with an id.
_PROTOCOL = re.compile(
    rb"\x1b(?:\[(?:[?\d;>]*[Rc]|\?[\d;]*[unS]|\??[\d;]*\$y|[IO]|[\d;]*t)"
    rb"|\][^\x07\x1b]*(?:\x07|\x1b\\)"
    rb"|(?:P(?:[>!]\||[01][$+]r)|_G[iI]=)[^\x00-\x1f\x7f]*\x1b\\)"
)
_PARTIAL_REPORT = re.compile(
    rb"\x1b(?:\[[?\d;<>$]*|\][^\x07\x1b]*\x1b?"
    rb"|(?:P(?:[>!]\||[01][$+]r)|_G[iI]=)[^\x00-\x1f\x7f]*\x1b?"
    rb"|P(?:[>!]|[01][$+]?)?|_(?:G[iI]?)?)\Z"
)
# Held in case a reply follows, but already a whole keypress: Alt+P and Alt+_.
_ALT_KEYS = (b"\x1bP", b"\x1b_")
# Arrow and editing keys, and SGR mouse reports.
_NAVIGATION = re.compile(rb"\x1b\[(?:[0-9;]*[A-FH~]|<[\d;]*[Mm])")
_PASTE_BOUNDARY = re.compile(rb"(\x1b\[20[01]~)")


class Watch:
    """Advance at most one synthetic key per poll, after completion checks."""

    def __init__(
        self, start: float, interval: float | None, limit: float | None,
        wrap_delay: float | None, request: str, bootstrap: bool,
        secrets: tuple[str, ...] | None, injected: list[str],
    ) -> None:
        self.interval = interval or _NEVER
        self.limit = limit or _NEVER
        self.hard = start + self.limit
        delay = wrap_after(self.limit) if wrap_delay is None else wrap_delay
        self.wrap = start + delay
        self.wrapping = delay <= 0  # already in the initial prompt
        self.request = request
        self.bootstrap = bootstrap
        self.secrets = secrets
        self.injected = injected
        self.activity = start
        self.text = Text()
        self.draft = False
        self.in_paste = False
        self.protocol = b""
        self.code = ""
        self.paste = ""
        self.typed = False
        self.next_key = self.grace = self.retry = _NEVER
        self.reply: Reply | None = None
        self.denials = 0
        self.reported = False
        self.answered = ""
        self.status = ""

    def output(self, now: float, data: bytes) -> None:
        active = self.text.feed(data)
        reply = self.reply
        if reply and not reply.finished and now < self.grace:
            matched = reply.matched
            reply.feed(data)
            if reply.matched and not matched:
                self.answered = time.strftime("%H:%M")
                self.status = ""
                self.retry = self.grace = _NEVER
            if reply.denied and not self.reported:
                self.denials += 1
                self.reported = True
            if reply.matched and reply.finished:
                self.status = safe_status(reply.status, self.secrets)
        if active and not self.paste and self.grace == _NEVER:
            self.activity = now

    def human(self, now: float, data: bytes, notify: Callable[[str], None]) -> None:
        keys = _PROTOCOL.sub(b"", self.protocol + data)
        self.protocol = b""
        # A query reply can straddle reads. A lone Esc remains a human
        # cancellation. Keep only incomplete protocol prefixes.
        if partial := _PARTIAL_REPORT.search(keys, max(0, len(keys) - 512)):
            self.protocol, keys = partial[0], keys[:partial.start()]
        if not keys and self.protocol not in _ALT_KEYS:
            return
        self.activity = now
        if self.paste or self.retry != _NEVER:
            notify("operator input interrupted supervisor keys")
            self.draft |= self.typed
            self.paste = ""
            self.typed = False
            self.next_key = self.retry = _NEVER
        for part in _PASTE_BOUNDARY.split(keys):
            # Newlines inside a bracketed paste are text, never submission.
            if part == b"\x1b[200~":
                self.in_paste = True
                self.draft = True
            elif part == b"\x1b[201~":
                self.in_paste = False
            elif not self.in_paste:
                # Navigation keys and the mouse interrupt injection but do not
                # type a draft.
                for key in _NAVIGATION.sub(b"", part):
                    if key in (3, 13, 10, 21, 27):
                        self.draft = False
                    elif key >= 32 and key != 127:
                        self.draft = True

    def _reason(self, cause: str) -> str:
        text = f"{cause}, reported denials {self.denials}"
        if self.answered:
            text += f", last answer {self.answered}"
            if self.status:
                text += ' "' + self.status[:236 - len(text)] + '"'
        return text + ")"

    def tick(
        self, now: float, pending: bool, send: Callable[[bytes], None],
    ) -> str | None:
        if now >= self.hard:
            return self._reason(f"session limit reached ({self.limit:g}s")
        if not self.wrapping and now >= self.wrap:
            if self.typed:
                # Never paste a second request into an unsent first one.
                if not pending and now >= self.next_key:
                    self._submit(now, send)
                    return None
            elif not pending and not self.draft:
                self.wrapping = True
                self.grace = self.retry = _NEVER
                self.reply = None
                self._begin(now, self.request, send)
                return None
        if now >= self.grace:
            return self._reason(
                f"no answer to liveness check (quiet {self.interval:g}s, grace {GRACE:g}s"
            )
        if pending or self.draft:
            return None
        if self.paste:
            if now >= self.next_key:
                if self.typed:
                    self._submit(now, send)
                else:
                    send(self.paste.encode())
                    self.typed = True
                    self.next_key = now + PASTE_DELAY
        elif now >= self.retry:
            self.retry = _NEVER
            send(b"\r")
        elif (not self.wrapping and self.grace == _NEVER
              and now - self.activity >= self.interval
              and now + ESC_DELAY + PASTE_DELAY < self.wrap):
            self.code = "".join(random.SystemRandom().sample("ABCDEFGHJKLMNPQRSTUVWXYZ", 8))
            self.reply = None
            self._begin(now, challenge(self.code, self.bootstrap), send)
        return None

    def _begin(self, now: float, text: str, send: Callable[[bytes], None]) -> None:
        send(b"\x1b")
        self.paste = text
        self.next_key = now + ESC_DELAY

    def _submit(self, now: float, send: Callable[[bytes], None]) -> None:
        send(b"\r")
        self.injected.append(self.paste)
        self.paste = ""
        self.typed = False
        self.next_key = _NEVER
        if not self.wrapping:
            self.reply = Reply(self.code)
            self.reported = False
            self.grace = now + GRACE
            self.retry = now + RETRY
