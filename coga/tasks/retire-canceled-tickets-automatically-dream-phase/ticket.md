---
title: Retire canceled tickets automatically (Dream Phase 4 or bulk retire)
status: active
owner: nicktoper
created: 2026-12-18 21:14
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

Nothing retires canceled tickets, so they pile up. Dream's Phase 4 deletes eligible done tickets on its weekly run, but it deliberately leaves every canceled ticket on disk as "retirement debt" for a human to clear with `coga retire <slug>`. Nobody does that. That path takes one launched review session per ticket and no command does it in bulk. In magicator2 on 2026-12-18 there were 38 canceled tickets in `coga/tasks/` and nothing scheduled that would ever remove them. The same debt builds up in every repo that uses Coga.

### Current behaviour (origin/main)

- `src/coga/resources/templates/coga/recurring/dream/ticket.md` around l.309–314: Phase 4 "also leaves canceled tickets for retirement" and lists them as deferred retirement debt. Around l.648: Phase 6 opens no PR for a `canceled` finding, because "retirement is its consumer".
- `src/coga/resources/templates/coga/bootstrap/retire/ticket.py` `retire()`: for a canceled ticket it creates one `direct/body` task from `src/coga/resources/retire.md` and launches it (or skips the launch with `--no-launch`). It takes one slug at a time.
- `src/coga/resources/retire.md`: the review prompt. It reads the cancellation reason, moves lasting knowledge to its canonical topic or files follow-ups, records the disposition, then runs `coga delete`.
- Background, now done: `decide-whether-coga-retire-runs-retro-on-canceled` settled that canceled tickets get the `retire.md` review rather than Retro.

### Goal

Retire canceled tickets automatically, with the same rule as done tickets: carry forward anything worth keeping, then delete the ticket. A repo running Dream weekly should end up with no canceled tickets older than one run, and no human should have to type `coga retire` once per ticket.

### Decision

**Owner, 2026-12-18: option 1, Dream Phase 4.** Do not build a bulk `coga retire`. Options 2 and 3 below are kept only as the record of what was weighed.

### Options considered

1. **Add canceled tickets to Dream's Phase 4 (recommended).** The Retro subagent already loads the knowledge corpus once and batches tickets into themed knowledge PRs. Feed it the canceled tickets too, using the `retire.md` review rules (cancellation reason, rejected approach and why, follow-ups). Keep the same eligibility gates as done tickets (no live checkout, no open PR touching the directory). Update the Phase 4 and Phase 6 text and the run summary's retirement-debt section to match.
   Tradeoff: Dream becomes the single retirement path and its run gets a bit longer.
2. **Bulk `coga retire`.** Accept several slugs, or a `--canceled` flag that selects every canceled ticket, and run one review session over all of them instead of one task each.
   Tradeoff: it stays manual, so the debt builds up until someone runs it.
3. Both: Dream calls the bulk path.

### Acceptance

- A Dream run on a repo with canceled tickets reviews each one, carries forward its durable knowledge (knowledge PR or follow-up ticket), and deletes it. Or, for option 2, one command does the same for all of them.
- Canceled tickets with a live branch or an open PR are skipped and listed, as done tickets are.
- The Dream template, `coga/lifecycle` and `coga/cli` (the `retire` row) all describe the new behaviour. Nothing still says that canceled tickets wait for a human.
- Tests cover choosing which canceled tickets are eligible.

### First consumer

magicator2 (`manycore-com/magicator2`) has 38 canceled tickets waiting. Its repo-local Dream override, `coga/recurring/dream/ticket.md`, will need the same change once this lands.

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

pr: https://github.com/FastJVM/coga/pull/1378
branch: coga/retire-canceled-tickets-automatically-dream-phas
base: main
remote: origin
reviewed: fa75b1f14390004519066305ae1d017dcde52a22

## Decisions (implement, 2026-12-18)

- Owner confirmed this plan in the attended implement session.
- Canceled tickets go to the same Retro subagent as done tickets, behind the
  same Phase 4 gates. A canceled ticket with a live checkout becomes
  `source: canceled+checkout`, which is retirement debt that Dream skips and
  lists. An open-PR skip is reported with its PR.
- Remaining work: Retro writes `follow-up <slug> — follow-ups/<slug>-<n>.md`
  receipts and never files tickets in the isolated checkout. Dream copies each
  one into `## Findings` as a `gap` with `follow-up-of:` before cleanup, and
  Phase 6 files it through the ordinary gap route. An uncopied receipt blocks
  cleanup.
