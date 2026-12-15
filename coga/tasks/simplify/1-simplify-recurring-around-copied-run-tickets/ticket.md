---
title: Simplify recurring around copied run tickets and template state
status: done
owner: nicktoper
created: 2026-12-04 12:06
contexts:
- coga-dev/principles
- coga-dev/microkernel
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
agent: claude
---

## Description

Recurring has grown a period ledger in `coga/log.md` with its own retention
rules, resume/replace/orphan rules for live period tasks, a second execution
path for `scope: clone`, a pause taxonomy (watchdog vs sweep vs human), and a
post-sweep one-shot analyst that writes `.coga/recurring-runs/`. Most of that
exists to tolerate several machines sweeping the same repo and periods that
outlive their firing. The owner has decided recurring runs on one host (the
configured recurring owner) and that a run is a disposable copy of its
template ticket. This ticket rebuilds recurring on that model so it fits in
one head. It is the core of a four-ticket split (owner, 2026-12-04):
`simplify/6-remove-recurring-clone-scope`,
`simplify/7-prepare-recurring-checkout-and-dedupe-all-by-rep` and
`simplify/8-turn-recurring-autofix-into-an-ordinary-job` carry the clone,
checkout/`--all` and autofix parts. The model paragraph below describes the
end state across all four; this ticket's criteria are the ones listed here.

Model, in one paragraph: when a template is due and no run of it is open,
the sweep copies the template into a run ticket at
`coga/tasks/recurring/<name>/`, records the period in the template's
blackboard (`## Recurring` / `serviced_period:`), and launches it. A run that
finishes is deleted at completion and its deletion published. A run that does
not finish is left `blocked` with an open ask; that ticket is the failure
record. While any run is open the template is skipped with a notification.
Each job appends one outcome line to `coga/log.md` (history only). An
ordinary `autofix` job, ordered last, turns blocked run tickets into a PR
adding reviewed autofix tickets. Recurring is run as a daily, attended
`coga recurring` started by the owner in a terminal; cron is a later goal and
is not designed for here.

### Acceptance criteria

Run lifecycle

- [ ] A due template with no open run gets exactly one run ticket at
      `coga/tasks/recurring/<name>/`, created `active` through the existing
      creator (`create_template` path), with `coga/period-task` attached and
      the reserved `ticket.py` and `state_keys` snapshot copied as today.
- [ ] A run whose final transition is `done` no longer exists in the working
      tree or on `<remote>/<base>` after its `exit` script succeeds, whether
      it was finished by the sweep, by `coga recurring launch`, or by a human
      after `coga unblock` + `coga launch`. If the publish fails the run
      directory stays on disk with its `## Step exit failure` record.
- [ ] After a launch returns, any run still present and not `done` /
      `blocked` (active after a timeout, an unfinished agent session, a
      non-zero `ticket.py`, a launch refusal) is moved to `blocked` by the
      runner through the same code path as `coga block`
      (`append_blocker_text` + `mark_blocked`, so `coga unblock` accepts it),
      with actor `system:recurring` and a specific reason (`timed out after
      <n>s`, `ticket.py exited <code>`, `agent session ended with the step
      open`, the refusal text). If the job already left an open ask, the
      runner adds none. It never writes over a `## Step exit failure`
      record. No recurring code path calls `mark_paused` any more. A test
      drives a runner-blocked run through the real `coga unblock` +
      `coga launch` path to completion and deletion.
- [ ] When the sweep finds any existing run ticket for a template (any status
      other than a `done` leftover, see next item; `canceled` included until
      a human deletes it), it does not create, resume, replace, or launch: it
      notifies once (`kind="recurring-error"`), prints a row
      `open run (<status>)`, and logs a `skipped` outcome. `--force` does not
      override this.
- [ ] `--rerun` is removed from `coga recurring launch`. A named launch is
      an explicit request: it runs the template's current period whatever
      `serviced_period` says, refused only by an open run, and records the
      period as serviced. `coga recurring --force` likewise ignores the
      schedule and `serviced_period`, never an open run.
- [ ] Exit codes: a sweep or named launch exits 2 when any template was
      skipped for an open run, refused, or failed, after every remaining
      due job has run; otherwise 0.
- [ ] A `done` run found at sweep time (a completion whose deletion did not
      happen, e.g. a workflow with no `exit`) is deleted and then treated as
      absent, unless it carries a `## Step exit failure` record, in which
      case it is an open run (pending handoff) and skipped as above.
- [ ] Removed: resume of `paused` periods, `PAUSE_WATCHDOG` /
      `PAUSE_SWEEP` provenance, prior-period-`done` replacement in
      `create_template`, the "Dream last so Retro sees this sweep's period
      tasks" rationale, and Dream's Retro handling of period tickets.

