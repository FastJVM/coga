from __future__ import annotations

import pytest

from coga.repl_checks import Reply, Watch, challenge, safe_status


def watch(limit: float | None = None, wrap: float | None = None) -> Watch:
    return Watch(0, 10, limit, wrap, "wrap up", False, (), [])


def test_fresh_fragmented_replies_and_denial_count(monkeypatch: pytest.MonkeyPatch) -> None:
    codes = iter(["MDYRVHNT", "BJVWRATD", "RXKADSGP"])
    monkeypatch.setattr("random.SystemRandom.sample", lambda *_: next(codes))
    keys = []
    w = watch()
    for t in (10, 13):
        w.tick(t, False, keys.append)
    w.output(14, b"TNHVRYDM early.")
    w.tick(14.5, False, keys.append)
    for text in (keys[1], b'"MDYRVHNT"', b"TNHVXRYDM", b"tnhvrydm"):
        w.output(15, text)
        assert not w.answered
    w.output(16, b"TNH\x1b[0mV\r\nRYDM")
    assert w.answered and not w.status
    w.output(17, b" waiting on the background sleep to finish before touching DONE.")
    assert w.status.endswith("DONE")
    w.tick(26, False, keys.append)
    assert len(keys) == 3
    for t in (27, 30, 31.5):
        w.tick(t, False, keys.append)
    w.output(32, b"TNHVRYDM previous answer.")
    assert w.grace == 151.5
    raw = "\x1b[22;1H• DTAR\x1b[40;18Hesc to interrupt\x1b[22;7HWVJB\x1b[22;12HDENIED waiting."
    for byte in raw.encode() * 2:
        w.output(33, bytes([byte]))
    assert w.status == "DENIED waiting" and w.denials == 1
    for t in (43, 46, 47.5, 55.5, 70):
        w.tick(t, False, keys.append)
    assert len(keys) == 10 and keys.count(b"\r") == 4
    assert len(w.injected) == 3 and "TNHVRYDM" not in w.injected[0]
    w.output(167, b"redrawing forever")
    reason = w.tick(167.5, True, keys.append)
    assert "quiet 10s, grace 120s, reported denials 1, last answer" in reason
    assert "DENIED waiting" in reason


@pytest.mark.parametrize("erase", [b"\x1b[2K", b"\x1b[2J", b"\x1b[22;3HX"])
def test_erased_or_overwritten_row_is_not_a_reply(erase: bytes) -> None:
    reply = Reply("BJVWRATD")
    reply.feed(b"\x1b[22;1HDTAR" + erase + b"\x1b[40;1Hbusy\x1b[22;5HWVJB")
    assert not reply.matched


@pytest.mark.parametrize("stage", [0, 1, 2, 3])
def test_pending_suppresses_each_key_without_starting_grace(stage: int) -> None:
    w = watch()
    keys = []
    for t in (10, 13, 14.5)[:stage]:
        w.tick(t, False, keys.append)
    assert w.tick(100, True, keys.append) is None
    assert len(keys) == stage
    if stage == 3:
        assert "no answer" in w.tick(134.5, True, keys.append)
    else:
        assert w.tick(1000, True, keys.append) is None
        w.tick(1001, False, keys.append)
        assert len(keys) == stage + 1


def test_pending_paste_submits_before_wrap() -> None:
    w = watch(40)
    keys = []
    for t in (10, 13):
        w.tick(t, False, keys.append)
    w.tick(21, True, keys.append)
    for t in (22, 23, 26, 27.5, 39):
        w.tick(t, False, keys.append)
    assert keys[2:] == [b"\r", b"\x1b", b"wrap up", b"\r"]
    assert "session limit reached" in w.tick(40, True, keys.append)


@pytest.mark.parametrize("stage", [1, 2, 3])
def test_operator_interrupts_without_submitting_draft(stage: int) -> None:
    w = watch(100)
    keys, notices = [], []
    for t in (10, 13, 14.5)[:stage]:
        w.tick(t, False, keys.append)
    w.human(15, b"\x1b[40;12R\x1b[?1;2c", notices.append)
    assert not notices
    w.human(16, b"edit", notices.append)
    w.tick(60, False, keys.append)
    assert len(keys) == stage and len(notices) == 1
    w.human(61, b"\x03", notices.append)
    w.tick(62, False, keys.append)
    assert keys[stage:] == [b"\x1b"]
    assert w.tick(100, True, keys.append)


def test_short_limit_overlap_and_late_start() -> None:
    keys = []
    w = watch(8)
    for t in (4, 7):
        w.tick(t, False, keys.append)
    assert w.tick(8, False, keys.append) and keys == [b"\x1b", b"wrap up"]
    w = watch(28)
    w.tick(10, False, keys.append)
    assert len(keys) == 2
    w = watch(120, -1)
    w.tick(100, False, keys.append)
    assert w.tick(120, False, keys.append) and len(keys) == 2


