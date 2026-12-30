---
schedule: "0 7 * * *"
schedule_comment: "Every day at 7am - file draft tickets for problems found in the logs"
title: "Autofix"
# No `workflow:`: the run is the one-step `recurring/body`. Its reserved
# `ticket.py` sibling is the deterministic half and runs first; the agent
# half below runs only when that script leaves the step open. The sweep
# launches this job after every other due job (`recurring.LAUNCH_LAST`).
---

## Description

Read Coga's logs and file a draft `autofix/` ticket for each real problem.

### What the script already did

`ticket.py` read every event log — each ticket's `events.log`, the session
logs under `coga/log/` and the retired logs under `coga/log/retired/` — and
kept the problem lines since this job last
finished: tracebacks and crashes, error lines, nonzero script exits,
timeouts, the sweep's `failed`/`skipped` outcome lines, and usage records of
failed sessions. With none, it completed this run and you are not running.

The list is on this run's blackboard under `## Autofix worklist`, with the
open `autofix/` tickets and the exact `draft.py` command to use.

### What you do

1. Group the problem lines by cause. The same traceback from several runs, or
   a template failing every day, is one cause.
2. For a cause an open `autofix/` ticket already covers, append the new
   lines (time, ref, log file and the key message) under a dated note on
   that ticket's blackboard. Do not file a second draft.
3. For every other real cause, write its description to a file under
   `$TMPDIR` and file one draft with the listed `draft.py` command. The
   helper picks the workflow, attaches `[autofix] contexts` and fixes
   heading depth. The title is one imperative line naming the fix, at most
   70 characters. The description says what failed, quotes the evidence
   (log file, ref, time, the traceback's last lines) and how to tell it is
   fixed. When the cause is a blocked recurring run, its done criteria
   include deleting that run once fixed (`coga delete recurring/<name>`), so
   the template stops being skipped.
4. Leave a routine owner ask to `recurring/blocker-reminders`. Before
   filing a draft for a failed or skipped run, identify the execution
   problem in its logs. An expected interruption or owner pause needs
   no draft.
5. Finish with `coga mark done <this run's slug>`.

Work from the logs and the tickets they name. Do not investigate or change
code: finding the fix is the draft's work. Never edit the tickets you read,
other than appending evidence to an open `autofix/` ticket's blackboard;
never open a PR or push. The recurring worktree's final push publishes the
drafts and the appended notes (`coga/recurring`, "Publication").

<!-- coga:blackboard -->

This blackboard persists across every run of this recurring job. The job
keeps no state here: each run reads its window from the logs.
