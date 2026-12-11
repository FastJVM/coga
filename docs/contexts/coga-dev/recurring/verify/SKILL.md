---
name: coga-dev/recurring/verify
description: Fire a Coga recurring job from a separate working copy so a change to a template, its `ticket.py`, or the recurring wiring can be exercised before it merges, then inspect the run outcome line, run ticket (if left open) and run record for the actual executor and outcome.
---

# Verify a recurring template

Verify from the checkout containing the intended template. Inspect the
local-first template selection, its workflow and required secrets. Use the
repo's supported test environment for real effects. `coga recurring list`
shows the templates and current periods. An on-demand
`coga recurring launch <name>` runs the job for the current period and
records local state (`serviced_period:` and an outcome line). Use a separate
working copy for a verification run when the real state or output must
remain untouched.

A finished run is deleted at completion, so inspect its `run <period> ...`
outcome line in the session log (`coga/log/<session-id>.log`) and the run
record; a run left open is blocked and stays on disk with its reason. Stop on an error and preserve the relevant state and evidence.
