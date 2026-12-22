---
title: Make megalaunch loop until no approved work is left
status: active
owner: nicktoper
created: 2026-12-10 15:42
contexts:
- coga-dev/principles
- coga/megalaunch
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
agent: claude
---

## Description

The owner wants to prepare tickets during the day and have megalaunch drain them unattended all night, in a terminal left open (tmux; the TTY requirement stays). Today one `coga megalaunch` run makes a single pass and stops the whole queue on a step-script or handoff failure, so a night of work needs someone to relaunch it. Make megalaunch itself the loop rather than adding a meta-megalaunch wrapper (owner decision 2026-12-10).

Shape to design: after a pass, megalaunch sweeps again while approved work remains (tickets opted in by overnight/1's `megalaunch:` field, tickets released by the dependency drain, tickets the owner approved since the pass started), and stops when a pass launches nothing. A failed ticket is recorded and the loop returns the checkout to the base branch and moves on instead of ending the night; only a failure that leaves the checkout unrecoverable stops it. Keep a whole-run budget (`--max-tasks` across passes, plus a wall-clock or stop-by limit) and decide how to react when an agent's usage limit is hit. The run ends with one summary for the morning covering every pass. Whether looping is the default or a flag is a design decision.

Owner gates already stop a ticket where its workflow requires (`code/with-review` stops at the PR review, `code/design-then-implement` at review-design), so no new workflow is needed. Prior art: the canceled `nightly-auto-drain-run-for-ready-tickets` (relay era, much broader scope). Depends on overnight/1. Update coga/megalaunch in the same PR.

### Design decision: sweeps loop by default; failures recover when the checkout is clean

A **pass** is what one run does today: the service-ordered sweep plus its dependency drain (`_run_sweep`, which ends in `_drain_satisfied_blockers`). After a pass, the run re-lists tasks and starts another pass. It stops when a pass launches nothing, or when a whole-run limit trips. Looping is the **default for the bare and directory sweep**, with no flag. A productive daytime run pays one extra pass that reads tickets and launches nothing. An explicit selection (`--pick`) stays a **single pass**, because it must never expand into unpicked work. The run-wide limits, failure recovery and summary below still apply to it.

The loop ends on its own. A launched chain that does not fail leaves its ticket at an owner step, `blocked`, terminal or removed. `_chain_stop_result` returns `None` only while the next step is agent-held, and the chain then fails at 8 steps or when the state does not change. A later pass can launch the ticket again only after a human acts: they pass an owner gate, approve the ticket, or a dependency finishes and the drain resolves the ask. Tickets with a `failed` row are excluded from later passes of the same run, and each ticket may still launch from the drain at most once per run.

So the loop picks up, on its next pass, every ticket that newly passes the sweep's gates since the previous pass began. That covers tickets approved with overnight/1's `megalaunch: true`, owner gates passed (for example review-design bumped from another terminal), new tickets, and drain releases. A ticket approved after a pass that launched nothing is not picked up, because the run has already ended (see Open Questions).

**Failure handling.** Today `stops_run` mixes two meanings: "the agent transport cannot start", and "enter ran and the step did not hand off, so the checkout may be mid-ticket". The second meaning becomes a new `needs_recovery` flag. After such a row, `_launch_until_stop` checks that the checkout is **recoverable** before it switches back to the start branch. Recoverable means `HEAD` is on a branch (not detached, as in an in-progress rebase), nothing is staged, and no tracked or untracked non-ignored path outside Coga state (`tasks/`, `log/`) differs from `HEAD`. If the checkout is recoverable, the existing `return_to_start_branch` runs. It carries the live ticket files, so the failure and the ticket's state are kept. The row stays `failed`, and the queue moves on to the next ticket. If not, the row gets `stops_run=True` and a detail naming the paths, and the run stops with the checkout left as it is (today's behavior). Megalaunch never commits, stashes or discards work to make a checkout recoverable: recovery remains a deliberate human act (coga-dev/principles, "Fail loud"). Commits that a failed ticket left on its own branch stay there.

