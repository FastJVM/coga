---
title: 6 Remove recurring clone scope
status: done
owner: nicktoper
created: 2026-12-04 14:54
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

pr: https://github.com/FastJVM/coga/pull/1333
branch: coga/simplify-6-remove-recurring-clone-scope
base: main
remote: origin
reviewed: d415f78bf4c294a170a504ac98e0ea1b35124e74


## Primary checkout verification

The first attempt on the feature branch hit the expected base-branch guard.
Codex then ran `coga recurring launch upstream-coga` from
`/home/n/Code/coga` on `main`, using the candidate package from
`03c49ef4bce1d50e9bd1d24e3bca47eba9937d84` and the two matching
template files temporarily applied to the working tree. The owner host's real
`coga.local.toml` has no upstream checkouts. The run used the normal
recurring enter and exit hooks with the outer review session environment
cleared and the optional autofix analyst disabled.

```text
Created recurring/upstream-coga
Launch: task recurring/upstream-coga (status=active, operator=claude)
→ entering step 1 (execute): execute (status=active, operator=claude)
recurring/upstream-coga: done
recurring-exit: published coga/tasks/recurring/upstream-coga to `origin/main`
[upstream] no checkouts configured — add `[upstream] checkouts = [...]` to coga.local.toml.
recurring/upstream-coga: script ran successfully
recurring/upstream-coga: task is done
```

The command exited 0. Commit `f0de60f07e41e9055e64c5295fc4766c01e547bb`
on `origin/main` contains the done period, its copied script and its four
audit lines. The temporary template changes were reversed, and the feature
branch was reconciled with that base. The candidate source, tests and
template match the reviewed tree byte for byte.

## Peer review

Codex reviewed Claude's implementation in a separate session. Review caught
stale checkout, recurring-list, migration and scratch-directory guidance. It
also found that deleting the clone-runner tests dropped eight checks of the
shared Windows Job Object and script wrapper. The review commit corrects the
guidance and preserves those checks in `tests/test_oscompat.py`.

The configured-client smoke test filed one draft, saved its source ID on the
template, and found zero new entries on an explicit rerun. Both periods
closed. The full Linux suite and repo validation receipts follow.

## PR

