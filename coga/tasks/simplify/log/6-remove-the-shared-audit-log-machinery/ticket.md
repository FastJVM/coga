---
title: 6 Remove the shared audit-log machinery
status: active
owner: nicktoper
created: 2026-12-04 22:45
contexts:
- coga-dev/principles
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
agent: claude
---

## Description

After tickets 3–5, nothing writes `coga/log.md`. Delete the code that existed only because the working log was shared and dirty: `log_rel` in `ticket_git.TicketPaths.carried`; `ticket_git.merged_log` and `log_lines_for`; `fast_forward_base`'s log prefix check and pending-line re-append; `git/ticket-enter`'s log special case; megalaunch's log carry (`return_to_start_branch`, `_restore_live_state`, `_merged_log`); and the `merge=union` attribute. Retire or retarget the `trim-log` recurring job, which has only the frozen legacy log left to trim. Fix any doc that still describes these (the docs for new behavior were already updated by tickets 2–5). Done when the removed code is gone, `grep` finds no writer of `coga/log.md`, and the suite passes.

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

The recurring runner writes delegate on materialized period tickets. It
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

### Group

Read `coga/tasks/simplify/log/README.md` first. It records the owner's decisions, the reader inventory and the ticket order. Cite code by module and symbol, not line numbers.

### Pointers

- `coga_edge.migrate_step_scripts` uses `merged_log` / `log_lines_for`. Keep them private to that module or drop that migration's log handling.
- Docs to check for leftovers (cited, not attached): `coga/git`, `coga/lifecycle`, `coga/usage`, `coga/recurring`, `coga/megalaunch`, `docs/contexts/coga-dev/codebase/SKILL.md`, and the `coga/.gitattributes` template.
- Whether to retire `trim-log` is the owner's decision at review.

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/simplify-log-6-remove-the-shared-audit-log-machi
base: main
remote: origin

## Owner decisions (2026-12-15, attended)

- Delete the remaining readers of `coga/log.md` too (logfile legacy collation,
  views, `service_order` fallback, phone-home cursor). Keep `bootstrap/migrate`,
  the `validate` legacy warning and the `LegacyLedger` guard so unmigrated
  adopters are told to migrate.
- Retire `trim-log` entirely: package job, workflow, `coga.log_retention`,
  `[log] retention_days`, fixtures, tests and this repo's state carrier.
- This repo was migrated first: `8a3b20f8a` on `main` (111 `created:` lines,
  `coga/log.md` deleted). The two uncommitted 2026-12-09 orient lines were
  dropped per the ticket-5 owner decision.

## Notes

- Observed: a failed `ticket-enter/run.py rebase` (dirty non-ticket files)
  restored an older copy of the live ticket (no `## Dev`) and the committed
  `coga/log.md`. The saved ref held the right bytes. Worth a follow-up
  ticket if it reproduces after this change.

## PR

```yaml
title: Remove the shared audit log machinery
author: claude
author_evidence: >-
  Attended implement session ran on Claude Opus 5.5 (claude-opus-5-5).
head: 8c8db70366be8f8b7577f7911f861ed8fa400ea6
base: 8a3b20f8a930287d41ea32c99bbaf466fd37982b
depth: deep
rationale: >-
  Large removal (125 files, about 2000 lines) across Git step scripts, the recurring runner, megalaunch, config and shipped docs; it drops a public step-script flag and a config section, and has no independent review yet.
implementation: >-
  Deletes the code that existed only because coga/log.md was shared and dirty (log carry and merge in ticket_git, ticket-enter/exit, megalaunch, recurring-exit and migrate-step-scripts; fast_forward_base's prefix check; the merge=union scaffold), the remaining legacy readers (logfile collation and first activity, views, service_order fallback), and the whole trim-log job. bootstrap/migrate, the validate legacy warning and the LegacyLedger guard stay.
deviations: >-
  Owner decisions in this session widened scope to the remaining readers and all of trim-log. recurring-exit no longer accepts --log-ref and its state commit is now "recurring: template state". A [log] section in coga.toml now fails as unknown. coga init no longer scaffolds coga/.gitattributes. ticket-exit no longer excludes coga/log.md from code commits, so an unmigrated checkout with a dirty log.md would commit it to the ticket branch; the release note tells operators to migrate before the next launch. Dream's retro-done-ticket no longer requires a coga/log.md snapshot, which would have stalled Retro. The ticket-enter rebase was skipped because the branch already sits on origin/main.
limitations: >-
  One pre-existing test, test_blocked_run_publishes_nested_tree_then_unblock_and_launch_delete_it, failed in one isolated run here and also at the base; it passed in the full runs. Windows and macOS checks are release-only and were not run.
files:
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git: Drop the log carry, merge and --log-ref from the shared Git library and step scripts.
  src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py: Leave a ticket branch without carrying the shared log.
  src/coga/recurring_runner.py: Publish template state only.
  src/coga/logfile.py: Remove legacy collation and first-activity readers.
  src/coga/config.py: Remove [log] retention_days.
  src/coga/resources/templates/coga/recurring/trim-log: Deleted with its workflow, coga.log_retention and tests.
  docs and shipped topics: Describe per-ticket and session logs only; release note covers the operator steps.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: The code/with-review review step follows.
checks:
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 8c8db70366be8f8b7577f7911f861ed8fa400ea6
    base: 8a3b20f8a930287d41ea32c99bbaf466fd37982b
    detail: 3099 passed, 27 skipped in 226.86s (Linux).
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --json
    status: passed
    head: 8c8db70366be8f8b7577f7911f861ed8fa400ea6
    base: 8a3b20f8a930287d41ea32c99bbaf466fd37982b
    detail: Exit 1 with the same 65 issues as origin/main (55 obsolete-key, 4 bad-shape, 3 empty-description, 2 large-blackboard, 1 missing-step-instructions); none new.
  - command: 'grep -rn "log_path" src/coga'
    status: passed
    head: 8c8db70366be8f8b7577f7911f861ed8fa400ea6
    base: 8a3b20f8a930287d41ea32c99bbaf466fd37982b
    detail: No writer of coga/log.md remains; readers are iter_log_messages (LegacyLedger), the validate warning and bootstrap/migrate.
```
