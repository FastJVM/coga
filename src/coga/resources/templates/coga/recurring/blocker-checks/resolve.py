"""The single writer of `recurring/blocker-checks`: answer or stamp one open ask.

    python <definition dir>/resolve.py <ref> <id> --key <ask-key> --dependency <dep-ref>
    python <definition dir>/resolve.py <ref> <id> --key <ask-key> --answer "<evidence>"
    python <definition dir>/resolve.py <ref> <id> --key <ask-key> --checked

The job's `ticket.py` loads this file for its matcher and runs it as a
subprocess for every mechanical answer; the run's agent runs the commands the
worklist prints. Neither passes an actor: identity comes from the
`recurring/blocker-checks` run named by `COGA_TASK_SLUG`, through
`completion_identity`. `--dependency` is the script's mode (`system`);
`--answer` and `--checked` are the agent's (`agent:<name>`). A human or any
other caller is refused.

Each call re-reads the target and requires exactly one open ask with that id
and key on a still-`blocked` ticket, so a stale or ambiguous command fails
instead of writing. A check or partial answer replaces only the blackboard
region against the bytes it read. The last answer splices the original bytes:
only the `status:` line and the blackboard region change, the prospective
ticket is validated, and the bytes are compared again just before one atomic
write. It never prepares, advances or launches the target. After an answer it
appends a target event, then sends one best-effort owner FYI.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from coga.atomicio import atomic_write_text
from coga.blackboard import (
    Blocker,
    resolve_blockers_text,
    scan_blockers,
)
from coga.commands.common import completion_identity
from coga.config import Config, load_config
from coga.logfile import append_log
from coga.notification import post
from coga.taskfile import (
    TaskFileError,
    body_sections,
    markdown_lines,
    read_blackboard,
    replace_blackboard,
)
from coga.tasks import TaskRef, list_tasks
from coga.ticket import Ticket, TicketError
from coga.validate import TaskValidationError, assert_task_valid

NAME = "blocker-checks"
JOB_REF = f"recurring/{NAME}"
CHECKS_HEADING = "Blocker checks"
STAMP_FORMAT = "%Y-%m-%d %H:%M"

# The only two asks the script may answer: the entire parsed reason, case
# sensitive. Anything else goes to the agent's full-text review.
_DEPENDS_ON = re.compile(r"Depends on (?P<ref>[^\s:]+):(?: done)?")
_HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")
_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?\r?\n)---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_BLOCKED_STATUS = re.compile(
    r"^status:[ \t]*(?P<quote>[\"']?)blocked(?P=quote)(?P<rest>[ \t]*(?:#[^\r\n]*)?)(?=\r?$)",
    re.MULTILINE,
)


class ResolveError(RuntimeError):
    """A refused, stale or invalid call. Nothing was written."""


@dataclass(frozen=True)
class OpenAsk:
    """One open ask on a blocked ticket, with any text that continues it."""

    ref: TaskRef
    title: str
    owner: str | None
    blocker: Blocker
    key: str
    continuation: tuple[str, ...]

    @property
    def text(self) -> str:
        """The full ask as written: the reason and its continuation lines."""
        return "\n".join((self.blocker.reason, *self.continuation))


def ask_key(blocker: Blocker, continuation: tuple[str, ...]) -> str:
    """Bind a worklist command to the whole ask, including later conditions."""
    stamp = blocker.created_at.strftime(STAMP_FORMAT) if blocker.created_at else ""
    raw = "\n".join((blocker.id, stamp, blocker.actor, blocker.reason, *continuation))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def task_index(cfg: Config) -> dict[str, TaskRef]:
    """Live tasks by exact ref; parked trees are not listed."""
    return {ref.id_slug: ref for ref in list_tasks(cfg)}


def _continuation(lines: list[tuple[str, bool]], start: int, end: int) -> tuple[str, ...]:
    out: list[str] = []
    for line, fenced in lines[start:end]:
        if not fenced and _HEADING.match(line.rstrip("\r\n")):
            # Coga inserts a separator before a new section. A separator
            # followed by more ask text must never hide that text.
            if out and out[-1] == "---":
                out.pop()
            break
        if line.strip():
            out.append(line.rstrip())
    return tuple(out)


def open_asks_in(region: str) -> list[tuple[Blocker, tuple[str, ...]]]:
    """Open asks in a blackboard region, each with its continuation lines."""
    lines = list(markdown_lines(region))
    records = scan_blockers(region)
    asks = []
    for i, (blocker, index) in enumerate(records):
        if not blocker.resolved:
            end = records[i + 1][1] if i + 1 < len(records) else len(lines)
            asks.append((blocker, _continuation(lines, index + 1, end)))
    return asks


def scan(cfg: Config, index: dict[str, TaskRef]) -> list[OpenAsk]:
    """Every open ask on every discoverable `blocked` ticket, all owners."""
    found: list[OpenAsk] = []
    for ref in index.values():
        try:
            ticket = Ticket.read(ref.ticket_path)
        except TicketError:
            continue
        if ticket.status != "blocked":
            continue
        region = read_blackboard(ref.ticket_path)
        for blocker, continuation in open_asks_in(region):
            found.append(OpenAsk(
                ref=ref, title=ticket.title, owner=ticket.owner, blocker=blocker,
                key=ask_key(blocker, continuation), continuation=continuation,
            ))
    return found


def dependency_ref(blocker: Blocker, continuation: tuple[str, ...]) -> str | None:
    """The ref of a standalone exact dependency ask, else None."""
    if continuation:
        return None
    match = _DEPENDS_ON.fullmatch(blocker.reason)
    return match["ref"] if match else None


def dependency_status(index: dict[str, TaskRef], ref: str) -> str | None:
    """The exact live task's status; None when no task has that exact ref."""
    task = index.get(ref)
    if task is None:
        return None
    return Ticket.read(task.ticket_path).status


