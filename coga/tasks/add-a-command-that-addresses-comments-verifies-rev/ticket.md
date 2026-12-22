---
title: Add a command that addresses comments, verifies, reviews and merges every open
  PR
status: active
owner: nicktoper
created: 2026-12-19 16:29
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

Owner request (2026-12-19, during reconcile-an-already-published-ticket-branch-witho). Add one command that, in a single sweep over every open pull request on the repository, does all of the following per PR: address the unresolved review threads and unanswered PR comments (apply fixes, push, reply); evaluate the PR and verify its checks (run the repo's checks and tests on the PR head and record the results); review the PR; and merge it itself once the review and evaluation pass, the way the code/agent-merge workflow merges. It must also be runnable as a daily recurring job. It replaces the address-pr-comments command and recurring sweep, which delete-address-pr-comments-step-context-command-ti removes; coordinate the order of the two so the repo is never left without a PR sweep. Settle in design: how a PR that fails evaluation or review is reported and left unmerged, how the pushes reconcile with the base (git/ticket-exit pushes with --force-with-lease after this ticket's change), what the owning ticket's final owner gate does after the command merges (coga close-merged), and whether this is a command ticket under bootstrap/ plus a recurring template, per the microkernel rule in coga-dev/microkernel.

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

## Design decisions (owner, 2026-12-20, attended implement session)

- Name: `merge-prs` — command ticket `bootstrap/merge-prs` (agent-backed, no
  `ticket.py`, no command handler), alias `merge-prs = launch bootstrap/merge-prs`,
  recurring template `recurring/merge-prs` with `delegate: bootstrap/merge-prs`,
  daily. Same shape as `resolve-conflicts`; microkernel: argv alias + edge ticket.
- Per PR: skip (draft/fork/base/conflicting/human-review/in-progress) →
  address comments (marker + exact lease, mechanics owned inline because the
  step context is being deleted) → review → verify locally before push
  → check GitHub and recheck eligibility → merge like `code/merge-pr` (`--match-head-commit`).
- Review failure: fix clear in-scope defects, re-verify, then merge; ambiguous
  findings get one marker comment keyed to the head OID and the PR stays
  unmerged (`review-failed` / `verify-failed` / `needs-human`).
