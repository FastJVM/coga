---
name: coga/pr-publication
description: Open a reviewable PR using the declared Git workflow script and the ticket's evidence.
---

# Open the ticket's PR

Use `run: git/push-and-open-pr` in a code workflow. It reads the ticket's
`## Dev` record, pushes the recorded branch, opens or reuses its PR, records
`pr:`, and bumps; it makes no commit itself.
The human and agent responsibilities are in [coga/git](../git/SKILL.md).

The script requires committed implementation changes. It pushes the branch
and checks GitHub for a PR on the recorded branch. It reuses an open PR on the
recorded base and readies a draft. A closed PR, wrong base, or failed Git or
GitHub operation stops the step. An already pushed branch or open PR can be
reused when retrying a partial run. Configure push access and authenticate
`gh` beforehand. A branch whose commits touch only ticket state has no PR
diff; the script closes the ticket instead of opening a PR, as
[coga/git](../git/SKILL.md#branch-to-merge) describes.

For a new PR the script renders the ticket's request, actual files changed,
and recorded evidence. Review and checks apply to their recorded revisions.
Follow [PR preparation](preparation/SKILL.md) for the evidence schema and
review recommendations.
