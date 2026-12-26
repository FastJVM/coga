---
title: 'validate-drift: bad-shape — idle-repo-issue frozen workflow still uses skills
  keys'
status: done
owner: nicktoper
created: 2026-12-14 09:41
agent: claude
workflow:
  name: brief-for-human
  steps:
  - name: brief-and-hand-off
    assignee: agent
  - name: human-executes
    assignee: owner
  - name: verify-read-only
    assignee: agent
---

## Description

Filed by Dream run recurring/dream, period 2026-W51, Phase 6 disposition of Phase 1 validate-drift.

validate-drift: bad-shape

Class: ticket frontmatter whose frozen workflow steps carry the retired `skills:` key. Run members (2026-W51): `idle-repo-issue` — four `bad-shape` errors ("workflow step #1..#4 has unknown key `skills:`; attach the step's procedure with `contexts: [<ref>]`"), plus the same root cause reported as `missing-step-instructions` (pr-proposal bucket): "frozen workflow 'code/with-review' step 'implement' has no contexts and no non-empty inline instructions". The ticket was missed by the 2026-12-11 hand migration off skills (the packaged migration ticket skills/04 was canceled). Remediation (worker text): ticket frontmatter shape is the source of truth; ask the owner to repair the file rather than synthesizing values. The skills/04 hand-migration map applies: `code/implement` -> `coga/steps/code/implement`, `code/peer-review` -> `coga/steps/code/peer-review`, `code/address-pr-comments` -> `coga/steps/code/address-pr-comments`, drop empty `skills: []`. The owner edits the frozen frontmatter directly (agents may not), then confirms with `coga validate --task idle-repo-issue --json`.

`coga validate --json` is the live member list; membership is not copied between runs. Keep this ticket open until the class is empty or the decision is recorded: before closing with accepted warnings remaining, preserve the same tag line, decision, rationale and scope in the appropriate context so later Dream runs can apply it.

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

Optional ## Blockers and ## Blocker reminders are CLI-maintained. Preserve
blocker IDs, timestamps, actor names, resolved answers, and reminder fingerprints
with last_reminded timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Brief (brief-and-hand-off, 2026-12-18)

**Goal.** Make `coga validate --task idle-repo-issue --json` report no
`bad-shape` / `missing-step-instructions` issues by converting the four retired
`skills:` keys in `coga/tasks/idle-repo-issue/ticket.md`'s frozen workflow to
`contexts:`. Live check (2026-12-18): idle-repo-issue is the only class member
repo-wide; 5 errors (4 bad-shape + 1 missing-step-instructions, same root cause).

**Steps (owner, by hand — agents may not edit frozen frontmatter).**
1. In `coga/tasks/idle-repo-issue/ticket.md` frontmatter, under `workflow.steps`:
   - `implement`: `skills: [code/implement]` -> `contexts:` + `- coga/steps/code/implement`
   - `peer-review`: `skills: [code/peer-review]` -> `contexts:` + `- coga/steps/code/peer-review`
   - `push-and-open-pr`: delete `skills: []`
   - `review`: `skills: [code/address-pr-comments]` -> `contexts:` + `- coga/steps/code/address-pr-comments`
   Keep every other field and the order. All three target contexts exist under
   `src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/`, and
   the result matches the current package `code/with-review` definition.
2. Run `coga validate --task idle-repo-issue --json`; expect no issues for it.
3. Commit the ticket edit, then `coga bump` this ticket to verify-read-only.

**Irreversible action.** None. It's a plain tracked-file edit; `git checkout` reverts it.
Don't use `coga bump --to` or relaunch idle-repo-issue as part of this fix.

**Done check.** `coga validate --json` shows no `bad-shape` or
`missing-step-instructions` issue for any task. The verify step re-runs this read-only.

### Outcome (human-executes, 2026-12-25)

Class is empty. `idle-repo-issue` is `done` and its frozen workflow has no
`skills:` keys. `coga validate --json` exits 0 with no `bad-shape` or
`missing-step-instructions` issue for any task. No accepted warnings to record.
Owner approved closing as done from this step; the same read-only check
planned for verify-read-only was run in this session.
