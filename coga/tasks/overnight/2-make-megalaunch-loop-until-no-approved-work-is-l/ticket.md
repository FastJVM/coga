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
    assignee: owner
step: 7 (review)
agent: claude
---

## Description

Let the owner line up tickets during the day and leave `coga megalaunch` running overnight in a terminal such as tmux. Keep the TTY and existing workflow gates. At the end, print one summary showing what ran, what failed and why the queue stopped.

**No approval field.** Megalaunch takes every available ticket in scope, as it does today. The owner chooses a night's work with a sub-directory (`coga megalaunch <dir>`) and holds a ticket back with `coga block`. This ticket does not depend on overnight/1.

### Design decision

- **Sweep until empty.** Bare and directory runs repeat the service-ordered sweep and its dependency drain by default. Stop at the first pass with zero launches, including drain launches. A productive daytime run pays one extra scan. Work that becomes ready after the last scan waits for another invocation. `--pick` runs once without a drain.
- **Continue after safe recovery.** Keep failures visible and never retry a failed ticket in the same run. Preserve newer ticket state, such as a block, on every return to the start branch. After a script or agent fails, check for dirty code even when the workflow has no `enter` hook and the checkout is already on the start branch. Stop on dirty code or conflicting state. Leave commits on their ticket branch.
- **Respect unfinished handoffs.** Coga writes a transition before the exit script runs. A ticket can say `done` while its code is still on a local branch. Until recovery, leave that ticket's blockers alone and keep asks that depend on it open. Unrelated work can continue.
- **Move on after each error.** Record one `failed` row with the ticket and cause, exclude its slug for the rest of this invocation and continue with the next eligible ticket as soon as the checkout is safe. Even a series of failures never stops the queue by itself. No retry, backoff, task count limit or run deadline. Keep the existing session and per-ticket limits.

### What counts as a failure

A ticket fails when Megalaunch cannot read, prepare or start it, a script or agent fails, the chain times out or makes no progress, or a handoff fails. An unexpected exception while processing an identifiable ticket follows the same rule. Report the cause even if nothing launched. A normal owner gate, deliberate block, unresolved dependency or cancellation is a normal outcome.

A failed row makes the final exit code 1 even when later tickets succeed. An ordinary session publication warning stays in the row detail. Stop immediately if the checkout cannot safely be reused. Operator interrupts and errors that prevent the queue itself from running still propagate.

### Acceptance criteria

#### Passes and dependency drain

- [ ] Preserve service order, owner, directory and launch gates on every pass. Reread each candidate when reached. Pick up new tickets, unblocked tickets and owner handoffs visible locally by the next pass if still eligible and the run continues. In pass 1 a fake session unblocks an already visited in-scope ticket or creates a new active launchable ticket. It runs in pass 2. The empty pass 3 ends the run with `Passes: 3` and `Stopped: no launchable work left`. Also test a later ref becoming eligible within pass 1 and an initially empty sweep (one pass).
- [ ] `--pick` and `--pick <dir>` run one pass without a drain. Apply the same recovery and no-retry rules to picks. A normal finish reports `selection finished`.
- [ ] After any `failed` row, exclude that slug immediately from all further sweep, drain and selection work in this invocation. In particular, a failed exit can leave a blocked ticket with a satisfied dependency. Do not answer its asks, release it, relaunch it or add another row, even in the same pass.
- [ ] **Failed prerequisite.** An ask naming A stays open if A failed in this run or still has a `## Step exit failure` record, even if A says `done`. In a fresh invocation, B must still wait while A's record remains. After recovery clears the record, a later run can release B if A is done. Test A outside the queue's owner or directory scope too. Checking A as a dependency never launches it or adds an out-of-scope row.
- [ ] An ask naming both failed A and finished C stays open. A separate ask naming only C can resolve. If A failed and then disappeared this run, its disappearance cannot satisfy the ask. A normally retired prerequisite still counts as finished.
- [ ] **Failed dependent.** When an in-scope blocked ticket B has a recorded exit failure, leave its status, asks and answers unchanged. Test both partially and fully satisfied dependencies. Replace any provisional skip with one non-launched `failed` row giving the exit diagnostic. Skip preparation, resolution, release and launch for B. An unrelated ready drain candidate still launches. After recovery, a new run can process B normally.
- [ ] Retain known dependency refs across passes, including finished and deleted tasks and refs outside the launch directory. Preserve the drain's one-launch-per-slug rule across the run. Partial answers do not use a launch. Preserve the existing exclusion for session-limit blockers.
- [ ] Stop at owner gates such as review-design and PR review. A ticket can launch again once the owner passes the gate. Its existing per-ticket agent-time budget is shared across chains and passes, including the drain. Test that a second chain sees the remaining time. The eight-step cap applies to each chain.