- Merge scope: only PRs whose owning ticket (matched by `pr:` URL) is on its
  final owner-held step, or PRs no ticket owns. Other ticket steps →
  `skipped-in-progress` (covers agent-merge's own merge step).
- Owner gate: after all PRs the sweep runs `coga close-merged` once.
- Ordering: this ticket switches `coga/recurring/jobs.toml` and
  `FRESH_RECURRING_SELECTION` from `address-pr-comments` to `merge-prs` and
  honours the legacy `coga:address-pr-comments` reply marker; the deletion
  ticket then removes the old files. Never two sweeps answering one comment.
- Base reconciliation: pushes go only to PR heads under an exact lease; `main`
  untouched. A stale local ticket branch's later push is rejected by the remote.

## Dev

pr: https://github.com/FastJVM/coga/pull/1389
reviewed: 6209084590a478c18c73aff5afad51a0091ed6a6
branch: coga/add-a-command-that-addresses-comments-verifies-r
base: main
remote: origin

## Implement handoff

- Implemented in the attended implement session (claude, Opus 5.5) after the
  owner chose the design above through four questions.
- Command ticket is self-contained: it restates the GraphQL thread query, the
  reply mutation and the exact-lease push, so the deletion ticket can remove
  `coga/steps/code/address-pr-comments` without breaking it.
- `coga/recurring/jobs.toml`: `address-pr-comments = false` (explicitly
  disabled), `merge-prs = true`. `FRESH_RECURRING_SELECTION` drops
  `address-pr-comments` and adds `merge-prs`. All `address-pr-comments` files,
  its alias and the tests that cover them stay in place for
  `delete-address-pr-comments-step-context-command-ti`. That ticket should now also delete the
  `address-pr-comments = false` line and the `coga:address-pr-comments`
  legacy-marker clause in `bootstrap/merge-prs` once old replies no longer
  matter (owner's call), and land **after** this one.
- The merge-prs recurring carrier is lazy (created on first admitted run), so
  it is listed in `LAZY_STATE_CARRIER_COUNTERPARTS`.
- Docs: coga/cli, coga/git, coga/workflows (Code review gate),
  coga/extension-model, coga/notifications/producers, and
  coga-dev/current-direction (the human-review-gate decision now records the
  merging sweep). coga-dev/microkernel needs no change (edge ticket + alias).
- Limitation: the sweep is an agent prompt. No end-to-end run against live
  PRs was done; tests cover the prompt, wiring, packaging and recurring closure.
- Ticket-exit note: `git/ticket-exit` currently pushes plain
  `git push <remote> <branch>`, not `--force-with-lease`. Either way, a stale
  local ticket branch is rejected rather than discarding sweep commits.

## Peer review

Codex reviewed Claude's initial diff and reproduced the detached-HEAD
refusal in a disposable recurring run. The owner asked to fix the findings.
The correction keeps publication with the runner, isolates PR edits, keeps
open decisions across retries and verifies current eligibility and merge
outcome. Rebased via git/ticket-enter and pushed the reviewed head using an
exact lease against bd111c7ff370aef13346260e4a4cc15fae46974e. The upstream
matches the approved head. PR preparation renders with all 25 files covered.

The initial Linux review on bd111c7ff370aef13346260e4a4cc15fae46974e
(Pop!_OS 24.04 LTS, Python 3.12.12, PYTHONPATH=$PWD/src .venv/bin/python
-m pytest -q) passed 3188, skipped 27, failed 0 in 231.65s. Current receipts
follow. Both repo validation errors also occur on the base, on tickets
session-publish-refuses-a-carried-ticket-on-its-ow and
session-publish-refuses-mergeable-state-on-a-stale.

## PR

```yaml
title: Add merge-prs to address, verify, review and merge open PRs
author: claude
author_evidence: >-
  Claude Opus 5.5 implemented the owner-approved design. Codex authored
  the peer-review corrections and their tests in the review session.
head: 6209084590a478c18c73aff5afad51a0091ed6a6
base: c8ef6c8a03a321e1ed8a2dbdd703a724afda7ad3
depth: deep
rationale: >-
  The sweep can merge open PRs and finish tickets at the owner gate.
  Review the authority checks and the detached publication path.
implementation: >-
  The agent command coga merge-prs [PR] and its daily delegate address
  review comments, verify and review the head, and merge eligible PRs
  targeting main with --match-head-commit. The sweep holds unresolved
  decisions and confirms the merge state. It runs close-merged once.
  Matching ticket closures travel with the recurring batch.
deviations: >-
  The command stays at the edge. Two scripts share the runner's publication
  target because recurring work uses detached HEAD. The companion deletion
  ticket must follow this change. The previous job is disabled here.
limitations: >-
  No live GitHub writes or real agent sweep were exercised. GitHub behavior
  is prompt-driven. The daily agent job requires a terminal. Windows and
  macOS verification are deferred to release.
files:
  coga/recurring/jobs.toml: "Disable address-pr-comments and select merge-prs in this repo."
  docs/contexts/coga-dev/current-direction/SKILL.md: "Record the owner's merging-sweep decision beside the human review gate."
  docs/contexts/coga-dev/internals/recurring-admission/SKILL.md: "Document how the runner passes its publication target to the child."
  src/coga/aliases.py: "Add the merge-prs default alias."
  src/coga/commands/update.py: "Fresh repos select merge-prs instead of address-pr-comments."
  src/coga/recurring_checkout.py: "Expose the publication remote and base only to consumers in the recurring root."
  src/coga/resources/templates/coga/bootstrap/close-merged/ticket.md: "Describe eligibility and publication in detached recurring runs."
  src/coga/resources/templates/coga/bootstrap/close-merged/ticket.py: "Require a matching publication target before closing in the recurring worktree."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: "List the merge-prs verb."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/extension-model/SKILL.md: "Name merge-prs as a shipped agent command ticket."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Describe sweep merges and how the recurring runner publishes completed PR tickets."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/producers/SKILL.md: "merge-prs is a silent delegated template."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Code review gate notes the merging sweep."
  src/coga/resources/templates/coga/bootstrap/merge-prs/ticket.md: "The new command contract."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/README.md: "Link the detached recurring publication rule."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/run.py: "Leave matching completed PR tickets for the recurring publication."
  src/coga/resources/templates/coga/recurring/merge-prs/ticket.md: "Daily delegated recurring template."
  tests/required_package_resources.txt: "Require both new package owners."
  tests/test_aliases.py: "Alias rewrite keeps the PR selector."
  tests/test_compose.py: "Verify markers and ordering in both attended and recurring prompts."
  tests/test_packaging.py: "Contract pins, lazy carrier, installed-wheel parent list."
  tests/test_recurring.py: "Delegated period inherits repo routing for merge-prs too."
  tests/test_recurring_state.py: "merge-prs is a bundled recurring job."
  tests/test_recurring_worktree.py: "Exercise real Git publication and mark done with fake GitHub responses."
  tests/test_validate.py: "merge-prs is an accepted shipped delegate target."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 6209084590a478c18c73aff5afad51a0091ed6a6
  base: c8ef6c8a03a321e1ed8a2dbdd703a724afda7ad3
  detail: >-
    Codex independently reviewed Claude's implementation with no session
    overlap. I wrote and self-reviewed the corrections, reread the full
    25-file diff and traced both launch paths, repeated decisions, stale
    heads, check failures, queued merges and owner gates. No open findings.
checks:
  - command: "PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q"
    status: passed
    head: 6209084590a478c18c73aff5afad51a0091ed6a6
    base: c8ef6c8a03a321e1ed8a2dbdd703a724afda7ad3
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.12.12. 3191 passed, 27 skipped in 246.80s, 0 failed. Includes real recurring publication to a temporary bare remote and simulated gh."
  - command: "PYTHONPATH=$PWD/src .venv/bin/coga validate --task \"$COGA_TASK_SLUG\" --json"
    status: passed
    head: 6209084590a478c18c73aff5afad51a0091ed6a6
    base: c8ef6c8a03a321e1ed8a2dbdd703a724afda7ad3
    detail: "One ticket checked, no issues."
  - command: "PYTHONPATH=$PWD/src .venv/bin/coga validate --json"
    status: failed
    head: 6209084590a478c18c73aff5afad51a0091ed6a6
    base: c8ef6c8a03a321e1ed8a2dbdd703a724afda7ad3
    detail: "Exit 1. All 57 warnings and both missing coga/git/session-publish context errors match the base after normalizing checkout paths."
  - command: "git diff --check origin/main...HEAD"
    status: passed
    head: 6209084590a478c18c73aff5afad51a0091ed6a6
    base: c8ef6c8a03a321e1ed8a2dbdd703a724afda7ad3
    detail: "No whitespace errors."
  - command: "PYTHONPATH=$PWD/src .venv/bin/coga recurring list"
    status: passed
    head: 6209084590a478c18c73aff5afad51a0091ed6a6
    base: c8ef6c8a03a321e1ed8a2dbdd703a724afda7ad3
    detail: "Daily merge-prs at 07:00, address-pr-comments disabled."
```