**Agent usage limits.** Megalaunch does not try to recognize agent-specific usage-limit output. That would be fragile per-agent text matching, the kind of rare-case detection the principles reject. A usage limit shows up generically: the session idles until the idle backstop kills it, or the agent exits non-zero. A **consecutive-failure breaker** therefore stops the run after `CONSECUTIVE_FAILURE_LIMIT = 3` consecutive `failed` rows that actually ran something (`launched=True`). The stop reason says that an agent usage limit or outage looks like this. Any launched row that is not `failed` resets the count. Rows that never launched (an unreadable ticket, a reclassification) neither count nor reset. With the default 900 s idle backstop, a limit costs at most about 45 minutes, and the remaining tickets stay untouched for the next night.

**Whole-run limits.** `--max-tasks N` keeps its meaning: launch attempts, now counted across every pass (sweep, drain and selection). A new `--stop-by HH:MM` (24-hour, local time, the next occurrence: today if it is still ahead, otherwise tomorrow) is a deadline. After it passes, no new ticket starts. It is checked wherever `--max-tasks` is checked today: before each sweep candidate, before each drain launch, and before each pick. A chain that is already running is not interrupted. Its per-session `max_session` and idle backstops still apply.

**One summary.** Rows accumulate across passes. Each row records its pass number. The run records how many passes ran and why it stopped. `render_run_summary` and the notification line both show these.

### Acceptance criteria

- [ ] A bare `coga megalaunch` and `coga megalaunch <dir>` run passes until a pass launches nothing. Each pass re-lists tasks through `_tasks_in_service_order` and `filter_tasks_under`, so a ticket created, approved, or moved past an owner gate during pass N runs in pass N+1. Test: a fake agent session in pass 1 makes a second in-scope ticket ready (approve it, or bump its owner step). The second ticket launches in pass 2, and the run ends after an empty pass 3, with `Passes: 3`.
- [ ] `--pick` / `--pick <dir>` runs exactly one pass and never runs the drain (unchanged). `--max-tasks`, `--stop-by`, the consecutive-failure breaker and recovery apply to it.
- [ ] A ticket with a `failed` row is not launched again in later passes of the same run. Its later pass produces no row.
- [ ] The dependency drain's one-launch-per-ticket limit (`drained_slugs`) and its `known` refs (finished and deleted tasks) last for the whole run, not one pass.
- [ ] Recovery: after a failure with `needs_recovery` (an enter script failure, a failed step after enter, or an exit failure recorded during this chain), when the checkout is clean outside Coga state and `HEAD` is on a branch, the checkout returns to the start branch with the failure and ticket files carried over. The session publish runs, and the next queued ticket launches. The row detail ends with `; returned to \`<start>\``. Test with a real Git fixture: the enter script creates and switches to a ticket branch, then the step fails. The next ticket launches from the start branch.
- [ ] Unrecoverable: the same failure with an uncommitted change outside Coga state (and, in a separate case, a staged change or a detached `HEAD`) stops the run. The row is `failed` with `stops_run=True`, its detail names the paths, the checkout stays on the ticket branch with the change intact, and no later ticket or drain runs. The stop reason is `checkout needs recovery: <slug>`.
- [ ] A `## Step exit failure` recorded before this run, found at the top of `_launch_chain` before anything ran, gives a plain `failed` row with no recovery and no stop, and the queue continues. Today it stops the whole run.
- [ ] An agent that fails to start (`session.exec_failed`) still stops the run (`stops_run=True`), with stop reason `agent could not start`. A failed `return_to_start_branch` still stops it.
- [ ] Three consecutive launched `failed` rows stop the run, whether in one pass or across passes, with stop reason `3 consecutive failed launches (an agent usage limit or outage looks like this)`. A launched non-failed row in between resets the count. Non-launched failed rows neither count nor reset it.
- [ ] `--stop-by HH:MM` parses as 24-hour local time and resolves to the next occurrence. An invalid value exits 2 before anything runs. Once the deadline has passed, no new candidate, drain launch or pick starts. The stop reason is `stop-by HH:MM reached`. A chain running at the deadline is not interrupted. Test with an injected clock, not a sleep.
- [ ] `--max-tasks N` counts attempts across every pass. When it is reached, the stop reason is `--max-tasks N reached`. The existing rule that a `skipped-*` reclassification consumes nothing still holds.
- [ ] One row per launch: a launched row is appended. A non-launched row replaces an earlier non-launched row for the same slug, and is dropped when the slug already has a launched row in this run. A ticket launched in pass 1 (stopping at review-design) and in pass 3 (after the owner bumped it) has two rows.
- [ ] `render_run_summary` adds `Passes: N` and `Stopped: <reason>` lines. When more than one pass ran, each outcome line is suffixed ` (pass K)`. `_drain_post_text` appends `; N passes; stopped: <reason>`. Exit code stays 1 when any row is `failed`, 2 for usage errors, otherwise 0.
- [ ] Docs updated in the same PR (see Proposed shape §5). `python -m pytest` passes and `coga validate --json` is clean, with receipts per coga-dev/testing.

