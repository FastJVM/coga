"""Blackboard region helpers — render the default template and edit sections.

The blackboard is the region of a task's `ticket.md` below the
`<!-- coga:blackboard -->` fence (see `coga.taskfile`). These helpers operate
on that region only: they read it with `read_blackboard`, manipulate the
section text, and write it back with `replace_blackboard`, so the frontmatter
and body above the fence are never touched.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from coga.atomicio import atomic_write_text
from coga.config import Config
from coga.paths import read_packaged_resource
from coga.taskfile import (
    TaskFileError,
    body_sections,
    fence_count,
    markdown_lines,
    read_blackboard,
    replace_blackboard,
)


BLACKBOARD_WARN_BYTES = 32 * 1024
PRODUCTION_NOTES_HEADING = "Production notes"
PRELAUNCH_AUTHORING_HEADINGS = (
    "Evaluator review",
    "Ticket authoring notes",
    "Proposals",
)
PRELAUNCH_SYNTHESIS_TEXT_CHARS = 600
BLOCKER_TS_FORMAT = "%Y-%m-%d %H:%M"


def update_blackboard(
    ticket_path: Path, transform: Callable[[str], str | None],
) -> bytes | None:
    """Transform and write the current blackboard as one local file change."""
    replacement = transform(read_blackboard(ticket_path))
    if replacement is None:
        return None
    return replace_blackboard(ticket_path, replacement)


def append_blackboard_report(
    cfg: Config,
    ticket_path: Path,
    report: str,
) -> bytes:
    """Append a report without crossing child release.

    Current task environments point at the fenced ``ticket.md`` itself. The
    fence-less branch preserves the older standalone report-file contract for
    callers/tests that still supply a path such as ``blackboard.md``.
    """
    if not ticket_path.parent.is_dir():
        raise RuntimeError(
            f"Blackboard parent does not exist: {ticket_path.parent}"
        )

    def append(region: str, *, newline: str) -> str:
        normalized_report = (
            report.replace("\r\n", "\n")
            .replace("\r", "\n")
            .replace("\n", newline)
        )
        if not region or region.endswith(newline * 2):
            separator = ""
        elif region.endswith(newline):
            separator = newline
        else:
            separator = newline * 2
        return region + separator + normalized_report

    raw = ticket_path.read_bytes()
    text = raw.decode("utf-8")
    newline = "\r\n" if b"\r\n" in raw else "\n"
    if fence_count(text):
        region = read_blackboard(ticket_path)
        return replace_blackboard(ticket_path, append(region, newline=newline))

    rendered = append(text, newline=newline)
    atomic_write_text(ticket_path, rendered)
    return rendered.encode("utf-8")


def render_blackboard(task_title: str) -> str:
    """Render the packaged blackboard template with task metadata filled in."""
    template = read_packaged_resource("blackboard.md")
    return template.replace("{task_title}", task_title)


_SECTION_RE = re.compile(r"^(## .+?)$", re.MULTILINE)
_CODE_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_TOP_LEVEL_HEADING_RE = re.compile(r"^ {0,3}#{1,2}(?:[ \t]+|$)")


DEV_HEADING = "Dev"
DEV_FIELDS = frozenset({"branch", "base", "remote", "reviewed", "pr"})
_FIELD_LINE = re.compile(
    r"(?P<prefix>[ \t]*(?:- +)?)(?P<key>[a-z][a-z_]*):[ \t]*(?P<value>[^\r\n]*)"
)
_PR_URL = re.compile(r"https?://[^/\s]+/[^/\s]+/[^/\s]+/pull/[0-9]+(?:[/?#][^\s]*)?")


def read_section_fields(
    region: str, heading: str, keys: frozenset[str],
    normalize: Callable[[str, str], str | None] | None = None,
) -> dict[str, str]:
    """Read the first usable `key: value` line for each of `keys` in a section.

    Only the first `## <heading>` section counts, fenced code is skipped, a
    backquoted value is unwrapped, and an empty or `(`-prefixed placeholder
    value is ignored. `normalize(key, value)` may rewrite a value or return
    None to skip that line, so a later line for the same key can count.
    Shared by `## Dev` (Git record) and `## Recurring` (a template's serviced
    period).
    """
    section = next((s for s in body_sections(region) if s.heading == heading), None)
    if section is None:
        return {}
    fields: dict[str, str] = {}
    for line, fenced in markdown_lines(region[section.content_start:section.end]):
        match = None if fenced else _FIELD_LINE.fullmatch(line.rstrip("\r\n"))
        if match is None or match["key"] not in keys:
            continue
        value = match["value"].strip()
        if value.startswith("`") and "`" in value[1:]:
            value = value[1:].partition("`")[0]
        if not value or value.startswith("("):
            continue
        if normalize is not None:
            normalized = normalize(match["key"], value)
            if normalized is None:
                continue
            value = normalized
        fields.setdefault(match["key"], value)
    return fields


def has_section(region: str, heading: str) -> bool:
    """Whether the blackboard region holds a `## <heading>` section."""
    return any(s.heading == heading for s in body_sections(region))


def set_section_fields(
    region: str, heading: str, keys: frozenset[str], **fields: str,
) -> str:
    """Set only the supplied fields of `## <heading>`, preserving other lines.

    A missing section is inserted before the region's first heading, or
    appended when it has none, so unheaded leading lines never fall inside
    it. Each key must be one of `keys`; values are single non-empty lines.
    """
    for key, value in fields.items():
        if key not in keys or not value.strip() or "\n" in value or "\r" in value:
            raise ValueError(f"Invalid {heading} field: {key!r}")
    if not fields:
        return region

    newline = "\r\n" if "\r\n" in region else "\n"
    sections = body_sections(region)
    section = next((s for s in sections if s.heading == heading), None)
    if section is None:
        entries = "".join(f"{key}: {value}{newline}" for key, value in fields.items())
        block = f"## {heading}{newline}{newline}{entries}"
        at = sections[0].start if sections else len(region)
        before, after = region[:at], region[at:]
        if not before.strip():
            before = newline
        elif not before.endswith(newline + newline):
            before = before.rstrip("\r\n") + newline + newline
        return before + block + (newline + after if after else "")
    rewritten: list[str] = []
    written: set[str] = set()
    for line, fenced in markdown_lines(region[section.content_start:section.end]):
        content = line.rstrip("\r\n")
        match = None if fenced else _FIELD_LINE.fullmatch(content)
        if match is None or match["key"] not in fields:
            rewritten.append(line)
            continue
        key = match["key"]
        if key not in written:
            rewritten.append(f"{match['prefix']}{key}: {fields[key]}{line[len(content):]}")
            written.add(key)
    missing = [f"{key}: {value}{newline}" for key, value in fields.items() if key not in written]
    header = region[:section.content_start]
    if missing:
        if not header.endswith(newline):
            header += newline
        index = 1 if rewritten and not rewritten[0].strip() else 0
        rewritten[index:index] = missing
    return header + "".join(rewritten) + region[section.end:]


def read_dev_fields(region: str) -> dict[str, str]:
    """Read the first usable value for each field in the live Dev section."""
    return read_section_fields(region, DEV_HEADING, DEV_FIELDS, _normalize_dev_field)


def _normalize_dev_field(key: str, value: str) -> str | None:
    if key != "pr":
        return value
    value = value.split()[0]
    return value if _PR_URL.fullmatch(value) else None


def set_dev_fields(region: str, **fields: str) -> str:
    """Set only the supplied fields, preserving unrelated lines."""
    return set_section_fields(region, DEV_HEADING, DEV_FIELDS, **fields)


def _without_superseded_designs(text: str, *, keep_lines: bool = False) -> str:
    """Omit exact archive sections, preserving all other text verbatim.

    Only an unindented, case-sensitive ``## Superseded designs`` line
    (with optional trailing whitespace) starts an archive. It runs through
    the next ATX level-1/2 heading (``#``/``##``) or EOF; deeper headings
    belong to the archive. Setext underlines are deliberately not boundaries:
    blackboards use ``---`` as a section separator, which CommonMark would
    otherwise read as a level-2 underline for the line above it.
    Backtick/tilde fenced examples never start or end a section.
    `keep_lines` replaces archived lines with blanks so a targeted writer can
    map the live projection back onto the original text.
    """
    live: list[str] = []
    archived = False
    fence_marker = ""
    for line in text.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        fence = _CODE_FENCE_RE.match(content)
        if fence_marker:
            if (
                fence
                and fence.group(1)[0] == fence_marker[0]
                and len(fence.group(1)) >= len(fence_marker)
                and not fence.group(2).strip(" \t")
            ):
                fence_marker = ""
        elif fence and (fence.group(1)[0] == "~" or "`" not in fence.group(2)):
            fence_marker = fence.group(1)
        elif _TOP_LEVEL_HEADING_RE.match(content):
            archived = content.rstrip(" \t") == "## Superseded designs"
        if not archived:
            live.append(line)
        elif keep_lines:
            live.append("\n")
    return "".join(live)


def blackboard_for_prompt(text: str, ticket_path: Path) -> str:
    """Project live state plus one archive pointer without changing the ticket."""
    live = _without_superseded_designs(text)
    if live == text:
        return text
    return (
        f"> Superseded design history omitted from this prompt; read `{ticket_path}` "
        "under `## Superseded designs` if needed.\n\n"
        + live
    )


def append_to_section_text(text: str, heading: str, entry: str) -> str:
    """Return `text` with `entry` appended to the `## <heading>` section.

    Pure text transform on the blackboard region. If the section isn't found, a
    new section is appended at the end.
    """
    entry = entry.rstrip() + "\n"
    target = f"## {heading}"

    matches = list(_SECTION_RE.finditer(text))
    for i, m in enumerate(matches):
        if m.group(1).strip() == target:
            # End of this section = start of next section, or EOF.
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            # Trim trailing "---" separator between sections so the entry sits inside the section.
            body_until_end = text[:end]
            trimmed = body_until_end.rstrip()
            separator_start = trimmed.rfind("---")
            if separator_start > m.end() and trimmed[separator_start:].strip() == "---":
                insertion = trimmed[:separator_start].rstrip() + "\n\n" + entry + "\n"
                return insertion + "\n---\n\n" + text[end:]
            return trimmed + "\n\n" + entry + text[end:]

    # Section not found — append a new one.
    tail = "" if text.endswith("\n") else "\n"
    return text + f"{tail}\n---\n\n## {heading}\n\n{entry}"


def _normalize_section_heading(heading: str) -> str:
    stripped = heading.strip()
    if stripped.startswith("## "):
        return stripped
    return f"## {stripped}"


def _has_section(text: str, heading: str) -> bool:
    target = _normalize_section_heading(heading)
    return any(
        match.group(1).strip() == target for match in _SECTION_RE.finditer(text)
    )


def _section_headings(text: str) -> list[str]:
    headings: list[str] = []
    for match in _SECTION_RE.finditer(text):
        headings.append(match.group(1).removeprefix("## ").strip())
    return headings


def _stock_placeholder() -> str:
    """The stripped packaged blackboard stub."""
    return read_packaged_resource("blackboard.md").strip()


def _is_stock_blackboard(text: str) -> bool:
    """Whether a blackboard region is empty or the untouched packaged stub."""
    return text.strip() in {"", _stock_placeholder()}


def without_stock_placeholder(text: str) -> str:
    """Drop the packaged blackboard stub wherever it stands as a block.

    A prompt projection, never a write. A match must be whole lines outside
    code fences, with a blank line or the region edge on both sides, so the
    placeholder is removed even after a launch-inserted `## Dev` section,
    while prose that merely quotes it stays. One blank line after a removed
    block goes with it.
    """
    needle = [line.rstrip() for line in _stock_placeholder().splitlines()]
    if not needle:
        return text
    lines = text.splitlines(keepends=True)
    while True:
        flagged = list(markdown_lines("".join(lines)))
        start = _standalone_block(flagged, needle)
        if start is None:
            break
        end = start + len(needle)
        if end < len(lines) and not lines[end].strip():
            end += 1
        del lines[start:end]
    return "".join(lines)


def _standalone_block(
    flagged: list[tuple[str, bool]], needle: list[str]
) -> int | None:
    size = len(needle)
    for start in range(len(flagged) - size + 1):
        window = flagged[start:start + size]
        if any(fenced for _, fenced in window):
            continue
        if [line.rstrip() for line, _ in window] != needle:
            continue
        before_ok = start == 0 or not flagged[start - 1][0].strip()
        after = start + size
        after_ok = after == len(flagged) or not flagged[after][0].strip()
        if before_ok and after_ok:
            return start
    return None


def _is_prelaunch_authoring_heading(heading: str) -> bool:
    normalized = " ".join(heading.split()).casefold()
    for marker in PRELAUNCH_AUTHORING_HEADINGS:
        marker_normalized = marker.casefold()
        if normalized == marker_normalized:
            return True
        suffix = normalized.removeprefix(marker_normalized)
        if suffix != normalized and suffix and not suffix[0].isalnum():
            return True
    return False


def prelaunch_blackboard_synthesis_reason_text(text: str) -> str | None:
    """Return why a draft blackboard must be synthesized before launch.

    A draft ticket's stock placeholder is empty authoring space. A
    `## Production notes` section is an explicit operator signal that the
    remaining blackboard content is intentional launch/handoff material.
    """
    # Archived designs are intentional history. Exclude only their section;
    # unrelated authoring notes must still pass the readiness gate.
    text = _without_superseded_designs(text)
    if _has_section(text, PRODUCTION_NOTES_HEADING):
        return None
    if _is_stock_blackboard(text):
        return None

    headings = [
        heading
        for heading in _section_headings(text)
        if _is_prelaunch_authoring_heading(heading)
    ]
    if headings:
        return "authoring section(s): " + ", ".join(f"## {h}" for h in headings)

    size = len(text.strip())
    if size >= PRELAUNCH_SYNTHESIS_TEXT_CHARS:
        return f"non-placeholder blackboard is {size} characters"
    return None


def append_to_section(
    ticket_path: Path,
    heading: str,
    entry: str,
    *,
    expected_bytes: bytes | None = None,
    after_write: Callable[[bytes], None] | None = None,
) -> None:
    """Append `entry` to the `## <heading>` section of the blackboard region.

    Reads and rewrites only the region below the fence; the body above stays
    byte-for-byte unchanged.
    """
    region = read_blackboard(ticket_path)
    written = replace_blackboard(
        ticket_path,
        append_to_section_text(region, heading, entry),
        expected_bytes=expected_bytes,
    )
    if after_write is not None:
        after_write(written)


def prelaunch_blackboard_synthesis_reason(
    ticket_path: Path,
    *,
    blackboard_required: bool = True,
) -> str | None:
    """Return why a ticket blackboard must be synthesized before first launch."""
    if (
        not blackboard_required
        and fence_count(ticket_path.read_text(encoding="utf-8")) == 0
    ):
        return None
    region = read_blackboard(ticket_path, blackboard_required=blackboard_required)
    return prelaunch_blackboard_synthesis_reason_text(region)


@dataclass(frozen=True)
class Blocker:
    """One unresolved or resolved blocker recorded in a task blackboard."""

    id: str
    created_at: datetime | None
    actor: str
    reason: str
    resolved: bool = False
    resolved_at: datetime | None = None
    answer: str | None = None


_CHECKBOX_BLOCKER_RE = re.compile(
    r"^- \[(?P<mark>[ xX])\]\s+"
    r"\[(?P<ts>[^\]]+)\]\s+"
    r"\[(?P<actor>[^\]]+)\]\s+"
    r"id=(?P<id>\S+)\s+"
    r"(?P<reason>.*)$"
)
_LEGACY_BLOCKER_RE = re.compile(
    r"^- \[(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2})\]\s+"
    r"\[(?P<actor>[^\]]+)\]\s+"
    r"(?P<reason>.*)$"
)
_RESOLVED_LINE_RE = re.compile(
    r"^\s+resolved:\s+\[(?P<ts>[^\]]+)\]\s+\[(?P<actor>[^\]]+)\]\s+(?P<answer>.*)$"
)


def _parse_ts(value: str) -> datetime | None:
    try:
        return datetime.strptime(value, BLOCKER_TS_FORMAT)
    except ValueError:
        return None


def _blocker_id(now: datetime) -> str:
    return now.strftime("%Y%m%dT%H%M%S")


def append_blocker(
    ticket_path: Path,
    actor: str,
    reason: str,
    *,
    expected_bytes: bytes | None = None,
    after_write: Callable[[bytes], None] | None = None,
) -> Blocker:
    """Write a timestamped blocker entry to the blackboard's Blockers section.

    `ticket_path` is the task's `ticket.md` (file-form: the `.md` file itself;
    directory-form: `<dir>/ticket.md`)."""
    entry, blocker = _new_blocker_entry(actor, reason)
    append_to_section(
        ticket_path,
        "Blockers",
        entry,
        expected_bytes=expected_bytes,
        after_write=after_write,
    )
    return blocker


def append_blocker_text(region: str, actor: str, reason: str) -> tuple[str, Blocker]:
    """`append_blocker` as a pure transform of a blackboard region."""
    entry, blocker = _new_blocker_entry(actor, reason)
    return append_to_section_text(region, "Blockers", entry), blocker


def _new_blocker_entry(actor: str, reason: str) -> tuple[str, Blocker]:
    now = datetime.now()
    ts = now.strftime(BLOCKER_TS_FORMAT)
    blocker_id = _blocker_id(now)
    entry = f"- [ ] [{ts}] [{actor}] id={blocker_id} {reason}"
    return entry, Blocker(
        id=blocker_id,
        created_at=now.replace(second=0, microsecond=0),
        actor=actor,
        reason=reason,
    )


def parse_blockers_text(text: str) -> list[Blocker]:
    """Parse live blockers, excluding archives and closed fenced examples.

    New entries use checkbox lines with a stable id. Historical panic entries
    had no checkbox or id; treat them as open until an unblock rewrite marks
    them resolved. Apply the existing archive projection first; its unmatched
    fences keep their EOF behavior. In the remaining live text, unmatched
    openers are ordinary text, as in the shared Markdown line reader.
    """
    return [blocker for blocker, _ in _scan_blockers(text)]


def without_open_blockers(text: str, pointer: str) -> str:
    """Replace the entries `parse_blockers_text` reports open with `pointer`.

    A prompt projection for when the blocker preamble already lists the open
    asks. The removed set is the parser's final state: an unchecked entry with
    a later `resolved:` line is resolved and stays, with its history. The
    pointer goes once where the first open entry was.
    """
    open_lines = {index for blocker, index in _scan_blockers(text) if not blocker.resolved}
    if not open_lines:
        return text
    out: list[str] = []
    for index, line in enumerate(text.splitlines(keepends=True)):
        if index not in open_lines:
            out.append(line)
        elif index == min(open_lines):
            out.append(pointer.rstrip("\n") + "\n")
    return "".join(out)


def _scan_blockers(text: str) -> list[tuple[Blocker, int]]:
    """Each parsed blocker with the line index of its entry in `text`.

    The archive projection keeps blank lines in place of archived ones, so
    indexes map onto `text` itself.
    """
    blockers: list[tuple[Blocker, int]] = []
    pending_index: int | None = None
    legacy_counter = 0
    live = _without_superseded_designs(text, keep_lines=True)
    for index, (line, fenced) in enumerate(markdown_lines(live)):
        if fenced:
            continue
        line = line.rstrip("\r\n")
        checkbox = _CHECKBOX_BLOCKER_RE.match(line)
        if checkbox:
            created_at = _parse_ts(checkbox.group("ts"))
            blockers.append((
                Blocker(
                    id=checkbox.group("id"),
                    created_at=created_at,
                    actor=checkbox.group("actor"),
                    reason=checkbox.group("reason").strip(),
                    resolved=checkbox.group("mark").lower() == "x",
                ),
                index,
            ))
            pending_index = len(blockers) - 1
            continue

        legacy = _LEGACY_BLOCKER_RE.match(line)
        if legacy:
            legacy_counter += 1
            created_at = _parse_ts(legacy.group("ts"))
            blockers.append((
                Blocker(
                    id=f"legacy-{legacy_counter}",
                    created_at=created_at,
                    actor=legacy.group("actor"),
                    reason=legacy.group("reason").strip(),
                    resolved=False,
                ),
                index,
            ))
            pending_index = len(blockers) - 1
            continue

        resolved = _RESOLVED_LINE_RE.match(line)
        if resolved and pending_index is not None:
            blocker, entry_index = blockers[pending_index]
            blockers[pending_index] = (
                Blocker(
                    id=blocker.id,
                    created_at=blocker.created_at,
                    actor=blocker.actor,
                    reason=blocker.reason,
                    resolved=True,
                    resolved_at=_parse_ts(resolved.group("ts")),
                    answer=resolved.group("answer").strip(),
                ),
                entry_index,
            )
    return blockers


def read_blockers(ticket_path: Path) -> list[Blocker]:
    """Read every blocker from a task's blackboard region."""
    return parse_blockers_text(read_blackboard(ticket_path))


