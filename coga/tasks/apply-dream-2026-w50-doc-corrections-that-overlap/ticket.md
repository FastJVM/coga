---
title: Apply Dream 2026-W50 doc corrections that overlap PR 1339
status: active
owner: nicktoper
created: 2026-12-07 13:29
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
agent: claude
---

## Description

Filed by Dream run recurring/dream, period 2026-W50, Phase 6 (proposal-ownership rule). Each finding below is a verified doc correction whose target file is also edited by open PR #1339 (https://github.com/FastJVM/coga/pull/1339, simplify/2-dissolve-coga-edge-into-ticket-and-skill-code), and #1339's diff does not carry the fix. Dream did not open overlapping proposal PRs. Apply these after #1339 merges, re-checking each against the merged text. Sources are Dream scan shards (ks = knowledge scan, ca = contract audit).

1. docs/contexts/coga-dev/internals/compose/SKILL.md:87-88 (ks-01, ca-01, drift). It says the stock-placeholder candidates "come from `_stock_templates`, shared with `_is_stock_blackboard`". No `_stock_templates` exists. src/coga/blackboard.py:320-339 has a single `_stock_placeholder()` used by both `_is_stock_blackboard` and `without_stock_placeholder`. Fix: "the stub comes from `_stock_placeholder()`, shared with `_is_stock_blackboard`".
2. docs/contexts/coga-dev/current-direction/SKILL.md:116-119 (ks-05, stale). It says recurring runs keep "the serviced period recorded in `coga/log.md`, completed runs cleaned up by Dream". Reality: the period lives in the template blackboard's `## Recurring` / `serviced_period:` (recurring.py read_serviced_period/write_serviced_period), and finished runs are deleted by their `git/recurring-exit` step script.
3. docs/contexts/coga-dev/current-direction/SKILL.md:191 (ks-08, ca-06). It cites the coga/workflows heading "Obligations the merge does not discharge". The heading is `## Obligations that outlast a merge`. The same fix for skills/direct/body ships in the Dream W50 proposal PR.
4. src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md:39-40 (ks-08, stale). It says "Status is the signal of who is working; there is no lock." That contradicts coga/lifecycle and coga/tickets: status never says whether a session is live, and the current step's assignee holds the ticket. Draft simplify/5-rethink-ticket-statuses already quotes the stale sentence. Fix: "There is no lock or live-session registry; status says whether work happens, the current step says who holds it (coga/lifecycle)."
5. Same file, `## Topic map` (lines 58-83) (ca-02, drift). It omits coga/changing-coga, the only shipped topic nothing links to. Fix: add it to the "Extend and ship code" line.
6. src/coga/resources/templates/coga/bootstrap/contexts/coga/changing-coga/SKILL.md:24-27 (ca-02, drift). It says "`coga ticket` runs bootstrap/ticket" as a built-in. `ticket` is a default alias (src/coga/aliases.py:57) and is listed in `_RETIRED_BUILTINS`. Only `coga recurring list` is a built-in that runs a packaged ticket.
7. docs/contexts/coga-dev/microkernel/objectives/SKILL.md:21-27,79-83 (ks-18, stale). It still calls for "one command" to make the effective source and customization discoverable. On 2026-12-03 the owner chose doc-only discovery through coga/changing-coga with an upstream PR as the change route, and dropped the bootstrap/fork command (done ticket v1/microkernel/add-coga-fork-to-find-and-copy-packaged-behavior, `## Superseded designs`; code preserved on origin/coga/v1-microkernel-05-make-packaged-behavior-discove-156f8c). Add a dated note and adjust the sentence.
8. src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/package-definitions-migration.md (ks-13, stale). Its Rollback section says "the ledger already records what ran", and section 2 says "unfinished and paused periods". The coga/log.md ledger and paused periods are gone since simplify/1 (PR #1332). Point to `## Recurring` / `serviced_period:` and to open (blocked or active) run tickets under coga/tasks/recurring/.
9. docs/contexts/coga-dev/internals/notifications/SKILL.md:102-111 (ks-25, stale). The "Live" caller list omits the blackboard-size producer, which posts with `fatal=False`. #1339 rewrites this list but still omits it. Add it at its post-#1339 path.
10. Same file, line 113 (ca-01, drift). It names `recurring_runner._report_scan_notes`, which does not exist. The real calls are `_report_scan` (skipped templates) and `_report_open_run` (open-run re-escalation). The list also omits the `recurring-error` notifies in `_publish_recurring_state`, `_sweep_identity` and `_prepare_checkout`.
11. src/coga/resources/templates/coga/recurring/dream/ticket.md:315-316 (ca-07, drift). It says "the bare task Markdown file or the complete task directory". The single-file task shape is retired (src/coga/tasks.py FileFormTaskError; delete_task.py deletes only `<slug>/` directories). Say "the complete task directory". The retro/done-ticket wording ships in the Dream W50 proposal PR.
12. src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md `## Checkout policy` (lines 16-24) (ks-06, extract from done+checkout ticket run-a-workflow-step-script-that-publishes-only-the, whose `### Design` says "One session per checkout is assumed (true in practice); enter does not guard against a concurrent launch switching the same checkout"). Add one sentence: the branch step scripts assume one live session per checkout and do not detect a second launch switching branches, so parallel ticket work needs separate checkouts.
13. src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/SKILL.md "Explicit local forks" (ks-19, extract from done+checkout ticket v1/microkernel/add-coga-fork-to-find-and-copy-packaged-behavior, evaluator review). A module copied over `ticket.py` works as a local fork only when the module has its own `__main__` entry point. A bare copy of `coga_edge.blackboard_size` exits 0 without reporting or completing the step. #1339 dissolves coga_edge, so re-check whether the gotcha still applies to the moved code before adding it.

PR #1339 already carries one more W50 finding: it removes the edge-code sentence "The discover/copy command is being delivered separately". Verify with `coga validate --json` and `python -m pytest tests/test_packaging.py` (shipped resources must not name retired commands).

## Context

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, draft cleanup, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal draft has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: draft                          # CLI state: draft, active, paused, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
    agent: codex                           # Optional configured main agent; activation supplies the default if absent.
    contexts:                              # Optional facts to include in every launch; attach only what is needed.
      - service/retries
    skills:                                # Optional ticket-wide procedures, in addition to workflow step skills.
      - infra/testing-conventions
    workflow: code/with-review             # Draft reference or null; live tickets have the frozen mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts, skills, and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow must be selected before activation. Creation with --workflow, or
activation of a draft reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      enter: git/ticket-enter              # Optional step scripts: run.py before each step,
      exit: git/ticket-exit                #   and after each step change.
      steps:
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                      # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
A workflow run: selects a script for its step. A sibling ticket.py supplies the default script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents activation while it is empty. Actual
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

Optional ## Blockers and ## Blocker reminders are CLI-maintained. Preserve
blocker IDs, timestamps, actor names, resolved answers, and reminder fingerprints
with last_reminded timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

pr: https://github.com/FastJVM/coga/pull/1379
branch: coga/apply-dream-2026-w50-doc-corrections-that-overla
base: main
remote: origin
reviewed: 47af4ef18e8810ed9c19e3af9eb99538c05aab9d

## Implementation notes

PR #1339 merged 2026-12-09; each finding re-checked against main `eae0a8725`.

- Applied: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12 (one commit `a5c533309`).
- 2: #1339 had already moved the period to `## Recurring`; only "cleaned up by
  Dream" stayed stale. Now names `serviced_period:` and `git/recurring-exit`.
- 8: section 2 covers all open runs under `coga/tasks/recurring/`, including
  blocked and active tickets.
- 10: the extra `recurring-error` notifies (`_publish_recurring_state`,
  `_sweep_identity`, `_prepare_checkout`) no longer exist under those names;
  after #1339 they are one helper, `recurring_checkout._alert`, called from
  `run_in_worktree`, `_publish` and `_preserve`. The list names those.
- 13 skipped (no longer applies): `coga_edge` is gone, edge-code has no
  "Explicit local forks" section, and a fork is now a full directory copy
  whose `ticket.py` carries its own implementation, so there is no module
  to copy over `ticket.py`.

## Peer review

Codex reviewed Claude's implementation independently. The review commit
corrects three points against the current source.

- Item 1. Only `without_stock_placeholder` calls `_stock_placeholder()`.
  `_is_stock_blackboard` is gone. The same section now names the current
  comment and blocker helpers.
- Item 8. `existing_run` also counts canceled tickets and pending exit
  failures as open. The sweep writes `serviced_period:` before launch.
- Item 10. `mark.py` sends `done` and `canceled`. Only the recurring
  callers in this list send `recurring-error`.

Also clarified the default alias expansion and the current step's assignee.
Confirmed item 13 is obsolete. Reconciled the published branch with
`origin/main`, preserving other tickets' edits outside the PR. The base and
head produced identical validation reports in scratch checkouts, including
the five errors on `idle-repo-issue`.

## PR

```yaml
title: Apply Dream 2026-W50 doc corrections deferred behind PR 1339
author: claude
author_evidence: >-
  Claude Code (Opus 5.5) implemented the changes in megalaunch. Codex made
  corrections during peer review.
head: 47af4ef18e8810ed9c19e3af9eb99538c05aab9d
base: ab7b81b0f7d964d4d5c51f8f6e9c1cff3a4a798b
depth: deep
rationale: >-
  The nine documentation files match the current code. Repository validation
  failed on a separate ticket, which warrants a visible check failure. Clean
  exports of the base and head produced identical results apart from timestamps.
implementation: >-
  Applies findings 1 through 12. Updates prompt composition, recurring state,
  notification callers, workflow references, ticket ownership, command discovery,
  the checkout policy and Dream's instructions for copying task directories.
deviations: >-
  Item 13 became obsolete when PR 1339 moved the implementation into ticket.py.
  Item 1 drops the removed _is_stock_blackboard helper. Item 8 covers all open
  runs, including canceled runs and pending exit failures. Item 10 follows the
  current recurring_checkout._alert call sites.
limitations: >-
  The unrelated idle-repo-issue workflow still has legacy skills keys.
  Native Windows and macOS verification is deferred to release. Linux checks
  used Pop!_OS 24.04 LTS, Python 3.12.12, the checkout .venv, TERM=dumb
  and PYTHONPATH=$PWD/src.
files:
  docs/contexts/coga-dev/current-direction/SKILL.md: "Items 2 and 3: serviced period location, run deletion, workflows heading."
  docs/contexts/coga-dev/internals/compose/SKILL.md: "Item 1: Current helper names and order of prompt projections."
  docs/contexts/coga-dev/internals/notifications/SKILL.md: "Items 9 and 10: blackboard-size producer and real recurring-error callers."
  docs/contexts/coga-dev/microkernel/objectives/SKILL.md: "Item 7: dated doc-only discovery decision replaces the one-command goal."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md: "Items 4 and 5: lock/status sentence and changing-coga in the topic map."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/changing-coga/SKILL.md: "Item 6: The default ticket alias and the recurring list built-in."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Item 12: one live session per checkout assumption."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/package-definitions-migration.md: "Item 8: open run tickets and serviced_period replace periods and the ledger."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Item 11: only the complete task directory shape remains."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 47af4ef18e8810ed9c19e3af9eb99538c05aab9d
  base: ab7b81b0f7d964d4d5c51f8f6e9c1cff3a4a798b
  detail: >-
    Codex was separate from Claude's implementation session. Reviewed the
    full base-to-head diff against the CLI, source, shipped workflows and
    owner decision. Checked failure paths, run state compatibility and all
    seven links on added lines. Re-read the final diff after my own fixes.
    No unresolved findings or changes to code, fixtures or stored data.
checks:
  - command: python -m pytest tests/test_packaging.py
    status: passed
    head: 47af4ef18e8810ed9c19e3af9eb99538c05aab9d
    base: ab7b81b0f7d964d4d5c51f8f6e9c1cff3a4a798b
    detail: "41 passed, 0 skipped, 0 failed in 14.23s."
  - command: python -m pytest
    status: passed
    head: 47af4ef18e8810ed9c19e3af9eb99538c05aab9d
    base: ab7b81b0f7d964d4d5c51f8f6e9c1cff3a4a798b
    detail: "3184 passed, 27 skipped, 0 failed in 235.26s."
  - command: coga validate --json
    status: failed
    head: 47af4ef18e8810ed9c19e3af9eb99538c05aab9d
    base: ab7b81b0f7d964d4d5c51f8f6e9c1cff3a4a798b
    detail: >-
      Exit 1 in 0.51s with 153 OK, 57 warnings and five errors, all errors on
      idle-repo-issue (four bad-shape, one missing-step-instructions). The
      same errors occur on the base. Neither revision introduces a difference
      in the clean export comparison.
  - command: coga validate --task apply-dream-2026-w50-doc-corrections-that-overlap --json
    status: passed
    head: 47af4ef18e8810ed9c19e3af9eb99538c05aab9d
    base: ab7b81b0f7d964d4d5c51f8f6e9c1cff3a4a798b
    detail: "One ticket OK, zero issues in 0.13s."
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 47af4ef18e8810ed9c19e3af9eb99538c05aab9d
    base: ab7b81b0f7d964d4d5c51f8f6e9c1cff3a4a798b
    detail: "No whitespace errors."
```
