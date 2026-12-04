---
name: coga-dev/microkernel
description: "Coga core placement: the microkernel rule, open command placement decisions, and moving built-ins to the edge."
---

# Coga microkernel boundary

The [microkernel objectives](objectives/SKILL.md) own the target architecture:
behavior carried by editable tickets, a small generic command surface, and a
program more contributors can understand. The rules below describe the current
boundary; the objectives guide review of its future shape.

## The microkernel rule

Code earns a permanent home in `src/coga/` in two ways. Existing command
heads awaiting that decision are recorded under “Open command placements” below.

1. **Shared infra with at least two real consumers**: compose, config,
   task/ticket IO, the launch machinery, shared parsers and gates (for example
   the `## Dev` parsers and `gh` helpers in `autoclose.py`).
2. **A reviewed, co-versioned command contract**: a function in the fixed
   `runner.RECIPES` registry, or a command whose contract names the
   package-private invariant or atomic transaction that an edge implementation
   using stable CLI and filesystem interfaces could not preserve. Python logic,
   operands, validation, or already living in `src/coga/` rule out alias sugar
   but do not by themselves prove a core home.

Everything else stays at the edge. A single-consumer helper lives beside the
ticket or skill that uses it, or in the wheel-distributed `src/coga_edge/`
package, and imports only appropriate shared core infra. Edge shipping does
not confer kernel status. Production `src/coga/` never imports or path-loads
`coga_edge` or ticket/skill implementations; repo shims choose their imports,
and packaged instructions name the module they run (Dream's Phase 1/5
`python -m coga_edge.<worker>`).
Distribution, upgrades and overrides are owned by
[coga/edge-code](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/SKILL.md). Skills are invocation contracts and
never executable launch plugins.

- **Count callers of one symbol, not copies of one body.** Three
  byte-identical private `append_report` helpers (`skill_update.py` and
  Dream's two workers, now `coga_edge.validate_drift` and
  `coga_edge.cleanup_orphan_markers`) were three single-consumer copies; all
  three edge modules, `coga_edge.skill_update` included, now call
  `blackboard.append_blackboard_report` directly. A helper earns a shared home
  only when the change that adds it migrates the existing duplicates onto it in
  the same PR.
- **The consumer test can keep a symbol in core.** When an implementation
  moves to the edge, any helper it shares with another core consumer stays.

## Open command placements

The following command heads have no `runner.RECIPES` entry or
ratified command-specific co-versioning proof. Their existing package
residence is provisional; registration as a built-in, Python logic, side
effects, or calling shared infrastructure does not settle their placement.

| Command surface | Open decision | Cleanup ticket |
| --- | --- | --- |
| `owner` | Placement of the ticket-owner reassignment head (a `mark`-shaped local write of `owner:`) | `15-lifecycle-verbs-to-ticket-operations` |

These tickets live under `coga/tasks/v1/microkernel/`; the owner's
2026-11-12 decision in [current direction](../current-direction/SKILL.md)
pulled this cleanup back into v1. Emptying this table is a v1 gate.
Commands stay where they are until a reviewed change settles their placement,
and the tickets retain the target
kernel boundary below rather than replacing it. Shared helpers and launch-time
trust hooks retain their own kernel justification independently of the
user-facing heads that call them.

The `owner` command reads the local ticket, validates the proposed owner
and writes the change atomically. Its placement remains open.

## Settled skill management placement

Owner direction (2026-12-02, `14-move-skill-management-to-command-tickets`):
"everything in a ticket (and libs in the core)". The whole `coga skill`
procedure (writers, reader and the `--pr` flow) lives in the stateless
command ticket `bootstrap/skill-manage/` (`ticket.py`, `skill_manager.py`,
`skill_update_pr.py`), fronted by the default aliases `skill` and
`skill-status`. The read-only alias passes a hidden `--read-status` operand
because the child cannot see its dispatch policy; with it present the script
refuses writer operands. No `coga` or `coga_edge` module imports the ticket's
modules. Core keeps only `paths.skills_root` and `bundled_skills_root`,
shared by `validate` and the ticket. The weekly `coga_edge.skill_update` job
calls the public `coga skill update --all --json [--pr]`, so a repo fork of
the directory governs it too. `skill` is a retired built-in: an alias
targeting it names `launch bootstrap/skill-manage --`.

## Settled read/report placements

Show, status, usage and recurring-list own their parsers and presentation in
packaged `bootstrap/<name>/ticket.py`, resolved local-first. Core never imports
these reports. `views.last_updated_map` (status and megalaunch) and
`views.operator_cell` (show and status) remain shared APIs. Usage record readers
and rollups remain shared with the weekly usage report; recurring catalog
selection remains shared with status and scheduling.

Validation stays in core: its public CLI and Dream's edge
`coga_edge.validate_drift` worker consume the fix-capable module entry and
JSON serialization. Both parsers call one core execution/rendering contract.
Safe local fixes write atomically.