def open_blockers(ticket_path: Path) -> list[Blocker]:
    """Read unresolved blockers from a task's blackboard region."""
    return [b for b in read_blockers(ticket_path) if not b.resolved]


def resolve_open_blockers(
    ticket_path: Path,
    actor: str,
    answer: str,
    *,
    expected_bytes: bytes | None = None,
    after_write: Callable[[bytes], None] | None = None,
) -> list[Blocker]:
    """Mark every currently open blocker resolved and append the answer.

    A blocked ticket may carry multiple asks. `coga unblock` answers all open
    asks in one transition so status and blackboard cannot disagree.
    """
    region = read_blackboard(ticket_path, expected_bytes=expected_bytes)
    if not [b for b in parse_blockers_text(region) if not b.resolved]:
        return []
    written = replace_blackboard(
        ticket_path,
        resolve_open_blockers_text(region, actor, answer),
        expected_bytes=expected_bytes,
    )
    if after_write is not None:
        after_write(written)
    return [b for b in read_blockers(ticket_path) if b.resolved and b.answer == answer]


def resolve_open_blockers_text(region: str, actor: str, answer: str) -> str:
    """`resolve_open_blockers` as a pure transform of a blackboard region."""
    now = datetime.now()
    ts = now.strftime(BLOCKER_TS_FORMAT)
    lines = region.splitlines()

    resolved_lines: list[str] = []
    legacy_counter = 0
    for line in lines:
        checkbox = _CHECKBOX_BLOCKER_RE.match(line)
        if checkbox:
            if checkbox.group("mark").lower() == "x":
                resolved_lines.append(line)
            else:
                resolved_lines.append(line.replace("- [ ]", "- [x]", 1))
                resolved_lines.append(f"  resolved: [{ts}] [{actor}] {answer}")
            continue
        legacy = _LEGACY_BLOCKER_RE.match(line)
        if legacy:
            legacy_counter += 1
            resolved_lines.append(
                "- [x] "
                f"[{legacy.group('ts')}] "
                f"[{legacy.group('actor')}] "
                f"id=legacy-{legacy_counter} "
                f"{legacy.group('reason').strip()}"
            )
            resolved_lines.append(f"  resolved: [{ts}] [{actor}] {answer}")
            continue
        resolved_lines.append(line)

    trailing = "\n" if region.endswith("\n") else ""
    return "\n".join(resolved_lines) + trailing


