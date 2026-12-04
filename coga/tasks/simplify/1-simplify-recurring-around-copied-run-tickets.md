---
title: Simplify recurring around copied run tickets and template state
status: blocked
owner: nicktoper
contexts:
- coga-dev/principles
- coga-dev/microkernel
- coga/recurring
- coga/recurring/scheduling
- coga/recurring/templates
- coga/recurring/autofix
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    skills:
    - code/design
    assignee: agent
  - name: evaluate-design
    skills:
    - code/review-design
    assignee: other-agent
  - name: review-design
    skills: []
    assignee: owner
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
step: 4 (implement)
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
one head, and removes recurring's use of `.coga/`.

Model, in one paragraph: when a template is due and no run of it is open,
the sweep records the period in the template's blackboard (`## Recurring`),
copies the template into a run ticket at `coga/tasks/recurring/<name>/`, and
launches it. A run that finishes is deleted at completion and its deletion
published. A run that does not finish is left `blocked` with the reason on
its blackboard; that ticket is the failure record. While any run is open the
template is skipped with a notification. Each job appends one outcome line to
`coga/log.md`; an ordinary `autofix` job, ordered last, turns new `failed`
lines into a reviewed autofix ticket.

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
      runner via `mark_blocked` with actor `system:recurring` and a specific
      reason (`timed out after <n>s`, `ticket.py exited <code>`,
      `agent session ended with the step open`, the refusal text). No
      recurring code path calls `mark_paused` any more.
- [ ] When the sweep finds any existing run ticket for a template (any status
      other than a `done` leftover, see next item), it does not create,
      resume, replace, or launch: it notifies once (`kind="recurring-error"`),
      prints a row `open run (<status>)`, and logs a `skipped` outcome.
      `--force` does not override this.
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

      period: 2026-W49
      ```

      One key, the latest period. Written by the sweep at run creation
      (before launch), under the existing parent-state lock, via a shared
      section-fields helper (see Proposed shape).
- [ ] The scan's "already serviced" test reads that value with
      `period_key_at_least` semantics; nothing reads `created|reused ... for
      <period>` lines from `coga/log.md` any more. A missing section means
      "never serviced" (first firing is retroactive, as today). A malformed
      `period:` is a template error reported by the sweep, `coga recurring
      list`, `coga status` and `coga validate`, never "serviced".
- [ ] The runner snapshots `## Recurring` before launch and, if the run
      changed or removed it, restores the snapshot and records a note in the
      outcome line reason (`recurring state rewritten by run; restored`).
- [ ] `git/recurring-exit` publishes, in its one commit: the run's task files
      (or their removal when the run is `done`), the template state file
      `coga/recurring/<name>/ticket.md`, and the run's `coga/log.md` lines.
      It still never publishes code or other tickets.
- [ ] Ledger retention is gone from `log_retention.select` (no
      `_LedgerAccumulator` import, no per-ref greatest-period preservation);
      trim-log treats `recurring/<name>` lines like any other history.
- [ ] Job cursors (`state_keys`, `period_state` snapshot, `mark done`'s
      stale-key warning) behave exactly as today.

Hosts, checkout and `--all`

- [ ] `coga recurring` and `coga recurring launch <name>` start by bringing
      the checkout to the remote base: on the base branch (same rule as
      `recurring_checkout.require_base_branch`), `git fetch <remote> <base>`,
      then `git merge --ff-only <remote>/<base>`. Detached HEAD, a non-base
      branch, a base ahead of or diverged from the remote, or a failed
      fast-forward refuses with exit 2 before anything is created, as the
      current preflight does. No remote: branch check only.
- [ ] `coga recurring --all <path>` computes a repo identity per discovered
      checkout and sweeps each identity at most once per invocation. A
      checkout whose preflight refuses is skipped with its reason and the
      next checkout of the same identity is tried; an identity with no
      usable checkout is reported as failed. The summary counts identities,
      not checkouts.
- [ ] The recurring-owner gate (`recurring_owner_refusal`) is unchanged and
      remains the only "one host" mechanism; its docstring no longer claims
      to guard the period ledger.

Clone scope

- [ ] `src/coga/recurring_clone.py`, `scan_clone_due`, `CloneDue`,
      `CloneScan`, `_declares_clone_scope`, `_run_clone_scoped`, the
      `--clone-only` recipe flag, `.coga/recurring-clone/` and the
      `COGA_RECURRING_SCOPE/TEMPLATE/PERIOD` env names are removed.
