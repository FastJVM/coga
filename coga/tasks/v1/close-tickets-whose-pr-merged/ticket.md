---
title: Close tickets whose PR merged
status: active
owner: nicktoper
created: 2026-12-01 12:58
contexts:
- coga-dev/microkernel/objectives
- coga/git
- coga/lifecycle
- coga/recurring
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
step: 5 (peer-review)
agent: claude
---

## Description

Coga no longer notices when a ticket's PR merges. The ticket sits `active` at
its owner `review` step until someone runs `coga mark done` by hand. Ten such
tickets were closed manually on 2026-12-01. The old autoclose job
(`src/coga/autoclose.py`, the `autoclose-merged` recurring template and its
tests) was deleted by the plain-Git migration (91c688048). The canceled
`v1/microkernel/17-move-autoclose-to-the-edge` (PR #1273) records what it did.
This ticket keeps only "close tickets whose PR merged". Checkout disposal, the
owned-branch sweep and worktree handling stay out (v1/03 decisions 1 and 2).

**Decision: a stateless script command ticket, not a recurring template.**
Ship `bootstrap/close-merged` (a `ticket.md` + `ticket.py` pair beside
`bootstrap/retire`), reached by a new default alias
`close-merged = "launch bootstrap/close-merged --"`. The owner runs
`coga close-merged` in their own checkout. Reasons:

- Closing must run the ticket's `exit` script. `git/ticket-exit` refuses a
  detached `HEAD` ("HEAD is detached; nothing was committed or published"),
  and recurring work always runs in a temporary worktree with a detached
  `HEAD` (`coga/recurring` checkout policy). A recurring template could only
  close tickets by skipping the exit script, which the constraint forbids.
- The owner is a ticket's single writer (microkernel objectives, owner
  2026-11-19). An owner-run command in the owner's checkout keeps that; an
  unattended worktree would not.
- It is pure edge code over stable interfaces (`gh pr view`, `coga mark
  done`), so it needs no core module and no `runner.RECIPES` entry, and a
  user can copy and change it like any command ticket.
- A pre-pass inside megalaunch (2,558-line `ticket.py`) would hide the
  behavior in the largest script and couple it to queue semantics. Whether
  megalaunch should later invoke this command is an open question; it is not
  part of this ticket.

### Acceptance criteria

- [ ] `coga close-merged` exists as a default alias expanding to
      `launch bootstrap/close-merged --`; `close-merged` is **not** in
      `BUILTIN_COMMANDS`.
- [ ] Packaged `src/coga/resources/templates/coga/bootstrap/close-merged/ticket.md`
      and `ticket.py` exist and are listed in `tests/required_package_resources.txt`
      and in `tests/test_packaging.py`'s package-resource list (beside
      `bootstrap/retire`).
- [ ] A candidate is a live ticket (from `coga.tasks.list_tasks`) whose
      `status` is `active` or `blocked` and whose `## Dev` records a valid
      `pr:` URL (`coga.blackboard.read_dev_fields`). Terminal tickets and
      tickets without `pr:` are ignored silently.
- [ ] For each candidate the script reads the PR state once with
      `gh pr view <pr-url> --json state` (run from the checkout top).
- [ ] `MERGED` + `active` + `owner == cfg.current_user` + the ticket's
      `base:` equals the checkout's current branch → the script runs
      `coga mark done <slug> --message "PR merged: <url>"` as a subprocess.
      This writes `status: done`, logs the event and runs the workflow's
      `exit` script (`git/ticket-exit`, which publishes the ticket to
      `<remote>/<base>`). Nothing in the script writes the ticket itself.
