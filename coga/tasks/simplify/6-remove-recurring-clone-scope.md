---
title: 6 Remove recurring clone scope
status: active
owner: nicktoper
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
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
step: 1 (implement)
agent: claude
---

## Description

Remove recurring's second execution path, `scope: clone`. Owner decision 2026-12-04: recurring runs on one host; `scope: clone` exists only for `upstream-coga` and is dropped. Done when the clone path and its `.coga/recurring-clone/` state are gone, `upstream-coga` runs as an ordinary repo job, the suite passes and `coga validate` is clean.

### Acceptance criteria

- [ ] `src/coga/recurring_clone.py`, `scan_clone_due`, `CloneDue`,
      `CloneScan`, `_declares_clone_scope`, `_run_clone_scoped`, the
      `--clone-only` recipe flag, `.coga/recurring-clone/` and the
      `COGA_RECURRING_SCOPE/TEMPLATE/PERIOD` env names are removed.
- [ ] Also removed: `recurring.Template.clone_scoped` / `.scope`, the
      `scope` field on the template status dataclass, the named-launch
      refusal for clone templates, and `recurring-list/ticket.py`'s clone
      rows and scope parsing.
- [ ] A template with `scope: clone` is a template error naming the removal.
      `scope: repo` earns an `obsolete-key` warning; that check does not
      exist for templates today, so add it in
      `validate._check_recurring_templates`.
- [ ] Leftover `.coga/recurring-clone/` directories on operators' machines
      are left alone (simplify/3 retires `.coga/`); the release note says
      they can be deleted.
- [ ] `coga/recurring/upstream-coga/ticket.md` drops `scope: clone` and runs
      as an ordinary repo job on the owner host, in the primary checkout
      (no disposable clone), so `[upstream] checkouts` from
      `coga.local.toml` resolves as it does today; verify that. Its cursor
      code is unchanged. It keeps filing draft tickets in `coga/tasks/` with
      `coga create`. They are published by the owner's session-end rule
      (push all `coga/` to main), implemented by
      `simplify/9-stop-leaving-the-audit-log-uncommitted`; until that lands
      they stay local for the owner to commit, as today. Remove the dead
      "bump only if a task exists" branch and update its `__main__`
      comment. Verified by one `coga recurring launch upstream-coga` on this
      repo with the output on the blackboard.
- [ ] Also updated: `tests/test_upstream_coga.py` (asserts `scope: clone`),
      `tests/test_packaging.py` (calls `recurring.scan_clone_due`), the
      `clone_only` kwarg of the fake runner in `tests/test_recurring.py`,
      `tests/fixtures/seeded-repo/coga/recurring/trim-log/ticket.md`
      (`scope: repo`), `docs/contexts/coga-dev/codebase/SKILL.md` and
      `docs/contexts/coga-dev/internals/SKILL.md` (index), the `coga/secrets`
      paragraph on the clone-scoped scrubbed `ticket.py`, and
      `coga/recurring/templates/package-definitions-migration.md`
      (`.coga/recurring-clone/` ledgers). Grep `scope`, `clone_only`,
      `recurring_clone`, `recurring-clone` before finishing.
- [ ] Docs: `coga-dev/internals/recurring-clone` deleted; the clone-scope
      text in `coga/recurring`, `coga/recurring/scheduling` ("Repo scope and
      clone scope") and `coga/recurring/templates` (`scope` field) removed;
      the shipped `trim-log` template drops `scope: repo`.
- [ ] Tests: `tests/test_recurring_clone.py` deleted; tests cover the
      `scope: clone` template error and the `scope: repo` warning.
      `uv run pytest` passes and `coga validate` is clean.


## Context

### Notes

- Sibling of `simplify/1-simplify-recurring-around-copied-run-tickets` (core
  recurring rework); independent of it and can land first. If simplify/1
  lands first, rebase onto its `recurring.py` / `recurring_runner.py`.
  This ticket owns deleting the "Repo scope and clone scope" section of
  `coga/recurring/scheduling` and the `trim-log` `scope: repo` removal;
  simplify/1 rewrites the rest of those contexts.
- Code map: `src/coga/recurring_clone.py` (clone ledger and logs under
  `.coga/recurring-clone/`); `recurring.scan_clone_due`,
  `recurring._declares_clone_scope`; `recurring_runner._run_clone_scoped`
  (called from `run_recurring_scan`); `bootstrap/recurring-list/ticket.py`
  clone rows. `coga/recurring/upstream-coga/ticket.md` is the only
  `scope: clone` user.
- Cited, not attached (being edited):
  `src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/`
  `SKILL.md`, `scheduling/SKILL.md`, `templates/SKILL.md`;
  `docs/contexts/coga-dev/internals/recurring-clone/SKILL.md`.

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

The blackboard is a notepad to be written to often as the human and agent works through a task.