#### Checkout and failure handling

- [ ] On any return, preserve newer unrelated state on the start branch, including updates fetched for fast-forward. In real Git, branch A while B is active, block B on the base, then enter A's old branch and fail cleanly. Recovery must leave B blocked in the worktree and after publication. Neither this pass nor the next launches B. Cover an ordinary return too, and keep `test_return_to_start_branch_keeps_ticket_state_committed_on_the_branch` green.
- [ ] Retain genuine branch edits and live ticket files, attachments, deletions and pending logs. If competing versions cannot safely be reconciled, stop before overwriting either version, name the paths and report failure. Test a conflicting edit to the same ticket and a base-only deletion. No stale file may be restored over a newer base and then published.
- [ ] Check recovery after a script or agent fails, an enter exception (even before `entered` is assigned), an incomplete handoff after enter, or an exit failure recorded during the chain. Require an attached branch, nothing staged, no tracked or non-ignored untracked changes outside Coga state and no conflicting Coga changes. On success, sync the start branch, run the usual per-item session publish and continue with the next eligible ticket. Append ``; returned to `<start>` `` only if the branch changed. Preserve the original outcome, including a skip or completed handoff. A failed step stays `failed`.
- [ ] **Failure without an enter hook.** In real Git, pick two tickets on the start branch. Have the first write `wip.py` and exit 7. Test both a script and an agent. Stop before the second ticket, leave the file intact and report the exit and unsafe path. Repeat with a clean failure and verify the second ticket starts on the base. Also test a clean failure after switching to a ticket branch.
- [ ] Test staged changes (including Coga state), tracked or untracked code changes, and detached HEAD separately. Refuse recovery before switching or publishing the item. Preserve the checkout and changes. Report `failed`, `stops_run=True` and `checkout needs recovery: <slug>`, naming offending paths or reporting detachment. This also applies when the original result was skipped or completed, including post-enter refusal, handoff or removal. Exit 1 and run no further picks, sweep or drain work.
- [ ] **Unreadable ticket after launch.** In real Git, enter a ticket branch and have the agent leave malformed `ticket.md` and untracked `wip.py`. Report one launched `failed` row with the read error and unsafe path, print the summary and exit 1. Both files stay on the ticket branch. No later work runs. Repeat without `wip.py` to verify that a safe return retains the malformed bytes, reports the failure once and lets the next ticket run. Preserve the existing outcome for a deliberately removed ticket.
- [ ] **Unreadable ticket after a script.** Have a sibling `ticket.py` write malformed `ticket.md` and exit 0. Report the read error in one launched `failed` row and the morning summary. Never start an agent for that step. Test clean continuation and dirty refusal as above. If the script instead exits 7, retain its exit code and stderr diagnostic even when the ticket cannot be read. A preflight refusal before any work ran stays non-launched.
- [ ] **Exception on one ticket.** Inject a `RuntimeError` inside Megalaunch while it processes a known ticket. Report the slug, exception type and message once, preserve the traceback on stderr and continue on a clean checkout. Test the sweep, drain and picker. Repeat after enter with dirty code. Keep the original error and name the unsafe paths, leave all work in place and stop.
- [ ] **Operator interrupt or queue-wide error.** Propagate an interrupt or a failure that prevents listing the queue. Guard any attempted return to base, never mask the original cause and never start another ticket on this path.
- [ ] A pre-existing `## Step exit failure` seen before any work in the chain is a non-launched failure. Continue without recovery. An exit failure recorded during the chain takes precedence over timeout or nonzero exit and requires recovery. Preserve any recorded failure and its detail.
- [ ] A failed agent start (`session.exec_failed`) reports `agent could not start` for that ticket. Check recovery and try the next eligible ticket, which may use a different agent. A failed branch return, including conflicting ticket edits, stops with ``could not return to `<start>` ``. Preserve Git's diagnostic and the original failure in one failed row. No further work or per-item publish follows a failed return.

#### Stopping and reporting