- [ ] `MERGED` but `blocked` → reported ("PR merged but ticket is blocked;
      answer or mark done by hand"), not closed.
- [ ] `MERGED` but owner is someone else → reported, not closed.
- [ ] `MERGED` but the checkout is on a different branch than `base:` →
      reported with both names ("switch to `<base>` and rerun"), not closed.
- [ ] `CLOSED` (closed without merge) → reported for the owner with the URL;
      never canceled or otherwise written.
- [ ] `OPEN` → nothing printed except in the summary count.
- [ ] Fail loud, no recovery: a detached `HEAD` refuses before any `gh`
      call (exit 2). A candidate whose `## Dev` records `pr:` but no `base:`
      or no `remote:` stops the run naming the ticket (exit 1). A failing
      `gh pr view` (missing `gh`, auth, network, unknown state value) stops
      the run naming the ticket and `gh`'s stderr (exit 1). A non-zero
      `coga mark done` stops the run with its exit code. Tickets already
      closed earlier in the run stay closed; the output says which.
- [ ] `--dry-run` prints what would be closed and reported and runs no
      `coga mark done`.
- [ ] The run ends with a one-line summary: closed / reported / open counts.
- [ ] The stale comment in `src/coga/aliases.py` above `DEFAULT_ALIASES` is
      cleaned up: the two garbled lines "PR discussion aliases accept a short
      launch-argument block. / launch-argument prompt block through the same
      argv rewrite." become one correct sentence, and a sentence for
      `close-merged` is added. No mention of autoclose remains there.
- [ ] Docs updated in the same PR (package copies): `coga/cli` alias table
      gets a `close-merged` row; `coga/git` "Branch to merge" says that
      `coga close-merged` closes owner-gate tickets whose PR merged, linking
      the command ticket; the command ticket's `ticket.md` owns the
      behavior. No `coga-dev/` topic is packaged.
- [ ] Tests (`tests/test_close_merged.py`) cover each outcome above with a
      fake `gh` on `PATH` and a recorded fake for the `coga mark done`
      subprocess; `tests/test_aliases.py` asserts the default alias.
      `python -m pytest` passes; `coga validate --json` is clean.

### Proposed shape

1. **`bootstrap/close-merged/ticket.py`** (Typer app, modeled on
   `bootstrap/retire/ticket.py`: honors `COGA_SCRIPT_HELP`, `_bail` exits
   2). Rough structure, ~120 lines:
   - `close_merged(dry_run: bool)` — `load_config()`; current branch via
     `git branch --show-current` (empty → refuse detached); iterate
     `list_tasks(cfg)`, `read_ticket(ref)`, skip terminal statuses
     (`coga.lifecycle.TERMINAL_STATUSES`), read Dev fields from the
     ticket's blackboard with `read_dev_fields`.
   - `pr_state(url) -> str` — `subprocess.run(["gh", "pr", "view", url,
     "--json", "state"], capture_output=True, text=True)`; non-zero or a
     state outside `{"OPEN", "CLOSED", "MERGED"}` raises.
   - `classify(...)` — pure function returning `close`, a report reason,
     or `open`, so tests can cover the decision table without Git.
   - Close by `subprocess.run([sys.executable, "-m", "coga.cli", "mark",
     "done", ref.id_slug, "--message", f"PR merged: {url}"])`, the same
     callback form `bootstrap/megalaunch/ticket.py` uses for
     `launch bootstrap/ticket`, so the installed interpreter's `coga` runs.
   - Collect report lines; print them grouped after the closes, then the
     summary.
2. **`bootstrap/close-merged/ticket.md`** — title, the one-paragraph job
   description, the decision table above, `--dry-run`, and how to customize
   (copy to `coga/bootstrap/close-merged/`).
3. **`src/coga/aliases.py`** — add the `DEFAULT_ALIASES` entry; fix the
   comment as described.
4. **Docs** — `coga/cli` row, `coga/git` "Branch to merge" sentence.
5. **Tests and packaging lists** as in the acceptance criteria.

### Out of scope

- Checkout disposal, deleting merged branches (local or remote), the
  owned-branch or clone-wide branch sweep, worktree handling (v1/03
  decisions 1 and 2; "manage merged branches separately with Git").
- Auto-canceling or blocking tickets whose PR was closed without merge.
- Review-thread reports and the old autoclose worklist.
- Running from a recurring template or unattended, and wiring the command
  into megalaunch (see Open Questions).
- Closing tickets owned by someone else, or tickets whose base is not the
  current branch.
- Stale `autoclose` mentions in tests (`tests/test_runner.py` uses it as a
  placeholder recipe name; `tests/test_init.py` and `tests/test_retire.py`
  fixtures) and in `coga/edge-code/edge-code-upgrades.md`, which documents
  retiring old local definitions and stays valid.
- Removing the stale untracked `__pycache__` directories left under
  `recurring/autoclose-merged/` and `recurring/branch-sweep/` (local
  artifacts, not tracked).

## Context

- `src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-exit/run.py`,
  `exit_()`: refuses a detached `HEAD`; with `branch:` recorded it needs
  `base:` and `remote:`; when the checkout is on `base` it only publishes
  the ticket (`publish_ticket`) and fast-forwards the base; on the ticket
  branch it would first commit pending code and push; on any other branch
  it refuses. The "base equals current branch" rule in this spec makes every
  close take the publish-only path.
- `src/coga/commands/mark.py`, `done()`: the CLI writer for `done`; it calls
  `coga.mark.mark_done` and then `step_scripts.run_exit_after_transition`,
  so a subprocessed `coga mark done` runs the exit script. `mark_done`
  validates the prospective `done` ticket before writing (`assert_task_valid`).
  `coga/lifecycle` allows `done` only from `active`.
- `src/coga/blackboard.py`, `read_dev_fields()`: parses `## Dev`; its
  `_normalize_dev_field` already rejects a `pr:` that is not a full
  `/pull/` URL. Used the same way by
  `bootstrap/workflows/_scripts/code/merge-pr/run.py`, whose `pr_view()` is
  the existing `gh pr view --json` pattern to follow.
- `src/coga/tasks.py`, `list_tasks()`: enumerates task directories, skipping
  parked `_` trees.
- `src/coga/aliases.py`, `DEFAULT_ALIASES` and the comment block above it;
  `BUILTIN_COMMANDS` must stay unchanged. `tests/test_aliases.py` checks the
  default alias table (see the `retire` assertions).
- `src/coga/resources/templates/coga/bootstrap/retire/ticket.py` and
  `ticket.md`: the nearest model for a small stateless script command
  ticket reached by a default alias.
- Docs: `src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md`
  (alias table, `retire` row) and `.../coga/git/SKILL.md` ("Branch to merge":
  "The owner reviews and merges the PR; the final bump publishes `status:
  done`...").
- The ticket's own `pr:` is written by `git/push-and-open-pr`; tickets on the
  `code/*` workflows reach the owner `review` step with `pr:` recorded.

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

## Decisions (implement, 2026-12-16, attended with nicktoper)

Open questions kept at the spec's answers, which the owner did not change:
not wired into megalaunch; blocked + merged is reported; only the current
user's tickets close; the run stops at the first failure.

How the evaluator's must-fixes were settled:

1. **Steps a merge can finish.** A ticket closes only on its final workflow
   step whose effective role (`bump.effective_step_role`) is `owner`. Any
   other step (agent step, nonfinal owner step, after a rewind) is reported
   with its step. Tests cover all three.
2. **Publication.** Owner: "push as often as possible (remote branch is
   truth: local branches are transient)". So no guard keeps
   `git/ticket-exit` from committing or pushing. The extra
   `branch`-distinct-from-`base` refusal was dropped. The spec's
   `base:`/`remote:` stop and its "checkout on `base:`" rule stay. The
   command ticket promises publication only through the workflow's `exit`.
3. **Read-only.** `COGA_SCRIPT_READ_ONLY=1` without `--dry-run` exits 2
   before any `gh` call.

Recommendations taken: the blocked message says "unblock it first, then
rerun or mark done by hand"; `--dry-run` says "would close"; a failure prints
the partial summary and "already closed: ..."; `coga mark done` output is not
captured; one test runs a real `mark done` whose `exit` fails (exit 7, ticket
stays `done` locally).

## Design notes

- Recurring was rejected: `git/ticket-exit` refuses a detached HEAD, and
  recurring worktrees are always detached.

## Evaluator review

Needs revision before implementation. The stateless command, alias, package
owners and workflow fit one PR. The body headings compose correctly.

### Must fix, in priority order

1. **Define which steps a merge can finish.** The description and Git docs
   target owner review. The close predicate checks the ticket owner alone
   for routing. A rewind preserves `pr:`, and packaged
   `bootstrap/workflows/code/agent-merge.md` ends on an agent step.
   `src/coga/commands/mark.py::done` accepts active tickets at any step,
   so the proposed rule could skip remaining work. Require a final owner
   review gate or explicitly justify broader completion against
   `coga/workflows` “Obligations that outlast a merge”. Test a rewind, an
   agent step and a nonfinal owner step with a merged PR. Use
   `src/coga/bump.py::effective_step_role` for inherited roles. All seven
   live PR records in this checkout are at final owner review, so restricting
   closure to that gate covers the observed cases. PR states were not queried.
2. **Make the publish-only guarantee true.** In packaged
   `bootstrap/workflows/_scripts/git/ticket-exit/run.py::exit_`, if
   `branch == base == HEAD` (branch names), the first arm calls
   `commit_code` and can push unrelated edits. Missing `branch:` selects
   the upstream remote or origin even if Dev names another remote.
   Require a recorded branch distinct from base before invoking mark and
   test both malformed records. Scope the publication promise to workflows
   using that exit. `src/coga/step_scripts.py::run_exit_script` returns
   success without running anything for a workflow with no exit.
3. **Protect read-only dispatch.** Direct `coga launch --read-only
   bootstrap/close-merged` can reach the writer. `coga/launch` “Read-only
   command dispatch” leaves enforcement to the script. Require and test
   refusal before any mark unless explicitly previewing, following
   `bootstrap/migrate/ticket.py::migrate` and `COGA_SCRIPT_READ_ONLY`.

### Recommendations

- Say “unblock first, then rerun or mark done” for blocked tickets.
  `commands/mark.py::_DONE_FROM` rules out the suggested direct mark.
- Specify “would close” for previews and partial counts on failure.
  Preserve child diagnostics. `mark.mark_done` prints done before the
  exit runs, so a failed handoff can leave a local close pending sync.
  Include a real mark with a failing test exit alongside the fake subprocess
  cases (`tests/test_step_scripts.py::test_failed_exit_keeps_the_write_and_fails_the_command`).

At `30ce7221c`, 12 focused pytest cases passed covering alias forwarding,
Dev parsing, rewind, mark, step exits, publication and read-only refusal.

## PR

```yaml
title: Add coga close-merged to close tickets whose PR merged
author: claude
author_evidence: >-
  Attended implement session on Claude Opus 5.5 (claude-opus-5-5) with the
  owner present; launched with agent=claude.
head: f62bcacf0b6329a89e5822ab6e540670b8721a0b
base: 55c6d385ff486bc0ae375c38d3c2d01d5a2e66b0
depth: deep
rationale: >-
  New owner-run command that writes ticket status and runs exit scripts that
  push. Read the step-eligibility rule (final owner gate only) and the
  owner's "push as often as possible" decision under Decisions.
implementation: >-
  Stateless script command ticket bootstrap/close-merged (ticket.md and
  ticket.py beside bootstrap/retire), reached by the default alias
  close-merged = "launch bootstrap/close-merged --". It lists live tickets
  with a pr: under Dev, reads each PR state once with gh pr view --json state,
  and runs coga mark done in its own process for an active ticket owned by
  the current user, on its final owner step, with the checkout on its base.
  Every other merged or closed-unmerged PR is reported. --dry-run previews;
  a read-only launch refuses without it. Pure edge code over gh and coga mark
  done; no core module and no runner.RECIPES entry.
deviations: >-
  Beyond the written acceptance criteria, per the evaluator review: closes
  only at the final owner gate, and refuses read-only launches without
  --dry-run. The evaluator's branch-distinct-from-base refusal was not added,
  on the owner's instruction to push as often as possible.
limitations: >-
  coga validate --json is not clean, but only because of the unrelated
  ticket idle-repo-issue (skills: keys, missing step instructions) and
  warnings on other tickets; nothing in this change. Native Windows and macOS
  runs are deferred to release. Not tried against a real gh or GitHub; gh is
  faked on PATH.
files:
  src/coga/aliases.py: >-
    Add the close-merged default alias and replace the garbled PR-discussion
    comment with one correct sentence plus a close-merged sentence.
  src/coga/resources/templates/coga/bootstrap/close-merged/ticket.md: >-
    Command ticket that owns the behavior, the decision table, failure modes
    and how to fork it.
  src/coga/resources/templates/coga/bootstrap/close-merged/ticket.py: Script implementation.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: Alias table row for close-merged.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: >-
    Branch to merge now points at coga close-merged for closing merged
    owner-gate tickets.
  tests/required_package_resources.txt: Require the two new package resources.
  tests/test_aliases.py: Assert the default alias and that close-merged is not a built-in.
  tests/test_close_merged.py: >-
    Cover every outcome with a fake gh on PATH and a recorded mark fake, plus
    one real mark done with a passing and a failing exit script.
  tests/test_packaging.py: List the new resources beside bootstrap/retire.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Implement step; the workflow's later review step owns code review.
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_close_merged.py tests/test_aliases.py
    status: passed
    head: f62bcacf0b6329a89e5822ab6e540670b8721a0b
    base: 55c6d385ff486bc0ae375c38d3c2d01d5a2e66b0
    detail: 57 passed (Linux, Python 3.12.12).
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: f62bcacf0b6329a89e5822ab6e540670b8721a0b
    base: 55c6d385ff486bc0ae375c38d3c2d01d5a2e66b0
    detail: >-
      3190 passed, 27 skipped in 239s on Linux, Python 3.12.12, at the rebased
      head (uncommitted tree identical apart from coga/tasks).
  - command: .venv/bin/coga validate --json
    status: failed
    head: f62bcacf0b6329a89e5822ab6e540670b8721a0b
    base: 55c6d385ff486bc0ae375c38d3c2d01d5a2e66b0
    detail: >-
      Exit 1 only because of the unrelated ticket idle-repo-issue (4 bad-shape
      errors, 1 missing-step-instructions error); no issue names this change.
  - command: native Windows and macOS full suite
    status: not-run
    detail: Deferred to release per coga-dev/testing.
```

## Dev

branch: coga/v1-close-tickets-whose-pr-merged
base: main
remote: origin

## Step exit failure

2026-12-16T21:33:55-08:00

v1/close-tickets-whose-pr-merged: exit script 'git/ticket-exit' failed (exit 1). The transition was written locally. The checkout was left where the script stopped.

Fix the cause and run `coga sync v1/close-tickets-whose-pr-merged`. If you finish the handoff by hand, remove the `## Step exit failure` section from '/home/n/Code/coga/coga/tasks/v1/close-tickets-whose-pr-merged/ticket.md' before launching again.
