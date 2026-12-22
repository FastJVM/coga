---
title: Apply Dream 2026-W52 doc corrections that overlap open PRs
status: active
owner: nicktoper
created: 2026-12-21 12:25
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
    assignee: owner
step: 4 (review)
---

## Description

Filed by Dream run recurring/dream, period 2026-W52, Phase 6 (proposal-ownership rule). Each finding below is a doc correction checked against the code at 3ff5e50de. Its target file is also edited by an open PR whose diff does not carry the fix, so Dream did not open an overlapping proposal. Apply each after the named PRs merge, re-checking it against the merged text. PR numbers are https://github.com/FastJVM/coga/pull/<n>. Sources are Dream scan shards (ks = knowledge scan, ca = contract audit).

1. docs/contexts/coga-dev/current-direction/SKILL.md, "V1 ships for first users" entry (ca-05; PRs 1378, 1379, 1387, 1389, 1391). It requires "the existing release and PostHog evidence", but the same file says PostHog was retired in 2026-12 and `[telemetry]` is inert. Drop the PostHog requirement. Owner decision: `v1/13-verify-posthog-telemetry-with-the-live-clean-wheel` (blocked), `v1/14-publish-coga-1-0-as-the-final-v1-step` and coga/tasks/v1/README.md still ask for that proof; confirm whether v1/13 should be canceled.
2. docs/contexts/coga-dev/internals/agent-spawn/SKILL.md (ca-05; PRs 1377, 1387). Remove both clauses about a recurring `analyze` argv and "the one-shot `codex exec` analyze argv": nothing in src/coga builds one. Also, `COGA_ASSIST_*` is not re-minted "only for a proven recorded assist"; launch passes it for an explicit `--agent` assist by a human operator (src/coga/launch.py, `human_assist`), with nothing recorded.
3. docs/contexts/coga-dev/microkernel/SKILL.md, "Git workflow scripts" (ks-12; PRs 1383, 1387). "Every Git command lives in git/ticket-enter/run.py and git/ticket-exit/run.py" is false: open-branch, push-and-open-pr, migration-publish and core (recurring_checkout.py) run Git too. Scope the sentence to the ticket-state enter/exit policy.
4. docs/contexts/coga-dev/codebase/gotchas/SKILL.md, "Prompt resources are the only copy of a rule" (ks-13; PR 1387). coga/context.md no longer "only describes the repo": it also carries the fail-loud rule.
5. src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md, "Triage: coga status" (ks-21; PRs 1378, 1387). The `updated` column does not fall back to the last commit. It reads only the ticket's events.log and shows `-` otherwise. `views._git_updated_by_slug` has no production caller; consider deleting it with its tests.
6. src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md (ca-01; PR 1381). Drop "the `mark done` product-stranding guard" from the things that follow `[layout] contexts`; the guard no longer exists.
7. src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/producers/SKILL.md (ca-02; PRs 1389, 1391). Add the ordinary script-failure post: any non-zero ticket.py or step-script exit on a task ticket posts "script failed" live, to flow unless the caller sets failure_important (recurring and megalaunch do). See src/coga/launch_script.py.
8. src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md (ca-03; PR 1384). A named launch is not "refused only by an open run". A disabled, parked or unselected job and a non-owner operator are refused too. The `run_recurring_named` docstring repeats the phrase.
9. src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md (ca-03; PRs 1384, 1387). "No ticket.py means agent-backed" omits a workflow whose first step declares `run:`, which `_has_template_script` in src/coga/recurring.py also counts as scripted.
10. src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/autofix/SKILL.md (ks-02; PR 1387). In a sweep, the recurring worktree's final push commits the tickets and notes, not the session-end publish.
11. src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/README.md (ca-04; PRs 1387, 1389). The closing paragraph should match coga/git: "On the base, or with no branch recorded, it only publishes. On any other branch it refuses."
12. src/coga/resources/templates/coga/bootstrap/contexts/coga/pr-publication/preparation/SKILL.md (ca-02; PR 1376). A trailing `---` is tolerated, text after the fence or a second block refuses, and prose before the fence does not refuse: the whole section is demoted to unverified legacy text and its structured receipts are dropped. See `_preparation` in git/push-and-open-pr/run.py. Decide whether that silent demotion should refuse instead.
13. src/coga/resources/templates/coga/recurring/dream/ticket.md (ks-05, ks-08, ca-09; PRs 1378, 1379, 1380). The intro says a later Dream run retires this task and Phase 1 says its blackboard is deleted "at the next firing"; both go when the run completes. Phase 1 "either a standalone Markdown file or a directory's ticket.md" and Phase 4 "a Markdown file or a directory" describe the retired file form. PR 1379 fixes only the "bare task Markdown file" sentence.
14. src/coga/resources/templates/coga/recurring/dream/scan/knowledge-scan.md, "Ticket evidence" (ks-08, ca-08; PRs 1378, 1380). Drop "every bare task Markdown file": every ticket is a directory holding ticket.md.

15. src/coga/resources/retire.md (ks-06 and Retro; PRs 1378, 1397). It sends the retirement reviewer to `events.log` for the cancellation reason, but tickets canceled before per-ticket logs have no such line. Point it at the recipe PR 1397 adds to `coga/tickets/discovery` for reading the retired shared log from Git history.

Verify with `coga validate --json` and `python -m pytest tests/test_packaging.py`.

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

pr: https://github.com/FastJVM/coga/pull/1402
branch: coga/apply-dream-2026-w52-doc-corrections-that-overla
base: main
remote: origin
reviewed: 7e333a3feebc0a1c9d43b142cee9b85bb4c9b87a

## Implementation

All 12 prerequisite PRs merged and are in cfd0891ea.

