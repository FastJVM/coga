---
title: Simplify recurring around copied run tickets and template state
status: active
owner: nicktoper
contexts:
- coga-dev/principles
- coga-dev/microkernel
- coga/recurring
- coga/recurring/scheduling
- coga/recurring/templates
- coga/recurring/autofix
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    skills:
    - code/design
    assignee: agent
  - name: evaluate-design
    skills:
    - code/review-design
    assignee: other-agent
  - name: review-design
    skills: []
    assignee: owner
  - name: implement
    skills:
    - code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    skills:
    - code/peer-review
    assignee: other-agent
  - name: push-and-open-pr
    skills: []
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    skills:
    - code/address-pr-comments
    assignee: owner
step: 1 (design)
agent: claude
---

## Description

Redesign recurring so a run is a disposable copy of its template ticket, cross-run state (last serviced period plus job cursors) lives only in the template blackboard, one owner host runs it, clone scope is dropped, and autofix becomes an ordinary recurring job. Removes recurring's use of coga/.coga/.

## Context

### Model

- A template is a ticket (local `coga/recurring/<name>/` or bundled). Each
  due period copies it into a run ticket at `coga/tasks/recurring/<name>/`.
- A run that finishes is deleted at completion (not later by Dream or the
  next sweep). A failed run stays, blocked, with the reason on its
  blackboard: it is the run record.
- A run still open when the next period is due: skip the job and notify. No
  resume/replace/orphan rules.

### Cross-run state

- Lives only in the template blackboard (for bundled jobs, the existing
  local state-only carrier).
- Last serviced period: a sweep-owned `## Recurring` section holding only
  the latest period (scan never chases missed periods, so one value is
  enough). CLI-owned like `## Dev` / `## Blocker reminders`, so an agent
  rewrite cannot erase it. Moves out of `coga/log.md`; drop the ledger
  retention rules there.
- Job cursors: unchanged (`state_keys:` etc.).

### Hosts and `--all`

- One host by design: the configured recurring owner. No cross-machine claim
  race, so drop publish-to-remote-tip-before-run machinery where it only
  served that.
- `coga recurring --all`: keep an in-memory set of repo identities already
  swept in this invocation (committed repo UUID, or remote URL) and skip
  further clones of the same repo. Before sweeping a repo, pull `main` so
  state from earlier runs (any clone) is present; then only one run per
  period is possible. If a clone cannot pull cleanly (dirty, other branch),
  skip it and try the next clone of the same repo. No worktree needed.
- Today `run_recurring_all_repos` (`recurring_runner.py:688`) sweeps every
  discovered checkout with no dedupe: two clones of one repo can both run.

### Drop clone scope

- `scope: clone` exists only for `upstream-coga` (reads machine-local
  `[upstream] checkouts`). With one owner host it becomes a normal repo job;
  its cursors already live on the template blackboard. Remove
  `recurring_clone.py` and `.coga/recurring-clone/`.

### Autofix becomes a recurring job

- Each run appends one outcome line to `coga/log.md`:
  `recurring/<name> <period> ok|failed|skipped (<reason>)`. Replaces
  `.coga/recurring-runs/`.
- `recurring/autofix` is an ordinary job ordered last (after Dream). Its
  `ticket.py` checks this sweep's outcome lines and exits without an agent
  when nothing failed; otherwise an agent reads the failed run tickets and
  opens a PR adding the autofix ticket for human review.
- Removes the post-sweep one-shot analyst (the only non-PTY agent spawn),
  `recurring_autofix.py`, and `bootstrap/autofix-analyze`'s `.coga`
  dependency. Accepted tradeoff: a sweep that crashes before autofix runs is
  only visible via exit code / cron output.

### Related

- `simplify/3-retire-the-hidden-coga-state-directory`: this ticket removes recurring's
  two `.coga/` users.
- `simplify/2-dissolve-coga-edge-into-ticket-and-skill-code`: recurring jobs become
  packaged tickets with bundled-unless-forked resolution; align the two.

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

<!-- coga:blackboard -->

## Origin

Decided with the owner in a `coga chat` session (2026-12-04). Considered and
rejected: a fresh worktree per sweep (pulling main is enough); a
cross-machine push-to-claim step (one owner host by design); dropping
autofix (kept, as a recurring job). Open for design: the sweep-owned section
format, repo identity key for `--all`, migration of existing ledger lines and
period tasks.
