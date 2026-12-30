---
title: 8 Turn recurring autofix into an ordinary job
status: done
owner: nicktoper
created: 2026-12-04 14:54
contexts:
- coga/script-tickets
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
    assignee: owner
agent: claude
---

## Description

Replace the post-sweep one-shot analyst (`recurring_autofix`, `.coga/recurring-runs/`) with a bundled, daily `recurring/autofix` job ordered last. Autofix reads the logs of every ticket and session and files draft `autofix/` tickets for the problems it finds (stack traces, errors, failed exits, failed recurring outcomes). Its script selects the problem lines from the logs; its agent half groups them and files the drafts. No PR: all `coga/` state is pushed to main at session end (shipped as `simplify/log/4-publish-session-logs-at-session-end`, which absorbed simplify/9). Done when the criteria below hold with tests, the suite passes and `coga validate` is clean.

### Owner decisions (2026-12-09)

These supersede the original worklist (blocked run tickets plus template load errors):

- **Input is the logs.** Every ticket's `events.log`, the session logs `coga/log/*.log`, `coga/log/retired/*.log` and the frozen legacy `coga/log.md`. A standalone `blocked:` event is an owner ask handled by `recurring/blocker-reminders`. Autofix triages evidence of execution failures, including the sweep's `run <period> failed|skipped (...)` lines. A draft needs an underlying problem beyond the ticket's blocked status.
- **Stack traces become log events.** A failing `ticket.py` logs its stderr tail (the traceback) on its `script exited with code N` event, and an uncaught exception in a `coga` command logs its traceback to the session log before re-raising. Each traceback is capped (about 4 KB).
- **Window without stored state:** from the sweep's last `run <period> ok` outcome line for `recurring/autofix`, or the last 7 days when there is none.
- **Dedupe with evidence:** a problem already covered by an open `autofix/` ticket gets the new lines appended to that ticket's blackboard instead of a second draft.
- **No code investigation in the job.** The agent groups lines and files drafts; reading the code is the draft's work.
- Out of scope: `coga validate` drift and knowledge scans (Dream), unanswered blockers (`blocker-reminders`), token/cost anomalies (a separate usage job), fixing anything.

### Acceptance criteria

Removal