def mechanical_dependency(ask: OpenAsk, index: dict[str, TaskRef]) -> str | None:
    """The dependency ref the script may answer for `ask`, or None."""
    ref = dependency_ref(ask.blocker, ask.continuation)
    if ref is None or dependency_status(index, ref) != "done":
        return None
    return ref


# --- identity -----------------------------------------------------------------


def run_actor(cfg: Config, index: dict[str, TaskRef]) -> str:
    """The audit actor of this job's run, or a refusal."""
    slug = os.environ.get("COGA_TASK_SLUG", "").strip()
    if slug != JOB_REF:
        raise ResolveError(
            f"{NAME}: runs only inside a {JOB_REF} run (COGA_TASK_SLUG={slug or 'unset'})"
        )
    run = index.get(JOB_REF)
    if run is None:
        raise ResolveError(f"{NAME}: no live {JOB_REF} run")
    actor, _ = completion_identity(cfg, run, Ticket.read(run.ticket_path))
    if actor != "system" and not actor.startswith("agent:"):
        raise ResolveError(f"{NAME}: refusing actor {actor}; only the run's script or agent writes")
    return actor


# --- edits ----------------------------------------------------------------------


def upsert_check(region: str, key: str, now: datetime) -> str:
    """Set this ask's `last_checked` stamp under `## Blocker checks`, in place."""
    entry = f"- {key} last_checked: {now.strftime(STAMP_FORMAT)}"
    section = next((s for s in body_sections(region) if s.heading == CHECKS_HEADING), None)
    newline = "\r\n" if "\r\n" in region else "\n"
    if section is None:
        separator = newline if region.endswith("\n") else newline * 2
        return region + separator + newline.join(("---", "", f"## {CHECKS_HEADING}", "", entry, ""))
    stamp = re.compile(rf"^- {re.escape(key)} last_checked:[^\r\n]*")
    offset = section.content_start
    for line, fenced in markdown_lines(region[section.content_start:section.end]):
        match = None if fenced else stamp.match(line)
        if match:
            return region[:offset] + entry + region[offset + match.end():]
        offset += len(line)
    # Insert at the live heading. A plain heading search can hit a fenced example.
    at = section.content_start
    return region[:at] + newline + entry + newline + region[at:]


def release(text: str, region: str, new_region: str) -> str:
    """`text` with `status: blocked` set to `active` and `new_region` after the fence.

    `region` is the blackboard region `text` holds.

    Every other byte is the original's; the frontmatter is never re-rendered.
    """
    frontmatter = _FRONTMATTER.match(text)
    if frontmatter is None:
        raise ResolveError("ticket has no YAML frontmatter to release")
    lines = list(_BLOCKED_STATUS.finditer(text, frontmatter.start(1), frontmatter.end(1)))
    if len(lines) != 1:
        raise ResolveError("ticket has no single plain `status: blocked` line to release")
    line = lines[0]
    head = text[: len(text) - len(region)]
    return head[: line.start()] + f"status: active{line['rest']}" + head[line.end():] + new_region


def _now() -> datetime:
    return datetime.now()


