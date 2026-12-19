---
title: Guard recurring sweeps against an editable coga on a feature branch
status: active
owner: nicktoper
created: 2026-12-07 13:33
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
step: 2 (peer-review)
---

## Description

### What broke

The 2026-12-07 13:10 bare sweep of `/home/n/Code/claude/coga` reported this template error:

> `phone-home`: …/coga/recurring/jobs.toml enables 'phone-home', but neither a local recurring/phone-home/ticket.md nor a bundled definition exists.

As a result, phone-home did not run this period. The sweep record does not count the skip as a failed task.

The repo was not at fault. `coga/recurring/phone-home/ticket.md` is a valid state-only carrier: it has the `coga:recurring-state` marker, so `inspect_parent_dir` classifies it as `CARRIER`. The definition comes from the package (`packaged_recurring_dir() / "phone-home"`). That definition exists on `main` in both checkouts on this machine. Run after the sweep, `template_source_for_selection(cfg, "phone-home", …)` returns `enabled / package` with either interpreter.

### Root cause

The `coga` on `PATH` (`~/.local/bin/coga`, a uv tool) is an **editable install of a different checkout**:

- `~/.local/share/uv/tools/coga/.../direct_url.json` → `file:///home/n/Code/coga`, `editable: true`
- `coga.__file__` → `/home/n/Code/coga/src/coga/__init__.py`

So `packaged_template_path()` (`src/coga/paths.py:50`) reads `src/coga/resources/` from whatever branch `/home/n/Code/coga` has checked out at that moment. The reflog for `/home/n/Code/coga` shows an agent working there during the sweep:

- 13:05–13:09: rebase, reset and commit on `coga/simplify-2-dissolve-coga-edge-into-ticket-and-sk`
- 13:13:48: back to `main`

On that branch's tip (`bd41e54c9`), `src/coga/resources/templates/coga/recurring/` has no `phone-home/`; the simplify/2 work removes it. The sweep therefore resolved bundled definitions against a feature branch that was in the middle of a rebase. The error message gave no hint of this: it names neither the package path it searched nor the fact that the package is an editable checkout.

### Related noise in the same record (no separate fix needed)

`recurring/dream — damaged-template` looks like a false alarm. `git diff` of `coga/recurring/dream/ticket.md` changes only `serviced_period: 2026-W49 → 2026-W50`, below the fence. The swept checkout itself also fast-forwarded mid-run (`634ebe394` at 13:10:33, five seconds after the sweep started). The run note itself names that as a possible cause. Open ticket `simplify/10` (run recurring work in a temporary worktree) already removes that hazard, so this ticket does not need to address it.

### Where it lives

- `src/coga/recurring.py`: `packaged_recurring_dir()` and `template_source_for_selection()`, which produce the "neither … nor a bundled definition" error around line 732
- `src/coga/paths.py`: `packaged_template_path()`
- The recurring sweep entry point (`coga recurring` / `--all`), where a preflight would go

### What a fix has to do

1. **Make the error diagnosable.** When a bundled definition is missing, the error must name the package resource directory it checked, for example `/home/n/Code/coga/src/coga/resources/templates/coga/recurring`. If the package is an editable or source checkout, the error should say so and give that checkout's current branch.
2. **Detect an unstable package source before sweeping.** At sweep start, take the package's resource root and check whether it sits inside a git work tree. If it is on a branch other than its default branch, is mid-rebase or merge, or has a dirty tree, do one of two things:
   - abort the sweep with a clear message, or
   - at minimum, report a sweep-level warning in the run record so the autofix analyst can tell this apart from a genuinely missing definition.

   Prefer to snapshot the package resource root once at sweep start, so all jobs in one sweep resolve against the same tree.
3. **Add a test.** Point `packaged_recurring_dir` at a temp git repo checked out on a non-default branch that lacks a job enabled in `jobs.toml`. Assert that the sweep reports the editable or unstable package source, not a bare "stale entry" error.
4. **Document it.** Add a note to the `coga/recurring` user topic (package copy under `src/coga/resources/templates/coga/bootstrap/contexts/`) that bundled definitions come from the running coga install. If that install is editable, it must stay on its base branch while sweeps run.

---

Written by the `coga recurring` autofix loop from the sweep this
ticket's `run-log.md` records. The finding is an agent's
reading of that run, not a verified diagnosis: confirm it against
`run-log.md` before changing anything, and close the ticket
through the workflow's already-satisfied path if the problem was
transient or already fixed.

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

## Dev

branch: coga/autofix-guard-recurring-sweeps-against-an-editab
base: main
remote: origin

## Findings

- Confirmed against run-log.md: the 2026-12-07 sweep reported phone-home as
  "neither a local … nor a bundled definition" while the repo had a valid
  carrier; root cause is the editable install on a feature branch, as described.
- Decision: implemented requirement 1 (the error names the searched package
  directory and says bundled definitions come from the running install, telling
  an editable user to check its branch) and requirement 4 (doc note in the
  coga/recurring Commands section). Did NOT add the git preflight (requirement 2)
  or editable/branch detection (1b): coga-dev/principles "Fail loud" and
  coga/context.md forbid code that detects or diagnoses a rare case. The error
  naming the cause (a path inside a source checkout) is the sanctioned remedy.
  Requirement 3's test was adapted: the existing
  tests/test_recurring_state.py::test_removed_job_reports_stale_schedule_and_alias
  already covers carrier + enabled + no bundled definition; it now asserts the
  package path and editable hint appear. If the owner still wants the preflight,
  that is a principles exception for a follow-up ticket.

## PR

```yaml
title: Name the searched package directory in the missing bundled recurring job error
author: claude
author_evidence: Implement session ran Claude Opus 5.5 under coga launch (COGA_EXPECTED_AGENT=claude).
head: d9060b3391345e0372b888b49a6420dc08e70263
base: 02b474d227277041f0c2a41290e99808a77d96cc
depth: skim
rationale: Error-message and doc-only change; read the deviation, which drops the ticket's requested git preflight on principle.
implementation: template_source_for_selection's missing-definition error now names packaged_recurring_dir()/<name> and says bundled definitions come from the running coga install, so an editable checkout on a feature branch is identifiable; coga/recurring documents keeping an editable install on its base branch during sweeps.
deviations: No sweep-start git preflight and no editable/branch detection (ticket requirements 2 and 1b); coga-dev/principles Fail loud forbids rare-case detection code. The test extends the existing carrier/enabled/no-definition scan test instead of building a temp git repo on a non-default branch.
limitations: The error does not itself report the checkout's branch; the operator reads it from the named path.
files:
  src/coga/recurring.py: Name the searched package directory and the editable-install hint in the missing bundled definition error.
  tests/test_recurring_state.py: Assert the error names the package path and the editable-checkout hint.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: Document that bundled definitions come from the running install and an editable install must stay on its base branch during sweeps.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Implement step; the workflow's review step owns review.
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: d9060b3391345e0372b888b49a6420dc08e70263
    base: 02b474d227277041f0c2a41290e99808a77d96cc
    detail: 3184 passed, 27 skipped (run before commit on identical tree; rebase was a no-op).
  - command: .venv/bin/coga validate --json
    status: passed
    head: d9060b3391345e0372b888b49a6420dc08e70263
    base: 02b474d227277041f0c2a41290e99808a77d96cc
    detail: No new issues; 62 issues identical with and without the change, errors only in unrelated ticket idle-repo-issue.
```
