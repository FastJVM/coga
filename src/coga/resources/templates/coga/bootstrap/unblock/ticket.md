---
title: Answer open blockers
---

Use `coga unblock <task> --answer "…"` to record one answer for every open ask.
Omit `--answer` to see the asks and enter an answer. Use `coga unblock --all`
to walk blocked tickets in turn. A blank answer skips that ticket. If a
ticket fails validation, the batch reports it and continues. If the open asks
change while you are answering, the script asks you to review them again.

A blocked ticket must pass validation. It returns to `active` at its
existing step; unblock does not check launch readiness, so a stub released
this way is refused by `coga launch` until it is ready. Active tickets can
also receive answers while keeping their status. Each resolution writes the local
ticket once and records the answer under the configured human in the audit log.

To customize the prompts, selection or answer handling, copy the packaged
`bootstrap/unblock/` directory to `coga/bootstrap/unblock/` in your repo
(`bootstrap/unblock/` in a root layout). Edit the sibling `ticket.py`. The
local copy takes precedence for both forms and stays in place on upgrade.
Remove the override to use the installed version again.