- [ ] A template with `scope: clone` is a template error naming the removal;
      `scope: repo` earns validate's `obsolete-key` warning.
- [ ] `coga/recurring/upstream-coga/ticket.md` drops `scope: clone` and runs
      as an ordinary repo job on the owner host; its cursor code is
      unchanged.

Outcome lines and autofix

- [ ] Every template the sweep or a named launch considers, other than
      not-due / disabled / parked ones, appends exactly one line to
      `coga/log.md` through `append_log` with ref `recurring/<name>` and
      actor `system:recurring`, message `run <period> ok`,
      `run <period> failed (<reason>)` or `run <period> skipped (<reason>)`
      (`-` for the period when the template could not be loaded). This line
      is history, not dedup state.
- [ ] `.coga/recurring-runs/`, `RunRecord`, `run_autofix`,
      `src/coga/recurring_autofix.py`, the `COGA_AUTOFIX*` env knobs and the
      `[autofix] agent` config key are removed, together with the
      `bootstrap/autofix-analyze` command ticket and its alias (or the
      ticket is reduced to something with no `.coga` dependency; see Open
      Questions). `[autofix] contexts` survives as the autofix job's input.
- [ ] A bundled `recurring/autofix` template exists with a `ticket.py` and a
      two-step-capable workflow: the script reads outcome lines after the
      cursor `outcomes_through` (a `state_keys` key on the template
      blackboard), and when there are no new `failed` lines advances the
      cursor and closes its step with no agent. Otherwise it writes the list
      of new failures (template, period, reason, run ticket path) to the run
      blackboard, advances the cursor, and exits 0 with the step open so the
      agent half runs: read the blocked run tickets, check open `autofix/`
      tickets and PRs for duplicates, and open a PR that adds one
      `coga/tasks/autofix/<slug>` draft ticket (workflow `code/with-review`
      or `code/with-self-review` per the existing peer rule, contexts from
      `[autofix] contexts`). It never edits the failed runs.
- [ ] The launch order puts `dream` before `autofix`, and both after every
      other job (`_order_for_launch`).
- [ ] `coga init`'s fresh `jobs.toml` enables `autofix`; existing repos opt
      in by adding it (package-upgrade rule unchanged).

Migration, docs, tests

- [ ] A one-shot `python -m coga_edge.migrate_recurring_state [--apply]`
      writes `## Recurring` / `period:` into every local template and carrier
      from the greatest valid ledger record in `coga/log.md`, and lists (and
      with `--apply` deletes) `done` run tickets under
      `coga/tasks/recurring/`. Non-`done` ones are listed for the human; it
      changes nothing else. Dry run is the default.
- [ ] Contexts rewritten to the new model and kept within size review:
      `coga/recurring`, `coga/recurring/scheduling`,
      `coga/recurring/templates`, `coga/recurring/autofix` (now describing
      the job), `coga/git` ("Recurring step scripts"), `coga/period-task`,
      the Dream template's Retro period-ticket sections,
      `coga-dev/internals/recurring-clone` (deleted),
      `coga-dev/internals/recurring-autofix` (deleted or reduced) and
      `coga-dev/internals/recurring-admission`.
- [ ] Tests: removed modules' tests deleted; new or updated tests cover each
      criterion above, including the restore of a rewritten `## Recurring`,
      done-run deletion on manual completion, open-run skip under `--force`,
      `--all` dedupe with a dirty first clone, and the autofix script's
      no-agent path. `uv run pytest` (or the repo's documented test command)
      passes and `coga validate` is clean on this repo after migration.

### Proposed shape

Order of work: (1) state section + scan, (2) run lifecycle + exit script,
(3) outcome lines, (4) checkout/`--all`, (5) clone removal, (6) autofix job
and analyst removal, (7) migration, (8) docs. Each step leaves the suite
green.

1. **`## Recurring` section.** Generalize `blackboard.read_dev_fields` /
   `set_dev_fields` into `read_section_fields(region, heading)` /
   `set_section_fields(region, heading, **fields)`, keeping the `## Dev`
   wrappers so existing callers are untouched (two consumers: Dev and
   Recurring). In `recurring_state`, add `read_serviced_period(cfg, name)`
   and `write_serviced_period(cfg, name, period)`; the writer goes through
   `ensure_parent_state` and the existing lock, and `update_blackboard`.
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
   run instead of resuming), else validate, write the serviced period,
   create, snapshot. Drop `replace_done`, `retain_paused`,
   `retain_canceled`, `serviced=` and the `replaced_done_*` plumbing. The
   done-leftover cleanup is a small helper called from `scan_due` before
   creation, reusing `delete_task.run_delete_task` and
   `step_scripts.exit_failure`. In `recurring_runner`, replace
   `_stop_if_unfinished_after_launch` with `_block_if_unfinished(cfg, ref,
   reason)` calling `mark.mark_blocked`, and delete `_resume_named_pause`,
   `_resume_paused_period`, `_prepare_forced_launch`,
   `_record_forced_period_locally`, `_append_forced_reused_log` and the
   pause columns of `_print_table`. In `recurring.py` delete
   `_pause_origin(s)`, `resumable_pause`, `_paused_period_has_open_asks`
   and the `DueTask` pause fields.