```yaml
title: "Remove recurring clone scope"
author: "claude"
author_evidence: "Claude Opus 5.5 implemented the change. Codex made documentation and shared-test corrections during independent review."
head: "d415f78bf4c294a170a504ac98e0ea1b35124e74"
base: "f0de60f07e41e9055e64c5295fc4766c01e547bb"
depth: "skim"
rationale: "Review the migration for custom templates and the owner-host checkout requirement. The live job completed, and the configured-client rerun filed each finding once."
implementation: "Remove the clone runner, ledger access, scan, CLI flag and list rows. A clone-scoped template now reports a removal error. The old repo default still runs and validation warns. The upstream job uses ordinary period creation and completion."
deviations: "The feature branch guard refused the initial live launch. Review ran the candidate package and template in the primary checkout on main with normal period publication. The blackboard includes its output."
limitations: "The owner host has no client checkouts configured. A separate test workspace exercised draft creation, cursor updates and reruns. Native Windows and macOS verification is deferred to release."
files:
  coga/recurring/upstream-coga/ticket.md: "Drop scope: clone; describe it as an ordinary owner-host repo job."
  coga/recurring/upstream-coga/ticket.py: "Remove the bump-only-if-task branch and update the __main__ comment."
  docs/contexts/coga-dev/codebase/SKILL.md: "Drop recurring_clone.py from the source map."
  docs/contexts/coga-dev/current-direction/SKILL.md: "Refer checkout selection to the recurring checkout policy."
  docs/contexts/coga-dev/internals/SKILL.md: "Drop the recurring-clone index entry."
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: "Drop clone-scoped runs from apply_tmp_env callers."
  docs/contexts/coga-dev/internals/recurring-clone/SKILL.md: "Deleted with the clone path."
  docs/release-notes/recurring-clone-scope.md: "Release note: removal, migration, leftover .coga/recurring-clone/ is deletable."
  src/coga/config.py: "Remove the obsolete clone-script reference from the Windows environment comment."
  src/coga/oscompat.py: "Describe Windows process-tree ownership after retiring the clone runner."
  src/coga/recurring.py: "Remove clone scan/types/props; reject removed scope values in Template.load."
  src/coga/recurring_clone.py: "Deleted: clone ledger and runner."
  src/coga/recurring_runner.py: "Remove _run_clone_scoped, --clone-only and clone dispatch."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: "Remove the retired clone script from the list of scratch directory users."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Replace clone scope instructions and document primary checkout requirements for named launches and sweeps."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: "Delete Repo scope and clone scope section; keep the owner sentence."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Document scope as removed."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/package-definitions-migration.md: "Drop .coga/recurring-clone/ ledger backup."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/secrets/SKILL.md: "Drop the clone-scoped ticket.py scrub paragraph."
  src/coga/resources/templates/coga/bootstrap/recurring-list/ticket.md: "Describe the ordinary serviced period shown in the report."
  src/coga/resources/templates/coga/bootstrap/recurring-list/ticket.py: "Remove clone rows."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/SKILL.md: "Describe verification of the invoking checkout."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-enter/run.py: "Align the script description with the recurring checkout policy."
  src/coga/resources/templates/coga/bootstrap/workflows/recurring/body.md: "Apply the default workflow to periods launched in the primary checkout."
  src/coga/resources/templates/coga/recurring/trim-log/ticket.md: "Drop scope: repo."
  src/coga/validate.py: "Warn obsolete-key on scope: repo."
  tests/fixtures/seeded-repo/coga/recurring/trim-log/ticket.md: "Drop scope: repo."
  tests/test_oscompat.py: "Retain eight shared Windows Job Object and wrapper checks from the deleted clone-runner tests."
  tests/test_packaging.py: "Drop scan_clone_due branch; trim-log has no scope."
  tests/test_recurring.py: "Drop clone_only kwarg; cover removed scope error and inert scope: repo."
  tests/test_recurring_clone.py: "Deleted with the clone path."
  tests/test_upstream_coga.py: "Assert no scope key."
  tests/test_validate.py: "Cover the scope: clone error and scope: repo warning."
review:
  reviewer: "codex"
  kind: "independent"
  status: "passed"
  head: "d415f78bf4c294a170a504ac98e0ea1b35124e74"
  base: "f0de60f07e41e9055e64c5295fc4766c01e547bb"
  detail: "Separate Codex reviewer traced all changed entry points and error paths, corrected stale checkout and migration instructions, restored shared Windows tests, and verified the resulting tree. Codex reviewed its own corrections."
checks:
  - command: "PYTHONPATH=\"$PWD/src:$PWD\" UV_CACHE_DIR=\"$TMPDIR/uv-cache\" uv run --no-sync pytest -q -p no:cacheprovider"
    status: "passed"
    head: "d415f78bf4c294a170a504ac98e0ea1b35124e74"
    base: "f0de60f07e41e9055e64c5295fc4766c01e547bb"
    detail: "Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 3190 passed, 27 skipped in 182.22s (0:03:02). The repository root on PYTHONPATH resolves the shared tests package."
  - command: "UV_CACHE_DIR=\"$TMPDIR/uv-cache\" uv run --no-sync coga validate --json"
    status: "passed"
    head: "d415f78bf4c294a170a504ac98e0ea1b35124e74"
    base: "f0de60f07e41e9055e64c5295fc4766c01e547bb"
    detail: "Exit 0, zero errors and 76 warnings. The tracked base snapshot reproduced 74. The other two identify pre-existing machine-local data and tmp directories."
  - command: "git diff --exit-code 03c49ef4b HEAD -- src coga/recurring/upstream-coga && COLUMNS=180 .venv/bin/coga recurring list"
    status: "passed"
    head: "d415f78bf4c294a170a504ac98e0ea1b35124e74"
    base: "f0de60f07e41e9055e64c5295fc4766c01e547bb"
    detail: "The final package and job exactly match candidate 03c49ef4b run on the primary checkout. Its named launch exited 0 and published the done period at f0de60f07. The final list shows that period done."
  - command: "coga recurring launch upstream-coga && coga recurring launch upstream-coga --rerun"
    status: "passed"
    head: "d415f78bf4c294a170a504ac98e0ea1b35124e74"
    base: "f0de60f07e41e9055e64c5295fc4766c01e547bb"
    detail: "Executed via python -m coga.cli in a temporary workspace with one configured client. First run filed one draft and saved its cursor. The rerun saw zero new entries. Both periods closed."
```