The owner approved rejecting prose before fenced YAML while retaining legacy
prose, removing the unused Git timestamp helper, and dropping the v1 PostHog
gate. Follow up separately to cancel blocked v1/13 because telemetry was
retired. This launch does not transition other tickets.

The merged Dream intro already covers deletion at completion (#13), and
`coga/recurring/autofix` links to the worktree's final publication (#10).
Fixed the remaining Dream phase instructions and two duplicate claims in
the recurring overview and template resolution text. The v1 queue and v1/14
now omit the proof from live requirements. Their edits travel with session
state on the base. The dated candidate brief remains historical.

Reconciled with packaged ticket-enter after committing. Checks below used
`export PATH="$PWD/.venv/bin:$PATH" PYTHONPATH="$PWD/src" TERM=dumb`.
Native Windows and macOS verification is deferred to release. Python 3.11
has no pytest installed here.

## Peer review

Codex also implemented this change, so this is self-review in a separate
session. The rebase onto 7054a5f18 preserved the implementation patch and
all four live files. The review found the same incorrect open-run claim in
`create_named` (#8). Commit 7e333a3fe documents the selection error and
the existing-run result separately. The corrected head is on origin.
All checks below passed on that head.

## PR

```yaml
title: Correct Dream W52 guidance and reject prose around PR receipts
author: codex
author_evidence: "Codex implemented the changes in the attended implement session."
head: 7e333a3feebc0a1c9d43b142cee9b85bb4c9b87a
base: 7054a5f187a5fa0b1c30266da026638cfda514ef
depth: deep
rationale: "Inspect the new refusal for leading prose before fenced receipts. Codex handled both sessions, so there was no independent review."
implementation: "Corrects the developer and shipped guidance, removes unused Git timestamp logic and rejects leading prose that used to hide structured receipts. Legacy prose and trailing section separators remain supported."
deviations: "The merged autofix publication guidance and Dream introduction already matched the code. The owner approved the parser change and removal of the PostHog gate."
limitations: "Cancellation of blocked v1/13 is a separate follow-up. The v1 queue and v1/14 are session state outside the PR. Native Windows, macOS and Python 3.11 verification are deferred to release."
files:
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: "Identify the fail-loud rule in the repository prompt."
  docs/contexts/coga-dev/current-direction/SKILL.md: "Remove the retired telemetry proof from v1."
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: "Explain the human assist environment and remove obsolete analyze commands."
  docs/contexts/coga-dev/microkernel/SKILL.md: "Scope the Git policy to ticket entry and exit."
  src/coga/recurring.py: "Distinguish a selection error from the returned open run in create_named."
  src/coga/recurring_runner.py: "Correct the named launch docstring."
  src/coga/resources/retire.md: "Point reviewers to the historical shared log recipe."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md: "Remove the obsolete completion guard."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Explain event-only status timestamps and missing values."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/producers/SKILL.md: "Identify script failure posts and their destinations."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/pr-publication/preparation/SKILL.md: "Explain mixed records, legacy prose and trailing separators."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Link named launches to their admission checks."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: "Explain selection, owner and open-run gates."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Account for first-step scripts and local overrides."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/push-and-open-pr/run.py: "Reject leading prose before a fenced YAML record."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/README.md: "Distinguish base and unrecorded branch cases."
  src/coga/resources/templates/coga/recurring/dream/scan/knowledge-scan.md: "Read ticket directories in the evidence corpus."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Correct the lifetime of findings and task paths in Phases 1 and 4."
  src/coga/views.py: "Delete the unused Git timestamp helper."
  tests/test_open_pr.py: "Exercise mixed receipts, multiple blocks and legacy prose."
  tests/test_retire.py: "Verify the historical log reference reaches the review ticket."
  tests/test_status.py: "Remove obsolete helper tests and clarify the committed rename case."
review:
  reviewer: codex
  kind: self
  status: passed
  head: 7e333a3feebc0a1c9d43b142cee9b85bb4c9b87a
  base: 7054a5f187a5fa0b1c30266da026638cfda514ef
  detail: >-
    Codex reviewed the full 22-file diff in a separate session after implementing
    the change. Traced the guidance to its CLI and workflow paths, checked
    event-only timestamps and compared PR parsing with the base. All 73
    structured and four prose-only records in the unparked ticket scan kept
    their classification. Mixed records failed in both the blackboard and
    ticket body. Corrected the duplicate named-run claim in create_named
    and reviewed the final diff. No unresolved findings.
checks:
  - command: "coga validate --json"
    status: passed
    head: 7e333a3feebc0a1c9d43b142cee9b85bb4c9b87a
    base: 7054a5f187a5fa0b1c30266da026638cfda514ef
    detail: "Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 142 OK, 0 errors, 48 obsolete-key, 2 large-blackboard and 1 orphan-tmp warning in 0.485s."
  - command: "python -m pytest tests/test_packaging.py"
    status: passed
    head: 7e333a3feebc0a1c9d43b142cee9b85bb4c9b87a
    base: 7054a5f187a5fa0b1c30266da026638cfda514ef
    detail: "Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 42 passed, 0 skipped, 0 failed in 21.29s."
  - command: "python -m pytest tests/test_open_pr.py tests/test_status.py tests/test_retire.py tests/test_recurring_state.py -q"
    status: passed
    head: 7e333a3feebc0a1c9d43b142cee9b85bb4c9b87a
    base: 7054a5f187a5fa0b1c30266da026638cfda514ef
    detail: "Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 108 passed, 0 skipped, 0 failed in 20.22s."
  - command: "python -m pytest"
    status: passed
    head: 7e333a3feebc0a1c9d43b142cee9b85bb4c9b87a
    base: 7054a5f187a5fa0b1c30266da026638cfda514ef
    detail: "Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 3278 passed, 27 skipped, 0 failed in 316.40s."
```