Cross-run state

- [ ] The serviced period lives only in the template blackboard (local
      definition's `ticket.md`, or the package-backed carrier from
      `recurring_state.ensure_parent_state`) as:

      ```
      ## Recurring

      serviced_period: 2026-W49
      ```

      One key, the latest period, named `serviced_period` so it cannot
      collide with a job's own `period` `state_keys` cursor
      (`period_state.parse_keys` takes the first matching `key:` line in the
      whole blackboard). Written by the sweep via a shared section-fields
      helper (see Proposed shape) **after** the run ticket is fully created
      (validated, `ticket.py` copied, snapshot written) and before launch.
      If creation fails, the partial run directory is deleted and the period
      is not recorded, so the next sweep retries it. No lock: recurring runs
      on one host and the sweep is sequential; a plain read-modify-write
      through `update_blackboard` is enough. A crash between creation and the
      write leaves a run with no watermark, which the next sweep sees as an
      open run (skip + notify). A test injects a creation failure and shows
      a second sweep services the period with unrelated cursor keys intact.
- [ ] The scan's "already serviced" test reads that value with
      `period_key_at_least` semantics; nothing reads `created|reused ... for
      <period>` lines from `coga/log.md` any more. A missing section means
      "never serviced" (first firing is retroactive, as today). A malformed
      `serviced_period:` is a template error reported by the sweep, `coga recurring
      list`, `coga status` and `coga validate`, never "serviced".
- [ ] The runner snapshots `## Recurring` before launch and, if the run
      changed or removed it, restores the snapshot and records a note in the
      outcome line reason (`recurring state rewritten by run; restored`).
- [ ] Publication is split by owner. `git/recurring-exit` publishes only
      the run: its task files, or their removal when the run is `done`, plus
      its own `coga/log.md` lines, as today. The runner owns the template
      state files and the outcome lines: once at the end of a sweep or
      named launch (after the `## Recurring` restore and the template-damage
      check), it makes one commit with the same temporary-index/push code
      containing every touched `coga/recurring/<name>/ticket.md` (or
      carrier) and every outcome line, skips and load errors included. A
      sweep with only skips still publishes its outcome lines, and the
      deletion of any `done` leftover the scan removed. The template file is
      published as the remote's text above the fence plus the local
      blackboard region, so the whole region travels together (job
      `state_keys` cursors with `## Recurring`) and local edits above a
      definition's fence are never published. Outcome lines are owned by
      the runner's commit; the exit script's `merged_log` may already carry
      some lines for the same `recurring/<name>` ref, and content
      reconciliation must keep each line exactly once (tested). Neither
      publisher ever publishes code or other tickets. Verified from a second clone of a bare
      remote: a successful script that advances both a job cursor and
      `## Recurring`, a failed run, a skips-only sweep, a manual completion,
      and a rejected push recovered with `coga sync`.
- [ ] Ledger retention is gone from `log_retention.select` (no
      `_LedgerAccumulator` import, no per-ref greatest-period preservation);
      trim-log treats `recurring/<name>` lines like any other history.
- [ ] Job cursors (`state_keys`, `period_state` snapshot, `mark done`'s
      stale-key warning) behave exactly as today.

Owner gate

- [ ] The recurring-owner gate (`recurring_owner_refusal`) is unchanged and
      remains the only "one host" mechanism; its docstring no longer claims
      to guard the period ledger.

Outcome lines

- [ ] Every template the sweep or a named launch considers, other than
      not-due / disabled / parked ones, appends exactly one line to
      `coga/log.md` through `append_log` with ref `recurring/<name>` and
      actor `system:recurring`, message `run <period> ok`,
      `run <period> failed (<reason>)` or `run <period> skipped (<reason>)`
      (`-` for the period when the template could not be loaded). This line
      is history, not dedup state.
Migration, docs, tests

- [ ] A one-shot `python -m coga_edge.migrate_recurring_state [--apply]`
      (dry run by default) writes `## Recurring` / `serviced_period:` into
      every local template and carrier from the greatest valid ledger record
      in `coga/log.md`, never lowering a newer value already present. It
      lists, and with `--apply` deletes, `done` run tickets under
      `coga/tasks/recurring/`, except those with a pending handoff
      (`step_scripts.exit_failure`, legacy markers included), which are
      listed as pending and kept. Non-`done` runs are listed for the human.
      It reports malformed ledger lines and ledger refs whose template is
      absent or parked. A second `--apply` changes nothing. It changes
      nothing else. It takes `--all <path>` to migrate every Coga repo
      discovered below a path (same discovery as `coga recurring --all`),
      reporting per repo. The upgrade note says to run it before the first
      sweep or trim-log after upgrading.
