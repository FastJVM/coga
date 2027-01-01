---
name: coga-dev/codebase/gotchas
description: Module seams and code-level hazards to respect when editing Coga's own Python (operator resolution, launch-preparation seam, blackboard writers, prospective validation, create guards, Typer calls, branch probes, resource packages, prompt resources, native Windows imports and writes).
---

# Editing gotchas in Coga's source

Each item names a real seam a new caller must keep. Environment and test
pitfalls live in [coga-dev/testing/environment](../../testing/environment/SKILL.md); checkout hazards in
[coga/git](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md).

## Seams

- **One operator resolver.** `bump.resolve_operator` is the single pure
  resolver that launch, transitions, script handoffs, status/show,
  notifications, and sweep eligibility read. Nothing stores or caches an
  assignment; a new consumer calls the resolver.
- **Launch preparation splits check-and-prepare from the write.**
  `readiness.prepare_launch` is pure: it refuses a terminal, workflow-less or
  undescribed ticket (`check_launchable`), freezes a bare workflow ref, seeds
  `step: 1`, fills `agent:`, re-derives the operator and checks required
  extension fields on an in-memory ticket, returns whether the frontmatter
  changed, and never touches `status:`. `prepared_copy` does the same on a
  copy. `readiness.LAUNCH_PREP_ERRORS` encodes the refusals raised before any
  byte is written: `TicketTerminal`, `WorkflowMissing`, `DescriptionMissing`,
  `WorkflowError`, `RequiredExtensionMissing`, and `MainAgentUnavailable`;
  `refusal_message` renders them. `launch.commit_launch_preparation` validates the
  prospective ticket and writes and logs changes. The shared loop calls it
  after preflight. Delegation calls it before bootstrap preflight.
  During dependency drain, `_release_for_launch` adds
  the blocker answers to the prepared copy and validates it before writing
  release and preparation together. See
  [coga/megalaunch](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md).
- **Blackboard writers are fence-aware.** Persist state below
  `<!-- coga:blackboard -->` only through `taskfile.read_blackboard` /
  `replace_blackboard` or `blackboard.append_blackboard_report` /
  `append_to_section`, from a `ticket.py`, recipe, or helper alike. A raw
  append onto a file ending at the fence line glues text to the marker,
  `fence_count` drops to zero, and every reader raises `TaskFileError`. A
  whole-file marker search mistakes body prose for state. Pass captured
  `expected_bytes` to `read_blackboard` / `replace_blackboard` /
  `append_to_section`; `append_blackboard_report(cfg, ticket_path, report)`
  re-reads the ticket bytes and rewrites only the blackboard region. Known gap:
  `replace_blackboard` splices directly after the marker, so when the file
  ends at the fence with no newline, start your content with a newline.
- **`create_task` validates after it writes and logs.** It calls
  `Ticket.write`, then `append_log`, then `assert_task_valid`, so a failed
  validation leaves the ticket and a `created` log line on disk. For the
  `description` argument, `create.description_structure_problem` rejects a
  `##` line outside a code fence and an own-line blackboard fence before
  anything is written, for every caller; generated text such as an autofix
  draft's description must be fitted first (`recurring/autofix/draft.py`
  `demote_headings`).
  The verbatim `body` argument has no such guard: an extra `##` there only
  earns validate's `uncomposed-section` warning.
- **Validate a prospective ticket before a config-dependent write.**
  `validate.assert_task_valid` leaves a bad written ticket on disk for the
  operator to fix, which is safe only for checks keyed off ticket content. A
  check that can fail on configuration (such as `unresolvable-step-assignee`)
  must run against a prospective copy before writing: copy the `Ticket`,
  apply the change, pass `ticket_override=...`, then write and log.
  `mark_done`, `mark_canceled`, `mark_blocked`, launch preparation, bump's
  step advance, and `coga owner` do this. `create_task` still validates after writing. The shared
  finalizers live in `src/coga/mark.py`. `bump.REWINDABLE_STATUSES` holds the
  rewind set.
- **Recipes report to the repo under test.** Pass the discovered root to
  `task_env.blackboard_from_env(coga_os_root)`; it refuses a blackboard
  outside that root's `tasks/` tree and fails closed to stdout.
