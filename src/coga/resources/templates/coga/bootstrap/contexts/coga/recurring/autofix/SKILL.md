---
name: coga/recurring/autofix
description: The bundled daily autofix job — which log lines it treats as problems, its window, the traceback events it relies on, the drafts it files, its `[autofix] contexts`, and template-damage detection.
---

# Recurring autofix

`recurring/autofix` is a bundled recurring job. Once a day it reads Coga's
event logs and files a draft `autofix/` ticket for each real problem it
finds: a crash, a failing `ticket.py`, a recurring run that failed or is
stuck, an error a command logged. It is an ordinary job: a run ticket at
`coga/tasks/recurring/autofix/`, the default `recurring/body` workflow, and a
`ticket.py` deterministic half followed by an agent half
([templates](../templates/SKILL.md)). The definition is the packaged
[`recurring/autofix/ticket.md`](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/autofix/ticket.md).

A fresh `coga init` selects it in `recurring/jobs.toml`; an existing repo
opts in with `autofix = true` there. The sweep launches it after every other
due job, just after Dream ([scheduling](../scheduling/SKILL.md)), so its
window includes that sweep's own failures.

## What it reads

Every event log: each live ticket's `events.log`, the session logs
`coga/log/*.log`, the retired ticket logs under `coga/log/retired/` and the
frozen `coga/log.md`. A blocked recurring run and a template that failed to
load appear in the sweep's `run <period> failed` or `skipped` outcome
lines. A standalone `blocked:` event is an ask for the owner. The
[`blocker-reminders` job](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.md)
follows up on unanswered asks.

The script keeps the events in its window that are problem lines:

- a Python traceback in a diagnostic, including the continuation lines of a
  legacy event;
- `crashed: coga ...`, an uncaught exception in a `coga` command;
- `script exited with code N` with N other than 0;
- the sweep's `run <period> failed (...)` and `skipped (...)` outcome lines;
- a usage record reporting a failed session, timeout, crash, nonzero exit
  code or unreadable usage data. A recorded user interrupt is an expected exit;
- an error line such as `Error:`, `Exception:` or `ValueError:`, or a
  diagnostic that says `timed out` or `timeout`.

The window starts at the sweep's last `run <period> ok` line for
`recurring/autofix`, written when a run finishes, or seven days back when
there is none (a new repo, or the line was trimmed). Timestamps have minute
precision. Within the outcome's log, only later events in that minute qualify.
Other logs retain the whole minute because their relative order is unknown. No cursor or
`state_keys` is stored, so a relaunched or blocked run recomputes the same
list.

### Tracebacks in the logs

Two writers put stack traces into the logs for this job to find. Each
traceback is capped at 4,000 characters, keeping its end, where the exception
line is.

- **A failing `ticket.py`.** The launcher appends the script's stderr report
  to the ticket's `script exited with code N` event: its last traceback, else
  its last line. The ticket's resolved secret values are redacted first.
  Notifications keep one line.
- **A crashing `coga` command.** During session dispatch, Coga records
  `crashed: coga <command>` and the traceback in the session log under the
  ref `coga`. The heading contains only the command name. Launch-bound
  secret values are redacted from the traceback. Coga re-raises the
  exception after recording it so the session exit can publish the log.

The logs are tracked and published to the base, so a traceback is shared with
the repo. Coga never logs a resolved secret, and a script must not print one.

## The run

**Script half.** With no problem lines, the script completes the run
(`coga bump`) and no agent starts. Otherwise it writes `## Autofix worklist` to
the run blackboard, replacing an earlier copy: the window, the open
`autofix/` tickets, each problem line with its time, ref, actor, log file and
message, and the exact command for `draft.py`. It exits 0 with the step open.

**Agent half.** Following the template body, the agent:

1. groups the lines by cause;
2. appends new evidence for a cause an open `autofix/` ticket already covers
   to that ticket's blackboard, instead of filing a second draft;
3. files one draft per remaining cause with the job's `draft.py`;
4. finishes with `coga mark done`.

It does not investigate or change code (finding the fix is the draft's work),
edit the tickets it reads, open a PR or push. The session-end publish
([coga/git](../../git/SKILL.md)) commits the drafts and the appended notes.

The agent half needs a TTY. Run unattended with problem lines, the agent
phase is refused and the runner blocks the run with that reason, keeping the
worklist on its blackboard. A blocked autofix run is skipped like any other
open run until its owner resolves it.

### `draft.py`

The run copies only `ticket.py`, so the worklist names `draft.py` in the job's
definition directory (a local override first, else the package):

```sh
python <definition dir>/draft.py --title "<imperative title>" --description-file <file>
```

It creates an `active` ticket under `coga/tasks/autofix/`, owned by the
current user, and prints its ref. With a workflow and a description it is
launchable at once, so a bare [megalaunch](../../megalaunch/SKILL.md) sweep
can pick it up:

- **Workflow.** `code/with-review` when an `other-agent` peer resolves for the
  default agent on this machine, else `code/with-self-review`.
- **Contexts.** The repo's `[autofix] contexts`.
- **Description.** The file's text, with headings shifted so the shallowest is
  `###`: a `#` or `##` line would end the ticket's `## Description`
  ([coga/tickets](../../tickets/SKILL.md)). Fenced code is left alone.

A draft for a blocked recurring run says in its done criteria to delete that
run (`coga delete recurring/<name>`) once fixed, so the template stops being
skipped.

## `[autofix] contexts`

Optional and shared-only in `coga.toml`: a list of non-empty context refs, for
example `contexts = ["coga/upstream", "team/triage"]`. `draft.py` attaches them
in declaration order to every new draft; existing tickets keep their contexts.
Every ref must resolve at config load through the
[context layout](../../context-layout/SKILL.md): the effective local root
(including `[layout] contexts`) first, the bundled fallback only when the local
artifact is absent. An invalid local override is an error even when a bundled
copy exists, and a missing ref stops every config-loading command. `contexts`
is the table's only key.

## Template damage

The runner, not this job, checks every run for damage. Immediately before
dispatch it snapshots the template's Description (the bytes above its single
blackboard fence) and compares after the firing. A change, or a template no
longer readable with exactly one fence, records `damaged-template` in the
run's outcome line and prints a red warning. `coga validate` separately
reports `recurring-template-fence`. Repair the template from Git history
before the next firing, and keep cross-run notes below the single fence:
merely appending a fence would turn the last run's output into the next run's
instructions.
