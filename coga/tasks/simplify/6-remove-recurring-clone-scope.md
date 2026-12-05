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
step: 2 (peer-review)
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
## Dev

branch: coga/simplify-6-remove-recurring-clone-scope
base: main
remote: origin


The blackboard is a notepad to be written to often as the human and agent works through a task.

## Implement handoff (2026-12-04, claude)

Done in `dc5684fe2` (on `origin/main` `b0074e943`; simplify/1 is not merged yet,
so no rebase onto its recurring rework was needed).

- Removed `recurring_clone.py`, `scan_clone_due`/`CloneDue`/`CloneScan`,
  `_declares_clone_scope`, `_run_clone_scoped`, `--clone-only`,
  `Template.scope`/`.clone_scoped`, `TemplateStatus.scope`/`clone_ledger`,
  the named-launch clone refusal and `recurring-list` clone rows.
- `Template.load`: any `scope` other than `repo` raises "`scope: <v>` was
  removed …" (bad-recurring-template). `validate._check_recurring_templates`
  warns `obsolete-key` for `scope: repo` (`recurring.OBSOLETE_SCOPE_REPO`).
- upstream-coga: `scope: clone` dropped, operating text updated, `__main__`
  always bumps `COGA_TASK_SLUG` after a successful `main`, as usage-report does.
  Cursor code unchanged.
- Docs: deleted `coga-dev/internals/recurring-clone`; edited `coga/recurring`,
  `scheduling` (section removed, owner sentence moved to Variants),
  `templates` (`scope` = removed), `secrets`, the package-definitions
  migration, `coga-dev/codebase`, `internals` index, `agent-spawn`. New
  `docs/release-notes/recurring-clone-scope.md` says leftover
  `.coga/recurring-clone/` can be deleted by hand.
- Repo grep for clone-scope names is clean apart from the new error text and tests.

### upstream-coga verification: open item for the post-merge run

`coga recurring launch upstream-coga` on this checkout output:
`Recurring sweep refused: HEAD is on the ticket branch
coga/simplify-6-remove-recurring-clone-scope; run recurring work from a
checkout of the base branch. No period task was created.` (The refusal also
sends an important `recurring-error` notification.) The `git/recurring-exit`
step publishes to `origin/main`, so a real period cannot run before merge.
Substitute evidence: in the primary checkout, `load_config()` gives
`repo_root=/home/n/Code/coga/coga`, `upstream_checkouts=()` (this machine
configures none), and the processor's `main(cfg)` printed
`[upstream] no checkouts configured — add [upstream] checkouts = [...] to
coga.local.toml.` exit 0. **Remaining:** after merge, run
`coga recurring launch upstream-coga` on main and paste its output here.

## PR

```yaml
title: Remove recurring clone scope
author: claude
author_evidence: Implement session ran as Claude (Opus 5.5) under megalaunch.
head: dc5684fe2305a0eee82e59073407b2e11541eabe
base: b0074e943f383b64c82b193674d3c9b7c4210029
depth: skim
rationale: >-
  The change mostly deletes code and has one owner-decided behavior change:
  `scope: clone` is now an error and `scope: repo` a warning. Read the
  upstream-coga bump change and the open item for the post-merge
  verification run.
implementation: >-
  Deletes the clone execution path (module, scan, runner, recipe flag,
  ledger, env names, list rows). Template.load rejects any scope other than
  repo, and validate warns obsolete-key on scope repo. upstream-coga becomes
  an ordinary period task that always bumps its period. The docs and a
  release note are updated.
deviations: >-
  The required live `coga recurring launch upstream-coga` was refused on
  the ticket branch by the sweep guard. Its exit step publishes to main, so
  it must run after merge. Config resolution and the processor were checked
  in the primary checkout instead.
limitations: >-
  This machine configures no `[upstream] checkouts`, so no draft tickets
  were filed. There was no independent review in this step.
files:
  coga/recurring/upstream-coga/ticket.md: "Drop scope: clone; describe it as an ordinary owner-host repo job."
  coga/recurring/upstream-coga/ticket.py: "Remove the bump-only-if-task branch and update the __main__ comment."
  docs/contexts/coga-dev/codebase/SKILL.md: "Drop recurring_clone.py from the source map."
  docs/contexts/coga-dev/internals/SKILL.md: "Drop the recurring-clone index entry."
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: "Drop clone-scoped runs from apply_tmp_env callers."
  docs/contexts/coga-dev/internals/recurring-clone/SKILL.md: "Deleted with the clone path."
  docs/release-notes/recurring-clone-scope.md: "Release note: removal, migration, leftover .coga/recurring-clone/ is deletable."
  src/coga/recurring.py: "Remove clone scan/types/props; reject removed scope values in Template.load."
  src/coga/recurring_clone.py: "Deleted: clone ledger and runner."
  src/coga/recurring_runner.py: "Remove _run_clone_scoped, --clone-only and clone dispatch."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Remove clone-scope overview and internals link."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: "Delete Repo scope and clone scope section; keep the owner sentence."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Document scope as removed."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/package-definitions-migration.md: "Drop .coga/recurring-clone/ ledger backup."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/secrets/SKILL.md: "Drop the clone-scoped ticket.py scrub paragraph."
  src/coga/resources/templates/coga/bootstrap/recurring-list/ticket.py: "Remove clone rows."
  src/coga/resources/templates/coga/recurring/trim-log/ticket.md: "Drop scope: repo."
  src/coga/validate.py: "Warn obsolete-key on scope: repo."
  tests/fixtures/seeded-repo/coga/recurring/trim-log/ticket.md: "Drop scope: repo."
  tests/test_packaging.py: "Drop scan_clone_due branch; trim-log has no scope."
  tests/test_recurring.py: "Drop clone_only kwarg; cover removed scope error and inert scope: repo."
  tests/test_recurring_clone.py: "Deleted with the clone path."
  tests/test_upstream_coga.py: "Assert no scope key."
  tests/test_validate.py: "Cover the scope: clone error and scope: repo warning."
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Review is a later workflow step.
checks:
  - command: uv run python -m pytest -q -p no:cacheprovider
    status: passed
    head: dc5684fe2305a0eee82e59073407b2e11541eabe
    base: b0074e943f383b64c82b193674d3c9b7c4210029
    detail: "3182 passed, 27 skipped in 208.79s."
  - command: uv run coga validate --json
    status: passed
    head: dc5684fe2305a0eee82e59073407b2e11541eabe
    base: b0074e943f383b64c82b193674d3c9b7c4210029
    detail: "0 errors; 76 warnings, all pre-existing (baseline count identical)."
  - command: uv run coga recurring launch upstream-coga
    status: failed
    head: dc5684fe2305a0eee82e59073407b2e11541eabe
    base: b0074e943f383b64c82b193674d3c9b7c4210029
    detail: "Refused by the sweep guard on the ticket branch (no period created); must run on main after merge."
```