def test_safe_reason_and_ambiguous_status() -> None:
    assert not safe_status("working", ())
    assert not safe_status("unknown.", None)
    assert not safe_status("token abcd.", ("abcd.efgh",))
    text = " @here <@U1>\r\n- [ ] forged *ask* ALPHA\r\r\nBRAVO."
    result = safe_status(text, ("ALPHA\nBRAVO",))
    assert not set("@<>[]*\r\n") & set(result)
    assert "ALPHA" not in result and "BRAVO" not in result
    w = watch(3600)
    w.answered = "14:02"
    w.status = safe_status("a" * 174 + "ALPHA\x1b[0mBRAVO" + "b" * 180 + ".", ("ALPHABRAVO",))
    reason = w.tick(3600, False, pytest.fail)
    assert len(reason) <= 240 and "ALPH" not in reason
    assert "bump" not in challenge("ABCDEFGH", True)


def test_claude_background_wait_with_column_moves() -> None:
    # Live Claude Code 2.1.356, 120 x 40 PTY.
    reply = Reply("VCXLJHEQ")
    reply.feed(
        b"\x1b[38;3H\x1b[H\r\x1b[2C\x1b[26BQEHJLXCV\x1b[12Gwaiting"
        b"\x1b[20Gfor\x1b[24Gthe\x1b[28Gbackground\x1b[39Gsleep\x1b[45Gto"
        b"\x1b[48Gfinish\x1b[55Gbefore\x1b[62Gtouching\x1b[71GDONE."
    )
    assert reply.matched
    assert reply.status.strip() == "waiting for the background sleep to finish before touching DONE."
    assert "background" not in safe_status(reply.status, ("background sleep",))


def test_protocol_fragments_and_navigation_leave_no_draft() -> None:
    w = watch()
    keys = []
    w.human(9, b"\x1b[40;", pytest.fail)
    w.human(9, b"2R", pytest.fail)
    w.tick(10, False, keys.append)
    assert keys == [b"\x1b"]
    w.human(11, b"\x1b[A", lambda _: None)
    assert not w.draft


@pytest.mark.parametrize("reply", [
    b"\x1bP>|tmux 3.4\x1b\\",  # version, which OpenCode asks for at startup
    b"\x1bP1+r544e=787465726d\x1b\\",  # terminfo capability
    b"\x1bP1$r0m\x1b\\",  # setting
    b"\x1bP!|00000000\x1b\\",  # device id
    b"\x1b_Gi=1;OK\x1b\\",  # graphics support
    b"\x1b[?2026;2$y",  # mode
    b"\x1b[?997;1n",  # colour scheme
])
def test_terminal_replies_are_not_a_draft_however_they_are_split(reply: bytes) -> None:
    # A read ending in a bare Esc stays a human cancellation, so start after it.
    for cut in range(2, len(reply) + 1):
        w = watch()
        keys = []
        for chunk in (reply[:cut], reply[cut:]):
            if chunk:
                w.human(9, chunk, pytest.fail)
        assert not w.draft
        # A read ending at the introducer is also Alt+P or Alt+_, so it is activity.
        alt = reply[:cut] in (b"\x1bP", b"\x1b_")
        assert w.activity == (9 if alt else 0)
        w.tick(19 if alt else 10, False, keys.append)
        assert keys == [b"\x1b"]


def test_mouse_movement_is_activity_but_not_a_draft() -> None:
    w = watch()
    w.human(5, b"\x1b[<35;10;5M\x1b[<0;10;5m", pytest.fail)
    assert w.activity == 5 and not w.draft


@pytest.mark.parametrize("text", [b"Go fix the bug", b"Gi=1 is wrong\r\nnext"])
def test_alt_underscore_then_typing_is_not_a_graphics_reply(text: bytes) -> None:
    w = watch()
    w.human(5, b"\x1b_", pytest.fail)
    for i, key in enumerate(text):
        w.human(6 + i, bytes([key]), pytest.fail)
    assert w.draft and w.activity == 5 + len(text)
    w.human(50, b"\x03", pytest.fail)
    assert not w.draft and w.activity == 50


@pytest.mark.parametrize("key", [b"\x1bP", b"\x1b_"])
@pytest.mark.parametrize("stage", [1, 2, 3])
def test_lone_alt_key_interrupts_injection(key: bytes, stage: int) -> None:
    w = watch()
    keys, notices = [], []
    for t in (10, 13, 14.5)[:stage]:
        w.tick(t, False, keys.append)
    w.human(15, key, notices.append)
    assert w.activity == 15 and len(notices) == 1
    for t in (16, 18, 23):
        w.tick(t, False, keys.append)
    assert len(keys) == stage


def test_alt_p_then_typing_is_still_a_draft() -> None:
    w = watch()
    w.human(5, b"\x1bP", pytest.fail)
    w.human(6, b"lan", pytest.fail)
    assert w.draft and w.activity == 6


