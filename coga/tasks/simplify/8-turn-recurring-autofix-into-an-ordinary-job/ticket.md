---
title: 8 Turn recurring autofix into an ordinary job
status: blocked
owner: nicktoper
contexts:
- coga/script-tickets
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

Replace the post-sweep one-shot analyst (`recurring_autofix`, `.coga/recurring-runs/`) with a bundled, daily `recurring/autofix` job ordered last. Its script builds a worklist from blocked recurring run tickets; its agent half triages them and files draft `autofix/` tickets with `coga create`. No PR: per the owner's rule (2026-12-04), all `coga/` state is pushed to main at the end of each session, which `simplify/9-stop-leaving-the-audit-log-uncommitted` implements. Depends on simplify/1 and simplify/9. Done when the criteria below hold with tests, the suite passes and `coga validate` is clean.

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

- [ ] A bundled `recurring/autofix` template (daily schedule, default
      `recurring/body` workflow, one hybrid agent step) with a `ticket.py`
      shim over `coga_edge.autofix`. **No cursor, no `state_keys`**: each
      run the script builds the worklist from current state, namely every
      `blocked` run ticket under `coga/tasks/recurring/` plus every current
      template load error, minus any already named (run ticket path or
      template name) in an open (`draft`/`active`/`blocked`/`paused`)
      `autofix/` ticket's body. An empty worklist closes the step with no
      agent (`python -m coga.cli bump`). Otherwise the script writes the
      worklist (template, period, reason, run ticket path) to the run
      blackboard and exits 0 with the step open.
- [ ] Tests: empty worklist (no agent), a worklist fully covered by open
      autofix tickets (no agent), a load-error entry, and a relaunch that
      recomputes the same worklist. Without a TTY the agent phase is
      refused (`recurring._AGENT_NEEDS_TTY`) and simplify/1's runner blocks
      the autofix run; test that path.

The job (agent half, specified in the template's run instructions)

- [ ] The run instructions tell the agent to read each listed blocked run,
      group duplicates, and file one draft per distinct problem with
      `coga create "autofix/<title>" --workflow <code/with-review or
      code/with-self-review per the peer rule> --description ...`, then add
      `[autofix] contexts` to its `contexts:` and demote headings in the
      body. Each draft's done criteria include deleting the blocked run it
      covers (`coga delete recurring/<name>`) once fixed, so the template
      stops being skipped and the run leaves the worklist. The agent never
      edits the failed runs, never opens a PR, and closes its step with
      `coga bump`. Publishing the drafts is simplify/9's session-end push.

Order, init, docs

- [ ] `_order_for_launch` puts `dream` before `autofix`, both after every
      other job. A blocked `recurring/autofix` run is skipped like any other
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

## Blockers

- [x] [2026-12-04 15:42] [agent:claude] id=20261204T154251 Depends on simplify/1-simplify-recurring-around-copied-run-tickets: blocked run tickets as the failure record and runner outcome lines.
  resolved: [2026-12-07 10:37] [system] Coga megalaunch automatically resolved this blocker after dependency simplify/1-simplify-recurring-around-copied-run-tickets finished.

- [ ] [2026-12-04 15:42] [agent:claude] id=20261204T154254 Depends on simplify/9-stop-leaving-the-audit-log-uncommitted: session-end push of all coga/ state publishes the autofix drafts.

---

## Blocker reminders

- 1f596dea1ed9 last_reminded: 2026-12-08 11:16

- 3911348f31be last_reminded: 2026-12-08 11:16