### Proposed shape

All code changes are in the edge script `src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py`. Nothing in `src/coga/` changes, so the microkernel rule holds.

1. **Run state object.** Replace the `attempted`/`max_tasks` integers threaded through `_run_sweep`, `_drain_satisfied_blockers` and `_run_selection` with one mutable `@dataclass _RunLimits`:
   - Fields: `max_tasks: int | None`, `stop_by: datetime | None`, `attempted: int = 0`, `consecutive_failures: int = 0`, `failed_slugs: set[str]`, `drained_slugs: set[str]`, `known: dict[str, TaskRef]`, `pass_number: int = 1`, `stop_reason: str | None = None`, and an injectable `now: Callable[[], datetime]` for tests.
   - `may_start() -> bool` checks the budget and the deadline, and sets `stop_reason` the first time either trips. It replaces every `max_tasks is not None and attempted >= max_tasks` check.
   - `record(result)` holds the attempt rule now copied in three places (`result.launched or not result.outcome.startswith("skipped-")`), plus the failure streak, `failed_slugs`, and the breaker's `stop_reason`.
   - Keep `_RunLimits` private.
2. **Passes.** In `_run_megalaunch_from`, the non-explicit branch calls a new `_run_passes(cfg, directory, owner_filter, limits, ...)`, which loops:
   - It increments `pass_number` and re-lists `queue = filter_tasks_under(_tasks_in_service_order(cfg), directory, cfg)`.
   - It calls `_run_sweep` with `limits`. `_run_sweep` skips `ref.id_slug in limits.failed_slugs` silently and stamps `pass_number` on each row.
   - It stops when `limits.stop_reason` is set, when any row has `stops_run`, or when the pass launched nothing (`stop_reason = "no launchable work left"`).
   - `_drain_satisfied_blockers` takes its `drained_slugs` and `known` from `limits` instead of creating them locally, and returns early on `not limits.may_start()`.
   - `_run_selection` uses the same `limits` and sets `stop_reason = "selection finished"` when it runs to completion.
   - `MegalaunchRun` gains `passes: int` and `stop_reason: str`.
3. **Result rows.**
   - Add `needs_recovery: bool = False` and `pass_number: int = 1` to `MegalaunchResult`. Thread them through `_result`.
   - Replace `_replace_result` with `_record_result` implementing the one-row-per-launch rule above. It is used by sweep, drain and selection, and by the `_has_result` checks the drain already makes. `MegalaunchRun.counts` counts rows as today, so `launched` counts launches.
4. **Recovery in `_launch_chain` / `_launch_until_stop`.**
   - In `_launch_chain`, every `stops_run=entered` becomes `needs_recovery=entered`. These are the enter-script failure, the post-enter re-preparation refusal, the post-enter routing failure, the post-enter human handoff, script and agent failures, timeouts, exit-code and unchanged-state failures, and removal after enter.
   - The `stops_run=True` set by `_chain_stop_result` for a recorded exit failure, and by the top-of-loop `exit_failure` check, become `needs_recovery=True`. The top-of-loop check passes `needs_recovery=launched`, so a failure from an earlier run that is found before anything ran needs no recovery and does not stop the run.
   - `exec_failed` keeps `stops_run=True`.
   - In `_launch_until_stop`, when `result.needs_recovery` and a start branch exists, call a new `_assert_recoverable(cfg, top)` before `return_to_start_branch`. It raises `StartBranchError` naming the paths when `HEAD` is detached, the index has staged changes, or a tracked or untracked non-ignored path outside Coga state differs from `HEAD`. On that error, return `replace(result, stops_run=True, detail=…)`, leave the checkout, and do not publish. Otherwise continue down today's return and publish path, appending `; returned to \`<start>\``.
   - Extract the shared path listing from `_leave_ticket_branch` (the `state_roots` / `is_state` / tracked+untracked computation) into one helper that both functions use, so "outside Coga state" has one definition.
   - The `_run_sweep` / drain / selection loops stop on `stops_run` as today, and record `stop_reason = f"checkout needs recovery: {slug}"`, or `"agent could not start"` for `exec_failed`. Use `"could not return to \`<start>\`"` for the return failure already in `_launch_until_stop`.