def resolve(
    cfg: Config, target_ref: str, blocker_id: str, key: str, *,
    dependency: str | None = None, answer: str | None = None, checked: bool = False,
) -> str:
    """Apply one call; returns a one-line report."""
    index = task_index(cfg)
    actor = run_actor(cfg, index)
    if dependency is not None and actor != "system":
        raise ResolveError(f"{NAME}: --dependency is the script's mode; {actor} may not use it")
    if dependency is None and actor == "system":
        raise ResolveError(f"{NAME}: --answer and --checked are the agent's modes")
    target = index.get(target_ref)
    if target is None:
        raise ResolveError(f"{NAME}: no live task with the exact ref {target_ref!r}")

    path = target.ticket_path
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    ticket = Ticket.parse(text)
    if ticket.status != "blocked":
        raise ResolveError(f"{target_ref} is {ticket.status or 'without status'}, not blocked")
    region = read_blackboard(path, expected_bytes=raw)
    asks = open_asks_in(region)
    matches = [
        (blocker, continuation) for blocker, continuation in asks
        if blocker.id == blocker_id and ask_key(blocker, continuation) == key
    ]
    if len(matches) != 1:
        raise ResolveError(
            f"{target_ref}: {len(matches)} open asks match id={blocker_id} key={key}; "
            "the worklist is stale or the ask is ambiguous"
        )
    blocker, continuation = matches[0]

    if checked:
        replace_blackboard(path, upsert_check(region, key, _now()), expected_bytes=raw)
        return f"{target_ref}: ask {blocker_id} checked, still blocked"

    if dependency is not None:
        if dependency_ref(blocker, continuation) != dependency:
            raise ResolveError(f"{target_ref}: ask {blocker_id} is not exactly `Depends on {dependency}:`")
        status = dependency_status(index, dependency)
        if status != "done":
            raise ResolveError(f"{target_ref}: dependency {dependency} is {status or 'not a live task'}")
        answer = f"{dependency} has status: done (exact ref, checked by {JOB_REF})"
    assert answer is not None
    answer = answer.strip()
    if not answer or "\n" in answer or "\r" in answer:
        raise ResolveError(f"{NAME}: --answer must be one nonblank line of evidence")

    # The shared writer matches first-line records, without continuations.
    if sum(other == blocker for other, _ in asks) != 1:
        raise ResolveError(f"{target_ref}: ambiguous blocker record for id={blocker_id}")
    resolved_region = resolve_blockers_text(region, actor, {blocker: answer})
    if open_asks_in(resolved_region):
        replace_blackboard(path, resolved_region, expected_bytes=raw)
        result = "blocked"
    else:
        released = release(text, region, resolved_region)
        prospective = Ticket.parse(released)
        if prospective.status != "active":
            raise ResolveError(f"{target_ref}: release did not produce status: active")
        try:
            assert_task_valid(cfg, target, action=NAME, ticket_override=prospective)
        except TaskValidationError as exc:
            raise ResolveError(f"{target_ref}: release would leave an invalid ticket: {exc}") from exc
        if path.read_bytes() != raw:
            raise ResolveError(f"{target_ref}: ticket changed during the check; rerun")
        atomic_write_text(path, released)
        result = "active"

    append_log(
        cfg, target.id_slug, actor,
        f"blocker answered (id={blocker_id}, ask={key}) by {actor}, status {result}: {answer}",
    )
    message = (
        f"Blocker check: *{target.id_slug}* ask {blocker_id} answered by {actor}: "
        f"{answer}. Ticket is now {result}."
    )
    try:
        post(cfg, message, task_path=target.path, owner=ticket.owner, fatal=False)
    except Exception as exc:  # noqa: BLE001 - the answer is saved; the FYI is best effort
        sys.stderr.write(f"{NAME}: FYI to the owner of {target.id_slug} failed: {exc}\n")
    return f"{target_ref}: ask {blocker_id} answered, status {result}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="resolve.py", description=__doc__.splitlines()[0])
    parser.add_argument("ref", help="the blocked task's exact ref")
    parser.add_argument("id", help="the ask's id")
    parser.add_argument("--key", required=True, help="the ask key from the worklist")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dependency", metavar="REF", help="script only: the exact done dependency")
    mode.add_argument("--answer", metavar="EVIDENCE", help="agent only: one line of evidence")
    mode.add_argument("--checked", action="store_true", help="agent only: record this check")
    args = parser.parse_args(argv)
    root = os.environ.get("COGA_COGA_OS_ROOT")
    cfg = load_config(Path(root) if root else None)
    try:
        report = resolve(
            cfg, args.ref, args.id, args.key,
            dependency=args.dependency, answer=args.answer, checked=args.checked,
        )
    except (ResolveError, TaskFileError, TicketError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
