---
name: coga-dev/codebase
description: Overview of the Coga source tree and contribution rules, with links to the testing, packaging, extension, and editing-gotcha topics; read before editing Coga's own code.
---

# Coga codebase

The repo separates implementation from the OS it operates:

- **`src/coga/`**: the kernel package and CLI.
- **`src/coga_edge/`**: edge job implementations shipped in the same wheel;
  placement is owned by [coga-dev/microkernel](../microkernel/SKILL.md).
- **`coga/`** plus the configured contexts root (`docs/contexts/` in this
  repo): the Coga OS this repo operates on. Layout is owned by
  [coga/context-layout](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md).

## Source map

- `src/coga_edge/phone_home.py`: the default telemetry implementation behind
  the repo shim; [phone-home ticket](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/phone-home/ticket.md) owns its contract.
- `src/coga_edge/validate_drift.py`, `src/coga_edge/cleanup_orphan_markers.py`:
  Dream's Phase 1 and Phase 5 workers, run by the packaged
  [Dream ticket](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/dream/ticket.md) as `python -m coga_edge.<worker>`
  through `runner.run_entry` (they never bump); their
  `bootstrap/dream/tasks/*` skills own the contracts.
- `src/coga_edge/blackboard_size.py`: the weekly oversized-blackboard report
  behind the `blackboard-size` shim; its [template](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blackboard-size/ticket.md) owns the contract.
- `src/coga_edge/blocker_reminders.py` and `src/coga_edge/skill_update.py`:
  the recurring blocker-reminders and skill-update jobs. Their packaged
  `ticket.py` shims call `main`, which runs `runner.run_entry`. The packaged
  [blocker-reminders](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/blocker-reminders/ticket.md)
  and [skill-update](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/skill-update/ticket.md)
  tickets own their contracts. `skill_update` reaches the updater only
  through `coga skill update --all --json [--pr]`.

- `src/coga/resources/templates/coga/bootstrap/skill-manage/`: the `coga skill`
  and `coga skill-status` command ticket. `ticket.py` routes argv (the
  read-only alias adds `--read-status`); `skill_manager.py` installs, updates
  and reports (`gh_skill_repo` decides GitHub-backed membership,
  `classify_gh_update_output` maps `gh` output to outcomes; a legacy digest
  that includes machine-local directories may still prove a tree unchanged,
  and status reuses update's comparisons without writing);
  `skill_update_pr.py` runs the `--pr` flow. The siblings import each other by
  bare name; nothing in `coga` or `coga_edge` imports them. `paths.skills_root`
  and `bundled_skills_root` stay in core for `validate`.

- `src/coga_edge/slack.py`: the `coga slack` FYI behind the
  `bootstrap/slack` shim; stateless completion is `commands/mark.py`
  `_finish_stateless_command`.

- `src/coga_edge/authoring.py`: guided interview and local validation behind
  the `bootstrap/ticket` shim. `coga.authoring.resolve_authoring_agent` also
  serves megalaunch, and `coga.create.create_draft` also serves `coga create`.

- `src/coga/commands/`: one Typer entrypoint per command. Thin entrypoints
  with no business logic are the target; `init.py` still carries substantial
  logic. Launch's command adapter calls shared `coga.launch`. `update.py` (init's
  template-copy helpers) and `common.py` are shared helpers, not commands.
- `config.py` (shared/local TOML, fixed schema; ticket secret refs in
  `parse_inline_secrets`, `select_launch_secrets`, `build_launch_env`,
  `scrub_op_auth_env`), `compose.py` (prompt layers),
  `tasks.py` / `taskfile.py` / `blackboard.py` (ticket IO),
  `workflow.py` / `bump.py` / `step_gate.py` / `mark.py` (steps, gates,
  status), `validate.py` (`coga validate`).
  `config.load_config` rejects unknown keys through `_reject_unknown_keys`,
  `_reject_unknown_sections` and the per-table parsers; removed or misplaced
  keys get tailored errors first. Adding a config key means adding it to its
  table's allowlist and the [coga/configuration](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md)
  table in the same change. Only `_resolve_secret_value` runs `env:`
  indirection, for the two Slack webhook keys.
