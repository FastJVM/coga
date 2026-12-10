"""The deterministic half of `recurring/autofix`: select problem lines from the logs.

Reads every event log (`logfile.log_files`: the frozen `coga/log.md`, the
session logs, the retired ticket logs and every live ticket's `events.log`)
and keeps the events in the window that look like problems: tracebacks and
crashes, `...Error:`/`...Exception:` lines, nonzero script exits, timeouts,
the sweep's `failed`/`skipped` outcome lines, and usage records of failed or
unparsed sessions.

The window starts at the sweep's last `run <period> ok` line for
`recurring/autofix` (written to a session log when a run finishes), or
`FALLBACK_DAYS` ago when there is none. Nothing else is stored, so a relaunch
recomputes the same list.

No problem lines: the script completes the run with `coga bump` and no agent
runs. Otherwise it writes the lines and the open `autofix/` tickets to the run
blackboard under `## Autofix worklist` (replacing an earlier copy) and exits
0 with the step open, so the agent half described in `ticket.md` runs.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from coga.config import Config, load_config
from coga.lifecycle import TERMINAL_STATUSES
from coga.logfile import LogEvent, log_files, parse_events
from coga.recurring import resolve_template_source
from coga.runner import run_reported
from coga.task_env import blackboard_from_env
from coga.taskfile import read_blackboard, replace_blackboard
from coga.tasks import list_tasks, read_ticket
from coga.text import TRACEBACK_HEADER
from coga.ticket import TicketError

NAME = "autofix"
JOB_REF = "recurring/autofix"
SWEEP_ACTOR = "system:recurring"
AUTOFIX_DIRECTORY = "autofix"
FALLBACK_DAYS = 7
WORKLIST_HEADING = "## Autofix worklist"
# One event's message as shown in the worklist; a traceback keeps its tail,
# where the exception line is.
MESSAGE_CHARS = 1500

_OK_LINE = re.compile(r"^run \S+ ok\b")
_SWEEP_PROBLEM = re.compile(r"^run \S+ (failed|skipped)\b")
_SCRIPT_EXIT = re.compile(r"^script exited with code (\d+)")
_ERROR_NAME = re.compile(r"\b[A-Z][A-Za-z0-9_]*(Error|Exception)\b:")
_TIMEOUT = re.compile(r"\btimed out\b", re.IGNORECASE)
_FAILED_OUTCOMES = frozenset({"failed", "timed_out"})
_FAILED_EXIT_KINDS = frozenset({"timeout", "crash"})


@dataclass(frozen=True)
class Problem:
    """One selected event, with the log file it came from."""

    source: str
    timestamp: datetime
    ref: str
    actor: str
    message: str
    why: str


def _events(cfg: Config) -> list[tuple[Path, LogEvent]]:
    out: list[tuple[Path, LogEvent]] = []
    for path in log_files(cfg):
        out.extend((path, event) for event in parse_events(path.read_bytes()))
    return out


def window_start(events: list[tuple[Path, LogEvent]], now: datetime) -> datetime:
    """The last `run <period> ok` time for this job, else `FALLBACK_DAYS` ago."""
    finished = [
        event.timestamp for _, event in events
        if event.timestamp is not None and event.ref == JOB_REF
        and event.actor == SWEEP_ACTOR and _OK_LINE.match(event.message or "")
    ]
    return max(finished) if finished else now - timedelta(days=FALLBACK_DAYS)


def _usage_problem(message: str) -> str | None:
    """Why a usage record (a JSON message) is a problem, or None."""
    if not message.startswith("{"):
        return None
    try:
        data = json.loads(message)
    except ValueError:
        return None
    if not isinstance(data, dict) or "usage_status" not in data:
        return None
    if data.get("outcome_status") in _FAILED_OUTCOMES:
        return f"session {data['outcome_status']}"
    if data.get("exit_kind") in _FAILED_EXIT_KINDS:
        return f"session exit {data['exit_kind']}"
    if data.get("usage_status") != "ok":
        return f"usage unparsed ({data.get('usage_reason') or 'no reason'})"
    return None


def problem_reason(event: LogEvent) -> str | None:
    """Why `event` is a problem line, or None for an ordinary event."""
    message = event.message or ""
    if TRACEBACK_HEADER in message:
        return "traceback"
    if message.startswith("crashed:"):
        return "crash"
    exit_match = _SCRIPT_EXIT.match(message)
    if exit_match:
        return "script failed" if exit_match.group(1) != "0" else None
    if event.actor == SWEEP_ACTOR:
        sweep = _SWEEP_PROBLEM.match(message)
        return f"recurring run {sweep.group(1)}" if sweep else None
    usage = _usage_problem(message)
    if usage is not None or message.startswith("{"):
        return usage
    if _ERROR_NAME.search(message):
        return "error"
    if _TIMEOUT.search(message):
        return "timeout"
    return None


def select_problems(cfg: Config, now: datetime) -> tuple[datetime, list[Problem]]:
    """`(window start, problem lines in the window)`, oldest first."""
    events = _events(cfg)
    start = window_start(events, now)
    found: list[Problem] = []
    for path, event in events:
        if event.timestamp is None or event.timestamp < start:
            continue
        why = problem_reason(event)
        if why is None:
            continue
        found.append(Problem(
            source=path.relative_to(cfg.repo_root).as_posix(),
            timestamp=event.timestamp, ref=event.ref or "", actor=event.actor or "",
            message=event.message or "", why=why,
        ))
    found.sort(key=lambda p: (p.timestamp, p.source))
    return start, found


def open_autofix_tickets(cfg: Config) -> list[tuple[str, str, str]]:
    """Open `autofix/` tickets as `(ref, title, status)`."""
    out: list[tuple[str, str, str]] = []
    for ref in list_tasks(cfg):
        if ref.directory != AUTOFIX_DIRECTORY:
            continue
        try:
            ticket = read_ticket(ref)
        except TicketError:
            continue
        if ticket.status in TERMINAL_STATUSES:
            continue
        out.append((ref.id_slug, ticket.title or "", ticket.status or "?"))
    return out


def _shown(message: str) -> str:
    if len(message) <= MESSAGE_CHARS:
        return message
    return "[... truncated ...]\n" + message[-MESSAGE_CHARS:]


def draft_command(cfg: Config) -> str:
    """The command that files one draft: this job's `draft.py`.

    A run carries only `ticket.py`, so the helper is run from the job's
    definition directory (a local override first, else the package).
    """
    source = resolve_template_source(cfg, NAME)
    if source.definition_dir is None:
        raise RuntimeError(f"{NAME}: no definition directory for recurring/{NAME}")
    script = source.definition_dir / "draft.py"
    if not script.is_file():
        raise RuntimeError(f"{NAME}: missing {script}")
    return f'{sys.executable} {script} --title "<title>" --description-file <file>'


def render_worklist(
    start: datetime, problems: list[Problem], open_tickets: list[tuple[str, str, str]],
    command: str,
) -> str:
    lines = [
        WORKLIST_HEADING, "",
        f"Window: since {start:%Y-%m-%d %H:%M}. {len(problems)} problem line(s).", "",
        f"File a draft with: `{command}`", "",
        "### Open autofix tickets", "",
    ]
    lines += [f"- `{ref}` — {title} ({status})" for ref, title, status in open_tickets] or ["(none)"]
    lines += ["", "### Problem lines", ""]
    for number, problem in enumerate(problems, 1):
        lines += [
            f"{number}. {problem.timestamp:%Y-%m-%d %H:%M} `{problem.ref}` "
            f"[{problem.actor}] — {problem.why} (`{problem.source}`)",
            "",
            "   ```text",
            *(f"   {line}" for line in _shown(problem.message).splitlines()),
            "   ```",
            "",
        ]
    return "\n".join(lines).rstrip() + "\n"


def _without_worklist(region: str) -> str:
    """`region` with an earlier `## Autofix worklist` section removed."""
    start = region.find(WORKLIST_HEADING + "\n")
    if start < 0:
        return region
    following = re.search(r"^## ", region[start + len(WORKLIST_HEADING):], re.MULTILINE)
    end = start + len(WORKLIST_HEADING) + following.start() if following else len(region)
    return region[:start] + region[end:]


def write_worklist(blackboard: Path, worklist: str) -> None:
    region = _without_worklist(read_blackboard(blackboard)).rstrip("\n")
    replace_blackboard(blackboard, (region + "\n\n" if region else "\n") + worklist)


def build(cfg: Config, now: datetime | None = None) -> bool:
    """Write the worklist when there are problem lines; True when it did."""
    start, problems = select_problems(cfg, now or datetime.now())
    if not problems:
        print(f"{NAME}: no problem lines since {start:%Y-%m-%d %H:%M}")
        return False
    blackboard = blackboard_from_env(cfg.repo_root)
    if blackboard is None:
        raise RuntimeError(f"{NAME} requires COGA_TASK_BLACKBOARD and COGA_TASK_SLUG")
    write_worklist(
        blackboard,
        render_worklist(start, problems, open_autofix_tickets(cfg), draft_command(cfg)),
    )
    print(f"{NAME}: {len(problems)} problem line(s) since {start:%Y-%m-%d %H:%M}; agent triage follows")
    return True


def main() -> int:
    cfg = load_config()
    triage: list[bool] = []

    def worker(cfg: Config, argv: list[str]) -> int:
        if argv:
            print(f"{NAME}: unexpected arguments: {' '.join(argv)}", file=sys.stderr)
            return 2
        triage.append(build(cfg))
        return 0

    code = run_reported(cfg, NAME, worker, sys.argv[1:])
    if code or triage[0] or not os.environ.get("COGA_TASK_SLUG"):
        # Problem lines: exit 0 with the step open, so the agent half runs.
        # Run by hand, there is no launched step to complete.
        return code
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", "bump", os.environ["COGA_TASK_SLUG"]], check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