The fixed `recurring list` adapter is a settled co-versioned exception: its
forwarding agrees with launch's private read-only boundary while retaining the
two-word spelling without nested aliases or another executor. Its ticket owns
all catalog presentation. Launch's prompt-report diagnostic also stays: it
reports launch-selected composition/provenance, refuses script targets and
refreshes the ignored skill view. The write-free compose API remains separate.
These decisions do not claim that diagnostic rendering has two consumers.

Running `show`, `status`, `usage` and `recurring list` as script tickets adds
a second interpreter startup per call. The owner accepted that cost in
exchange for editable reports and set no latency target. Paired medians at
migration (Linux, Python 3.12, one fixture) were about +0.16 s per command
under light load; under full-suite load `show` went 0.36→0.53 s and `status`
0.28→0.49 s. Do not move these reports back in-process for speed without
reopening that decision; to cut the overhead, trim the scripts' import cost
first.

## Settled orchestration boundary

Megalaunch is an editable bootstrap script and complete `coga_edge.megalaunch`
module, reached through direct launch aliases. Core never imports its policy.
The queue uses the shared step-script resolver and agent executor. It owns
selection, ordering, budgets and stop classification. `session_limits` shares
environment and config parsing between recurring and megalaunch.

Guided authoring lives at the edge in `coga_edge.authoring`, behind
`bootstrap/ticket/ticket.py`. Megalaunch invokes that same command ticket in
a child process. Core shares the interviewer precedence in
`authoring.resolve_authoring_agent` and the raw draft path in
`create.create_draft`.

Slack is settled by separating completion from notification (owner decision,
2026-11-17, `move-slack-fyis-to-a-command-ticket`). The former head joined
notification delivery, audit append and bootstrap-session completion, and
script isolation clears the supervisor identity a completion needs. Stateless
command completion is therefore a lifecycle case of `mark done` on a
`bootstrap/<name>` ref, run in the agent's own supervised process and gated on
its audit line reaching control. `coga slack` is a pure FYI: the
`bootstrap/slack` script ticket over `coga_edge.slack`, forkable like
megalaunch and never terminal. No parent callback, new transport or completion
credential was added; the cost is that the roll-up FYI and completion are two
commands rather than one atomic one.

## Retained support commands

Owner-reviewed boundary (2026-11-16): retain `secret get` and `uninstall`
as co-versioned built-ins. Neither uses a bootstrap override or a second
recovery launcher.

- **Secret inspection.** `commands.secret.get` calls
  `config.select_launch_secrets` in the CLI parent, where `op read` inherits
  the operator's authentication. `config.build_launch_env` scrubs that auth
  from task children. Moving the query to `ticket.py` would break the
  service-account verification in [coga/secrets](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/secrets/SKILL.md),
  or silently use a broader personal login. Preserving it there would require
  a new privileged child policy or argv-aware acquisition in the executor.
  The retained contract couples parent-side resolution to launch's private
  environment policy and keeps the value out of composition and publication.
  This gives up repo-local customization of this head. Reopen only with a
  reviewed execution policy that preserves operator authentication without
  widening ordinary task access; read-only execution alone is insufficient.
- **Removal recovery.** `cli.main` admits `uninstall` despite malformed
  shared/local config and dispatches before alias validation. It returns
  without publication, checkout refresh or audit after roots are deleted.
  An alias cannot preserve this spelling and admission boundary: it runs
  after config and alias validation. Early dispatch into `coga_edge` would
  invert the dependency rule. A separate recovery loader adds config bypass
  and teardown machinery for one procedure without an identified saving.
  `commands.uninstall` owns its installer detection, package name and managed
  gitignore removal; marker constants remain shared with init's writer in
  `commands.update`, and the guide template remains shared with init.