- [ ] Guard: while `coga/log.md` still holds old serviced-period ledger
      records for a template whose state has no `## Recurring` section, the
      sweep and a named launch refuse that template (template error naming
      `python -m coga_edge.migrate_recurring_state`), and `coga validate`
      reports it. Trim-log refuses to run in the same condition, so it
      cannot erase the evidence first. A repo with no ledger lines is
      unaffected. After migration, the implementing agent runs it with
      `--apply` on this repo and records the output on the blackboard.
- [ ] Contexts and shipped text rewritten to the new model and kept within
      size review: `coga/recurring` (daily attended run as the model; cron
      later), `coga/recurring/scheduling`, `coga/recurring/templates`,
      `coga/git`
      ("Recurring step scripts"), `coga/period-task`, the Dream template's
      Retro period-ticket sections, the `retro/done-ticket` skill, the
      `recurring/body` workflow prose, the `trim-log` template (ledger
      retention text),
      and `coga-dev/internals/recurring-admission`. Clone and autofix docs
      belong to simplify/6 and simplify/8.
- [ ] Tests: removed modules' tests deleted; new or updated tests cover each
      criterion above, including the restore of a rewritten `## Recurring`,
      done-run deletion on manual completion, open-run skip under `--force`,
      and the runner-blocked → unblock → relaunch path. Extend the bare-remote
      fixture in `tests/test_recurring_enter_exit.py` for publication,
      including nested tickets (`ticket_git._task_files` excludes them while
      `delete_task.run_delete_task` deletes recursively).
      `uv run pytest` (or the repo's documented test command) passes and `coga validate` is clean on this repo after migration.

### Proposed shape

One PR. Order of work, each step leaving the suite green: state section +
scan, run lifecycle, exit script + runner publication + outcome lines,
migration, docs.

1. **`## Recurring` section.** Generalize `blackboard.read_dev_fields` /
   `set_dev_fields` into `read_section_fields(region, heading)` /
   `set_section_fields(region, heading, **fields)`, keeping the `## Dev`
   wrappers so existing callers are untouched (two consumers: Dev and
   Recurring). In `recurring_state`, add `read_serviced_period(cfg, name)`
   and `write_serviced_period(cfg, name, period)`; the writer goes through
   `ensure_parent_state` and `update_blackboard` (no lock).
   In `recurring.py`, replace `read_serviced_ledger`, `serviced_periods`,
   `_advance_serviced_period`, `_record_run`, `format_serviced_log`,
   `ServicedPeriodLedger`, `_LedgerAccumulator`,
   `parse_serviced_period_entries[_reverse]` and `_template_period_targets`
   with the per-template read; keep `_period_key`, `_period_bucket`,
   `_period_key_position` and `period_key_at_least`. `scan_due` loses
   `period_targets` and the ledger fields on `DueScan`;
   `list_templates`/`TemplateStatus` read the same function.
2. **Run lifecycle.** `create_template` shrinks to: refuse if any ticket
   exists at `recurring/<name>` (return a `CreateOutcome` describing the open
   run instead of resuming), else validate, create, snapshot (deleting the
   partial directory on any failure), then write the serviced period.
   Drop `replace_done`, `retain_paused`,
   `retain_canceled`, `serviced=` and the `replaced_done_*` plumbing. The
   done-leftover cleanup is a small helper called from `scan_due` before
   creation, reusing `delete_task.run_delete_task` and
   `step_scripts.exit_failure`. In `recurring_runner`, replace
   `_stop_if_unfinished_after_launch` with `_block_if_unfinished(cfg, ref,
   reason)` sharing `coga block`'s ask-append + `mark.mark_blocked` path,
   remove `--rerun` from `commands/recurring.py::launch`, and delete
   `_resume_named_pause`,
   `_resume_paused_period`, `_prepare_forced_launch`,
   `_record_forced_period_locally`, `_append_forced_reused_log` and the
   pause columns of `_print_table`. In `recurring.py` delete
   `_pause_origin(s)`, `resumable_pause`, `_paused_period_has_open_asks`
   and the `DueTask` pause fields.
3. **Exit script.** In `git/recurring-exit/run.py` read the ticket status;
   pass a `remove_task=True` flag for `done` into a recurring variant of
   `ticket_git.publish_ticket` that `git rm --cached` the task path in the
   temporary index. Only after the push succeeds (or when nothing needs
   publishing / no remote) delete the run directory from the working tree
   with `run_delete_task`. Keep `publish_ticket` itself unchanged for
   `git/ticket-exit`.
4. **Outcome lines and runner publication.** One `_log_outcome(cfg,
   template, period, result, reason)` in `recurring_runner` used by the
   sweep loop, the scan's error/skip rows and `run_recurring_named`.
   `_task_outcome` / `_record_outcome` call it, and until simplify/8 lands
   they must still fill `RunRecord` / `TaskOutcome` (`record.add(outcome)`)
   and print the template-damage warning, so `run_autofix` keeps working.
   A final
   `_publish_recurring_state(cfg, touched_templates)` reuses the
   temporary-index/push helpers in `coga_edge.ticket_git` to commit the
   touched template state files plus the outcome lines; it must handle
   `fast_forward_base` catch-up for newly created carriers, and a rejected
   push leaves the same recovery record `coga sync` retries.
5. **Migration** as `coga_edge.migrate_recurring_state`, reading the ledger
   with a private copy of the old parser (the parser leaves core). Place it
   in `coga_edge` regardless of `simplify/2`, which is blocked; that ticket
   moves it if it lands.

### Out of scope

- Any cross-machine claim or lock beyond the existing owner gate.
- Chasing missed periods, or a seeding field for first firings.
- Changing `delegate:` periods, `state_keys` semantics, the
  `jobs.toml`/carrier selection rules, the inactivity gate, or the
  template-damage check on `## Description`.
- Retiring the rest of `.coga/` (`simplify/3-retire-the-hidden-coga-state-directory`)
  and moving `coga_edge` code next to tickets
  (`simplify/2-dissolve-coga-edge-into-ticket-and-skill-code`).
- Clone-scope removal (`simplify/6-remove-recurring-clone-scope`), checkout
  fast-forward and `--all` dedupe
  (`simplify/7-prepare-recurring-checkout-and-dedupe-all-by-rep`), and the
  autofix job plus analyst removal
  (`simplify/8-turn-recurring-autofix-into-an-ordinary-job`). Until
  simplify/8 lands, keep the existing post-sweep `run_autofix` call working
  against the new outcomes (it reads blackboards, not the ledger).
- A new ticket status or blocked→draft transition
  (`simplify/5-rethink-ticket-statuses`).
- Changing `git/recurring-enter`'s checks or the `recurring/body` workflow
  beyond what the exit script needs.

## Context

### Owner decisions (2026-12-04)

From the `coga chat` design session. Considered and rejected there: a fresh
worktree per sweep, a cross-machine push-to-claim, and dropping autofix.

- One host by design: the configured recurring owner. No worktree per sweep;
  pulling the base first is enough. No push-to-claim, and no parent-state
  lock (the sweep is sequential on one host).
- Recurring is run as a daily `coga recurring` the owner starts in a
  terminal and watches (TTY, attended). Cron "will be later; it doesn't work
  well enough for that yet": do not design unattended agent work here.
- A run is a disposable copy; finished runs are deleted at completion,
  failed runs stay blocked as the record; an open run means skip + notify.
- Last serviced period moves from `coga/log.md` into a sweep-owned
  `## Recurring` / `serviced_period:` section; ledger retention goes.
- Dream's Retro no longer sees finished runs. This supersedes the
  2026-11-27 rejection of "sweep commits period tickets"; durable learnings
  belong on the template blackboard.
- `scope: clone` exists only for `upstream-coga` and is dropped.
- Autofix becomes an ordinary daily job ordered last, cursor-free, with an
  agent half that opens the PR. Accepted tradeoff: a sweep that crashes
  before autofix runs is visible only via its exit code and console.
- Runner (not the exit hook) publishes template state and outcome lines.
- Keep the migration script. Delete `autofix-analyze`. `--all` identity is
  the normalized remote URL (no committed UUID). A base ahead of its remote
  still refuses. `--rerun` is removed.

### Cited contexts (pre-change state, to be rewritten)

These describe the model being replaced (ledger, pauses, clone scope,
one-shot analyst), so they are cited, not attached. Open them when you
reach the docs step, and use them as the pre-change reference for behavior
you must keep (carrier rules, `state_keys`, template damage, inactivity):

- `coga/recurring` —
  `src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md`
- `coga/recurring/scheduling` — `.../coga/recurring/scheduling/SKILL.md`
  (periods, ledger, sweep order, failures and exit code)
- `coga/recurring/templates` — `.../coga/recurring/templates/SKILL.md`
  (selection and state, carriers, transform, `ticket.py` reporting)

Facts this ticket depends on: period keys bucket hourly/daily/weekly/monthly
and step down when a schedule fires more than once per bucket
(`recurring._period_key`); the first sweep of a new template services the
most recent past firing; carriers are created once with `O_EXCL` by
`recurring_state.ensure_parent_state`, and only `retires.md` may sit beside
one.

### Code map (symbols; verify after any rebase)

- `src/coga/recurring.py` — `scan_due` (per-template admission; calls
  `create_template` and reads the ledger via `read_serviced_ledger`),
  `create_template` (resume/replace/create; calls `_advance_serviced_period`
  → `_record_run` → `append_log`), `_order_for_launch` (Dream last via
  `_CLEANUP_TEMPLATE`), the ledger block from `SERVICED_LOG_VERBS` through
  `serviced_periods`, pause provenance (`_pause_origins`,
  `resumable_pause`), clone scanning (`scan_clone_due`,
  `_declares_clone_scope`), `list_templates` (read by
  `bootstrap/recurring-list/ticket.py` and `coga status`).
- `src/coga/recurring_runner.py` — `run_recurring_scan` (preflight, scan,
  launch loop, `_run_clone_scoped`, `run_autofix` in `finally`),
  `run_recurring_named`, `run_recurring_all_repos` (loops every
  `discover_coga_repos` result with no dedupe; each repo runs
  `_run_repo_recurring` → `coga run recurring-scan`), `_launch_created`
  (calls `_stop_if_unfinished_after_launch` → `mark.mark_paused`),
  `_refuse_unpublishable_checkout` → `recurring_checkout.sweep_preflight`.
- `src/coga/recurring_state.py` — carrier classification,
  `parent_state_path`, `ensure_parent_state`; the only writer of carriers.
- `src/coga/period_state.py`, `src/coga/mark.py`
  (`_warn_if_state_not_advanced`) — the `state_keys` snapshot; unchanged.
- `src/coga/log_retention.py` — `select` imports
  `recurring._LedgerAccumulator` to keep the greatest period per ref; this
  is what "drop the ledger retention rules" removes. Consumer:
  `coga_edge.trim_log`.
- `src/coga/recurring_autofix.py` — `RunRecord`, `run_autofix`,
  `write_run_log` (writes `.coga/recurring-runs/`), `analyze_record` (the
  only non-PTY agent spawn), `create_autofix_ticket`, `demote_headings`,
  `autofix_workflow`. Consumers: `recurring_runner`,
  `bootstrap/autofix-analyze/ticket.py` (reads `.coga/recurring-runs/`).
- `src/coga/recurring_clone.py` — clone ledger/logs under
  `.coga/recurring-clone/`.
- `src/coga/resources/templates/coga/bootstrap/skills/git/recurring-exit/run.py`
  → `coga_edge.ticket_git.publish_ticket` (stages only `_task_files` of the
  run plus `merged_log`; today the template state file is never published,
  so cursor writes reach the base only when someone commits them).
- `src/coga/step_scripts.py` — `run_exit_script` writes
  `## Step exit failure` onto the run ticket after a failed exit; the exit
  script must therefore delete the run directory only after a successful
  publish.
- `src/coga/blackboard.py` — `read_dev_fields` / `set_dev_fields`, the model
  for the section-fields helper.
- Dream template (`src/coga/resources/templates/coga/recurring/dream/ticket.md`)
  — Retro's "Untracked period tickets" and period-ticket disposition text
  assume done period tickets persist until Retro or the next sweep.
- Tests to revisit: `tests/test_recurring.py`, `test_recurring_clone.py`,
  `test_recurring_autofix.py`, `test_recurring_enter_exit.py`,
  `test_log_retention.py`, `test_recurring_state.py`,
  `test_recurring_shims.py`, `test_period_state.py`.

### Related

- `simplify/2-dissolve-coga-edge-into-ticket-and-skill-code` (blocked):
  put the migration in `coga_edge`; simplify/2 moves it if it lands.
- `simplify/9-stop-leaving-the-audit-log-uncommitted`: the runner commit
  here publishes recurring lines only; simplify/9 designs log publication
  for everything else and should reuse this commit's helper, not duplicate
  it.
- Background only, owned by siblings: the Code map entries for
  `recurring_autofix` and `recurring_clone`, and the Owner decisions on
  clone scope, `--all` and autofix, are simplify/6/7/8 work.

### Interim behavior and self-migration

- Until simplify/7 lands, `recurring_checkout.sweep_preflight` still
  refuses a dirty tree. This repo's `coga/log.md` is routinely dirty, and a
  sweep that crashes after writing `## Recurring` but before the runner's
  publish leaves the template dirty too. Bare-remote tests use their own
  clean fixtures; for the self-migration below, commit or stash
  `coga/log.md` first and note it.
- Self-migration: run `python -m coga_edge.migrate_recurring_state --apply`
  on this repo on the feature branch and include its changes (written
  `## Recurring` sections, deleted `done` runs) in this PR, with the
  output on the blackboard.
- Scope cut if peer review stalls: migration + docs can move to a follow-up
  ticket.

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

pr: https://github.com/FastJVM/coga/pull/1332
reviewed: 1c452353caf8533167f406cf5bed2db1ed3718e1
branch: coga/simplify-1-simplify-recurring-around-copied-run-
base: main
remote: origin



## Owner decisions recorded (2026-12-04)

The 7 Open Questions, the first evaluator's 7 must-resolve items, and a
second cold review were settled with the owner in a `coga ticket` edit
session and folded into `## Description` and `## Context`. The work was
split: this ticket keeps state, run lifecycle, publication, outcome lines,
migration and docs (one PR); clone removal, checkout/`--all`, and autofix
moved to simplify/6, simplify/7 and simplify/8. The open blocker's text
predates these decisions; its answer points here.

## Blockers

- [x] [2026-12-04 12:52] [agent:claude] id=20261204T125205 Implementation needs owner answers before code: the 7 Open Questions and 7 evaluator must-resolve items were not answered at review-design. Proposed answers are on the blackboard under '## Implement: blocked on owner decisions'. Key changes from the spec: autofix becomes fully deterministic (draft ticket per blocked run, no agent/cursor), runner (not exit hook) publishes template state + outcome lines, watermark key renamed serviced_period. Reply 'ok' to accept all, or amend per item.
  resolved: [2026-12-04 15:36] [human:nicktoper] Owner resolved all items on 2026-12-04 in a coga ticket edit session. Decisions are folded into ## Description and ## Context, superseding the blocker's proposal: autofix keeps an agent half (daily attended TTY runs), with no cursor. No parent-state lock. --rerun removed. Work split: this ticket is one PR for core state/lifecycle/publication/migration/docs; clone, checkout/--all and autofix moved to simplify/6, 7 and 8.

## Implement handoff (2026-12-04)

Implemented on `coga/simplify-1-simplify-recurring-around-copied-run-` in two
commits: the rebuild (code, docs, tests) and the self-migration. Rebased with
`git/ticket-enter/run.py rebase` onto `origin/main`; full suite and validate
re-run at the rebased head (see `## PR`).

Self-migration (`python -m coga_edge.migrate_recurring_state --apply`, with
`coga/log.md` stashed first and restored after):

```text
recurring/address-pr-comments: wrote serviced_period: 2026-12-04
recurring/autoclose-merged: recurring/autoclose-merged is not enabled; skipped
recurring/blackboard-size: wrote serviced_period: 2026-W49
recurring/blocker-reminders: wrote serviced_period: 2026-12-04
recurring/branch-sweep: recurring/branch-sweep is not enabled; skipped
recurring/digest: recurring/digest is not enabled; skipped
recurring/dream: wrote serviced_period: 2026-W49
recurring/megalaunch: recurring/megalaunch is not enabled; skipped
recurring/phone-home: wrote serviced_period: 2026-W49
recurring/rebase-stale-worktrees: recurring/rebase-stale-worktrees is not enabled; skipped
recurring/resolve-conflicts: wrote serviced_period: 2026-W49
recurring/skill-update: recurring/skill-update is not enabled; skipped
recurring/trim-log: wrote serviced_period: 2026-W49
recurring/upstream-coga: wrote serviced_period: 2026-W42
recurring/usage-report: wrote serviced_period: 2026-W49
recurring/dream: deleted finished run
```

A second `--apply` reported "already at" for every template and changed
nothing. `coga validate` is clean of errors afterwards.

## Peer review

Codex independently reviewed Claude's implementation and authored the review fixes.
A bare remote accepted a finished run's removal and rejected only the runner's
state commit. Before the fix, `coga sync` could not find the deleted run and the
next sweep exited 0 while the remote still lacked its outcome. The runner now
writes a local recovery ticket only on publication failure. Its frozen exit
script retries the selected paths and audit refs through ordinary `coga sync`.

Review also found a stale removal deleting a blocked replacement, rollback
deleting an existing task directory, identical same-minute outcomes collapsing,
and a human handoff logged as completed. The corrected paths have regression
coverage. The run publisher deletes completed run tickets under `recurring/`.
An ordinary ticket using the same workflow keeps its done ticket.

The recorded base advanced by one ticket-state commit. The prescribed rebase
preserved both implementation patches (verified with git range-diff). Joining
the old published tip preserved its ancestry for a fast-forward branch push.
A second rebase attempted to replay that same published implementation.
It was aborted and the ticket and log restored from the hook's snapshot.
Both origin/main and the published feature tip are ancestors of the approved head.

## PR

```yaml
title: Simplify recurring around copied run tickets and template state
author: claude
author_evidence: >-
  Implement session ran on Claude (claude-opus-5-5) in megalaunch; two forked
  Claude sub-sessions reworked tests/test_recurring.py and the docs under its direction.
head: 1c452353caf8533167f406cf5bed2db1ed3718e1
base: 9889cf56eda637fe639059d194c8d168d26c09e2
depth: deep
rationale: >-
  This changes which files are deleted at completion, how the serviced period
  survives across runs, and what reaches the base on a partial failure.
implementation: >-
  The runner copies a due template to a stable run path, records its serviced
  period on the parent blackboard and blocks unfinished work. Open runs get a
  skipped outcome. The run exit publishes completion and removes the run.
  The runner restores its section and publishes template state and outcomes.
  Migration transfers existing periods out of the audit log before trimming.
deviations: >-
  A runner push can fail after every run has been deleted. In that case the
  publisher creates a local draft recovery ticket whose frozen exit script replays
  the selected paths via coga sync. A missing blackboard fence requires repair.
  An explicit cancellation stays terminal and is recorded as a failure. A
  subsequent sweep skips the canceled run until it is deleted.
limitations: >-
  Clone scope, checkout preparation, multi-repo deduplication and replacing the
  one-shot analyst belong to simplify/6, /7 and /8. Recovery requires the
  original checkout. Reports on finished run blackboards are disposable.
  Windows and macOS verification is deferred to release under coga-dev/testing.
files:
  coga/recurring/address-pr-comments/ticket.md: "Self-migration output: serviced_period written; carrier prose no longer describes the ledger."
  coga/recurring/blackboard-size/ticket.md: "Self-migration output: serviced_period written; carrier prose no longer describes the ledger."
  coga/recurring/blocker-reminders/ticket.md: "Self-migration output: serviced_period written; carrier prose no longer describes the ledger."
  coga/recurring/dream/ticket.md: "Self-migration output: serviced_period written; carrier prose no longer describes the ledger."
  coga/recurring/phone-home/ticket.md: "Self-migration output: serviced_period written; carrier prose no longer describes the ledger."
  coga/recurring/resolve-conflicts/ticket.md: "Self-migration output: serviced_period written; carrier prose no longer describes the ledger."
  coga/recurring/trim-log/ticket.md: "Self-migration output: serviced_period written; carrier prose no longer describes the ledger."
  coga/recurring/upstream-coga/ticket.md: "Self-migration output: serviced_period written; carrier prose no longer describes the ledger."
  coga/recurring/usage-report/ticket.md: "Self-migration output: serviced_period written; carrier prose no longer describes the ledger."
  coga/tasks/recurring/dream/ticket.md: "Self-migration deleted the finished recurring/dream run."
  docs/contexts/coga-dev/internals/agent-config/SKILL.md: "Dev topic updated to the copied-run model (no pauses, ledger, forced reruns)."
  docs/contexts/coga-dev/internals/recurring-admission/SKILL.md: "Dev topic updated to the copied-run model (no pauses, ledger, forced reruns)."
  docs/contexts/coga-dev/patterns/SKILL.md: "Dev topic updated to the copied-run model (no pauses, ledger, forced reruns)."
  src/coga/blackboard.py: "Generic section-field read/write; missing sections insert before the first heading."
  src/coga/commands/recurring.py: "Drop --rerun; --force help no longer overrides open runs."
  src/coga/launch.py: "LaunchBail.script_failed and human_handoff helper; delegated call drops continue_after_timeout."
  src/coga/launch_script.py: "ScriptChainResult.script_failed marks a ticket.py phase that ran and failed."
  src/coga/log_retention.py: "Ledger and pause retention removed from select."
  src/coga/recurring.py: "Scan/create on ## Recurring state, open runs, done-leftover deletion, legacy-ledger guard; ledger, pause, replace and Dream-last code removed."
  src/coga/recurring_autofix.py: "Scan rows shared with the runner table."
  src/coga/recurring_runner.py: "Runner blocks unfinished runs, restores serviced_period, writes outcome lines and publishes state via publish-state."
  src/coga/recurring_state.py: "Manage the serviced period and snapshot and restore the complete runner-owned blackboard section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/blackboard/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/producers/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/period-task/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/autofix/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/recurring-list/ticket.py: "List wording for open runs and finished leftovers."
  src/coga/resources/templates/coga/bootstrap/skills/coga/blockers/remind/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/skills/coga/recurring/verify/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-exit/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-exit/run.py: "Publish a done run as its removal then delete; add publish-state mode."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-publish/SKILL.md: "Document the recovery ticket exit hook."
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-publish/run.py: "Run the retry from coga sync and return the publication result."
  src/coga/resources/templates/coga/bootstrap/skills/retro/done-ticket/SKILL.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/unblock/ticket.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/unblock/ticket.py: "Help text no longer promises sweep resume of paused runs."
  src/coga/resources/templates/coga/bootstrap/workflows/blocker-reminders/run.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/workflows/recurring/body.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/bootstrap/workflows/recurring/publish-state.md: "Give failed runner publication a workflow exit that coga sync can retry."
  src/coga/resources/templates/coga/recurring/address-pr-comments/ticket.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/recurring/resolve-conflicts/ticket.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/recurring/trim-log/operations.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/templates/coga/recurring/trim-log/ticket.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/resources/ticket.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  src/coga/step_scripts.py: "Share the standard exit-failure record with the runner publisher."
  src/coga/taskfile.py: "split_at_fence helper for state publication."
  src/coga/validate.py: "bad-recurring-state for malformed or unmigrated serviced periods."
  src/coga_edge/blocker_reminders.py: "Drop sweep-pause provenance; a paused run is a human pause."
  src/coga_edge/migrate_recurring_state.py: "One-shot ledger-to-template migration with --apply and --all."
  src/coga_edge/recurring_publication.py: "Publish selected state and outcome refs and retry them from a local recovery ticket."
  src/coga_edge/ticket_git.py: "Publish run removals, state files and log occurrences using a temporary Git index."
  src/coga_edge/trim_log.py: "Refuse while any enabled template is unmigrated."
  src/coga_edge/validate_drift.py: "Classify bad-recurring-state as human-needed."
  tests/fixtures/seeded-repo/coga/recurring/watchdog-example/ticket.md: "Shipped prose rewritten to the copied-run model and ## Recurring state."
  tests/required_package_resources.txt: "Require the recovery workflow and hook in the wheel."
  tests/test_blackboard_size.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_blocker_reminders.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_create.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_dream_worker_templates.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_edge_distribution.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_launch_script.py: "Verify that a recurring handoff to the owner preserves the step with an open blocker."
  tests/test_log_retention.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_migrate_recurring_state.py: "Migration and guard coverage."
  tests/test_notification_messages.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_packaging.py: "Check the canonical path of the packaged retry script."
  tests/test_period_state.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_recurring.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_recurring_autofix.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_recurring_clone.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_recurring_enter_exit.py: "Verify deletion, blocked replacement, independent manual completion and rejected state push recovery against a bare remote."
  tests/test_recurring_shims.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_recurring_state.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_retro_skill_template.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
  tests/test_trim_log.py: "Tests updated to the copied-run model (removed behavior deleted, new criteria covered)."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 1c452353caf8533167f406cf5bed2db1ed3718e1
  base: 9889cf56eda637fe639059d194c8d168d26c09e2
  detail: >-
    Codex reviewed the base-to-head diff in a separate session from the Claude
    implementer, traced creation, admission, launch, migration and Git publication,
    and reproduced the rejected runner push in a bare remote. Codex authored and
    reviewed the corrections. A second clone confirmed the blocked replacement,
    skip-only outcomes, manual completion, and recovery after the runner push failed.
    The final head passes the full Linux suite and repository validation.
checks:
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 1c452353caf8533167f406cf5bed2db1ed3718e1
    base: 9889cf56eda637fe639059d194c8d168d26c09e2
    detail: "Linux: 3150 passed, 29 skipped in 256.15s (0:04:16)."
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --json
    status: passed
    head: 1c452353caf8533167f406cf5bed2db1ed3718e1
    base: 9889cf56eda637fe639059d194c8d168d26c09e2
    detail: "Exit 0 with 0 errors and 75 warnings."
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m coga_edge.migrate_recurring_state --apply
    status: passed
    head: 1c452353caf8533167f406cf5bed2db1ed3718e1
    base: 9889cf56eda637fe639059d194c8d168d26c09e2
    detail: "Repeat application wrote and deleted nothing. Nine existing watermarks were current and seven historical refs were skipped."
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 1c452353caf8533167f406cf5bed2db1ed3718e1
    base: 9889cf56eda637fe639059d194c8d168d26c09e2
    detail: "No whitespace errors."
```