3. **Exit script.** In `git/recurring-exit/run.py` read the ticket status;
   pass the template state path (derived from the run ref
   `recurring/<name>` → `recurring_state.parent_state_path(cfg, name)`) and
   a `remove_task=True` flag for `done` into a recurring variant of
   `ticket_git.publish_ticket` that stages extra paths and `git rm
   --cached` the task path in the temporary index. Only after the push
   succeeds (or when nothing needs publishing / no remote) delete the run
   directory from the working tree with `run_delete_task`. Keep
   `publish_ticket` itself unchanged for `git/ticket-exit`.
4. **Outcome lines.** One `_log_outcome(cfg, template, period, result,
   reason)` in `recurring_runner` used by the sweep loop, the scan's
   error/skip rows and `run_recurring_named`. `_task_outcome` /
   `_record_outcome` collapse into it.
5. **Checkout and `--all`.** `recurring_checkout.sweep_preflight` gains the
   fast-forward and becomes `prepare_checkout(cwd) -> str | None`.
   `run_recurring_all_repos` groups `discover_coga_repos` results by
   `repo_identity(path)`: normalized URL of the base remote
   (`git remote get-url <remote>`, strip `.git`, scheme and credentials,
   lowercase host); no remote → resolved `git rev-parse --git-common-dir`
   (also dedupes linked worktrees). It runs `prepare_checkout` in the parent
   process per candidate and runs `_run_repo_recurring` for the first that
   passes. The in-memory `set` lives in that function only.
6. **Clone scope removal** as listed in the criteria; also
   `recurring-list/ticket.py`'s clone rows and `Template` scope parsing.
7. **Autofix job.** `src/coga/resources/templates/coga/recurring/autofix/`
   with `ticket.md` (schedule hourly `0 * * * *`, `state_keys:
   [outcomes_through]`, run instructions as `###` headings), `ticket.py`
   shim over a new edge worker (place it per
   `simplify/2-dissolve-coga-edge-into-ticket-and-skill-code` if that has
   landed, else `coga_edge.autofix`), and a workflow
   `autofix/run` with one agent step using `git/recurring-enter/exit`. Keep
   `demote_headings` and `autofix_workflow`'s peer rule by moving them into
   the worker. The cursor is the last processed log line's timestamp plus a
   fingerprint (reuse `movement_cursor.fingerprint`) so equal timestamps are
   unambiguous.
8. **Migration** as `coga_edge.migrate_recurring_state`, reading the ledger
   with a private copy of the old parser (the parser leaves core).

### Out of scope

- Any cross-machine claim or lock beyond the existing owner gate.
- Chasing missed periods, or a seeding field for first firings.
- Changing `delegate:` periods, `state_keys` semantics, the
  `jobs.toml`/carrier selection rules, the inactivity gate, or the
  template-damage check on `## Description`.
- Retiring the rest of `.coga/` (`simplify/3-retire-the-hidden-coga-state-directory`)
  and moving `coga_edge` code next to tickets
  (`simplify/2-dissolve-coga-edge-into-ticket-and-skill-code`).
- A new ticket status or blocked→draft transition
  (`simplify/5-rethink-ticket-statuses`).
- Changing `git/recurring-enter`'s checks or the `recurring/body` workflow
  beyond what the exit script needs.

## Context

### Owner decisions (2026-12-04 chat, see blackboard `## Origin`)

