---
title: Clarify when peer reviewers can fix findings
status: active
owner: nicktoper
created: 2026-12-18 19:09
agent: claude
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    contexts:
    - coga/steps/code/design
    assignee: agent
  - name: evaluate-design
    contexts:
    - coga/steps/code/review-design
    assignee: other-agent
  - name: review-design
    assignee: owner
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
step: 3 (review-design)
---

## Description

Co-design the wording with the owner in an attended session before implementing it. Keep the instruction change entirely in `src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/peer-review/SKILL.md`. Leave the shared attended prompt, other steps, and prompt assembly unchanged.

During peer review of `autofix/record-the-agent-cli-s-own-error-when-a-launched-s`, the reviewer reproduced a redaction leak and paused for permission to fix it. The review step already directs reviewers to apply and commit must-fix corrections. The attended prompt asks for confirmation before substantive changes. Reviewers need a clear way to distinguish a correction covered by the ticket from a decision the owner still needs to make.

Agree on that boundary with the owner. Use fixing a leak against an explicit redaction requirement and changing the approved redaction policy as contrasting cases. Keep permission to rewrite published Git history separate from permission to correct code. Check the resulting composed peer-review prompt and confirm that other steps retain their existing behavior.

The owner approved the wording below in the attended design session on 2026-12-20.

### Acceptance criteria

- [ ] In `src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/peer-review/SKILL.md`, the sentence "Apply and commit must-fix corrections, then review and verify the resulting head." is replaced by the approved wording in *Proposed shape*. Small copyedits are fine; the meaning must not change.
- [ ] The wording tells the reviewer to fix a must-fix finding without asking when the ticket, its recorded decisions and its contexts already require the correction. The example is a reproduced leak past an approved redaction rule.
- [ ] The wording tells the reviewer to ask the owner through session conduct before a fix that settles an open question or changes a settled one. The examples are changing the approved redaction policy, widening scope, and altering a contract the ticket did not mention.
- [ ] The wording separates permission to correct code from permission to rewrite history. Without the owner's explicit approval, the reviewer must not rebase, amend, squash or force-push commits already on the remote. Corrections are added as new commits, and the reviewer reconciles with the base by merging `<remote>/<base>`, not rebasing.
- [ ] The rest of the file is unchanged: the frontmatter, reading `coga/git`, the `## PR` receipt, `reviewed:` and the authorship disclosure.
- [ ] No other file changes behavior. That covers `src/coga/resources/prompt-attended.md` and the other conduct resources, other step contexts, workflows, `coga/git`, and prompt assembly in `src/coga/compose.py`. The only additions allowed are a test and, if needed, the same-PR doc fix described under *Out of scope*.
- [ ] `tests/test_bootstrap_workflow_review_sections.py` gets assertions, in the style of `test_peer_review_context_carries_the_authorship_caveat()`, that the context contains a whitespace-normalized phrase for each of these: fix without asking, ask the owner, the history rule, and merging the base.
- [ ] The implementer composes the peer-review prompt for a ticket on a shipped workflow, for example with `coga prompt` or the `_conduct_step_task()` path in `tests/test_compose.py`. They confirm the new text appears under the current-step layer and that the attended conduct layer is unchanged. The result is recorded on the blackboard.
- [ ] `python -m pytest` passes on Linux. The existing compose and conduct tests in `tests/test_compose.py` and `tests/test_bootstrap_workflow_review_sections.py` pass unmodified, which shows the other steps keep their behavior.

### Proposed shape

Edit only the step body of `peer-review/SKILL.md`. Replace the sentence named above with these two paragraphs, keeping the file's line wrapping:

> Fix a must-fix finding without asking when the correction only makes the change do what the ticket, its recorded decisions and its contexts already require. For example, a reproduced leak past an approved redaction rule is a defect: fix it. Ask the owner through session conduct before a fix that settles a question those sources leave open, or that changes something they settled. Examples are changing what the approved redaction policy keeps or drops, widening scope, or altering a contract the ticket did not mention. Commit each correction, then review and verify the resulting head.
>
> Permission to correct code is not permission to rewrite history. The handoff has already pushed this branch. Do not rebase, amend, squash or force-push commits the remote already has unless the owner explicitly approves it. Add corrections as new commits, and reconcile with the base by merging `<remote>/<base>` rather than rebasing.

The existing "Discuss blockers through session conduct." sentence can stay before the new paragraphs. Then add the test assertions and run the suite.

### Out of scope

