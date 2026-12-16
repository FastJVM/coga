---
name: coga-dev/recurring/verify
description: Fire a Coga recurring job to exercise a change to a template, its `ticket.py`, or the recurring wiring, either side-effect-free against a disposable remote or for real against the hosting remote, then inspect the run outcome line, run ticket (if left open) and run record for the actual executor and outcome.
---

# Verify a recurring template

`coga recurring launch <name>` runs in a temporary worktree at a fresh
fetch of `<remote>/<base>` and pushes everything the run changed there when
it ends ([checkout policy](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md#checkout-policy)).
It never reads or changes your checkout, whatever its branch or edits, so
the candidate **template** must be on the remote's base to be exercised; a
local uncommitted template is invisible to the run. The candidate
**package** is whatever the invoking `python -m coga.cli` imports, since the
worktree's child runs the same interpreter with the same `PYTHONPATH`. A
repository without a remote refuses. Pick one of two routes:

- **Side-effect-free.** Build a disposable workspace whose `origin` is a
  disposable bare repository, commit and push the candidate template to its
  base, and run `python -m coga.cli recurring launch <name>` with the
  candidate package on `PYTHONPATH`. Inspect the result on that bare
  remote; repeat by launching again.
- **Real publication.** Land the candidate template on the hosting remote's
  base and run the candidate package from any checkout of the repository.
  The run records `serviced_period:` and an outcome line and pushes them, so
  use this route only when a real run for the current period is wanted.

In either route, inspect the local-first template selection, its workflow
and required secrets first, and use the repo's supported test environment
for real effects. `coga recurring list` shows the templates and current
periods.

A finished run is deleted at completion, so inspect its `run <period> ...`
outcome line in the session log (`coga/log/<session-id>.log`) and the run
record on the remote's base (pull, or `git show <remote>/<base>:<path>`); a
run left open is blocked and published there with its reason. Stop on an error and preserve the relevant state and evidence.