- One host by design: the configured recurring owner. No worktree per sweep;
  pulling the base first is enough. No push-to-claim.
- A run is a disposable copy; finished runs are deleted at completion,
  failed runs stay blocked as the record; an open run means skip + notify.
- Last serviced period moves from `coga/log.md` into a sweep-owned
  `## Recurring` section; ledger retention goes.
- `scope: clone` exists only for `upstream-coga` and is dropped.
- Autofix becomes an ordinary job ordered last. Accepted tradeoff: a sweep
  that crashes before autofix runs is visible only via exit code and cron
  output.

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

- `simplify/3-retire-the-hidden-coga-state-directory`: this ticket removes
  recurring's two `.coga/` users (`recurring-runs/`, `recurring-clone/`).
- `simplify/2-dissolve-coga-edge-into-ticket-and-skill-code`: recurring jobs
  become packaged tickets with bundled-unless-forked resolution; place the
  new autofix worker and migration consistently with it.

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

branch: coga/simplify-1-simplify-recurring-around-copied-run-
base: main
remote: origin



## Open Questions

1. **Retro loses done period tickets.** Deleting runs at completion means
   Dream's Retro no longer sees a finished run's blackboard (`## Gotchas`).
   Proposed: durable learnings go to the template blackboard; Dream's
   period-ticket Retro text is removed. Owner rejected "sweep commits period
   tickets" on 2026-11-27 for Retro's sake — confirm that decision is
   superseded.
