---
title: 12-Run packaged one-time jobs once per repo after an upgrade
status: active
owner: nicktoper
created: 2026-12-09 20:49
workflow: code/design-then-implement
---

## Description

One-shot migrations reach a repo only when someone remembers to launch them.
simplify/9 had to run three of them by hand in eleven repos before it could
delete them. The owner asked (2026-12-07) for a "one-time recurring task": a
packaged job that runs once in each repo after an upgrade, records that it
ran, and never runs again there. A future migration would then ship as such
a job and reach every repo with no manual launch.

Done means: Coga can ship a one-time job in the package. Each repo runs it
at most once, without being asked, and keeps a committed record that it has
run. A repo that skips several releases runs every job it missed, in order.
Validation reports a job that failed or is still pending. Tests cover a
first run, a run that is skipped because it is recorded, and catching up
over several releases. The design step turns this into acceptance criteria.

## Context

### Design questions for the design step

- **Trigger:** when does a pending job run? Options include the recurring
  sweep, the first `coga launch` after an upgrade, or an explicit
  `bootstrap/migrate` run that validation nags about.
- **Record:** how does a repo record that a job has run? Recurring already
  records "serviced" per job in the template's `## Recurring` /
  `serviced_period:` field; a once-only job could reuse that, or use a
  committed marker file. The record has to be durable and committed, so it
  can't live in `.coga/` or `coga.local.toml`.
- **Home:** `bootstrap/migrate` (`tasks.MIGRATE_COMMAND`) already runs an
  ordered list of idempotent steps with report and `--apply` modes. Decide
  whether one-time jobs extend it or are a new kind of recurring job.
- **Safety:** migrations can rewrite tickets and push to the base, as
  `migrate-step-scripts` did. Decide which jobs may run unattended and which
  need an owner to approve them.
- **Retiring:** decide how a job is deleted from the package once every repo
  has run it, and what happens to a repo that never did.

### Related

simplify/13 is a concrete, time-boxed bridge for the three existing
migrations; it auto-runs them in old-format repos until 2027-03-09. Its
design is a useful input here, but this ticket is the general mechanism.

### Provenance

This came out of simplify/9 (deleting the one-shot migrations). That ticket
deliberately left this question out of scope.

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