- Superseded cancellations produce no follow-up, because the successor owns
  the work.
- `coga retire <slug>` is unchanged. It is the manual path for one ticket and
  still uses `retire.md`, not Retro.
- Kept the file name `retro-done-ticket.md` to avoid renaming it across
  packaging lists and links.
- "Tests cover eligibility" means template-text assertions. Phase 4
  eligibility is prose that the Dream agent runs; there is no Python
  selector, even for done tickets.

## Peer review

- Codex found that Retro could push a deletion while follow-ups existed only
  in disposable scratch. Owner approved keeping filing in Dream. Phase 6
  publishes follow-up-only deletions with their tickets in the recurring
  commit. Knowledge and reference-pin PRs carry full follow-up text.
- The Phase 4 checklist and Retro guard cover every open PR touching
  the ticket directory, including an attachment-only edit.
- Rebased onto 9f92a9018 and merged the published tip back with no tree
  change to preserve fast-forward publication. Restored unrelated work.
- Approved the corrected head after reviewing the full diff and verifying
  the publication paths. The initial run spanned edits (3181 passed, 27
  skipped, 4 failed in 546.73s on Pop!_OS 24.04, Python 3.12.12, same pytest
  command as below). Three assertions still expected the prior prompt and
  one PTY test read an empty receipt. All passed on the final head.

## Remaining work

- magicator2's repo-local Dream override (`coga/recurring/dream/ticket.md`)
  needs the same change after this lands. That work belongs in magicator2,
  not in this PR.

## PR