5. **CLI and docs.**
   - `megalaunch()` gains `--stop-by` (`metavar="HH:MM"`). Parse it in the command and exit 2 with a red message on a bad value. Pass a resolved `datetime` into `run_megalaunch(stop_by=…)`.
   - Update the `--max-tasks` help ("across every pass"), the `megalaunch()` docstring (loops until a pass launches nothing), the module docstring, the `run_megalaunch` and `_run_sweep` docstrings, and `render_run_summary`, `_drain_post_text` and `__all__` if a name changes.
   - `src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md`:
     - New `### Passes` section: the loop, termination, what is picked up, failed tickets excluded, that `--pick` is single-pass, and tmux as the overnight transport.
     - Rewrite the "Sessions" sentences that say a step-script or handoff failure "stops the queue" to describe recovery versus unrecoverable stops.
     - Add `--stop-by`, run-wide `--max-tasks` and the consecutive-failure breaker (with the usage-limit rationale) to "Budget, agent, scope, summary".
     - Update the summary paragraph: one row per launch, passes, stop reason. Change "one row per task", which no longer holds.
   - Check `coga/git` "Session publish" ("after each queue item") still reads true. No change is expected.
6. **Tests** (`tests/test_megalaunch.py`, reusing its `repo` fixture and fake session doubles):
   - One test per acceptance criterion above.
   - Update existing assertions that expect `stops_run` on post-enter failures (for example around the `row.stops_run and row.launched` and `all(not row.stops_run …)` cases) to the new recover-or-stop split.
   - Add a real-Git fixture case for both recoverable and dirty checkouts, and a summary-render test for `Passes:` / `Stopped:` / `(pass K)`.

Order of work: `_RunLimits` refactor with no behavior change (tests stay green), then `_record_result`, then `needs_recovery` and recovery, then passes, then `--stop-by` and the breaker, then summary and docs.

### Out of scope

- Waiting or polling for new work after an empty pass (a daemon mode). The run ends when a pass launches nothing. See Open Questions.
- Agent-specific usage-limit detection, or sleeping until a limit resets.
- Interrupting a running chain or session at `--stop-by`. Existing per-session backstops bound it.
- Automatic WIP commits, stashes or discards to make a dirty checkout recoverable, and retrying a failed ticket in the same run.
- Writing the summary to a file or blackboard. Stdout (tmux scrollback) and the one notification line are the morning record, as today.
- A cleanliness check on the ordinary (non-failure) return path. Today's behavior is unchanged.
- Passing `--stop-by` into overnight/3 batches. A nested batch counts as one attempt and is not interrupted (overnight/3 Open Question 3).
- The approval field itself and its checks. Those belong to overnight/1; this ticket only re-runs the sweep that applies them.

## Context

### Codebase facts for the implementer