def resolve_blockers_text(region: str, actor: str, answers: dict[Blocker, str]) -> str:
    """Resolve only the selected live, open blocker records, with individual answers.

    Keep examples, superseded designs, and previous answers verbatim. Legacy
    IDs are counted using the same live projection as `parse_blockers_text`.
    Full records distinguish asks whose timestamp-based IDs collide.
    """
    blockers = iter(parse_blockers_text(region))
    ts = datetime.now().strftime(BLOCKER_TS_FORMAT)
    resolved_lines: list[str] = []
    live = _without_superseded_designs(region, keep_lines=True)
    for original, (line, fenced) in zip(
        region.splitlines(keepends=True), markdown_lines(live), strict=True
    ):
        checkbox = None if fenced else _CHECKBOX_BLOCKER_RE.match(line)
        legacy = None if fenced else _LEGACY_BLOCKER_RE.match(line)
        blocker = next(blockers) if checkbox or legacy else None
        if blocker is None or blocker.resolved or blocker not in answers:
            resolved_lines.append(original)
            continue
        if checkbox:
            resolved = original.rstrip("\r\n").replace("- [ ]", "- [x]", 1)
        else:
            assert legacy is not None
            resolved = (
                f"- [x] [{legacy.group('ts')}] [{legacy.group('actor')}] "
                f"id={blocker.id} {legacy.group('reason').strip()}"
            )
        ending = "\n" if original.endswith("\n") else ""
        resolved_lines.append(
            f"{resolved}\n  resolved: [{ts}] [{actor}] {answers[blocker]}{ending}"
        )
    return "".join(resolved_lines)


