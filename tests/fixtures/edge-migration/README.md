# Legacy migration evidence

These files are archived test baselines, not shipped implementations or
fallbacks.

`dream-old.md` contains the actual dispatch and Phase 1/5 command paragraphs
from the pre-`coga_edge` Dream template, which named the removed `coga run
validate-drift` and `coga run cleanup-orphan-markers` recipes.
`dream-edge.md` is the same resumable period with the dispatch and
`python -m coga_edge.*` passages the next release shipped. The tests reconcile both with the passages
in `coga/edge-code/edge-code-upgrades.md` ("Dissolving `coga_edge`").

`blocker-reminders-old-{705,827}.py` are the two stock shims shipped at
`src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.py`.
PR 705 used a direct import (commit `df1d06022`, blob `6f84c3843db5`).
PR 827 used `runner.run_recipe` and bumped the period itself (commit
`368ae080b`, blob `035f27cb0bcf`).

`blocker-reminders-edge.py`, `ticket-edge.py` and `ticket-exit-edge.py` are
the last shipped `coga_edge` generations of
`recurring/blocker-reminders/ticket.py`, `bootstrap/ticket/ticket.py` and
`bootstrap/skills/git/ticket-exit/run.py` (commit `65e87e8dc`).