- **Dependency on overnight/1.** Overnight/1 (at review-design, branch `coga/overnight-1-opt-tickets-into-megalaunch-with-a-m`) adds `_approved()` to the same `ticket.py`. It filters `_run_sweep`, `_drain_satisfied_blockers` and `_launch_chain`. Implement this ticket after overnight/1 merges, rebased onto it. The loop needs nothing from approval beyond re-running the sweep that checks it. Overnight/3 (batches) also builds on this file and on the loop's failure contract.
- **Where the queue lives.** `src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py` holds the whole policy. `run_megalaunch()` captures and syncs the start branch, then calls `_run_megalaunch_from()`, which chooses `_run_selection()` (explicit) or `_run_sweep()`. `_run_sweep()` takes the queue snapshot listed once in `_run_megalaunch_from()` and ends by calling `_drain_satisfied_blockers()`, which already re-lists tasks on every drain pass and loops until a drain pass launches nothing.
- **How a ticket runs.** `_launch_until_stop()` wraps `_launch_chain()` in `run_state.launch_tmp_scope`. It then returns to `_START_BRANCH` through `return_to_start_branch()` and publishes through `_publish_session()`. When `result.stops_run` is set, it returns early with no return and no publish. That early return is the hook for recovery.
- **What sets `stops_run` today.**
  - In `_launch_chain()`: the top-of-loop `exit_failure(cfg, ref)` check (`True`), enter-script exceptions (`True`), post-enter re-preparation and routing (`True`), post-enter human handoff (`True`), and every later failure as `stops_run=entered`. `exec_failed` is always `True`.
  - `_chain_stop_result()` sets it for a recorded exit failure, and as `entered` for non-active, non-terminal status.
  - `_launch_until_stop()` sets it when `return_to_start_branch()` raises `StartBranchError`.
  - Because the shipped `code/*` workflows use `enter: git/ticket-enter`, `entered` is true for almost every launch. That is why one failure ends today's night.
- **Recorded exit failures.** `src/coga/step_scripts.py::exit_failure()` reads a `## Step exit failure` section from the ticket's blackboard. The section persists until a human runs `coga sync <slug>` or removes it, so today one old exit failure stops every later run at its first candidate.
- **Silent carry hazard.** `return_to_start_branch()` backs up and restores only paths under `tasks_dir(cfg)` / `logs_dir(cfg)`, then runs `git switch --no-overwrite-ignore`. Git carries non-conflicting uncommitted code changes onto the target branch, which is why recovery needs its own check. `_leave_ticket_branch()` already computes "changes outside Coga state" (staged, tracked, untracked non-ignored, and ignored event logs). Extract that rather than writing a second version.
- **Shared attempt rule.** `_run_sweep()` and `_drain_satisfied_blockers()` each repeat `if result.launched or not result.outcome.startswith("skipped-"): attempted += 1`, and `_run_selection()` has its own budget check. `_RunLimits.record()` replaces all three.
- **Rows.** `_replace_result()` keeps one row per slug, so a drain launch replaces the sweep's `skipped-unresolved-blocker` row. `_has_result()` stops the drain re-adding a row. `MegalaunchRun.counts` indexes by `MegalaunchOutcome`, so no new outcome value is added. Stop reasons are run-level text, not outcomes.
- **Liveness.** `QUEUE_IDLE_TIMEOUT_SECONDS = 900.0` is the queue's idle default, resolved through `src/coga/session_limits.py::resolve_idle_timeout()`. A timeout comes back as `session.termination_kind == "timeout"` with `termination_reason`, and `_launch_chain()` turns it into a `failed` row. That is how a usage-limited agent appears to the breaker.
- **Tests.** `tests/test_megalaunch.py` (65 tests) builds a temporary repo through its `repo` fixture and stubs sessions. It already asserts `stops_run` behavior in the failed-handoff cases that this ticket changes.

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

## Open Questions

1. **Looping by default.** The spec makes the sweep loop with no flag, because the termination rule (stop after a pass that launches nothing) makes daytime runs cost one empty extra pass. The alternative is opt-in `--loop` (or `--overnight`), which keeps today's single pass as the default. That is more conservative, but the owner then has to remember the flag every night.
2. **Waiting for late approvals.** The run ends at the first empty pass. A ticket the owner approves at 1am, after an empty pass, waits for the next run. Should `--stop-by` also mean "keep polling (for example every 10 minutes) until the deadline"? The spec says no: wait-loops are daemon-like machinery and tmux plus a rerun covers the case.
3. **Breaker threshold.** The spec uses a fixed `CONSECUTIVE_FAILURE_LIMIT = 3`, which also applies to `--pick`. Make it a flag, use a different number, or count only timeouts? Counting only timeouts misses an agent that exits non-zero on a limit.
4. **Deadline spelling.** `--stop-by HH:MM` (local, next occurrence) only. Is a duration form (`--for 8h`) also wanted?
5. **Dirty checkout after failure.** The spec stops the night when a failed ticket leaves uncommitted code. The alternative is a WIP commit on the ticket branch before returning. That keeps the night going but is hidden recovery machinery, against "Fail loud".

