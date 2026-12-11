---
name: git/push-and-open-pr
description: Push the recorded ticket branch, open or reuse its pull request, and advance the workflow.
---

Use this script as a workflow `run: git/push-and-open-pr` step. Commit
implementation changes before entering the step. The script uses the current
ticket environment and the `branch:`, `remote:` and `base:` fields in
`## Dev`. It refuses uncommitted changes outside `coga/tasks/**` and
`coga/log.md`, pushes the branch, opens or reuses its pull request, records
the URL as `pr:` in `## Dev`, and runs `coga bump` as its last action. The
workflow's `exit` script then makes the handoff commit and publishes the
ticket state ([coga/git](../../../../contexts/coga/git/SKILL.md)).