- [ ] Remove the existing `--max-tasks` option. Do not add `--stop-by`. Neither appears in help. Passing either must produce a usage error (exit 2) before any work starts, so a formerly limited command cannot silently run the whole queue. Test that an unreadable ticket is reported and the next ready ticket still runs.
- [ ] Fail the first four tickets in sequence, including an agent start failure. The fifth runs if the checkout is safe. Test consecutive failures in picks and across passes. Assert each failed slug appears once, none is retried on the next pass or in the drain, and the final summary still reports all failures.
- [ ] Keep every launch and every failure in order, once each. A later failed enter with `launched=False` after an earlier launch of the same slug must remain visible, count as failed and cause exit 1. Keep only the latest provisional non-launched skip per slug. Clear that skip on launch or failure and suppress later skips for that slug. A drain launch replaces its sweep skip. A ticket launched in passes 1 and 3 after an owner handoff has two rows.
- [ ] Print one morning summary with `Passes: N` and `Stopped: <reason>`. Suffix each row with ` (pass K)` for multi-pass runs. Append `; N passes; stopped: <reason>` to the single notification when sent. Suppress the notification when there are no rows. Still print the summary. Count launches, including repeats. Exit 1 on any failed row, 2 on usage errors and 0 otherwise.
- [ ] Update help and both packaged topics listed below. Run `python -m pytest` and `coga validate --json` on the rebased implementation and record passing Linux receipts per `coga-dev/testing`.

### Proposed shape

Keep production changes in `src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py`. No kernel change is needed.

1. **One invocation.** In `_run_megalaunch_from` construct the existing `QueueLimits` once. Keep its per-slug time accounting intact. Add private run state for failed and drained slugs, known refs, pass number, stop reason and accumulated rows. Remove `max_tasks` and the `attempted` counters from the queue API, sweep, drain and selection. Carry explicit stop reasons from the failure sites instead of parsing detail strings.
2. **Passes.** Number the first pass 1. Each sweep pass lists `_tasks_in_service_order(cfg)`, updates known refs before `filter_tasks_under` and passes the filtered snapshot to `_run_sweep`. Retain the drain's own re-listing and restart after each drain launch. Check failed slugs before reading a candidate in either loop. Use actual launches in this pass to decide whether to start another. A non-launched failure alone never starts another pass. Keep `_run_selection` separate.
   - In `_finished_blocker_dependencies` match names against all known refs. For each matched slug, check run failures before applying the retirement rule, and check the recorded exit failure before accepting `done`. Apply both checks on the initial and captured reads. Remember observed prerequisite failures for the rest of the run, even without a result row, so a later deletion cannot turn them into successful retirements. Keep failed refs in name matching so an ask naming several tickets cannot silently drop a requirement.
   - In `_drain_satisfied_blockers` check the dependent's own exit record after the scope, owner and blocked gates, before selecting answers. Recheck on the captured revision before either partial resolution or release. A recorded failure here is a non-launched failure.
