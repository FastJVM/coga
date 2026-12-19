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
step: 4 (review)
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

pr: https://github.com/FastJVM/coga/pull/1375
branch: coga/make-push-and-open-pr-handle-a-ticket-branch-wit
base: main
remote: origin
reviewed: d5e6716fca653bc58940a7b64e286c7138f6eb29

## Implement handoff

- `mark done` from a `run:` script was verified to behave like the old
  `coga bump` call. It checks `exit` first, runs `exit` after the
  transition (publishing the ticket and returning to the base), and credits
  the close to `system` because `SCRIPT_TASK_ENV` is set. With
  `SENTINEL_ENV=""` set by `launch_script`, both the command and the
  script's `main()` request a marker but neither writes a sentinel file.
  It bypasses the `requires: pr` gate, and
  `launch_script` stops the chain on the terminal status. The end-to-end
  test `test_pr_step_closes_only_when_ticket_state_survives_branch_deletion`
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

## Peer review findings

- Codex independently reviewed Claude's seven-file diff at d61edcce.
  The 28 focused tests passed. Repeating the launch test with the other
  ticket committed before the first bump reproduced data loss. The ticket
  became done and both branch refs disappeared, but origin/main retained
  the other ticket's old body. Step exit publishes only this ticket and
  session exit publishes uncommitted changes. Neither publishes another
  ticket committed exclusively to the branch.
- Confirmed in a scratch repo that the NUL-delimited original history scan stripped
  a literal leading newline from `\ncoga/tasks/file` and misclassified the
  path as ticket state.
- Scoped validation passed. Repository validation exited 1 with five errors
  in idle-repo-issue and 57 warnings. The implement receipt incorrectly
  described that validation as passed.
- The owner approved stopping on unpublished state, literal path handling,
  the ticket-enter rebase and a push lease pinned to d61edcce. The rebase
  preserved the ticket, events and log byte for byte. Commit d5e6716fc
  fixes both reproductions. The two affected test modules passed (71 tests).
  Scratch Git checks covered a nested root, published and unpublished log
  deletions, unrelated base changes, a merged non-state path, a rename into
  state, and an unpublished mode change.
- The pinned push updated only the ticket branch from d61edcce to d5e6716fc.
  The repository validation findings match the base. A scratch export of
  41d252846 with its own validator reported only one additional warning
  because the export lacked the untracked user config. Native Windows and
  macOS verification remains deferred to release.

## PR

```yaml
title: Close tickets without a PR when all branch work is published ticket state
author: claude
author_evidence: >-
  Claude Code (claude-opus-5-5) implemented the change in an attended
  session. Codex made the review corrections in d5e6716fc.
head: d5e6716fca653bc58940a7b64e286c7138f6eb29
base: 41d252846de7edaa82724d17c75e274b7d63f24f
depth: deep
rationale: >-
  Review the decision to bypass owner review and delete both branch refs.
  The original implementation could discard a committed edit to another
  ticket. The regression test now verifies that both refs survive that case.
implementation: >-
  The PR step fetches the base and checks literal paths in every branch
  commit. Any non-state path keeps the normal PR flow, even after a revert.
  Failed PR creation gives retry and manual closure instructions. For
  state-only history, each path changed between the merge base and HEAD
  must match the fetched base. The script then records the no-PR outcome
  under `## Dev` and marks the ticket done with a pointer to the blackboard.
  After step exit publishes the ticket and returns to the base, it deletes
  the local and remote branches. Cleanup failures warn.
deviations: >-
  The owner approved stopping on unpublished committed state after review
  reproduced data loss. The script names the differing paths and leaves
  the ticket active for reconciliation.
limitations: >-
  A newer base edit to a path changed by a state-only branch also requires
  reconciliation. Other tickets' working edits rely on session publication.
  GitHub calls were stubbed. Native Windows and macOS runs are deferred
  to release.
files:
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/push-and-open-pr/run.py: >-
    Check branch history and publication, close and clean up eligible branches,
    and explain failed PR creation.
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/push-and-open-pr/README.md: >-
    Document the close, refusal and recovery paths.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: >-
    Explain step and session publication, the no-PR record and branch cleanup.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/pr-publication/SKILL.md: >-
    Link the no-PR case to the Git contract.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/implement/SKILL.md: >-
    Record outstanding owner decisions before a tasks-only handoff.
  tests/test_open_pr.py: >-
    Exercise a fresh fetch, cleanup warnings, invalid branch records, literal
    paths, reverted code, PR creation failure and retry.
  tests/test_ticket_enter_exit.py: >-
    Exercise the launch chain with working edits and branch-only commits
    to another ticket against a bare Git remote.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: d5e6716fca653bc58940a7b64e286c7138f6eb29
  base: 41d252846de7edaa82724d17c75e274b7d63f24f
  detail: >-
    Codex reviewed the full seven-file diff and traced script dispatch,
    completion signaling, publication and cleanup. No overlap with Claude's
    implementation session. Codex authored and self-reviewed the corrections,
    reran both reproductions and reviewed the final diff. No outstanding
    findings on this change.
checks:
  - command: 'TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider'
    status: passed
    head: d5e6716fca653bc58940a7b64e286c7138f6eb29
    base: 41d252846de7edaa82724d17c75e274b7d63f24f
    detail: >-
      Pop!_OS 24.04 LTS on Linux, Python 3.12.12. 3191 passed, 27 skipped,
      0 failed in 246.45s.
  - command: 'PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_ticket_enter_exit.py tests/test_open_pr.py'
    status: passed
    head: d5e6716fca653bc58940a7b64e286c7138f6eb29
    base: 41d252846de7edaa82724d17c75e274b7d63f24f
    detail: >-
      Pop!_OS 24.04 LTS on Linux, Python 3.12.12. 71 passed, 0 skipped,
      0 failed in 28.75s on the identical tree before commit.
  - command: 'git diff --check origin/main...HEAD'
    status: passed
    head: d5e6716fca653bc58940a7b64e286c7138f6eb29
    base: 41d252846de7edaa82724d17c75e274b7d63f24f
    detail: "No whitespace errors."
  - command: 'PYTHONPATH=$PWD/src .venv/bin/coga validate --task "$COGA_TASK_SLUG" --json'
    status: passed
    head: d5e6716fca653bc58940a7b64e286c7138f6eb29
    base: 41d252846de7edaa82724d17c75e274b7d63f24f
    detail: "One ticket validated with no issues."
  - command: 'PYTHONPATH=$PWD/src .venv/bin/coga validate --json'
    status: failed
    head: d5e6716fca653bc58940a7b64e286c7138f6eb29
    base: 41d252846de7edaa82724d17c75e274b7d63f24f
    detail: >-
      Exit 1. Five errors on idle-repo-issue (four legacy skills keys and
      missing implement instructions), 57 warnings. All were reproduced
      with the validator and ticket tree from the base. No new issues.
```
