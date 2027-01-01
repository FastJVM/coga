---
name: coga-dev/codebase
description: Overview of the Coga source tree and contribution rules, with links to the testing, packaging, extension, and editing-gotcha topics; read before editing Coga's own code.
---

# Coga codebase

The repo separates implementation from the OS it operates:

- **`src/coga/`**: the kernel package and CLI.
- **`src/coga/resources/templates/coga/`**: packaged definitions, including
  edge code beside its owning ticket or workflow script; placement is owned by
  [coga-dev/microkernel](../microkernel/SKILL.md).
- **`coga/`** plus the configured contexts root (`docs/contexts/` in this
  repo): the Coga OS this repo operates on. Layout is owned by
  [coga/context-layout](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md).

## Source map

Packaged edge code (paths under `src/coga/resources/templates/coga/`):

- `recurring/dream/{validate-drift,cleanup-orphan-markers}/run.py`:
  Dream's Phase 1 and Phase 5 workers, run by the packaged
  [Dream ticket](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/dream/ticket.md) through
  `runner.run_entry` (they never bump); the `README.md` beside each owns
  its contract.
- `recurring/autofix/{ticket,draft}.py`: the daily log scan that writes the
  worklist, and the helper its agent half runs to file each draft; the
  [`coga/recurring/autofix`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/autofix/SKILL.md)
  topic owns the contract.
- `recurring/blackboard-size/ticket.py`: the weekly oversized-blackboard
  report; its [template](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blackboard-size/ticket.md) owns the contract.
- `recurring/blocker-reminders/ticket.py` implements the scheduled reminder
  report. The [blocker-reminders](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.md)
  template owns the schedule and report contract.
- `recurring/blocker-checks/ticket.py` answers exact done-dependency asks and
  writes the agent's worklist; `resolve.py` beside it is the job's only
  writer (identity from the run, byte-splice release). The
  [blocker-checks](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blocker-checks/ticket.md)
  template owns the decision rules.
- `bootstrap/slack/ticket.py`: the `coga slack` FYI; stateless completion is
  `commands/mark.py` `_finish_stateless_command`.
- `bootstrap/ticket/ticket.py`: guided interview and local validation.
  `coga.authoring.resolve_authoring_agent` also serves megalaunch, and
  `coga.create.create_stub` also serves `coga create`.
- `bootstrap/megalaunch/ticket.py`: the editable queue policy.

- `src/coga/commands/`: one Typer entrypoint per command. Thin entrypoints
  with no business logic are the target; `init.py` still carries substantial
  logic. Launch's command adapter calls shared `coga.launch`. `update.py` (init's
  template-copy helpers) and `common.py` are shared helpers, not commands.
- `config.py` (shared/local TOML, fixed schema; ticket secret refs in
  `parse_inline_secrets`, `select_launch_secrets`, `build_launch_env`,
  `scrub_op_auth_env`), `compose.py` (prompt layers),
  `tasks.py` / `taskfile.py` / `blackboard.py` (ticket IO; every ticket is
  `<slug>/ticket.md`, and `tasks.loose_ticket_paths` is the one classifier
  of retired file-form tickets, shared by `list_tasks`, `git/ticket-enter`
  and the packaged `bootstrap/migrate` command ticket),
  `workflow.py` / `bump.py` / `step_gate.py` / `mark.py` (steps, gates,
  status; `mark.py` keeps only the blocked/done/canceled writers),
  `lifecycle.py` (status sets; `REMOVED_STATUS_MIGRATIONS` gives the fix
  for a leftover `draft` / `paused`), `readiness.py` (launch readiness and
  preparation: `check_launchable`, `unlaunchable_reason`, `prepare_launch`,
  `prepared_copy`, `refusal_message`, `LAUNCH_PREP_ERRORS`; shared by launch,
  the recurring runner, bump and megalaunch), `validate.py`
  (`coga validate`). `taskfile.section_text` is the one `## Description`
  reader validate, compose and readiness share.
  `config.load_config` rejects unknown keys through `_reject_unknown_keys`,
  `_reject_unknown_sections` and the per-table parsers; removed or misplaced
  keys get tailored errors first (for example the removed
  `default_status`). Adding a config key means adding it to its
  table's allowlist and the [coga/configuration](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md)
  table in the same change. Only `_resolve_secret_value` runs `env:`
  indirection, for the two Slack webhook keys.