3. **Stops and rows.** Record each failure and exclude its slug before moving on. Keep this state in memory for this invocation only. Stamp `MegalaunchResult` with its pass. Replace `_replace_result` and audit `_has_result` so only provisional skips can be hidden or replaced. All failure paths, including scan and preparation errors, update the failed set. Track `passes` and `stop_reason` on `MegalaunchRun`. Update `render_run_summary` and `_drain_post_text`.
4. **Recovery.** Give `MegalaunchResult` a `needs_recovery` flag distinct from `stops_run`. Audit literal stops and `stops_run=entered` in `_launch_chain` and `_chain_stop_result`. Mark enter exceptions unconditionally for recovery. In `_launch_until_stop`, require the check for `needs_recovery` or any launched failure, regardless of `entered` or the current branch. Ordinary successful returns still protect newer base state but skip the extra code cleanliness check. At the top-of-loop exit-failure check use `needs_recovery=launched`. Recognize recorded exit failures independently of `stop.stops_run` before handling agent timeout or exit code. Route `session.exec_failed` through normal failure recovery.
   - Handle ticket parse and read errors at the post-session reread inside `_launch_chain`. Preserve `launched=True` and the diagnostic, then route the result through the recovery check. Do not let a routine ticket error escape the queue or turn an interrupt into a result row.
   - Handle `TicketError` from the script's post-execution reread at the `run_script_phase` call in `_launch_chain`. It can escape before `phase.ran` is available. Record the executed script as `launched=True` and route it through the same failure handling as an unreadable post-agent ticket. Keep this handler separate from preparation and preflight errors. Preserve the existing nonzero `phase.exit_code` path and the intentional removal case.
   - Isolate unexpected `Exception` failures at the individual ticket boundary, including selection preparation, sweep classification, drain writes and chain execution. Preserve whether work launched. Guard recovery before continuing if the checkout may have changed. Do not catch interrupts, queue-wide errors or recovery failures as ordinary ticket errors.
   - Share the same pre-switch recovery check with `run_megalaunch`'s outer `except BaseException` cleanup. Guard the return there too, including on `KeyboardInterrupt`. On refusal report the cause and leave the checkout in place. Re-raise the original exception in all cases.
   - When recovery is required, check before any switch, fast-forward or per-item publication. Share the state-path classification with `_leave_ticket_branch`. Use `tasks_dir(cfg)` and `logs_dir(cfg)`, including ignored event logs. Convert a refused recovery to an explicit failed stop with the original detail and cause. Outside Git there is no branch to recover.
   - In `return_to_start_branch` separate live changes against `HEAD` from committed ticket-branch changes since the merge base. Comparing all paths directly with the start branch mistakes base-only updates for branch edits. Check the actual destination including fetched advances before mutating the checkout. Use the publish base recorded by the Git step scripts for a carried file when available. A live edit to the current ticket may start from a newer base copy than its branch contains. Preserve changes unique to either side and refuse ambiguous overlaps before restoring files. The same protection applies on ordinary returns. Keep the existing session publisher and its failure reporting.
5. **CLI and docs.** Remove the task cap from CLI parsing, help and documentation. Update the module and command docstrings and sweep and run docs. In `src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md` add Passes, revise Sessions and Budget, agent, scope, summary, and explain tmux, recovery, the no-retry rule and the existing per-ticket time budget. Update “Dependencies and supersession” in the sibling `lifecycle/SKILL.md` with the failed-handoff exception for Megalaunch. Link it from “Dependency drain” and keep explicit human answers and recurring blocker checks unchanged. Check the session-publish topic for consistency.
6. **Tests.** Use fake sessions in `tests/test_megalaunch.py`. Replace cap-specific tests with coverage of continued draining, fresh status checks and leaving later picks unprepared after an immediate stop. Use `te` in `tests/test_ticket_enter_exit.py` for Git returns, including a fetched block and conflicting edits. Change failed-start tests to expect continuation when safe. Keep coverage for uncommitted code, ordinary nonzero exits and genuine branch commits.

### Out of scope

- A wrapper, daemon, polling after an empty pass, or a loop flag.
- Provider-specific usage detection, waiting for a reset, stopping after a fixed number of failures or a duration flag.
- Automatic WIP commits, stashes, discards, retries of failed tickets or a new code cleanliness check on ordinary successful returns.
- Closing abandoned PRs, deleting ticket branches or resetting a ticket for a fresh implementation. The owner will handle cleanup separately. Megalaunch preserves the branch and PR after a failure.
- A summary file or blackboard. Stdout in tmux and the existing notification are the morning record.
- An approval field or any other per-ticket opt-in. Sub-directories and `coga block` cover it.

## Context

### Integration notes

- Overnight/3's draft assumes a task cap and will need separate alignment.
- The design branch predates `QueueLimits` on `main`. The 900-second quiet interval triggers a liveness check. Preserve the rebased session limits, wrap-up behavior and per-ticket budget across all passes.
- `src/coga/step_scripts.py::exit_failure` reads a persistent `## Step exit failure` record. Only the operator's deliberate recovery clears it. A clean branch return must never imply the exit succeeded.
- The owner chose to loop within Megalaunch on 2026-12-10 and confirmed default looping on 2026-12-23. On 2026-12-24 the owner dropped the task cap, proposed deadline and consecutive-failure cutoff. The canceled `nightly-auto-drain-run-for-ready-tickets` had broader scope.

### Regression evidence

The design review reproduced these failures with disposable fixtures on the existing queue. Use them to test the revised behavior.

