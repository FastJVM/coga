---
name: coga/steps/code/peer-review
description: Independently review the committed change and record the reviewed head.
---

Read the ticket and its `## Dev` record. Switch to the recorded branch
if needed and stop if Git refuses. Read `coga/git` and
`coga/pr-publication/preparation`.

Review the full diff against the recorded base, in this session: do not start
another agent CLI from its shell
([coga/sandboxes](../../../sandboxes/SKILL.md#restricted-sandboxes)). Check normal entry points,
behavioral changes, data compatibility and failure paths. Run the required
verification. Discuss blockers through session conduct.

Fix a must-fix finding without asking when the correction only makes the
change do what the ticket, its recorded decisions and its contexts already
require. For example, a reproduced leak past an approved redaction rule is
a defect: fix it. Ask the owner through session conduct before a fix that
settles a question those sources leave open, or that changes something
they settled. Examples are changing what the approved redaction policy
keeps or drops, widening scope, or altering a contract the ticket did not
mention. Commit each correction, then review and verify the resulting head.

Permission to correct code does not extend to dropping commits. Add
corrections as new commits, and do not amend or squash commits the remote
already has. To reconcile with the base, run the local or packaged
`git/ticket-enter/run.py rebase` with the ticket environment, which keeps
the live ticket. Do not push the rebased branch by hand: the step's exit
script pushes it with a lease and a reflog check, so a remote commit your
branch does not include stops the push instead of being lost
([step scripts](../../../git/step-scripts/SKILL.md#branch-step-scripts)). If a
rebase or push would discard a commit on the remote branch or the base,
stop and ask the owner. Review and verify the rebased head before
recording `reviewed:` and `## PR`.

Record the review method, actual reviewer identity, conclusions and
verification receipts in `## PR`. Record the approved full HEAD OID as
`reviewed:` under `## Dev`, preserving the other fields. Stop when you
cannot approve that head. Otherwise bump with the handoff ready.

The step assigns a reviewer role. In the review receipt, record the actual reviewer
identity and disclose any overlap with the implementation session.