- Changing `prompt-attended.md`, `prompt-queue`/megalaunch/recurring conduct, `coga/git`'s general reconcile-by-rebase guidance, other step contexts (`implement`, `address-pr-comments`, `review-design`), workflows, or compose code.
- Changing `git/ticket-enter/run.py rebase` or adding a merge mode to it.
- Unattended behavior beyond what session conduct already does. In a queue run, "ask the owner" resolves to `coga block` through the queue conduct layer, and that is intended.
- If a topic restates the peer-review step's fix rule, the implementer fixes it to link instead, in the same PR, as `coga/knowledge` requires. No new topic.

## Context

### Codebase facts

- Every packaged workflow with a peer-review step (`bootstrap/workflows/code/with-review.md`, `code/agent-merge.md`, `code/design-then-implement.md`) composes the `coga/steps/code/peer-review` context. The inline `## peer-review` section in those workflows only carries the authorship caveat, so changing the context changes the fix rule everywhere.
- The attended conduct layer (`src/coga/resources/prompt-attended.md`) says "State a one- or two-sentence plan and its tradeoff, then let the human confirm or redirect before you write code." The new step wording narrows when a reviewer's fix counts as already decided. It doesn't touch that layer. `tests/test_compose.py` (`_ATTENDED_CLAUSES`, `test_compose_selects_exactly_one_session_conduct_layer()`) builds a peer-review prompt on `code/with-review` and pins the conduct clauses.
- `git/ticket-exit` (`coga/git`, "Branch step scripts") pushes the ticket branch at each handoff when the remote lacks its tip. The branch is therefore already published when peer review starts, so a `run.py rebase` there rewrites pushed commits. `coga/git` already recommends `git merge <remote>/<base>` "once the branch's PR is pushed" in its loose-ticket recovery note.
- The incident: the `autofix/record-the-agent-cli-s-own-error-when-a-launched-s` blackboard, under "Peer review", records the owner approving the corrections and, separately, "a merge to preserve the published tip".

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

branch: coga/clarify-when-peer-reviewers-can-fix-findings
base: main
remote: origin

## Design decisions

- 2026-12-20, attended: the owner approved the proposed fix/ask wording and the history paragraph ("sound good").
- Reconcile by merging the base, not rebasing. This was the recommendation the owner accepted, and it matches the incident's approved merge and `coga/git`'s guidance for a pushed branch.
- Unattended runs: "ask the owner through session conduct" becomes `coga block` under the queue conduct layer. This was presented with the proposal and accepted with it, and needs no step-specific text.

## Open Questions

None. Both questions raised in design were answered in the attended session (see Design decisions).

## Evaluator review

The fix/ask boundary and redaction examples are implementable as written. One handoff issue needs an owner decision before implementation.

### Must fix

1. **Preserve live ticket state across the merge.** Under `bootstrap/workflows/_scripts/git/`, `ticket-exit/run.py::exit_` publishes ticket state to the base after pushing code. `_lib/ticket_git.py::switch_carrying` brings that state back as local changes on the branch. In a disposable repo reproducing that handoff, Git refused the base merge because it would overwrite `ticket.md` and `events.log`. The save/restore in `ticket-enter/run.py::rebase` does not run for a merge. The approved replacement rules out that helper but omits its safeguard. Allow the history paragraph to direct reviewers to fetch the base, safely set aside and restore the live ticket, attachments and pending logs around the merge, keep them out of review commits, and review and verify the **post-merge** head before recording `reviewed:` and `## PR`. This fits the single-context scope without adding a script mode.

### Optional corrections

- Narrow “every packaged workflow” to the three named `code/*` workflows. `bootstrap/workflows/docs/with-review.md` owns a separate inline fix rule and should stay unchanged. `code/design-then-implement.md` has no inline `## peer-review`. All three code workflows select the shared context directly through `src/coga/compose.py::_step_layers`, which skips inline text when contexts exist.
- Drop the `coga prompt` example. The checkout CLI has no such command. Use `tests/test_compose.py::_conduct_step_task` with `compose_prompt_report` and inspect the `step_context` and rendered `session_conduct` layers. This also avoids matching the proposed wording in this ticket's own Description.

### Evidence

Checked the existing `code/with-review` fixture in attended, megalaunch and recurring modes. Each selected the packaged peer-review context. The rendered attended layer matched `src/coga/resources/prompt-attended.md`. Baseline checks passed on Linux.

- `.venv/bin/python -m pytest -q tests/test_bootstrap_workflow_review_sections.py tests/test_compose.py` — 132 passed.
- `.venv/bin/python -m pytest -q tests/test_ticket_enter_exit.py -k 'first_step_branches or enter_carries_published or rebase_keeps_the_live_ticket'` — 3 passed.