- **Branch return.** On an old ticket branch, `return_to_start_branch` treated every difference from the base as a branch edit. Even with a clean index and tree, it restored an older copy of an unrelated ticket over its newer state on the base. Preserve genuine branch edits as covered by `tests/test_ticket_enter_exit.py::test_return_to_start_branch_keeps_ticket_state_committed_on_the_branch`.
- **Exception cleanup.** A malformed ticket after agent exit raised `TicketError`. The outer cleanup switched to main with both the broken ticket and an untracked `wip.py` and produced no summary.
- **No enter hook.** In a two-pick Git run, the first agent wrote `wip.py` and exited 7. The next agent saw that file because `_launch_chain` tied recovery to `entered`.
- **Script reread.** A sibling `ticket.py` left invalid YAML and exited 0. `src/coga/launch_script.py::run_script_phase` raised `TicketError` before returning its result, bypassing the queue summary.
- **Dependency drain.** A failed exit on a `done` prerequisite let its dependent launch. A failed exit on the dependent let the drain answer its ask and make it active before reporting failure. Preserve the successful drain behavior in `tests/test_megalaunch.py::test_megalaunch_dependency_drain_reaches_fixed_point`.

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

## Owner review

2026-12-24 — The owner approved the revised design and requested advancement to implementation.

2026-12-24 — The ticket on main outlives a disposable implementation. The owner chose to separate cleanup from overnight/2. Keep the recovery rules above. Report each ticket error once and move on without retrying that ticket during the run. No task cap, deadline or consecutive-failure cutoff.

2026-12-24, implement session: the owner dropped the approval field as overkill. Sub-directories choose the work and `coga block` holds a ticket back. The spec above no longer mentions approval, and overnight/1 is no longer a prerequisite; the owner cancels it separately. The title still says "approved" because agents may not edit frontmatter.

## Implementation handoff

Implemented by Claude (Opus 5.6) at `4abaff18bdc829b65370b88a472d09e7903e3b59`, on `origin/main` `b24cbac94631f03722e81a5cf46f51d6cd48b4be`. The ticket no longer has an approval field, by owner decision in this session.

- **Return rules.** `_plan_carry` in megalaunch's `ticket.py` reuses `state_candidates`, `snapshot` and `reconcile` from `git/session-exit/session_publish.py` instead of adding a second policy. Separate edits to one ticket merge; conflicts refuse before anything changes. This adds an edge-to-edge import, declared in `tests/test_edge_distribution.py` and documented in `coga/edge-code`.
- **Return order.** The local start branch is fast-forwarded before the switch, so the checkout changes once.
- **Failure row for an unexpected spawn error.** `launched` is true only once the agent session has returned; recovery is checked either way.
- **Prerequisites.** An unreadable prerequisite also stays unfinished for the rest of the run, so deleting it later does not satisfy an ask.
- **Not started.** Overnight/3's draft still assumes `--max-tasks`. Overnight/1 is obsolete and is the owner's to cancel.

## Peer review

Codex rebased both implementation commits with the packaged ticket-enter script. Range-diff showed unchanged patches. The shared publisher import keeps the same conflict rules on return and publication. A local fork must keep the documented Python interface.

Regression tests reproduced and now cover invalid ticket bytes, dirty checkouts after blocked picks and session errors, failed handoffs at owner gates, premature drain exclusion, late exit records during resolution, conflicting log deletions, lost executable bits and a directory replacing a file. Empty picks print a summary. A third-pass handoff keeps both rows even if the second enter fails.

## PR

