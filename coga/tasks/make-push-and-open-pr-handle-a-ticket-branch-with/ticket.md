---
title: Make push-and-open-pr handle a ticket branch with no PR diff
status: active
owner: nicktoper
created: 2026-12-18 10:46
agent: claude
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: implement
    contexts:
    - coga/steps/code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    contexts:
    - coga/steps/code/peer-review
    assignee: other-agent
  - name: push-and-open-pr
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
step: 2 (peer-review)
---

## Description

Reported from solarmonero, 2026-12-18. Ticket `attach-the-slices-native-route-context-to-the-open` (workflow `code/with-review`) only edited other tickets' `contexts:` and bodies under `coga/tasks/**`. As `coga/git` "Branch to merge" says since PR #1311, such work has no PR diff: `git/ticket-exit` publishes it to the base, and the ticket branch ends at the base commit.

Step 3 (`run: git/push-and-open-pr`, `requires: pr`) then pushed the branch and `gh pr create` failed with `GraphQL: No commits between main and coga/... (createPullRequest)`. Script exit 1, with no explanation of what the human should do next. The owner had to `coga mark done` by hand, then switch to the base and delete the empty branch locally and on the remote. This is the second case after `refresh-the-v1-microkernel-task-readmes-after-the` (W49). Dream-filed "attach the context" tickets hit it every time.

Target: `src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/push-and-open-pr/run.py` and its README.

### Decision (owner, 2026-12-18): close automatically

When the branch has no PR diff, `push-and-open-pr` closes the ticket itself instead of failing. Why: `git/ticket-exit` publishes `coga/tasks/**` edits to the base at every step change, so by step 3 the deliverables are already live and peer review has checked them. The owner's `review` step would gate nothing.

Requirements:
- **Detect conservatively.** Before pushing, fetch, then compare HEAD against its merge base with `<remote>/<base>`. Close automatically only when no commit on the branch touches a path outside `<coga root>/tasks/**` and `<coga root>/log/**`. Anything else continues on the normal path: push, then open the PR. If the PR still cannot be created there, fail with an actionable message, never a bare `gh` error.
- **Record and close.** Write a blackboard note under `## Dev` (for example `pr: none (no diff; deliverables on <base>)`, or another field that `coga/git` documents). Then `coga mark done <slug> --message "no PR diff; deliverables already on <base>; see blackboard"`. First verify that `mark done` works from a workflow `run:` script the way the current `coga bump` call does: supervisor sentinel and done marker, `exit` script publication, and the return to the base. If it does not, fix that or choose the closest supported path, and record which.
- **Keep owner decisions visible.** The done notification must say there was no PR and point to the blackboard, so open owner choices recorded there are not lost.
- **Delete the empty branch** locally and on the remote, once `exit` has switched to the base. Branches are ephemeral; the ticket text is the durable record (coga principles), so the delete needs no extra safeguard. If it fails, warn and do not fail the close.
- **Docs and tests.** Update the script README, and `coga/git` "Branch to merge", to state this behavior. Add tests for the empty-branch close, for the case where a branch with a non-state commit is not closed, and for the delete-failure warning.

Also check whether `implement` or `peer-review` should note a tasks-only deliverable earlier.

## Context

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, stale notes, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal stub has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: active                         # CLI state: active, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
    agent: codex                           # Optional configured main agent; launch supplies the default if absent.
    contexts:                              # Optional knowledge to include in every launch; attach only what is needed.
      - service/retries
    workflow: code/with-review             # Bare reference or null; launch freezes it into the mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow and a non-empty Description must be in place before launch.
Creation with --workflow, or launching with a bare reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      enter: git/ticket-enter              # Optional step scripts: run.py before each step,
      exit: git/ticket-exit                #   and after each step change.
      steps:
        - name: implement                  # Ordered step name.
          contexts:                        # Optional procedure contexts for this step; else its inline section.
            - coga/steps/code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                      # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
A workflow run: selects a script for its step. A sibling ticket.py supplies the default script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents launch while it is empty. Actual
values live below the extensions marker comment in the YAML header. Preserve
them; do not invent extension fields or change their definitions in config.

The recurring runner writes delegate on recurring run tickets. It
names the parent template's frozen bootstrap/<name> target.

BLACKBOARD (BELOW THE FENCE)
Keep current decisions and their reasons, verification, next actions, and
blockers here. Update current values in place instead of appending stale copies.

Optional ## Dev records branch:, base:, remote:, reviewed: (the commit OID),
and pr: (the full /pull/ URL). Write one field per line and omit unknown
values. coga/git owns the fields and the workflow that writes them.