```yaml
title: 'Retire canceled tickets in Dream''s Phase 4'
author: claude
author_evidence: 'Claude Code (Opus 5.5) implemented the owner-approved approach. Codex made the owner-approved
  follow-up and PR gate fixes during peer review.'
head: fa75b1f14390004519066305ae1d017dcde52a22
base: 9f92a9018e5f02378d6ece954a7e41d10009b1a3
depth: deep
rationale: 'Review the deletion paths closely. The weekly run can now retire canceled tickets, and agents
  enforce the gates from prose.'
implementation: 'Phase 4 checks done and canceled tickets for live checkouts and open PRs before Retro
  reviews them. Phase 6 reconciles remaining work with open tickets. For sources with follow-ups, a deletion
  PR carries their full text or Dream publishes the deletion with the follow-ups in the recurring commit.
  Manual single-ticket retirement is unchanged.'
deviations: 'The owner chose Dream Phase 4 and confirmed the Phase 6 handoff during review. The existing
  retro-done-ticket.md filename stays in use.'
limitations: 'Eligibility tests check the prompts. A scripted recurring job exercised publication in temporary
  repositories, with no live agent-driven Dream run. Deletions proposed in PRs await merge. The magicator2
  override needs a separate update after landing. Native Windows and macOS checks are deferred to release.
  The test environment used Python 3.12.12 because the Python 3.11 interpreter lacked pytest.'
files:
  docs/contexts/coga-dev/current-direction/SKILL.md: 'Replace the 2026-12-01 canceled-retirement posture
    with the 2026-12-18 owner decision.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/blackboard/SKILL.md: 'Point flagged canceled
    tickets at Dream''s retirement split.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: 'Describe retire as the manual
    single-ticket path beside Dream.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: 'Add the retirement rule
    for done and canceled tickets.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/discovery/SKILL.md: 'Name Dream as
    routine cleanup and retire as the sooner path.'
  src/coga/resources/templates/coga/bootstrap/retire/ticket.md: 'Note Dream retires terminal tickets on
    schedule.'
  src/coga/resources/templates/coga/recurring/dream/retro-done-ticket.md: 'Review cancellations, preserve
    follow-up text in PRs and defer unreferenced follow-up-only deletions.'
  src/coga/resources/templates/coga/recurring/dream/scan/knowledge-scan.md: 'Split source canceled into
    canceled and canceled+checkout.'
  src/coga/resources/templates/coga/recurring/dream/ticket.md: 'Share eligibility gates, verify receipts
    and publish pending deletions with follow-ups.'
  tests/test_dream_retro_template.py: 'Cover canceled review, PR text, and the order of filing and deletion.'
  tests/test_dream_worker_templates.py: 'Cover shared eligibility, attachment edits, unavailable PR checks
    and reporting.'
review:
  reviewer: codex
  kind: independent
  status: passed
  head: fa75b1f14390004519066305ae1d017dcde52a22
  base: 9f92a9018e5f02378d6ece954a7e41d10009b1a3
  detail: 'Codex reviewed the full base-to-head diff independently of the Claude implementation session.
    Traced discovery, cancellation logs, manual retire, Retro, recurring publication, interruption and
    PR paths. Codex authored and re-reviewed the corrections to follow-up durability and the open-PR gate.
    No unresolved findings on this head.'
checks:
- command: '.venv/bin/python -m pytest'
  status: passed
  head: 77603092c90d86f7ad55ef2854272122d2bd8d25
  base: c8a90e45e6df2184ee7eb67dbbad96d73a552ecc
  detail: '3185 passed, 27 skipped in 422.54s; Pop!_OS 24.04 LTS, Python 3.12.12 (3.11 not used). Run
    on the working tree committed unchanged as head; the ticket-enter rebase was a no-op.'
- command: '.venv/bin/coga validate --json'
  status: failed
  head: 77603092c90d86f7ad55ef2854272122d2bd8d25
  base: c8a90e45e6df2184ee7eb67dbbad96d73a552ecc
  detail: 'Implementation run reported 152 OK, 57 warnings and 5 errors on idle-repo-issue. Reclassified
    as failed because validation reported errors. The peer review separately compared the issues with
    the base.'
- command: 'git diff --check origin/main...HEAD'
  status: passed
  head: fa75b1f14390004519066305ae1d017dcde52a22
  base: 9f92a9018e5f02378d6ece954a7e41d10009b1a3
  detail: 'No whitespace errors.'
- command: 'PYTHONPATH=$PWD/src .venv/bin/coga validate --task "$COGA_TASK_SLUG" --json'
  status: passed
  head: fa75b1f14390004519066305ae1d017dcde52a22
  base: 9f92a9018e5f02378d6ece954a7e41d10009b1a3
  detail: '1 OK, no issues.'
- command: 'PYTHONPATH=$PWD/src .venv/bin/coga validate --json'
  status: failed
  head: fa75b1f14390004519066305ae1d017dcde52a22
  base: 9f92a9018e5f02378d6ece954a7e41d10009b1a3
  detail: 'Exit 1 with 152 OK, 57 warnings and 5 errors. The entire issues array matches a separate export
    of the recorded base. All errors belong to idle-repo-issue, with four obsolete skills keys and missing
    instructions on its frozen implement step.'
- command: 'PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q tests/test_dream_{retro_template,worker_templates}.py
    --tb=short'
  status: passed
  head: fa75b1f14390004519066305ae1d017dcde52a22
  base: 9f92a9018e5f02378d6ece954a7e41d10009b1a3
  detail: 'Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 29 passed, 0 skipped, 0 failed in 0.42s.'
- command: 'PYTHONPATH=$PWD/src:$PWD/tests .venv/bin/python -m pytest -q -p conftest "$TMPDIR/test_dream_publication.py"'
  status: passed
  head: fa75b1f14390004519066305ae1d017dcde52a22
  base: 9f92a9018e5f02378d6ece954a7e41d10009b1a3
  detail: 'Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 3 passed, 0 skipped, 0 failed in 5.49s. Disposable
    test using the test_recurring_worktree fixture and a script job. Checked one commit for creation,
    deletion and log retirement, and source retention when filing was skipped or rejected.'
- command: 'PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q ''tests/test_ticket.py::test_ticket_cancellation_pty_finalizes_sibling_or_reports_retained_state[validation]'''
  status: passed
  head: fa75b1f14390004519066305ae1d017dcde52a22
  base: 9f92a9018e5f02378d6ece954a7e41d10009b1a3
  detail: 'Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 1 passed, 0 skipped, 0 failed in 2.14s. The initial
    suite overlapped template and test edits and read an empty cancel-exit.json in this unrelated case.
    The isolated and final suite runs passed.'
- command: 'PYTHONPATH=$PWD/src .venv/bin/python -m pytest'
  status: passed
  head: fa75b1f14390004519066305ae1d017dcde52a22
  base: 9f92a9018e5f02378d6ece954a7e41d10009b1a3
  detail: 'Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 3186 passed, 27 skipped in 538.09s, 0 failed on the
    committed tree.'
```
