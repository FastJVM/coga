---
name: coga-dev/recurring/verify
description: Fire a Coga recurring job to exercise a change to a template, its `ticket.py`, or the recurring wiring, either side-effect-free in a disposable workspace without a hosting remote or for real on the base checkout, then inspect the run outcome line, run ticket (if left open) and run record for the actual executor and outcome.
---

# Verify a recurring template

`coga recurring launch <name>` prepares the checkout before it creates
anything ([checkout check](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md#recurring-step-scripts)):
it refuses a feature or ticket branch, a detached HEAD, or a base ahead of or
diverged from its remote, and fast-forwards the base in place. The run's
exit then publishes the period to the base remote. A feature-branch checkout
cannot run the job, and any checkout of the hosting remote publishes real
state. Pick one of two routes:

- **Side-effect-free.** Build a disposable temporary workspace with no
  hosting remote, place the candidate template there, and run
  `python -m coga.cli recurring launch <name>` with the candidate package on
  `PYTHONPATH`. Without a remote the checkout check is only the base-branch
  rule and exit only deletes a finished run locally, so the run can be
  repeated.
- **Real publication.** Apply the candidate template in the primary checkout
  on the base branch and run the candidate package there. The run records
  `serviced_period:` and an outcome line and publishes them, so use this
  route only when a real run for the current period is wanted.

In either route, inspect the local-first template selection, its workflow
and required secrets first, and use the repo's supported test environment
for real effects. `coga recurring list` shows the templates and current
periods.

A finished run is deleted at completion, so inspect its `run <period> ...`
outcome line in the session log (`coga/log/<session-id>.log`) and the run
record; a run left open is blocked and stays on disk with its reason. Stop on an error and preserve the relevant state and evidence.