## Dev

branch: coga/overnight-2-make-megalaunch-loop-until-no-approv
base: main
remote: origin

## Evaluator review

**Resolve before implementation.** The body sections compose correctly. The frozen workflow, attached contexts and single edge script fit the work. Overnight/1 is still at owner review. Its approval checks are a prerequisite. Queue symbols below refer to `src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py`.

### Must fix, highest impact first

1. **Recovery can reinstate a withdrawn approval.** Reproduced in disposable Git with packaged `workflows/_scripts/git/ticket-enter/run.py` and `return_to_start_branch`. Branch A from main with B approved, withdraw B's approval on main, enter A's existing branch (clean index and tree), then return. The working diff on main adds `megalaunch: true` back to B. The helper's `committed` list carries every difference against the start branch, including stale files A never edited. The next sweep can launch B. Require recovery to preserve newer unrelated base state or stop before overwriting it. Test this alongside `tests/test_ticket_enter_exit.py::test_return_to_start_branch_keeps_ticket_state_committed_on_the_branch`, which protects genuine branch edits.
2. **Keep failures visible and exclude them from the drain.** After a successful owner handoff, a later enter failure for the same slug has `launched=False`. The proposed row rule drops it, so `MegalaunchRun.counts` and the CLI can report success. Retain failures even after launches. Specify that a launch clears a prior provisional skip (see `tests/test_megalaunch.py::test_megalaunch_dependency_drain_reaches_fixed_point`). Check `failed_slugs` before any drain resolution or release, including in the same pass. A failed exit can leave a blocked ticket with a satisfied dependency. The sweep guard alone permits an automatic retry.
3. **Make recovery outcomes explicit.** In `_launch_chain` enter exceptions use literal `stops_run=True` and can occur before `entered` is assigned. Post-enter refusal, handoff and removal can return skipped or completed. Merely setting `stops_run` on those rows when recovery fails leaves exit code 0. Require every refused recovery to produce `failed`, including detached HEAD (report detachment, no path required). Preserve recorded exit failures ahead of timeout/nonzero handling, where the agent path currently tests `stop.stops_run`. Give checkout and transport stops priority over a simultaneous third failure.
4. **Define attempt and deadline boundaries.** Today only returns from `_launch_until_stop` use the attempt formula. Applying it to every row charges unreadable scans and drain preparation failures. Test an unreadable ticket followed by a ready one with `--max-tasks 1`. In `_run_selection`, phase 1 can start multiple agent interviews before phase 3 checks any limit. Specify whether the deadline covers those interviews. Check it before drain release and launch, and settle the stop reason when the last pick exactly exhausts the budget.
5. **Correct the pass timing test.** `_run_sweep` snapshots refs and reads each ticket when reached. Approving a later ref can launch it in the same pass. The drain also re-lists immediately. Require pickup by the next pass if still eligible. For the three-pass test approve an already visited ref or create a new active ticket. Count from 1 (`pass_number=1` plus a pre-increment starts at 2).

### Optional recommendations

- Describe 45 minutes as an estimate for three continuously idle sessions. Output resets the idle timer in `src/coga/repl_supervisor.py` and `src/coga/session_limits.py::resolve_max_session` has no implicit cap.
- Reuse the real Git `te` fixture in `tests/test_ticket_enter_exit.py`. The cited `tests/test_megalaunch.py` assertions cover exec failure and ordinary nonzero exits and should still hold.

Baseline on Linux before implementation, `.venv/bin/python -m pytest -q tests/test_megalaunch.py tests/test_ticket_enter_exit.py -k 'megalaunch or return_to_start_branch'` passed 90 tests. `.venv/bin/python -m coga.validate --json` exited 1 before review edits. Two unrelated `session-publish-refuses-*` tickets reference missing `coga/git/session-publish`. No issue on this ticket.
