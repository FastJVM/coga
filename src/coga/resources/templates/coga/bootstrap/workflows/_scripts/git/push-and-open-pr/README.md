---
name: git/push-and-open-pr
description: Push the recorded ticket branch, open or reuse its pull request, and advance the workflow.
---

Use this script as a workflow `run: git/push-and-open-pr` step. Commit
implementation changes before entering the step. The script uses the current
ticket environment and the `branch:`, `remote:` and `base:` fields in
`## Dev`. It refuses uncommitted changes outside `coga/tasks/**` and
`coga/log/**`, pushes the branch, opens or reuses its pull request, records
the URL as `pr:` in `## Dev`, and runs `coga bump` as its last action. The
workflow's `exit` script then makes the handoff commit and publishes the
ticket state ([coga/git](../../../../contexts/coga/git/SKILL.md)).

Before pushing, it fetches `<remote>/<base>` and lists the paths every branch
commit since their merge base touched. When none lies outside
`<coga root>/tasks/**` and `<coga root>/log/**` (or there are no commits), the
script compares the paths changed between the merge base and HEAD with the
fetched base. If any still differ, it stops before closing or deleting the
branch. Reconcile the listed files on the base, publish them, and rerun
`coga launch <slug>`. See [Branch to merge](../../../../contexts/coga/git/SKILL.md#branch-to-merge)
for how step and session publication divide the work.

When those changes are already on the base or there are none, the script
records `pr: none (no diff; deliverables on <base>)` under `## Dev`, runs
`coga mark done <slug> --message "no PR diff; deliverables already on <base>;
see blackboard"` (whose `exit` publishes the ticket and switches to the base),
and deletes the branch locally and on the remote. A failed delete prints a
warning and the close still succeeds. A branch with any other commit, even
one a later commit reverts, takes the normal path; if `gh pr create` then
fails, the script stops with a message naming the next step.