2. **Autofix input: cursor vs "this sweep".** The ticket said the autofix
   script checks *this sweep's* outcome lines. The spec uses a
   `state_keys` cursor over all outcome lines instead (no sweep id to pass,
   and a named launch's failure is also covered). Confirm.
3. **Autofix schedule and log noise.** An hourly autofix job writes one
   `run <period> ok` line per hour to `coga/log.md`. Alternatives: daily
   schedule, or the runner always appends autofix last whenever any job
   failed (a special case). Spec picks hourly + trim-log.
4. **`bootstrap/autofix-analyze`.** Delete it with its alias (spec default),
   or keep a variant that re-analyzes a blocked run ticket on demand?
5. **Migration vs one duplicate run.** Spec adds a one-shot migration
   script. Without it, each job re-runs its latest period once after
   upgrade (Dream included). Keep the script?
6. **Repo identity for `--all`.** No committed repo UUID exists today. Spec
   uses the normalized base-remote URL, falling back to the Git common dir.
   Adding a committed UUID (e.g. in `coga.toml`) is left out; confirm.
7. **Ahead-of-remote base.** Spec keeps refusing a local base that is ahead
   of the remote (unpushed commits) rather than sweeping and publishing on
   the remote tip. Confirm that `--all` should then fall through to the next
   clone of the same repo.

## Origin

Decided with the owner in a `coga chat` session (2026-12-04). Considered and
rejected: a fresh worktree per sweep (pulling main is enough); a
cross-machine push-to-claim step (one owner host by design); dropping
autofix (kept, as a recurring job). Open for design: the sweep-owned section
format, repo identity key for `--all`, migration of existing ledger lines and
period tasks.

## Evaluator review

Revise before implementation. The workflow and composed sections fit the change. The unresolved decisions affect whether a fresh checkout sees the right period, whether a failed run can be resumed, and whether autofix processes its findings.

### Must resolve before implementation

1. **Decide who publishes the final state and outcome.** In `src/coga/recurring_runner.py`, `_launch_created` checks template damage and classifies the result *after* launch returns. By then a final bump has already run `git/recurring-exit/run.py`. That hook could publish a rewritten period or damaged local definition and delete the run before the runner restores the period or writes the outcome. Skips and load errors never invoke an exit hook. `coga_edge.ticket_git.merged_log` only publishes lines for the exiting slug, and `fast_forward_base` carries the ticket and log, so a newly created or modified parent also needs handling during catch-up. Specify the publication point, which parent edits may go to the remote, and how post-launch findings reach it. Verify from a second clone after a successful script that changes both a job cursor and the reserved section, a failed run, and a sweep containing only skips. Cover manual completion and a rejected push followed by `coga sync`.

2. **Make blocked runs answerable.** `src/coga/mark.py::mark_blocked` writes status and audit. `src/coga/commands/block.py` also adds an entry with `append_blocker_text` and runs the workflow exit. Without that entry, `bootstrap/unblock/ticket.py::_check_unblockable` refuses the promised recovery. Require one open ask with the specific reason and actor, preserve a blocker already written by the job, and exercise the real unblock and relaunch path. Define the treatment of an explicit cancellation and a failed intermediate exit so a later blocker write cannot erase the original handoff failure.

3. **Specify unattended autofix and its retry.** `recurring_runner.run_recurring_scan` refuses agent work without a TTY. In `src/coga/launch.py::_run_initial_script` a hybrid script runs first, and its open agent phase is then refused. On an attended relaunch the script runs again. If it already advanced `outcomes_through`, its no-new-failures branch can finish the run and delete the only pending worklist without opening a PR. Decide whether cron should leave a recoverable batch for a human or must produce the PR unattended. Specify one hybrid step or two distinct steps, and when the batch counts as processed. Test no TTY → unblock → relaunch, a duplicate-only batch, and retry after the PR already exists.

4. **Define an outcome cursor that can actually identify the input.** `src/coga/movement_cursor.py::fingerprint` returns `None` for every `recurring/*` ref. Even a general line hash cannot distinguish byte-identical outcomes from two same-minute forced runs. `log_retention.select` can remove an old cursor line, and `ticket_git.merged_log` reconciles by line content. Specify first use, duplicate lines, a trimmed anchor and autofix's own failures. A scan error can have no run ticket, and a repaired run can be deleted or replaced at its stable path before analysis. Define which evidence the agent uses in those cases. Test that a later failure still reaches triage exactly as intended.

5. **Define the commit point for servicing a period.** Proposed shape writes the period before creation. `recurring._create_at_slug` can still fail during task validation, script copy or snapshot creation. A watermark without a usable run suppresses the retry, and a partial ticket triggers the open-run skip. `recurring_state.ensure_parent_state` uses exclusive creation only for a new carrier. `blackboard.update_blackboard` is a read/transform/write with no shared parent lock. Specify the supported writer ordering, failure cleanup and retry, including a crash between scan and dispatch since `scan_due` materializes jobs before the loop launches them. Inject a creation failure and show a second sweep can service that period while preserving unrelated cursor writes. Preserve existing jobs declaring `state_keys: [period]` too. `period_state.parse_keys` currently takes the first matching line across the whole blackboard.

6. **Protect pending handoffs during migration.** The migration criterion deletes every done run, while the sweep criterion preserves a done run with an unpublished exit. Use the same exception for migration, including legacy markers recognized by `step_scripts.exit_failure`. The real-remote tests `test_recurring_relaunch_preserves_the_period_after_a_failed_push` and `test_recurring_rerun_honors_primary_checkout_legacy_marker` cover both forms. Specify migration before the first trim or sweep, how malformed ledger evidence and absent or parked parents are reported, and what a second `--apply` does when the parent already has a newer period. A retry must preserve both that newer value and the operator's recovery record.

7. **Set the admission and command results explicitly.** `commands/recurring.py::launch` exposes `--rerun` for an already-finished period. Once completion deletes the ticket, define the result of plain named launch versus `--rerun` with only the current watermark present. Specify exit codes for open-run skips, launch refusals and failures after the remaining jobs finish. For `--all`, a dirty but up-to-date clone can pass a fast-forward, so define which dirt warrants trying another clone. Preserve the explicit fetch refspec in `recurring_checkout.fetch_and_compare` and its non-Git behavior. Define identity for non-Git workspaces and relative local remotes. Re-read configuration and the owner gate after fast-forward if the new tip changes them.

### Recommendations

- Extend the bare-remote fixture in `tests/test_recurring_enter_exit.py` for publication and recovery. Include isolation of staged files, nested tickets, and unrelated parent-definition edits. `ticket_git._task_files` excludes nested tickets, while `delete_task.run_delete_task` recursively deletes a directory.
- Include the shipped `retro/done-ticket` skill, `recurring/body` workflow prose, and `trim-log/ticket.md` in the contract update. They independently instruct operators about period disposal, disposable checkouts and ledger retention. The shipped trim-log template also declares the newly obsolete `scope: repo`. Resolve the existing Open Questions at the owner gate so the implementation has one target.

## Implement: blocked on owner decisions (2026-12-04)

The ticket was advanced past review-design with no answer recorded for the
7 Open Questions or the evaluator's 7 must-resolve items. Several change the
product, not just the code (Q1 reverses a 2026-11-27 owner decision; item 3
decides whether cron can produce autofix work at all). So no code was
written. For each item, a proposed answer is below; "ok" accepts all.

**Evaluator items**

1. *Publication point.* The exit hook publishes the run's removal (done) or
   task files, plus its own log lines, as today. The runner owns the template
   state file and outcome lines: after the sweep or named launch, one final
   runner commit publishes, with the same temp-index/push code, every touched
   `coga/recurring/<name>/ticket.md` (after the `## Recurring` restore and the
   damage check) and every outcome line, skips included. Manual completion
   changes no template state that needs the runner. This drops "exit hook
   stages the template file".
2. *Blocked runs.* The runner calls the `coga block` code path
   (`append_blocker_text` + `mark_blocked`, actor `system:recurring`), not
   bare `mark_blocked`. If the job already left an open ask, the runner adds
   nothing. It never writes over `## Step exit failure`. A `canceled` run is
   an open run (skip + notify) until a human deletes it.
3. *Unattended autofix.* Make autofix fully deterministic, with no agent
   half. Its `ticket.py` writes a **draft** `coga/tasks/autofix/<slug>`
   ticket that names the failing template, period, reason and run path,
   commits it through the exit hook, and closes its step. Megalaunch or a
   human picks it up. This removes the TTY refusal / retry / lost-worklist
   problem entirely. It is the change from the spec's "agent opens a PR".
4. *Cursor.* Drop the log cursor. The failure record is the blocked run
   ticket itself (per the model). For each `blocked` run under
   `coga/tasks/recurring/`, and for each current template load error, autofix
   creates one ticket unless an open `autofix/` ticket already names that run
   path or template. It is idempotent with no `state_keys`, fingerprint, or
   trim interaction. Outcome lines stay as history only.
5. *Commit point.* Create the run (validate, copy, snapshot) first. On any
   failure, delete the partial directory. Write `## Recurring` last, under
   the parent-state lock, with read-modify-write inside the lock. A crash
   between the two leaves a run with no watermark: the next sweep sees an open
   run, so it skips and notifies, which is visible. Name the key
   `serviced_period:`, not `period:`, so `period_state.parse_keys` (which
   matches the first `key:` line anywhere) cannot collide with a job's own
   `period` cursor.
6. *Migration.* It skips done runs with `step_scripts.exit_failure`
   (legacy markers included) and lists them as pending handoffs. It never
   lowers a newer `serviced_period`, and a second `--apply` is a no-op. It
   reports malformed ledger lines and absent or parked parents. The upgrade
   note says to run it before the first sweep or trim.
7. *Command results.* A plain named launch of an already-serviced period
   prints "already serviced" and exits 0. `--rerun` creates a new run for the
   current period whatever the watermark says, but an open run still refuses
   it. An open-run skip, launch refusal or failure makes the sweep exit 2
   after the remaining jobs run. In `--all`, the next clone is tried only
   when preflight refuses. Uncommitted changes under `coga/` count as a
   refusal; other dirt does not. A non-Git workspace's identity is its
   resolved path. A relative local remote is resolved against the checkout.
   Config and the owner gate are reloaded after the fast-forward. The
   explicit fetch refspec is kept.

**Open Questions**: Q1 yes, superseded (learnings go to the template
blackboard). Q2 superseded by item 4. Q3 is moot once autofix writes no ok
line. Instead, autofix appends an outcome line only when it creates a
ticket, and its schedule is daily. Q4 delete `autofix-analyze` and its
alias. Q5 keep the migration. Q6 yes, normalized remote URL. Q7 yes.

**Size.** The diff is an 8-phase rewrite. Suggest landing it as stacked PRs
(state+scan+lifecycle / exit+outcomes / checkout+--all / clone removal /
autofix / migration+docs) from this one ticket.

---

## Blockers

- [ ] [2026-12-04 12:52] [agent:claude] id=20261204T125205 Implementation needs owner answers before code: the 7 Open Questions and 7 evaluator must-resolve items were not answered at review-design. Proposed answers are on the blackboard under '## Implement: blocked on owner decisions'. Key changes from the spec: autofix becomes fully deterministic (draft ticket per blocked run, no agent/cursor), runner (not exit hook) publishes template state + outcome lines, watermark key renamed serviced_period. Reply 'ok' to accept all, or amend per item.