Optional ## PR: one fenced YAML mapping of PR-preparation receipts (title,
author, head/base OIDs, review depth, files, review, checks). Record only actual
implementation and evidence, never placeholders; coga/pr-publication/
preparation owns the fields and the publishing workflow the review rules.

Optional ## Blockers, ## Blocker reminders and ## Blocker checks are
CLI-maintained. Preserve blocker IDs, timestamps, actor names, resolved
answers, reminder fingerprints with last_reminded timestamps, and ask keys
with last_checked timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/make-push-and-open-pr-handle-a-ticket-branch-wit
base: main
remote: origin

## Implement handoff

- `mark done` from a `run:` script was verified to behave like the old
  `coga bump` call. It checks `exit` first, runs `exit` after the
  transition (publishing the ticket and returning to the base), and credits
  the close to `system` because `SCRIPT_TASK_ENV` is set. With
  `SENTINEL_ENV=""` it emits no done marker of its own; the script's
  `main()` emits it. It bypasses the `requires: pr` gate, and
  `launch_script` stops the chain on the terminal status. The end-to-end
  test `test_pr_step_closes_a_ticket_state_only_branch_and_deletes_it`
  covers this through `coga launch`.
- `pr: none (...)` is safe to write: `blackboard._normalize_dev_field` drops
  any non-URL `pr:` value, so `close-merged`, the step gate and reruns all
  read it as "no PR".
- Earlier note: implement now tells agents that a tasks-only deliverable
  leaves nothing to commit, and that any decision the owner still owes goes
  on the blackboard. Peer review needed no change, because it reviews
  whatever the diff is.
- `coga validate --json` reports errors only on the unrelated ticket
  `idle-repo-issue` (legacy `skills:` step keys); they predate this work.
- Native Windows/macOS runs are deferred to release, per coga-dev/testing.

## PR

```yaml
title: Close a ticket-state-only branch in push-and-open-pr instead of failing
author: claude
author_evidence: >-
  Attended implement session run by Claude Code (claude-opus-5-5); owner
  approved the plan in-session.
head: d61edcce872320aac9adaea54d05b8ff0809c68a
base: 220b8391e33cc2e9564ce3afd48eda169dc9352a
depth: skim
rationale: >-
  Bounded change to one workflow script. Read the detection rule: per commit,
  any path outside coga/tasks/** or coga/log/** keeps the normal PR path. Also
  read how the close reuses `coga mark done` and the `exit` script.
implementation: >-
  Before pushing, push-and-open-pr fetches <remote>/<base>. It then lists the
  paths touched by every commit since the merge base (git log --name-only
  --no-renames -m). If all of them are ticket state, it records
  `pr: none (no diff; deliverables on <base>)` under ## Dev and runs
  `coga mark done` with a message saying there was no PR and pointing to the
  blackboard; `exit` publishes the ticket and switches to the base. It then
  deletes the branch locally and on the remote, warning if either delete
  fails. On the normal path, a failed `gh pr create` now raises an
  OpenPrError that names the rerun and mark-done options.
deviations: >-
  None. The closest-supported-path fallback was not needed, because
  `mark done` works from a run script.
limitations: >-
  A branch that adds a code change and later reverts it still takes the PR
  path. This is deliberate, conservative behavior. Native Windows and macOS
  runs are deferred to release.
files:
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/push-and-open-pr/run.py: >-
    Detect a ticket-state-only branch, close the ticket without a PR, delete
    the branch, and make a failed `gh pr create` actionable.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/push-and-open-pr/README.md: >-
    Document the no-diff close.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: >-
    State the no-diff close in "Branch to merge".
  src/coga/resources/templates/coga/bootstrap/contexts/coga/pr-publication/SKILL.md: >-
    Point to the no-diff close.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/implement/SKILL.md: >-
    Tell implement how to hand off a tasks-only deliverable.
  tests/test_open_pr.py: >-
    Cover the state-only close with the delete-failure warnings, the
    non-state-commit path (PR opened, or an actionable failure), and the
    retry-create exit code.
  tests/test_ticket_enter_exit.py: >-
    End-to-end launch through ticket-enter/exit: the run step closes the
    ticket, publishes it and deletes the branch.
review:
  kind: none
  detail: Peer review is the next workflow step.
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: d61edcce872320aac9adaea54d05b8ff0809c68a
    base: 220b8391e33cc2e9564ce3afd48eda169dc9352a
    detail: 3188 passed, 27 skipped (Linux).
  - command: .venv/bin/coga validate --json
    status: passed
    head: d61edcce872320aac9adaea54d05b8ff0809c68a
    base: 220b8391e33cc2e9564ce3afd48eda169dc9352a
    detail: >-
      Only errors on the unrelated ticket idle-repo-issue (legacy skills
      keys), which predate this change.
```