- [ ] Removed: `.coga/recurring-runs/`, `src/coga/recurring_autofix.py`
      (all of it, including `RunRecord`, `TaskOutcome`, `run_autofix`,
      `analyze_record`, `parse_analysis`, `build_prompt`,
      `scan_lines_for_record`, `write_run_log`), the `COGA_AUTOFIX*` env
      knobs, the `[autofix] agent` config key (update
      `config._ALLOWED_AUTOFIX_KEYS` and its comments), the
      `bootstrap/autofix-analyze` command ticket and its alias (and
      `validate`'s alias handling for it), and simplify/1's interim
      `RunRecord` bridge in `recurring_runner`. Update the
      `runner.FAILURE_REPORT_CHARS` comment that cites
      `_MAX_BLACKBOARD_CHARS_PER_TASK`, and check `recurring_activity`'s
      `autofix/` ref filter still holds. `[autofix] contexts` survives as
      the job's input. Keep `demote_headings` and `autofix_workflow`'s peer
      rule by moving them into the worker.

The job (script half, unit-tested)

- [ ] Traceback logging: a failing `ticket.py`'s stderr tail rides its
      `script exited with code N` event; an uncaught exception in `coga`'s
      `main()` is logged with its capped traceback to the session log and
      re-raised. Tested.
- [ ] A bundled `recurring/autofix` template (daily schedule, default
      `recurring/body` workflow, one hybrid agent step) whose `ticket.py`
      lives beside it (simplify/2 dissolved `coga_edge`). **No cursor, no
      `state_keys`**: each run the script reads every log line in the
      window (above) and keeps the problem lines (tracebacks, `Error:` /
      `Exception` lines, nonzero exits, timeouts, the
      sweep's `failed`/`skipped` outcomes, usage records with a failing
      `exit_code`/`outcome_status`/`usage_status`), each with its source
      file and ref. An empty list closes the step with no agent
      (`python -m coga.cli bump`). Otherwise the script writes the lines
      and the open `autofix/` tickets to the run blackboard and exits 0
      with the step open.
- [ ] Tests: no problem lines (no agent), the window starts after the last
      `ok` outcome, the 7-day fallback, a traceback event selected, and a
      relaunch that recomputes the same list. Without a TTY the agent phase
      is refused (`recurring._AGENT_NEEDS_TTY`) and the runner blocks the
      autofix run; test that path.

The job (agent half, specified in the template's run instructions)

- [ ] The run instructions tell the agent to group the listed lines by
      cause; append new evidence to the blackboard of an open `autofix/`
      ticket that already covers a cause; and file one draft per remaining
      cause through the job's sibling `draft.py` helper, which applies the
      peer rule (`code/with-review` or `code/with-self-review`), attaches
      `[autofix] contexts` and demotes headings (`coga create` cannot
      attach contexts). A draft that covers a blocked recurring run says
      in its done criteria to delete that run (`coga delete
      recurring/<name>`) once fixed. The agent never edits the tickets it
      reads, never investigates or fixes code, never opens a PR, and closes
      its step with `coga mark done`. Publishing the drafts is the
      session-end push.

Order, init, docs

- [ ] `DueScan.due` (simplify/1 removed `_order_for_launch`) puts `dream`
      before `autofix`, both after every other job. A blocked `recurring/autofix` run is skipped like any other
      open run; the notification names it and it is the owner's to clear.
- [ ] `coga init`'s fresh `jobs.toml` enables `autofix`; existing repos opt
      in by adding it.
- [ ] Docs: `coga/recurring/autofix` rewritten to describe the job;
      `coga-dev/internals/recurring-autofix` deleted or reduced;
      `coga/recurring` "Where each part is specified" updated.
      `uv run pytest` passes and `coga validate` is clean.

## Context

### Notes

- Depends on `simplify/1-simplify-recurring-around-copied-run-tickets`
  (runs that do not finish are `blocked` with an open ask at
  `coga/tasks/recurring/<name>/`; finished runs are deleted; outcome lines)
  and `simplify/9-stop-leaving-the-audit-log-uncommitted` (session-end push
  of all `coga/` state, which publishes the drafts). Megalaunch holds it
  with dependency blocks until both are done.
- Owner decisions 2026-12-04: recurring runs as a daily, attended
  `coga recurring` in a terminal (TTY), so the agent half can run; cron is
  later. Autofix is cursor-free so a relaunch never loses the worklist
  (`movement_cursor.fingerprint` returns `None` for `recurring/*` refs and
  trim-log can drop an anchor). No PR: `coga/git` says a PR carries no
  ticket state, and the owner wants all `coga/` pushed to main instead.
  Delete `bootstrap/autofix-analyze` and its alias.
- Code map: `src/coga/recurring_autofix.py` (consumers
  `recurring_runner.run_recurring_scan` in `finally` and
  `bootstrap/autofix-analyze/ticket.py`); `recurring._order_for_launch`
  orders Dream last via `_CLEANUP_TEMPLATE`; `config._parse_autofix`.
  Place the worker in `coga_edge.autofix`; `simplify/2` (blocked) moves it
  if it lands.
- `coga/script-tickets` is attached: the hybrid hand-off (exit 0 with the
  step open runs the agent; a closed step skips it) is the core mechanism.
- Cited, not attached (being edited): `coga/recurring/autofix` at
  `src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/autofix/SKILL.md`.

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

---

## Dev

pr: https://github.com/FastJVM/coga/pull/1347
branch: coga/simplify-8-turn-recurring-autofix-into-an-ordina
base: main
remote: origin
reviewed: dc8019e5208d89f9e0a5fbbad3a94db0c7591855

## Blockers

- [x] [2026-12-04 15:42] [agent:claude] id=20261204T154251 Depends on simplify/1-simplify-recurring-around-copied-run-tickets: blocked run tickets as the failure record and runner outcome lines.
  resolved: [2026-12-07 10:37] [system] Coga megalaunch automatically resolved this blocker after dependency simplify/1-simplify-recurring-around-copied-run-tickets finished.

- [x] [2026-12-04 15:42] [agent:claude] id=20261204T154254 Depends on simplify/9-stop-leaving-the-audit-log-uncommitted: session-end push of all coga/ state publishes the autofix drafts.
  resolved: [2026-12-09 14:40] [human:nicktoper] simplify/9-stop-leaving-the-audit-log-uncommitted was absorbed into simplify/log and deleted; its session-end publish of coga/ state (including coga create drafts) shipped as simplify/log/4-publish-session-logs-at-session-end (done, on main). Dependency satisfied.

---

## Blocker reminders

- 1f596dea1ed9 last_reminded: 2026-12-08 11:16

- 3911348f31be last_reminded: 2026-12-08 11:16

## Owner follow-up

The owner confirmed that unanswered asks belong to the existing blocker-reminders
job. A separate draft, `simplify/resolve-blockers-that-need-follow-up-work`,
captures how to handle blockers that require follow-up work.

## PR

```yaml
title: Turn recurring autofix into an ordinary log-reading job
author: claude
author_evidence: >-
  Attended implement session run by Claude Opus 5.5 (claude-opus-5-5) with
  the owner present. Codex authored the corrections during independent
  peer review after the owner confirmed their scope.
head: dc8019e5208d89f9e0a5fbbad3a94db0c7591855
base: a9c622bed87ccbc7e61deaba5dcc44f1ab1b81e5
depth: deep
rationale: >-
  Removes a core module, two config keys, an alias and a command ticket, adds
  a bundled job with an agent half, and changes what failing scripts and
  crashing commands write to tracked logs. Inspect the diff, especially the
  problem-line filter and the traceback logging.
implementation: >-
  Deletes recurring_autofix and its bridge in recurring_runner (replaced by a
  local RunOutcome), bootstrap/autofix-analyze, COGA_AUTOFIX*, [autofix] agent
  and [agents.*].analyze. Adds recurring/autofix (ticket.md, ticket.py,
  draft.py): the script selects problem lines from every log since the last
  `run ... ok` outcome for the job (else 7 days) and either bumps or writes
  `## Autofix worklist` for the agent half. launch_script keeps the last
  traceback (capped 4000 chars, secrets redacted) on `script exited` events;
  cli._run_app records the command name and a redacted traceback before
  re-raising. The job and draft helper use the launch-selected workspace.
  DueScan.due launches dream then autofix last; fresh init
  selects autofix.
deviations: >-
  Owner redirected the input from blocked run tickets plus load errors to all
  event logs, added traceback logging to this ticket, and chose
  evidence-append over a script-side dedupe. Draft filing goes through
  draft.py rather than plain `coga create`. `_order_for_launch` no longer
  existed, so ordering lives in DueScan.due. [agents.*].analyze was also
  removed. Blocked events are owner asks. Autofix triages the recurring
  sweep's failed and skipped outcomes for evidence of an execution problem.
limitations: >-
  The filter cannot see a job that silently did nothing. A crash event counts
  as repo activity for the inactivity gate. The agent half is specified in
  the template body and not exercised by tests (no agent spawn in tests).
  Windows and macOS verification is deferred to release. The pre-existing
  Windows process-recovery test still references retired runner internals.
files:
  docs/contexts/coga-dev/codebase/SKILL.md: Source map drops recurring_autofix and adds the autofix job scripts.
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: Point demote_headings at draft.py; note autofix's conditional bump.
  docs/contexts/coga-dev/internals/SKILL.md: Drop the deleted recurring-autofix internals entry.
  docs/contexts/coga-dev/internals/agent-config/SKILL.md: Remove the analyst from default-agent consumers.
  docs/contexts/coga-dev/internals/notifications/SKILL.md: Remove deleted analyst producers.
  docs/contexts/coga-dev/internals/recurring-autofix/SKILL.md: Deleted with the analyst it described.
  docs/contexts/coga-dev/microkernel/SKILL.md: Record where autofix code now lives.
  src/coga/aliases.py: Remove the autofix-analyze alias.
  src/coga/cli.py: Log an uncaught command exception with its traceback to the session log.
  src/coga/commands/update.py: Fresh jobs.toml selects autofix.
  src/coga/config.py: Remove [autofix] agent and [agents.*].analyze; keep [autofix] contexts.
  src/coga/launch_script.py: Keep a failing script's last traceback for its log event.
  src/coga/recurring.py: Launch dream then autofix after every other due job.
  src/coga/recurring_autofix.py: Deleted post-sweep analyst.
  src/coga/recurring_runner.py: Replace the RunRecord bridge with a local RunOutcome; no post-sweep analysis.
  src/coga/resources/templates/coga/bootstrap/autofix-analyze/ticket.md: Deleted command ticket.
  src/coga/resources/templates/coga/bootstrap/autofix-analyze/ticket.py: Deleted command ticket script.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: Drop the autofix-analyze alias row.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: Update allowed keys.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/edge-code-upgrades.md: Tell adopters to drop autofix-analyze callers and removed keys.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: Update the autofix pointer.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/autofix/SKILL.md: Rewritten to describe the job and traceback events.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: Launch order and outcome lines as autofix input.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/inactivity/SKILL.md: Autofix is an ordinary template under the gate.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/secrets/SKILL.md: Drop the analyst from the scrub list.
  src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py: One-line failure summary from the stderr report.
  src/coga/resources/templates/coga/coga.toml: Replace analyst comments with an [autofix] contexts example.
  src/coga/resources/templates/coga/recurring/autofix/draft.py: Files one draft with peer-rule workflow, contexts and demoted headings.
  src/coga/resources/templates/coga/recurring/autofix/ticket.md: The job definition and agent-half instructions.
  src/coga/resources/templates/coga/recurring/autofix/ticket.py: Selects problem lines from the logs and writes the worklist or bumps.
  src/coga/runner.py: Update the FAILURE_REPORT_CHARS comment.
  src/coga/text.py: Shared traceback limits, tail selection and secret redaction.
  tests/conftest.py: Remove the COGA_AUTOFIX autouse fixture.
  tests/packaged_code.py: Register the autofix scripts for tests.
  tests/required_package_resources.txt: Require the autofix job files; drop autofix-analyze.
  tests/test_aliases.py: Assert the autofix-analyze alias is gone.
  tests/test_autofix_job.py: Unit tests for the log scan, window, worklist, ordering and draft.py.
  tests/test_cli.py: Crash logging tests.
  tests/test_config.py: Removed analyst keys are rejected; contexts still parse.
  tests/test_edge_distribution.py: Inventory also finds `coga autofix-analyze` callers.
  tests/test_launch_script.py: Traceback reaches the script exit event; drop autofix-analyze help case.
  tests/test_notification_messages.py: Scan report without RunRecord.
  tests/test_packaging.py: Expected resources updated.
  tests/test_recurring.py: Capture RunOutcome instead of RunRecord; scan table actions.
  tests/test_recurring_autofix.py: Deleted with the analyst.
  tests/test_recurring_enter_exit.py: End-to-end no-TTY autofix run is blocked with its worklist; drop COGA_AUTOFIX.
  tests/test_recurring_scripts.py: Autofix ticket.py is a full implementation.
  tests/test_recurring_state.py: Autofix is a bundled job.
  tests/test_runner.py: Drop RunRecord rendering and unused imports.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: dc8019e5208d89f9e0a5fbbad3a94db0c7591855
  base: a9c622bed87ccbc7e61deaba5dcc44f1ab1b81e5
  detail: >-
    Codex independently reviewed Claude's full branch diff and reproduced
    omissions with synthetic logs, a long traceback and a nested workspace.
    Codex also authored and reviewed the resulting corrections. Regressions
    cover crash headings and redaction, retention of the final traceback
    line, launch-selected scanning, completion and filing, legacy log
    continuations, usage exits, ordinary asks and the same-minute window.
    The published and rebased implementation trees matched outside ticket
    state. The reconciliation commit preserved both histories and changed no files.
checks:
  - command: 'UV_CACHE_DIR="$TMPDIR/uv-cache" PYTHONPATH="$PWD/src" TERM=dumb uv run --no-sync python -m pytest -q -p no:cacheprovider < /dev/null'
    status: passed
    head: dc8019e5208d89f9e0a5fbbad3a94db0c7591855
    base: a9c622bed87ccbc7e61deaba5dcc44f1ab1b81e5
    detail: >-
      Pop!_OS 24.04 LTS x86_64, Python 3.12.12. 3,149 passed, 27 skipped,
      zero failures in 275.15 seconds. This includes the real script and
      bump subprocesses, draft creation and runner refusal without a TTY.
  - command: 'PYTHONPATH="$PWD/src" .venv/bin/coga validate --json'
    status: passed
    head: dc8019e5208d89f9e0a5fbbad3a94db0c7591855
    base: a9c622bed87ccbc7e61deaba5dcc44f1ab1b81e5
    detail: >-
      Pop!_OS 24.04 LTS x86_64, Python 3.12.12. Exit 0.
      Zero errors and 68 warnings, matching the pre-correction count.
  - command: 'git diff --check origin/main...HEAD'
    status: passed
    head: dc8019e5208d89f9e0a5fbbad3a94db0c7591855
    base: a9c622bed87ccbc7e61deaba5dcc44f1ab1b81e5
    detail: "Exit 0. The review covers all 49 paths in the base-to-head diff."
```

## Retro

status: processed
skill: retro/done-ticket
result: knowledge-pr
title: New context: the Windows recovery tests call removed recurring code