- **Shipped recurring `ticket.py` files are the whole job.** Each is a
  complete implementation, not a wrapper. `blackboard-size` and
  `blocker-reminders` reach `runner.run_entry`, which records failures and
  bumps a launched script task once on success. `autofix` calls
  `runner.run_reported` and bumps its own step only
  when it found no problem lines, leaving the step open for its agent half
  otherwise. A period copies the file when
  it is created, so editing the packaged file changes only later periods
  ([coga/edge-code](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/SKILL.md#upgrades)).
- **`reminders.py` is only `run()` plus `SweepResult`** for downstream sweep
  scripts: it parses `--today` / `--tasks-dir` / `--dry-run`, prints the
  report, and posts alerts through `coga slack` by default (a `ticket.py` gets
  no operands). Date math, frontmatter reads, and acks (blackboard
  `key: value` lines read with `period_state.parse_keys`) stay in each script;
  `tests/fixtures/reminders/` holds worked examples.

## Code-level hazards

- **Patch a name where it is used.** `commands/init.py` imports `AGENT_CLIS`
  and `packaged_template_root` by name, so monkeypatching
  `coga.dependencies.AGENT_CLIS` or `coga.commands.update.packaged_template_root`
  does not reach init: patch `coga.commands.init.AGENT_CLIS` /
  `init_cmd.packaged_template_root`. `tests/test_init.py`'s `fake_vendor`
  patches only `update_cmd`, so `_do_init` still copies the real packaged
  template; tests comparing against the packaged `coga.toml` use
  `_PACKAGED_COGA_TOML`.
- **`coga validate` does not check a bootstrap ticket's `agent:`.** Its
  `unknown-agent` / `missing-main-agent` check (`validate._check_main_agent`)
  runs only on refs from `list_tasks(cfg)`, which walks `coga/tasks/`, so a
  repo-local `bootstrap/ticket` or `bootstrap/orient` whose `agent:` names an
  undeclared type validates clean and fails only when `coga ticket` or
  `coga chat` resolves the operator. The packaged copies name no agent. The
  onboarding ticket `plan-your-project` lives under `tasks/` and is checked. Separately,
  validate's success line prints `All good (1 tasks checked).` with no
  singular form (`validate.py`, cosmetic, no ticket).
- **Calling a Typer command from Python passes `OptionInfo` sentinels** for
  every omitted option, not defaults (this crashed `repl_supervisor`'s timeout
  comparison once). Pass every parameter, or better call a non-Typer helper.
  An alias avoids it because it goes through real CLI parsing.
- **Use `git branch --show-current`, never `rev-parse --abbrev-ref HEAD`.** A
  tag with the branch's name makes the latter return `heads/<name>`. Fail
  closed when the probe errors instead of treating it as an empty branch.
  The packaged `git/open-branch` and `git/push-and-open-pr` runners,
  `code/merge-pr` and Dream's `validate-drift/run.py` all use `--show-current`;
  keep new branch probes on that form.
- **Prompt resources are the only copy of a rule most agents see.**
  `src/coga/resources/prompt*.md` compose into every launch, while contexts
  attach per ticket. Restate a rule there completely or point at the topic,
  never halfway (an abridgement once dropped the `runner.RECIPES` exception).
  When a guard spans two resources, pin both halves in
  `tests/test_compose.py` and grep the other resources before calling a
  sentence redundant. They compose into every repo's launches, not only
  this one's, so a rule about Coga's own source tree (`src/coga/`, the
  microkernel boundary) belongs in the `coga-dev/microkernel` topic, which
  owns it. This repo's root `AGENTS.md` summarizes the rule and links to it.
  `coga/context.md` describes the repo, points to `coga-dev/principles` and
  carries the fail-loud rule. The test
  `test_packaged_prompt_layers_carry_no_coga_source_rules` checks the shipped layers.
- **Every `files("coga.<pkg>")` anchor must be a regular package.** On a
  directory without `__init__.py`, `importlib.resources.files` returns a
  `MultiplexedPath`; before 3.12 its `joinpath` takes one segment and it has
  no `__fspath__`, so a multi-segment lookup raises `TypeError` (it broke
  `coga init` on 3.11, #831). Keep `src/coga/resources/__init__.py`;
  `test_coga_resources_is_a_regular_package` pins it. A green
  3.12 run says nothing about the declared 3.11 floor: run resource-lookup or
  version-sensitive stdlib changes on a real 3.11 too.
- **A blackboard section heading does not run to EOF.** A recurring digest
  writer once treated its `### State` heading as running to the end of the
  parent blackboard and swallowed the scheduler's `last_serviced_period`
  appended after it; the two writers then alternated, and every sweep re-fired
  the same period while the scan table showed an ordinary `ready` / `→ launch`.
  Bound each writer's region explicitly and test both orderings and repeated
  alternating writes ([coga/period-task](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/period-task/SKILL.md)).
- **A recorded "rebases clean" expires.** Re-measure drift at implement time;
  never let an inherited note stand in for running the rebase.
- **Native Windows imports and writes.** `cli.py` imports each
  built-in's module on first use. An unguarded top-level `fcntl`, `pty`,
  `termios`, `tty` or `select` import breaks, on Windows, every command whose
  module chain reaches it, plus top-level `coga --help` and an unknown
  command, which load every built-in. In a module that `cli.py` itself imports
  at top level it breaks the whole CLI. One working command therefore does not
  prove the others import; smoke-check with `coga --help`. Guard those imports
  with `if os.name == "posix":`, as `repl_supervisor` and `oscompat` do, or import them inside the
  function that runs the PTY. Use `oscompat` for locks and process-tree
  ownership, not `fcntl` or process groups directly. Keep that module to
  locks, liveness and process trees; it is not a home for one-off platform
  checks. Text-mode writes turn `\n` into `\r\n` on Windows and break
  byte guards such as the `expected_bytes` comparison in
  `taskfile.read_blackboard` / `replace_blackboard`. Write any
  file Coga or Git reads back through `atomicio.atomic_write_text`, or with
  `encoding="utf-8", newline="\n"`, and read it with `encoding="utf-8"`.
  Coga's own `.gitattributes` checks every text file out as LF, because Git
  for Windows' default `core.autocrlf=true` would otherwise give a CRLF
  source checkout that breaks byte pins and guarded audit rewrites in tests
  and would ship CRLF templates in a wheel built there. Renormalize an older
  Windows checkout once with `git rm --cached -r -q . && git reset --hard`.
  A new agent-session entry point must run `launch.agent_command_refusal()`
  before launch preparation, ticket creation or queue admission, so it can refuse an
  unrepresentable Windows command line before those writes.
- **Retired-ticket searches span two trees.** Tasks lived under
  `relay-os/tasks/` before the relay → coga rename (`d0645a197`, #454); add
  `':(glob)relay-os/tasks/**/<slug>.md' ':(glob)relay-os/tasks/**/<slug>/**'`
  to the [discovery](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/discovery/SKILL.md) pathspecs, or a
  `coga/tasks/`-only search misses earlier deletions.
- **Git workflows require a branch where the task records one.** Git
  workflow scripts check the recorded branch before pushing or merging.
  Preserve local work when a Git operation fails.
- **The deferred done marker has known limits.** `completion_pending` treats
  any pending file whose PID `oscompat.process_is_running` reports alive as
  live, so on POSIX a SIGKILLed Coga command left as an unreaped zombie holds
  off the terminal-status backstop and supervisor input until it is reaped.
  A hard deadline and an already submitted check's grace still apply.
- **Blocker ids are not unique.** `blackboard._blocker_id` formats only whole
  seconds (`%Y%m%dT%H%M%S`), so two asks appended in the same second (for
  example back-to-back `coga block` calls) share an `id=`. Never key
  resolution, deduplication or lookup on `Blocker.id` alone:
  `resolve_blockers_text` takes `dict[Blocker, str]` and matches whole frozen
  `Blocker` records, and blocker-reminders' `ticket.py` fingerprints id, stamp, actor and
  reason together. ID generation is unchanged and no follow-up ticket exists;
  a consumer that must address blockers by id first has to make ids unique
  (for example with a sub-second or counter suffix).
