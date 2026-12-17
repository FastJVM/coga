"""Tests for blackboard helpers."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from coga.blackboard import (
    blackboard_for_prompt,
    blackboard_size_warning,
    open_blockers,
    parse_blockers_text,
    read_blockers,
    render_blackboard,
    resolve_blockers_text,
    resolve_open_blockers_text,
    without_open_blockers,
    without_stock_placeholder,
)


@pytest.mark.parametrize("fence", ["```", "~~~", "````"])
def test_blocker_examples_are_inert_for_readers(tmp_path: Path, fence: str) -> None:
    text = (
        "## Blockers\n"
        "- [ ] [2026-09-18 12:00] [human:marc] id=live Real ask\n"
        f"{fence}markdown\n"
        "  resolved: [2026-09-18 13:00] [human:marc] Example answer\n"
        "## Superseded designs\n"
        "- [ ] [2026-09-18 12:00] [human:marc] id=example Example ask\n"
        "- [2026-09-18 12:00] [human:marc] Legacy example\n"
        f"{fence}\n"
        "- [X] [2026-09-18 12:00] [human:marc] id=done Answered ask\n"
        "  resolved: [2026-09-18 13:00] [human:marc] Real answer\n"
    )
    ticket = tmp_path / "ticket.md"
    ticket.write_text("---\ntitle: Work\n---\n<!-- coga:blackboard -->\n" + text, encoding="utf-8", newline="\n")
    before = ticket.read_bytes()

    blockers = parse_blockers_text(text)

    assert [b.id for b in blockers] == ["live", "done"]
    assert [b.resolved for b in blockers] == [False, True]
    assert [b.answer for b in blockers] == [None, "Real answer"]
    assert read_blockers(ticket) == blockers
    assert [b.id for b in open_blockers(ticket)] == ["live"]
    assert ticket.read_bytes() == before


def test_legacy_plain_line_blockers_are_plain_text() -> None:
    """The removed `- [ts] [actor] reason` format is plain text, not an ask."""
    text = (
        "## Blockers\n"
        "- [ ] [2026-09-18 12:00] [human:marc] id=live Real ask\n"
        "- [2026-09-18 12:00] [human:marc] Legacy open ask\n"
    )

    blocker, = parse_blockers_text(text)

    assert (blocker.id, blocker.resolved, blocker.answer) == ("live", False, None)
    resolved = resolve_blockers_text(text, "system", {blocker: "Answered"})
    assert resolved.count("  resolved: ") == 1
    assert parse_blockers_text("## Blockers\n- [2026-09-18 12:00] [human:marc] Legacy\n") == []
    assert "- [2026-09-18 12:00] [human:marc] Legacy open ask\n" in resolved
    assert resolve_open_blockers_text(text, "system", "All").count("id=legacy") == 0


@pytest.mark.parametrize("example", [
    "```\n{answer}```\n",
    "~~~\n{answer}~~~\n",
    "## Superseded designs\n{answer}## Notes\n",
])
def test_blocker_resolution_examples_cannot_resolve_a_live_ask(example: str) -> None:
    text = (
        "- [ ] [2026-09-18 12:00] [human:marc] id=live Real ask\n"
        + example.format(
            answer="  resolved: [2026-09-18 13:00] [human:marc] Example answer\n"
        )
    )

    blocker, = parse_blockers_text(text)

    assert blocker.id == "live"
    assert not blocker.resolved
    assert blocker.answer is None


@pytest.mark.parametrize("ending", ["", "\n"])
def test_resolve_blockers_targets_records_and_preserves_inert_text(ending: str) -> None:
    ask = "- [ ] [2026-09-18 12:00] [claude] id=same {reason}\n"
    legacy = "- [2026-09-18 12:00] [claude] Legacy dependency\n"  # plain text
    example = "```markdown\n" + ask.format(reason="Finished dependency") + legacy + "```\n"
    archive = "## Superseded designs\n" + ask.format(reason="Finished dependency") + legacy
    answered = (
        "- [x] [2026-09-18 12:00] [claude] id=answered Old ask\n"
        "  resolved: [2026-09-18 13:00] [human:marc] Prior answer\n"
    )
    text = (
        ask.format(reason="Finished dependency")
        + ask.format(reason="Unfinished dependency")
        + example + archive + "## Blockers\n" + legacy + answered
        + "## Superseded designs\nArchived tail" + ending
    )
    finished, unfinished, already_answered = parse_blockers_text(text)

    resolved = resolve_blockers_text(text, "system", {finished: "Finished A"})

    blockers = parse_blockers_text(resolved)
    assert [b.resolved for b in blockers] == [True, False, True]
    assert [b.answer for b in blockers] == ["Finished A", None, "Prior answer"]
    assert blockers[1] == unfinished
    assert blockers[2] == already_answered
    assert "## Blockers\n" + legacy + answered in resolved
    assert example in resolved
    assert archive in resolved
    assert answered in resolved
    assert resolved.endswith("Archived tail" + ending)
    assert resolve_blockers_text(resolved, "system", {finished: "New answer"}) == resolved


def test_blockers_archive_boundaries_and_duplicate_sections() -> None:
    ask = "- [ ] [2026-09-18 12:00] [human:marc] id={id} Ask\n"
    text = (
        ask.format(id="before")
        + "## Superseded designs \t\n"
        + ask.format(id="archived")
        + "### Old details\n---\nSetext title\n===\n"
        + ask.format(id="still-archived")
        + "~~~markdown\n## Blockers\n~~~\n"
        + ask.format(id="after-example")
        + "# Current handoff\n"
        + ask.format(id="middle")
        + "## Superseded designs\n"
        + ask.format(id="second-archive")
        + "   ## Blockers ##\n"
        + ask.format(id="after")
    )

    assert [b.id for b in parse_blockers_text(text)] == ["before", "middle", "after"]


@pytest.mark.parametrize("heading", [
    "## Superseded designs (notes)", "## superseded designs",
    "## Superseded designs ##", " ## Superseded designs", "### Superseded designs",
])
def test_blockers_archive_requires_an_exact_heading(heading: str) -> None:
    text = heading + "\n- [ ] [2026-09-18 12:00] [human:marc] id=live Real ask\n"

    assert [b.id for b in parse_blockers_text(text)] == ["live"]


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_blockers_unclosed_fences_preserve_archive_projection(
    tmp_path: Path, fence: str,
) -> None:
    ask = "- [ ] [2026-09-18 12:00] [human:marc] id=live Real ask\n"
    # The shared line reader treats an unmatched opener as ordinary text.
    live = f"{fence}markdown\n## Superseded designs\n" + ask
    assert [b.id for b in parse_blockers_text(live)] == ["live"]
    assert blackboard_for_prompt(live, tmp_path / "ticket.md") == live
    # Archive projection keeps its existing fence-to-EOF rule: a heading in
    # an unmatched archived example cannot bring the rest back into live state.
    archived = f"## Superseded designs\n{fence}markdown\n## Blockers\n" + ask
    assert parse_blockers_text(archived) == []
    assert "Real ask" not in blackboard_for_prompt(archived, tmp_path / "ticket.md")


def test_superseded_designs_archive_ends_only_at_atx_headings(tmp_path: Path) -> None:
    # `coga/blackboard` narrows the boundary to ATX `#`/`##` lines: a Setext
    # underline is not a boundary because `---` is also the blackboard's
    # section separator and would split the archive at every separator.
    text = dedent(
        """        ## Notes
        Live notes.

        ## Superseded designs
        ### 2026-09-18 — Old plan
        Old plan text.
        ---
        Still archived after the separator.
        Current handoff
        ---------------
        Still archived: a Setext underline is not a boundary.

        ## Verification
        Live again.
        """
    )
    projected = blackboard_for_prompt(text, tmp_path / "ticket.md")
    assert "Live notes." in projected
    assert "Live again." in projected
    assert "Old plan text." not in projected
    assert "Still archived after the separator." not in projected
    assert "Still archived: a Setext underline is not a boundary." not in projected


def test_blackboard_size_warning_measures_live_prompt_content(tmp_path: Path) -> None:
    ticket = tmp_path / "ticket.md"
    ticket.write_text(
        "---\ntitle: Work\n---\n\n## Description\nCurrent work.\n\n"
        "<!-- coga:blackboard -->\n\n## Superseded designs\n"
        + "Old design. " * 4000,
        encoding="utf-8", newline="\n",
    )
    before = ticket.read_bytes()

    assert blackboard_size_warning(ticket) is None
    assert ticket.read_bytes() == before

    ticket.write_bytes(before + b"\n## Notes\n" + b"Live notes. " * 4000)
    assert blackboard_size_warning(ticket) is not None


_POINTER = "- Open asks are listed above."


def test_without_open_blockers_follows_the_parsers_final_state() -> None:
    """Exactly the entries the parser reports open are replaced, once."""
    text = dedent(
        """\
        ## Blockers

        - [ ] [2026-09-18 12:00] [agent:claude] id=a First open ask
        - [x] [2026-09-18 12:01] [agent:claude] id=b Answered ask
          resolved: [2026-09-18 13:00] [human:marc] Yes.
        - [ ] [2026-09-18 12:02] [agent:claude] id=c Unchecked but answered

        Interleaved prose.

        ```text
        fenced line
        ```
          resolved: [2026-09-18 14:00] [human:marc] Answered later.
        - [2026-09-18 12:03] [agent:claude] Legacy open ask
        ```text
        - [ ] [2026-09-18 12:04] [agent:claude] id=d Fenced example
        ```
        - [ ] [2026-09-18 12:05] [agent:claude] id=e Second open ask
        """
    )

    projected = without_open_blockers(text, _POINTER)

    assert [b.reason for b in parse_blockers_text(text) if not b.resolved] == [
        "First open ask", "Second open ask",
    ]
    for gone in ("First open ask", "Second open ask"):
        assert gone not in projected
    for kept in (
        "id=b Answered ask",
        "resolved: [2026-09-18 13:00] [human:marc] Yes.",
        "id=c Unchecked but answered",
        "resolved: [2026-09-18 14:00] [human:marc] Answered later.",
        "Interleaved prose.",
        "Legacy open ask",
        "id=d Fenced example",
    ):
        assert kept in projected
    assert projected.count(_POINTER) == 1
    assert projected.startswith("## Blockers\n\n" + _POINTER + "\n- [x]")
    assert [b for b in parse_blockers_text(projected) if not b.resolved] == []


def test_without_open_blockers_leaves_text_without_open_asks() -> None:
    text = (
        "- [x] [2026-09-18 12:01] [agent:claude] id=b Answered ask\n"
        "  resolved: [2026-09-18 13:00] [human:marc] Yes.\n"
    )
    assert without_open_blockers(text, _POINTER) == text


def test_without_stock_placeholder_removes_standalone_packaged_stub() -> None:
    stub = render_blackboard("Work").strip()

    assert without_stock_placeholder(stub + "\n") == ""
    after_dev = f"## Dev\n\nbranch: feature\n\n\n{stub}\n\n## Notes\n\nLive.\n"
    assert without_stock_placeholder(after_dev) == (
        "## Dev\n\nbranch: feature\n\n\n## Notes\n\nLive.\n"
    )
    # Quoted inside prose, a fence, or glued to another line, it stays.
    for kept in (
        f"Notes: {stub}\n",
        f"```text\n{stub}\n```\n",
        f"Lead-in line.\n{stub}\n",
    ):
        assert without_stock_placeholder(kept) == kept


def test_dev_fields_round_trip_preserves_unknown_lines_and_examples() -> None:
    from coga.blackboard import read_dev_fields, set_dev_fields

    region = (
        "\n## Dev\n\nbranch: `coga/one`\ncustom: keep me\n"
        "```md\npr: https://example.com/team/repo/pull/1\n```\n"
        "\n## Notes\n\nremote: example\n"
    )
    assert read_dev_fields(region) == {"branch": "coga/one"}
    updated = set_dev_fields(region, remote="origin", pr="https://example.com/team/repo/pull/2")
    assert read_dev_fields(updated) == {
        "branch": "coga/one",
        "remote": "origin",
        "pr": "https://example.com/team/repo/pull/2",
    }
    assert "custom: keep me" in updated
    assert "```md\npr: https://example.com/team/repo/pull/1\n```" in updated
    assert updated.endswith("\n## Notes\n\nremote: example\n")
