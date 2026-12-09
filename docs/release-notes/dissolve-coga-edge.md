# Dissolve `coga_edge` release notes

The wheel no longer ships the `coga_edge` package. Each module now lives
beside the ticket or skill that runs it, as that file's full implementation.
Code in Coga now has two homes: beside its owner, or in the microkernel
(`src/coga/`).

| Old module | New home (under `coga/resources/templates/coga/`) |
| --- | --- |
| `authoring` | `bootstrap/ticket/ticket.py` |
| `megalaunch` | `bootstrap/megalaunch/ticket.py` |
| `slack` | `bootstrap/slack/ticket.py` |
| `trim_log` | `recurring/trim-log/ticket.py` |
| `blocker_reminders` | `recurring/blocker-reminders/ticket.py` |
| `blackboard_size` | `recurring/blackboard-size/ticket.py` |
| `validate_drift` | `bootstrap/skills/bootstrap/dream/tasks/validate-drift/run.py` |
| `cleanup_orphan_markers` | `bootstrap/skills/bootstrap/dream/tasks/cleanup-orphan-markers/run.py` |
| `ticket_git`, `git_workflow`, `recurring_publication` | `bootstrap/skills/git/_lib/` |
| `migrate_step_scripts` | `bootstrap/migrate-step-scripts/` |
| `migrate_in_progress` | `bootstrap/migrate-in-progress/` |
| `migrate_recurring_state` | `bootstrap/migrate-recurring-state/` |
| `phone_home` | removed |

- **phone-home is removed.** Coga sends no telemetry. The `recurring/phone-home`
  job, its workflow and the movement cursor are gone. `[telemetry]` in
  `coga.toml` or `coga.local.toml` is still accepted so existing configs load,
  but nothing reads it. Remove `phone-home = true` from `recurring/jobs.toml`
  (`coga validate` reports it as `bad-recurring-template`) and delete the
  `recurring/phone-home/` carrier.
- **trim-log** keeps only age-based retention: it no longer holds back
  movement unread by phone-home. Adopt it with the packaged script:
  `"$COGA_PY" "$("$COGA_PY" -c 'from coga.paths import packaged_template_path as p; print(p("recurring", "trim-log", "ticket.py"))')" --install`.
- **Migrations are command tickets.** Replace
  `python -m coga_edge.migrate_step_scripts`, `…migrate_in_progress` and
  `…migrate_recurring_state` with `coga launch bootstrap/migrate-step-scripts`,
  `coga launch bootstrap/migrate-in-progress` and
  `coga launch bootstrap/migrate-recurring-state`, passing options after
  `--`. They need a configured user, resolve a relative `--path` or `--all`
  against the directory you ran the command from, and refuse `--apply` under
  `--read-only`. They are temporary and will be removed once every repo has
  run them.
- **Dream Phases 1 and 5** run each worker skill's `run.py`, resolved
  local-first through `coga.paths.script_skill_library`, instead of
  `python -m coga_edge.<worker>`.
- **Git step scripts** load their helpers from the `git/_lib` skill library,
  resolved local-first as a whole directory. `git/_lib` has no `SKILL.md` and
  is not a skill ref.
- **blocker-reminders by hand** is `python <its ticket.py> --manual`, which
  never bumps.
- **Breaking.** Every `python -m coga_edge.*` spelling and every local shim
  that imports `coga_edge` now fails with `ModuleNotFoundError`. That covers
  stock shims in a full local recurring definition, outstanding period
  copies, and local `bootstrap/*/ticket.py` or `skills/{git,code}/**/run.py`
  overrides. A local full script no longer follows wheel updates: it freezes
  its implementation until its owner reconciles it. Follow
  [Dissolving `coga_edge`](../../src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/edge-code-upgrades.md#dissolving-coga_edge)
  to replace stock shims and list edited ones for manual porting.

Recurring periods copy the installed packaged `ticket.py` when they are
created, so after an upgrade the next period runs the new code. A period that
already exists keeps its frozen copy.