- The Git workflow scripts live under `bootstrap/workflows/_scripts/`:
  `git/ticket-enter`, `git/ticket-exit`, `git/push-and-open-pr` and
  `code/merge-pr` (`git/open-branch` remains for older snapshots). They
  import shared helpers from `bootstrap/workflows/_scripts/git/_lib/`
  (`ticket_git.py`, `git_workflow.py`, and `publish_base.py`, which
  `git/session-exit` also imports), found
  with `paths.script_library("git/_lib")`. `_lib` has no `run.py` and is
  not a step script ref. The temporary `bootstrap/migrate-step-scripts` command
  ticket rewrites the older Git workflow snapshots documented in
  [coga/git/step-scripts](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md#recurring-step-scripts);
  `bootstrap/migrate-in-progress` and `bootstrap/migrate-removed-statuses`
  (`draft`, `paused`) apply the status migrations from
  [coga/lifecycle](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md),
  and `bootstrap/migrate-recurring-state` the recurring state migration from
  [coga/recurring](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md).
  Their relative `--path` operands resolve through
  `task_env.invocation_path`.
  The session-end publisher lives beside its caller in `git/session-exit/session_publish.py`.
  `sync_checkout.py` there holds what `coga sync` from a shell adds.
  The packaged `bootstrap/migrate` command ticket (`ticket.py`, an ordered
  list of plan/apply steps) converts file-form tickets to directories.
- `runner.py`: the fixed `coga run` registry; recipes live in focused modules
  such as `delete_task.py`.
  It also owns the shared `## Recipe Failure` floor (`run_reported`, with an
  optional root resolver) and the edge entry sequence `run_entry`
  (report, then bump).
- `inbound_refs.py` finds live links to a task before `coga delete` or the
  retire `ticket.py` removes it (Git-free walk).
- `oscompat.py` provides owned process trees for recurring and the Windows
  supervisor. Its interactive mode runs `_nt_session_wrapper.py`.
  `system_tmpdir()` is where Coga's own temp files go inside a launch.
- `run_state.py` owns the per-checkout work area, the per-launch scratch
  scope, the orphan sweep, and reporting for retired state. Launch,
  megalaunch, the recurring worktree, and validate consume it
  ([coga/launch](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md#run-state)).
- `session.py` owns the session id (`COGA_SESSION_ID`, `COGA_SESSION_ROOT`;
  one session log per outermost `coga` process) and runs the `[session]
  exit` script after dispatch (`cli._run_with_session`, megalaunch per item,
  `coga sync` with no argument). It is Git-free. It also records whether this
  process owns the session (`owns_session`) and lets the format bridge skip
  the exit (`suppress_session_exit`).
- `format_bridge.py` is temporary (simplify/13; simplify/9 deletes it after
  2027-01-31). It holds the one admission check that ordinary launch, named
  recurring launch and the sweep share. It detects stale workflows,
  live tickets with a removed status (`in_progress`, `draft`, `paused`) and
  unmigrated ledgers, runs the three packaged migration workers
  (`migrate-in-progress`, `migrate-removed-statuses`,
  `migrate-recurring-state`), and hands Git to the packaged `git/migration-publish`
  script ([coga/git/format-migration](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/format-migration/SKILL.md)).
- `migration_files.py` records the three format workers’ file changes in
  invocation scratch for verified publication and byte-preserving rollback.
- `launch.py` owns the shared step loop (`run_ticket`), one agent session
  (`spawn_agent_session`) and the single preparation writer
  (`commit_launch_preparation`). `launch_script.py`
  resolves workflow scripts and ticket scripts and runs step scripts
  (`run_hook_script`). `task_env.py` owns the names of
  every variable that identifies a Coga session, their two clearing helpers
  (`clear_launch_env`, `clear_task_env`) and the `COGA_TASK_*` exports,
  `repl_supervisor.py` with its native Windows backend
  and command planner `repl_supervisor_nt.py` (imported only on Windows by
  the shared entry),
  `service_order.py` (drain), `session_limits.py` (shared liveness parsing), `process_relay.py`
  (`run_foreground_child`, the one runner for scripts and foreground
  commands), `recurring_runner.py`,
  `recurring_checkout.py` (shared base-branch checks, the temporary
  recurring worktree with its final push, and repository identity).
  `recurring.py` also owns the effective recurring
  catalog (`iter_template_sources`, `resolve_template_source`, `jobs.toml`
  selection); `recurring_state.py` classifies parent directories and owns
  state-only carriers (`parent_state_path`, `ensure_parent_state`), so
  definition lookup and repo-local state writes stay separate. A package-backed period copies the installed `ticket.py` when it is
  created (`recurring._create_at_slug`). Definition
  resolution for other refs (`resolve_context_path`, `local_definition_entry`,
  and whole-directory `resolve_script_library` / `script_library` for
  `workflows/_scripts/<ref>/`) is in `paths.py`;
  `launch_script.resolve_step_script` uses `resolve_script_library`.
- `dependencies.py` (supporting-tool install manifest, supported agent CLI
  scan order, and the shared missing-agent requirement). Each `AGENT_CLIS`
  record needs a matching packaged `[agents.*]` table;
  `tests/test_dependencies.py` enforces the parity.
- `notification/`,
  `text.py` (shared ANSI stripper), `reminders.py` (sweep harness for
  downstream scripts).
- `resources/`: prompt resources and the packaged Coga OS under
  `resources/templates/coga/`; see [coga-dev/packaging](../packaging/SKILL.md).
- `tests/` (`tests/test_*.py`, named after the command or module) and
  `tests/fixtures/seeded-repo/coga/`, the seeded end-to-end fixture.

Module-level seams a new caller must respect (operator resolution, the
`readiness.prepare_launch` / launch-write split, blackboard writers, create guards) are
in [coga-dev/codebase/gotchas](gotchas/SKILL.md).

## Contribution rules

- **Microkernel.** Core holds only shared infra with two or more real
  consumers or a reviewed co-versioned command contract. The rule and its
  exceptions are owned by [coga-dev/microkernel](../microkernel/SKILL.md).
- **Style.** Python 3.11+, 4-space indentation,
  `from __future__ import annotations`, explicit type hints, `snake_case`
  modules and functions, `PascalCase` dataclasses and exceptions, standard
  library first, small command handlers. Keep projects, contexts, workflows,
  and tasks distinct.
- **Fixtures.** Changes to prompt composition, workflow freezing, config
  loading, or task creation update `tests/fixtures/seeded-repo/` or related fixtures.
- **Docs travel with behavior.** A behavior change updates its owning topic in
  the same PR. One owner per fact; see
  [coga/knowledge](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/knowledge/SKILL.md).
- **One owner per shipped definition.** Edit the package copy under
  `src/coga/resources/`; never add a live counterpart. A local copy of a
  shipped ref is a reviewed override, and only physical scaffolds are
  compared byte-for-byte; see [coga-dev/packaging](../packaging/SKILL.md).
- **Commits and PRs.** Short factual subjects; a ticket prefix only when a
  ticket exists. A PR explains the behavior change, names fixture and doc
  touchpoints, and lists the exact verification commands and counts
  ([coga-dev/testing/verification](../testing/verification/SKILL.md)).
- **Legibility.** Changes that hide state, move logic into opaque services,
  or blur the correction loop are usually wrong
  ([coga/architecture](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md)).

## Related topics

- [coga-dev/testing](../testing/SKILL.md): running the suite and
  test-writing rules; its children own environment pitfalls, verification
  tiers (no hosted CI), receipts and known suite failures.
- [coga-dev/packaging](../packaging/SKILL.md): package owners, state exceptions, wheel.
- [coga-dev/releasing](../releasing/SKILL.md): PyPI release and install gate.
- [coga/context-layout](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md): context and workflow-script resolution.
- [coga/git](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md): code-ticket checkouts and
  the `## Dev` linkage.