- The Git workflow scripts live in the packaged `git/ticket-enter`,
  `git/ticket-exit`, `git/push-and-open-pr` and `code/merge-pr` skills
  (`git/open-branch` remains for older snapshots). The step scripts share
  helpers in `coga_edge/ticket_git.py`; the PR and merge scripts share
  `coga_edge/git_workflow.py`. `coga_edge/migrate_step_scripts.py` rewrites
  the older Git workflow snapshots documented in
  [coga/git](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md).
  `coga_edge/migrate_in_progress.py` applies the status migration from
  [coga/lifecycle](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md).
- `runner.py`: the fixed `coga run` registry; recipes live in focused modules
  such as `delete_task.py`.
  It also owns the shared `## Recipe Failure` floor (`run_reported`, with an
  optional root resolver) and the edge entry sequence `run_entry`
  (report, then bump).
- `oscompat.py` provides owned process trees for recurring and the Windows
  supervisor. Its interactive mode runs `_nt_session_wrapper.py`.
  `system_tmpdir()` is where Coga's own temp files go inside a launch.
- `run_state.py` owns the per-checkout work area, the per-launch scratch
  scope, the orphan sweep, and reporting for retired state. Launch,
  megalaunch, recurring clone, and validate consume it
  ([coga/launch](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md#run-state)).
- `launch.py` owns launch readiness and supervision. `launch_script.py`
  resolves workflow scripts and ticket scripts. `task_env.py` exports
  (`COGA_TASK_*`), `repl_supervisor.py` with its native Windows backend
  and command planner `repl_supervisor_nt.py` (imported only on Windows by
  the shared entry),
  `coga_edge/megalaunch.py` (editable queue policy) plus `service_order.py` (drain), `session_limits.py` (shared liveness parsing), `process_relay.py`
  (foreground command/relay waits), `recurring_runner.py`, `recurring_autofix.py`,
  `recurring_clone.py`. `recurring.py` also owns the effective recurring
  catalog (`iter_template_sources`, `resolve_template_source`, `jobs.toml`
  selection); `recurring_state.py` classifies parent directories and owns
  state-only carriers (`parent_state_path`, `ensure_parent_state`), so
  definition lookup and repo-local state writes stay separate. Definition
  resolution for other refs (`resolve_skill_path`, `local_definition_entry`)
  is in `paths.py`. Task-to-template promotion lives in the packaged
  `bootstrap/recurring-promote` command ticket.
- `dependencies.py` (supporting-tool install manifest, supported agent CLI
  scan order, and the shared missing-agent requirement).
- `notification/`,
  `text.py` (shared ANSI stripper), `reminders.py` (sweep harness for
  downstream scripts).
- `resources/`: prompt resources and the packaged Coga OS under
  `resources/templates/coga/`; see [coga-dev/packaging](../packaging/SKILL.md).
- `tests/` (`tests/test_*.py`, named after the command or module) and
  `tests/fixtures/seeded-repo/coga/`, the seeded end-to-end fixture.

Module-level seams a new caller must respect (operator resolution, the
`prepare_active` / `mark_active` split, blackboard writers, create guards) are
in [coga-dev/codebase/gotchas](gotchas/SKILL.md).

## Contribution rules

- **Microkernel.** Core holds only shared infra with two or more real
  consumers or a reviewed co-versioned command contract. The rule and its
  exceptions are owned by [coga-dev/microkernel](../microkernel/SKILL.md).
- **Style.** Python 3.11+, 4-space indentation,
  `from __future__ import annotations`, explicit type hints, `snake_case`
  modules and functions, `PascalCase` dataclasses and exceptions, standard
  library first, small command handlers. Keep projects, skills, contexts,
  workflows, and tasks distinct.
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
  ([coga-dev/testing](../testing/SKILL.md)).
- **Legibility.** Changes that hide state, move logic into opaque services,
  or blur the correction loop are usually wrong
  ([coga/architecture](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md)).

## Related topics

- [coga-dev/testing](../testing/SKILL.md): running the suite, environment
  pitfalls, verification tiers (no hosted CI), receipts.
- [coga-dev/packaging](../packaging/SKILL.md): package owners, state exceptions, wheel.
- [coga/releasing](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/skills/coga/releasing/SKILL.md): PyPI release and install gate.
- [coga/skill-management](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/skill-management/SKILL.md): skill shapes and
  `coga skill`.
- [coga/git](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md): code-ticket checkouts and
  the `## Dev` linkage.