The owner restored [`coga sync`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md#manual-publish-coga-sync)
on 2026-11-25. The command uses the same isolated exit-script runner as a
step transition. A retry must reach that runner while the exit-failure
record blocks ordinary launch. The kernel clears its recovery gate after
the runner succeeds. An alias through `coga launch` cannot provide that
admission path through the stable CLI, and an edge command would have to
manage the kernel's recovery record and reproduce the hook environment.
The workflow's exit script owns publication.

Launch-adjacent checks retain independent core justifications:
`launch._preflight_push_auth` is used by launch and recurring admission;
`github_preflight.check_git_auth` also serves the shared preflight and
megalaunch. Keep authentication enforced before the relevant startup writes,
not deferred to a later failing subprocess. `agent_skills.refresh_agent_skill_view`
is shared by init and ordinary launch. No installed/source skew diagnostic
exists in launch or validate; documentation must not promise one. No readiness
check moves into agent instructions as part of this classification.

## The `ticket.py` script phase

The user contract is [coga/script-tickets](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md).
Owner-accepted design (2026-08-18, PR #700); do not re-argue it without
engaging these reasons:

- **Agent work is deduced from completion, not declared.** Whether the agent
  half runs depends only on whether the script completed its own step, never
  on a static signal such as "the step declares skills". A forgotten
  completion fails toward running the agent (visible, costs tokens, skips
  nothing), never toward silently skipping it. For the same reason launch
  never advances a step on the script's behalf.
- **`ticket.py`, not `run.py`.** A task directory also holds attachments, and
  a `run.py` repro script is a likely accidental trigger; nobody attaches a
  `ticket.py` by accident. The executable bit is ignored because `ls`, GitHub
  and zips do not show or keep it.
- **A stat, not a plugin host.** PR #670's objection ("no plugin host, no
  recursive discovery") does not apply: this is one `stat()` at one fixed path
  inside the target's own directory, affecting only that target, with no scan
  or registry, and core subprocesses the file rather than importing it.
- **Trust caveat, recorded rather than hidden.** A `ticket.py` is a
  git-tracked file reviewed in the PR that adds it, but it runs arbitrary code
  at launch. In a repo where `coga/tasks/**` is granted or reviewed more
  loosely than `src/coga/**`, adding it widens who can cause code to execute
  during launch. Coga's own trust model treats both as "anyone who can write
  this repo", so its threat model does not move; a team that splits those
  permissions should know it.

Source map: `launch_script.script_entry_point` is the classifier;
`run_script_phase` runs one phase (secrets via `build_launch_env`) and
`run_script_chain` chains phases with agent steps. Exit 75 is
`git.RETRY_WITHOUT_SWEEP_EXIT_CODE`. Attribution reads
`task_env.is_script_task`; `task_env.TASK_ENV_KEYS` is the namespace,
cleared by `apply_task_env` and set by `build_task_env`.

## Migrating a built-in to the edge

A stateless verb outside the launch closure and recipe table, with no
co-versioning proof, moves without changing semantics: keep shared parsers,
preflights, and declarative gates (such as `requires: pr` in `bump`) in core
when they have other consumers; keep tests pointed at the moved code with the
same failure behavior; expose the bootstrap target and add an alias only for a
stable spelling; never create a task per invocation.

## The kernel tier and its edges

The kernel is launch/compose and what launch calls mid-flight (`mark`, `bump`,
secret injection, notify dispatch), what must exist before any launch
(`create`, fresh `init`), the `block`/`unblock` state transitions, the fixed
`runner.RECIPES`, thin heads over a fixed recipe (`delete` over `delete-task`,
bare `recurring` over `recurring-scan`), and proven co-versioned commands.
[coga/extension-model](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/extension-model/SKILL.md) owns the tiers a
repo chooses from.

- **No inversion.** Moving logic out of the kernel moves the substance
  unchanged: deterministic Python stays Python (a recipe or `ticket.py`),
  never agent judgment.
- **Git workflow scripts.** Branch creation and PR operations live beside
  their packaged workflow skills and read the ticket's Git record. Step
  scripts follow the same rule: a frozen `enter:` / `exit:` names a skill,
  and `coga.step_scripts` only runs its `run.py` through
  `launch_script.run_launch_hook`. Every Git command lives in
  `git/ticket-enter/run.py` and `git/ticket-exit/run.py`, with shared helpers
  in `coga_edge.ticket_git` and branch naming in `coga_edge.git_workflow`. A
  different Git policy is a different pair of skills, not kernel Git logic.
- **Skill provenance at use is unbuilt.** Compose does not verify loaded
  skills against a provenance digest; that launch-time trust hook would be
  kernel when built.
- **Keep the bad-alias escape hatch.** `aliases.validate_aliases` failing
  makes `cli.main` exit 2 before ordinary commands. `uninstall` dispatches
  before alias validation runs; `init` and the `recurring --all` parent catch
  the error, warn, and fall back to `aliases.DEFAULT_ALIASES`. Keep both seams
  when tightening validation.

## Edge packaging invariants

`src/coga_edge/` ships in the same wheel as `src/coga/`. Edge modules may
import shared `coga` infrastructure; core never imports edge implementations.
`coga_edge/__init__.py` has no eager job imports or side effects. Phone-home's
module imports only stdlib and shared `coga.*`, never relative or sibling
edge modules, and carries both normal and private `--worker` dispatch behind
`__main__`; its worker executes that same file, including when copied to a
local fork. Preserve these constraints when refactoring it.

The recurring blocker-reminders and skill-update jobs
(`coga_edge.blocker_reminders`, `coga_edge.skill_update`) follow the same
import rule. Each exposes `main`, which runs `runner.run_entry` with its own
root resolver: skill-update passes `target_root`, and blocker-reminders uses
the invoking root. Their packaged shims call `main([], scheduled=True)`, and a copy of the
module over `ticket.py` is a complete fork. Their recipe names left
`runner.RECIPES`. The skill-update job imports nothing from the
`bootstrap/skill-manage` command ticket it drives through the CLI.

The autofix run-log replay also left `runner.RECIPES`. It has one consumer,
so the whole adapter lives in the `bootstrap/autofix-analyze` command
ticket's `ticket.py`, and core keeps only the analysis and ticket creation
that live sweeps share.

Size exception: placement rules, open decisions and retained proofs stay together so reviewers can assess each command against the same kernel boundary.