```yaml
title: Run megalaunch until no launchable work is left
author: claude
author_evidence: >-
  Claude Code (Opus 5.6) implemented the queue. Codex added corrections and
  regression tests during peer review.
head: 9c8e9949fe701cca3ab487736bfc274b0ab36ad8
base: 7b84e9ffc60e8f7f89abd297b19576c080031e72
depth: deep
rationale: >-
  Review how the queue decides to continue after failure and which ticket
  edits cross a Git branch switch. A mistake could lose work or start
  another ticket in an unsafe checkout.
implementation: >-
  Bare and directory runs repeat ordered sweeps and dependency drains until
  a pass launches nothing. Picks run once. Failures stay in the summary and
  exclude the slug for the run. A failed handoff keeps dependent asks open.
  Before continuing after failure, Megalaunch checks the checkout and
  reconciles live changes against the fetched start branch. The summary and
  notification include the pass count and stop reason. Removed --max-tasks.
deviations: >-
  The owner dropped the approval field and the dependency on overnight/1.
  Megalaunch reuses the Git session publisher's reconciliation code. Local
  forks of git/session-exit must preserve that interface. The notification
  uses the singular for one pass.
limitations: >-
  Tests used simulated agent sessions and real disposable Git repositories.
  No live overnight run. Python 3.11 received a syntax check only. Native
  Windows and macOS verification is deferred to release.
files:
  src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/SKILL.md: "Tell forks of git/session-exit what megalaunch imports."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/session-publish/SKILL.md: "Say which queue items are followed by a publish."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Add the failed-handoff exception to the dependency contract."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Document passes, failures, recovery and the summary."
  src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.md: "Refresh the policy summary."
  src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py: "Implement passes, recovery, safe return and reporting."
  tests/test_edge_distribution.py: "Declare the session publisher import and its resolver."
  tests/test_megalaunch.py: "Cover passes, repeated launches, handoff failures, dependency checks and CLI reporting."
  tests/test_ticket_enter_exit.py: "Cover returns and recovery in real Git repositories."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 9c8e9949fe701cca3ab487736bfc274b0ab36ad8
  base: 7b84e9ffc60e8f7f89abd297b19576c080031e72
  detail: >-
    Codex (GPT-6), separate from Claude's implementation session, reviewed
    the full nine-file diff against origin/main, traced CLI and failure paths,
    reproduced defects with fake sessions and real Git remotes, and reviewed
    the corrected head. Codex self-reviewed its own follow-up commits.
    Corrections cover unreadable tickets, dirty failed picks, exit records,
    drain eligibility, empty selections and preservation of logs and attachments.
    The documented edge import keeps conflict decisions consistent with
    publication. No unresolved must-fix findings.
checks:
  - command: |-
      export PYTHONPATH="$PWD/src" TERM=dumb
      for i in {0..5}; do
        .venv/bin/python -m pytest -q -p no:cacheprovider $(ls -S tests/test_*.py | awk -v i="$i" '(NR-1)%6==i') > "$TMPDIR/review-$i.log" 2>&1 &
      done
      wait
    status: passed
    head: 9c8e9949fe701cca3ab487736bfc274b0ab36ad8
    base: 7b84e9ffc60e8f7f89abd297b19576c080031e72
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.12.12. Full suite in six concurrent groups covering all 91 files once. All six exited 0. Of 3,457 collected tests, 3,430 passed, 27 skipped and 0 failed in 111 seconds wall time."
  - command: |-
      PYTHONPATH="$PWD/src" TERM=dumb coga validate --json
    status: passed
    head: 9c8e9949fe701cca3ab487736bfc274b0ab36ad8
    base: 7b84e9ffc60e8f7f89abd297b19576c080031e72
    detail: "Exit 0 on Linux Pop!_OS 24.04 LTS, Python 3.12.12. No errors and 50 warnings (48 obsolete-key and 2 large-blackboard)."
  - command: |-
      git diff --check origin/main...HEAD
    status: passed
    head: 9c8e9949fe701cca3ab487736bfc274b0ab36ad8
    base: 7b84e9ffc60e8f7f89abd297b19576c080031e72
    detail: "No whitespace errors."
  - command: |-
      python3.11 -m py_compile src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py tests/test_megalaunch.py tests/test_ticket_enter_exit.py tests/test_edge_distribution.py
    status: passed
    head: 9c8e9949fe701cca3ab487736bfc274b0ab36ad8
    base: 7b84e9ffc60e8f7f89abd297b19576c080031e72
    detail: "All four changed Python files compiled on Linux Pop!_OS 24.04 LTS, Python 3.11.15."
  - command: |-
      PYTHONPATH="$PWD/src" TERM=dumb .venv/bin/python -m coga.cli megalaunch --help
    status: passed
    head: 9c8e9949fe701cca3ab487736bfc274b0ab36ad8
    base: 7b84e9ffc60e8f7f89abd297b19576c080031e72
    detail: "Help explains repeated passes and one-shot picks. Neither removed limit appears."

```

## Dev

pr: https://github.com/FastJVM/coga/pull/1414
reviewed: 9c8e9949fe701cca3ab487736bfc274b0ab36ad8
branch: coga/overnight-2-make-megalaunch-loop-until-no-approv
base: main
remote: origin

## Evaluator review

2026-12-24 — Both remaining findings are incorporated in Checkout and failure handling and Proposed shape. The tests must cover clean and dirty failures without an enter hook and malformed tickets after script execution. Regression evidence records the original behavior.
