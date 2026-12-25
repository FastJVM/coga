---
title: Answer open blockers
---

Use `coga unblock <task> --answer "…"` to record one answer for every open ask.
Omit `--answer` to see the asks and enter an answer. Use `coga unblock --all`
to walk blocked tickets in turn. A blank answer skips that ticket. If a
ticket fails validation, the batch reports it and continues. If the open asks
change while you are answering, the script asks you to review them again.

An answer returns a blocked ticket to `active` at its existing step. A missing
workflow definition can be repaired before the next launch. Other validation
errors still require repair before unblock. Active tickets can
also receive answers while keeping their status. Each resolution writes the local
ticket once. The audit log and the resolved ask credit whoever ran the command:
the agent when it runs in a supervised `coga launch` session, otherwise the
configured human. An agent relaying a person's answer is still credited as the agent.

To customize the prompts, selection or answer handling, copy the packaged
`bootstrap/unblock/` directory to `coga/bootstrap/unblock/` in your repo
(`bootstrap/unblock/` in a root layout). Edit the sibling `ticket.py`. The
local copy takes precedence for both forms and stays in place on upgrade.
Remove the override to use the installed version again.
