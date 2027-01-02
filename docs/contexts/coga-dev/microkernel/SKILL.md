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
   the `## Dev` parsers `blackboard.read_dev_fields` / `set_dev_fields`,
   read by `step_gate` and the packaged Git step runners).
2. **A reviewed, co-versioned command contract**: a function in the fixed
   `runner.RECIPES` registry, or a command whose contract names the
   package-private invariant or atomic transaction that an edge implementation
   using stable CLI and filesystem interfaces could not preserve. Python logic,
   operands, validation, or already living in `src/coga/` rule out alias sugar
   but do not by themselves prove a core home.

Everything else stays at the edge. Code has two homes: beside its owner, or
the kernel. A single-consumer helper lives beside the ticket or workflow script
that uses it — a command ticket's or recurring job's `ticket.py`, or a
workflow script's `run.py` and helpers under `workflows/_scripts/<ref>/` — and imports only appropriate shared core
infra. Shipping it in the wheel under `src/coga/resources/` does not confer
kernel status. No production `src/coga/` module outside `resources/` imports
or path-loads a `.py` under `resources/templates/`; core may return such a
path so a caller can subprocess it. Packaged instructions name the file they
run (Dream's Phase 1/5 `run.py` workers beside the Dream job).
Distribution, forks and upgrades are owned by
[coga/edge-code](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/SKILL.md). Contexts are invocation contracts and
never executable launch plugins.

- **Count callers of one symbol.** Dream’s validation and cleanup workers call
  `blackboard.append_blackboard_report` directly. A helper earns a shared home
  only when the change that adds it migrates the existing duplicates onto it in
  the same PR.
- **The consumer test can keep a symbol in core.** When an implementation
  moves to the edge, any helper it shares with another core consumer stays.

## Open command placements

All command placements reviewed for v1 have been settled.

| Command surface | Open decision | Cleanup ticket |
| --- | --- | --- |

## Lifecycle command placements

The complete unblock procedure lives in `bootstrap/unblock/ticket.py`.
Single and batch answers use the same local write and validation; unblock
returns a ticket to `active` without launch preparation. A repo can change how it selects tickets and asks for answers.

`block`, `mark` and `bump` stay direct because their transitions use the
calling session's identity and can signal its supervisor after saving.
Moving `block` requires a launch-owned way to attribute the ask and stop
the matching session. The direct `owner` head checks the caller's supervised
identity before reassigning a ticket. A command-ticket child loses that
identity at launch. Moving reassignment requires preserving its refusal to
change the owner of the caller's own supervised ticket.

## Settled read/report placements

Show, status, usage and recurring-list own their parsers and presentation in
packaged `bootstrap/<name>/ticket.py`, resolved local-first. Core never imports
these reports. `views.last_updated_map` (status and megalaunch) and
`views.operator_cell` (show and status) remain shared APIs. Usage record readers
and rollups remain shared with the weekly usage report; recurring catalog
selection remains shared with status and scheduling.

Validation stays in core: its public CLI and Dream's edge
`recurring/dream/validate-drift/run.py` worker consume the fix-capable module entry and
JSON serialization. Both parsers call one core execution/rendering contract.
Safe local fixes write atomically.

The fixed `recurring list` adapter is a settled co-versioned exception: its
forwarding agrees with launch's private read-only boundary while retaining the
two-word spelling without nested aliases or another executor. Its ticket owns
all catalog presentation. Launch's prompt-report diagnostic also stays: it
reports launch-selected composition/provenance and refuses script targets. The write-free compose API remains separate.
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

Megalaunch is an editable bootstrap script whose `bootstrap/megalaunch/ticket.py`
holds the complete queue policy, reached through direct launch aliases. Core never imports its policy.
`launch.run_ticket` owns step progression for ordinary launch, recurring
and megalaunch. The queue owns selection, ordering, per-ticket budgets and
the mapping from a launch result to a row and checkout recovery policy. `session_limits` shares
environment and config parsing between recurring and megalaunch.

Guided authoring lives at the edge in `bootstrap/ticket/ticket.py`.
Megalaunch invokes that same command ticket in
a child process. Core shares the interviewer precedence in
`authoring.resolve_authoring_agent` and the raw stub path in
`create.create_stub`.

Slack is settled by separating completion from notification (owner decision,
2026-11-17, `move-slack-fyis-to-a-command-ticket`). The former head joined
notification delivery, audit append and bootstrap-session completion, and
script isolation clears the supervisor identity a completion needs. Stateless
command completion is therefore a lifecycle case of `mark done` on a
`bootstrap/<name>` ref, run in the agent's own supervised process and gated on
its audit line reaching control. `coga slack` is a pure FYI: the
`bootstrap/slack` script ticket, its `ticket.py` the whole implementation, forkable like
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
  after config and alias validation. Early dispatch into a packaged
  `ticket.py` would invert the dependency rule. A separate recovery loader adds config bypass
  and teardown machinery for one procedure without an identified saving.
  `commands.uninstall` owns its installer detection, package name and managed
  gitignore removal; marker constants remain shared with init's writer in
  `commands.update`, and the guide template remains shared with init.

The owner restored [`coga sync`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md#manual-publish-coga-sync)
on 2026-11-25. The command uses the same isolated exit-script runner as a
step transition. A retry must reach that runner while the exit-failure
record blocks ordinary launch. The kernel clears its recovery gate after
the runner succeeds. An alias through `coga launch` cannot provide that
admission path through the stable CLI, and an edge command would have to
manage the kernel's recovery record and reproduce the hook environment.
The workflow's exit script owns publication.

No installed/source skew diagnostic
exists in launch or validate; documentation must not promise one. No readiness
check moves into agent instructions as part of this classification.

## The `ticket.py` script phase

The user contract is [coga/script-tickets](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md).
Owner-accepted design (2026-08-18, PR #700); do not re-argue it without
engaging these reasons:

- **Agent work is deduced from completion, not declared.** Whether the agent
  half runs depends only on whether the script completed its own step, never
  on a static signal such as "the step declares contexts". A forgotten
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
`launch.run_ticket` decides what runs next. Attribution reads
`task_env.is_script_task`; `task_env.TASK_ENV_KEYS` is the namespace,
cleared by `apply_task_env` and set by `build_task_env`.
`task_env.clear_launch_env` also clears `SUPERVISOR_ENV_KEYS` and is the only
scrub a child environment needs. `process_relay.run_foreground_child` runs
every script; its `defer_interrupt` flag decides who handles Ctrl-C.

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
(`create`, fresh `init`), the supervised `block` transition, the fixed
`runner.RECIPES`, thin heads over a fixed recipe (`delete` over `delete-task`,
bare `recurring` over `recurring-scan`), and proven co-versioned commands.
[coga/extension-model](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/extension-model/SKILL.md) owns the tiers a
repo chooses from.

- **No inversion.** Moving logic out of the kernel moves the substance
  unchanged: deterministic Python stays Python (a recipe or `ticket.py`),
  never agent judgment.
- **Git workflow scripts.** Branch creation and PR operations live in
  packaged workflow scripts and read the ticket's Git record. A frozen
  `enter:` / `exit:` names a script ref resolved under `workflows/_scripts/`,
  and `coga.step_scripts` only runs its `run.py` through
  `launch_script.run_launch_hook`. The ticket-state enter and exit policy lives in
  `git/ticket-enter/run.py` and `git/ticket-exit/run.py`, with shared helpers
  in `git/_lib/ticket_git.py`, branch naming in `git/_lib/git_workflow.py`,
  and the publish bases that `git/session-exit` shares with them in
  `git/_lib/publish_base.py`. `git/ticket-exit` also imports
  `published_state` from `git/session-exit/sync_checkout.py`, so a local copy
  of `git/session-exit` must provide it.
  `git/_lib` has no `run.py`, so it is not a step script; each Git script puts
  `script_library("git/_lib")` on `sys.path`. A different Git policy is
  a different pair of scripts, not kernel Git logic.
- **Context provenance at use is unbuilt.** Compose does not verify loaded
  contexts against a provenance digest; that launch-time trust hook would be
  kernel when built.
- **Keep the bad-alias escape hatch.** `aliases.validate_aliases` failing
  makes `cli.main` exit 2 before ordinary commands. `uninstall` dispatches
  before alias validation runs; `init` and the `recurring --all` parent catch
  the error, warn, and fall back to `aliases.DEFAULT_ALIASES`. Keep both seams
  when tightening validation.

## Packaged code invariants

The migrated tickets, Dream workers and Git library use the standard library,
Coga's declared runtime dependencies and `coga.*`. Other packaged definitions
can own sibling helpers. For Git workflow code, the Git step scripts, `code/merge-pr` and
`bootstrap/migrate-step-scripts` import `git/_lib` modules after putting
`coga.paths.script_library("git/_lib")` on `sys.path`, so a local
`coga/workflows/_scripts/git/_lib/` replaces the packaged library for all of them. Core
never imports packaged code. Preserve these constraints when refactoring it.

Running blocker-reminders' `ticket.py` directly is the scheduled entry; it
runs `runner.run_entry` against the invoking root. `--manual` reports and
never bumps. A copy of that file in a full local definition is a complete
fork.

The autofix run-log replay also left `runner.RECIPES`, then went away with
the post-sweep analyst. Autofix is now the bundled `recurring/autofix` job:
its log scan is the job's `ticket.py` and its draft filing is the sibling
`draft.py` the agent runs, both beside the definition; core keeps only the
traceback logging at the launch and command boundaries (`launch_script`,
`cli._log_crash`).

Size exception: placement rules, open decisions and retained proofs stay together so reviewers can assess each command against the same kernel boundary.