def format_bytes(size: int) -> str:
    """Human-friendly binary size."""
    if size < 1024:
        return f"{size} B"
    return f"{size / 1024:.1f} KiB"


def blackboard_size_warning(
    ticket_path: Path,
    *,
    max_bytes: int = BLACKBOARD_WARN_BYTES,
) -> str | None:
    """Return a warning if the ticket's blackboard region is large enough to
    bloat prompts.

    Measures the live region and archive pointer that compose includes in
    launch prompts, not stored design history or the whole `ticket.md`.
    """
    try:
        region = read_blackboard(ticket_path)
    except (FileNotFoundError, TaskFileError):
        return None
    size = len(blackboard_for_prompt(region, ticket_path).encode())
    if size <= max_bytes:
        return None
    return (
        f"blackboard region is {format_bytes(size)} "
        f"(warning threshold {format_bytes(max_bytes)}); it is included in "
        "launch prompts. Consider summarizing old notes."
    )


__all__ = [
    "BLACKBOARD_WARN_BYTES",
    "PRODUCTION_NOTES_HEADING",
    "PRELAUNCH_AUTHORING_HEADINGS",
    "PRELAUNCH_SYNTHESIS_TEXT_CHARS",
    "update_blackboard",
    "append_blackboard_report",
    "render_blackboard",
    "blackboard_for_prompt",
    "Blocker",
    "append_to_section_text",
    "prelaunch_blackboard_synthesis_reason_text",
    "append_to_section",
    "prelaunch_blackboard_synthesis_reason",
    "append_blocker",
    "parse_blockers_text",
    "without_open_blockers",
    "without_stock_placeholder",
    "read_blockers",
    "open_blockers",
    "resolve_open_blockers",
    "resolve_blockers_text",
    "format_bytes",
    "blackboard_size_warning",
]