@pytest.mark.parametrize(("raw", "secret"), [
    ("checking ALPHA BRAVO.", "ALPHA\nBRAVO.CHARLIE"),
    ("checking ALPHA\r\nBRAVO.", "ALPHABRAVO.CHARLIE"),
])
def test_period_inside_reflowed_secret_suppresses_status(raw: str, secret: str) -> None:
    assert not safe_status(raw, (secret,))


def test_incomplete_reply_cannot_capture_a_later_line() -> None:
    reply = Reply("BJVWRATD")
    reply.feed(b"DTARWVJB checking\r\n")
    reply.feed(b"Unrelated tool output.")
    assert reply.matched and reply.finished and not reply.status


def test_dropping_incomplete_status_keeps_one_reported_denial() -> None:
    w = watch()
    keys = []
    for t in (10, 13, 14.5):
        w.tick(t, False, keys.append)
    answer = w.code[::-1].encode() + b" DENIED waiting\r\n"
    w.output(15, answer * 2)
    assert w.answered and w.denials == 1 and not w.status


@pytest.mark.parametrize("move", [b"\x1b[1G", b"\x1b[G", b"\x1b[22H"])
def test_repainting_prefix_in_place_cannot_complete_code(move: bytes) -> None:
    reply = Reply("BJVWRATD")
    reply.feed(b"\x1b[22;1HDTAR" + move + b"WVJB")
    assert not reply.matched


@pytest.mark.parametrize(("erase", "matches"), [
    (b"\x1b[23;1H\x1b[J", True),
    (b"\x1b[21;1H\x1b[1J", True),
    (b"\x1b[21;1H\x1b[J", False),
    (b"\x1b[23;1H\x1b[1J", False),
])
def test_display_erase_only_invalidates_affected_rows(erase: bytes, matches: bool) -> None:
    reply = Reply("BJVWRATD")
    reply.feed(b"\x1b[22;1HDTAR" + erase + b"\x1b[22;5HWVJB")
    assert reply.matched == matches


@pytest.mark.parametrize("chunks", [
    [b"\x1b[200~draft\n\x1b[201~"],
    [b"\x1b[200~draft", b"\r", b"\x1b[20", b"1~"],
    [b"\x1b]11;rgb:1/2/3\x1b\\draft\x1b]10;rgb:4/5/6\x1b\\"],
])
def test_pasted_or_interleaved_draft_defers_wrap(chunks: list[bytes]) -> None:
    w = watch(100)
    keys = []
    for chunk in chunks:
        w.human(5, chunk, pytest.fail)
    w.tick(50, False, keys.append)
    assert not keys
    w.human(51, b"\r", pytest.fail)
    w.tick(52, False, keys.append)
    assert keys == [b"\x1b"]


def test_split_colour_report_does_not_interrupt_or_clear_draft() -> None:
    w = watch()
    w.human(1, b"draft", pytest.fail)
    w.human(2, b"\x1b]11;rgb:1/2/3\x1b", pytest.fail)
    w.human(3, b"\\", pytest.fail)
    assert w.draft and w.activity == 1


@pytest.mark.parametrize("introducer", [b"]", b"P", b"X", b"^", b"_"])
def test_fragmented_control_string_payload_is_never_a_reply(introducer: bytes) -> None:
    reply = Reply("BJVWRATD")
    for byte in b"\x1b" + introducer + b"DTARWVJB hidden.\x1b\\":
        reply.feed(bytes([byte]))
    assert not reply.matched
    reply.feed(b"DTARWVJB visible.")
    assert reply.matched and reply.status == " visible."


# Live OpenCode 1.18.9, 40 x 120 PTY: the spinner beside a permission question,
# and the bar it adds while a command runs.
SPINNER = (
    "\x1b[?2026h\x1b[?25l\x1b[9;6H\x1b[38;2;245;167;66m\x1b[48;2;10;10;10m⠦"
    "\x1b[0m\x1b[0m\x1b[39;4H\x1b[38;2;92;156;245m■⬝⬝\x1b[0m\x1b[?2026l"
).encode()


@pytest.mark.parametrize("size", [1, 7, 4096])
def test_symbol_only_animation_is_quiet(size: int) -> None:
    w = watch()
    keys = []
    stream = SPINNER * 9
    for i in range(0, len(stream), size):
        w.output(9 * i / len(stream), stream[i:i + size])
    assert w.activity == 0
    w.tick(10, False, keys.append)
    assert keys == [b"\x1b"]


@pytest.mark.parametrize("text", ["7", "Finagling…", "作業中"])
def test_text_behind_a_spinner_is_activity(text: str) -> None:
    w = watch()
    for byte in SPINNER + text.encode() + SPINNER:
        w.output(9, bytes([byte]))
    assert w.activity == 9
    assert w.tick(18, False, pytest.fail) is None


def test_title_animation_is_quiet_and_unreadable_escape_is_activity() -> None:
    w = watch()
    w.output(5, b"\x1b]0;busy 12")
    w.output(6, b"s\x07")
    assert w.activity == 0
    w.output(7, b"\x1b]0;" + b"x" * 4097)
    assert w.activity == 7
