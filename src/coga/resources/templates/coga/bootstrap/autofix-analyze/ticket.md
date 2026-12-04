---
title: Re-analyze a recorded recurring run
---

# Re-analyze a recorded recurring run

Use `coga autofix-analyze [<run-log.md>] [--agent X] [--dry-run]` to run the
[autofix](../contexts/coga/recurring/autofix/SKILL.md) analysis again over a
run record already on disk. It does not rerun the sweep that produced the
record. Pass a path to choose a record. A relative path resolves against the
directory you run the command from. With no path, it reads the newest
`.coga/recurring-runs/*.md` by file name.

- An `ok` or `duplicate` verdict prints one line and exits 0.
- A problem creates an `active` ticket under `tasks/autofix/`, posts the usual
  notification and exits 0. `--dry-run` prints the problem instead and creates
  nothing.
- `--agent` picks the analyst agent; the default follows `[autofix] agent`,
  then `Config.default_agent()`.
- A missing run log or invalid workspace configuration exits 2. A failed
  analysis exits 1. If notification fails after ticket creation, the command
  reports the failure and exits 1. The created ticket retains the run log.

The command runs as a stateless script: it creates no task for itself, and
`ticket.py` beside this file holds the whole adapter. The analysis and ticket
creation it calls stay in `coga.recurring_autofix`.
