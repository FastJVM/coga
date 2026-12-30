# Findings and evidence

Copied from the Dream 2026-W53 scan at commit 9489095eb. Line numbers refer to that commit. Shard ids: ks = knowledge scan, ca = contract audit.

## 1. `coga sync <ticket>` and step exit can overwrite a remote ticket edit without a conflict check

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1405, https://github.com/FastJVM/coga/pull/1417

- shard: ks-17
- class: extract
- target: session-publish-refuses-a-carried-ticket-on-its-ow
- area: coga/git
- source: done+checkout
Target file: `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md`, section "Manual publish: coga sync" (lines 134-140), with a pointer from item 2 of `git/ticket-exit` if useful. The ticket's blackboard records that "Ticket-specific sync can overwrite remote edits, so the refusal omits that shortcut" (ticket.md:191, and `deviations:` at 214), but no topic says so. The two publishers differ: the session publish (plain `coga sync`) compares every path with its publish base and merges or refuses when the remote changed it (`coga/git/session-publish`, "The remote is the truth"). `git/ticket-exit`, which `coga sync <ticket>` runs for `code/*` workflows, checks only event logs. In `_scripts/git/_lib/ticket_git.py`, `publish_ticket` (line 521) fetches the base and `_stage_ticket_tree` (line 496) stages this checkout's `ticket.md` and attachments over the base's copies; `_ticket_log_plan` (line 447) is its only divergence check. So a body or blackboard edit published from another checkout with no new event in that ticket's `events.log` is silently replaced. Step-scripts currently recommends `coga sync <ticket>` "to publish blackboard and body edits" with no such caution. Proposed addition: "`coga sync <ticket>` replaces the base's copy of the ticket's non-log files with this checkout's; only the event logs are checked for divergence. If a session publish refused this ticket because the remote changed it, do not use `coga sync <ticket>` to get past the refusal. Reconcile on the base and run plain `coga sync`."

## 2. `git/ticket-exit` pushes code to the base when `branch:` equals `base:`, and the owner declined a guard

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1405, https://github.com/FastJVM/coga/pull/1417

- shard: ks-18
- class: extract
- target: v1/close-tickets-whose-pr-merged
- area: coga/git
- source: done+checkout
Target file: `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md`, "Branch step scripts", step 1 of `git/ticket-exit`. The topic (lines 64-65) and the script README (line 31) say "On the base, or with no branch recorded, it only publishes." That is false when `## Dev` records the same name for `branch:` and `base:`. In `_scripts/git/ticket-exit/run.py:104-121` the `start == branch` arm is tested before the base case, so on that checkout the exit runs `commit_code` (every non-Coga-state change in the tree) and pushes it to `<remote>/<base>` with no PR. `git/ticket-enter` does not catch it: `enter()` returns early when HEAD is the recorded branch (`ticket-enter/run.py:127-135`). Only `git/push-and-open-pr` refuses (`run.py:464`, "The recorded ticket branch and base must be different"), which is after the implement and peer-review exits have already pushed. `ticket-enter` never writes such a record itself; it takes a hand-written `## Dev`. The ticket's evaluator raised this as a must-fix for `coga close-merged`, and the owner declined the guard there (blackboard Decision 2: "push as often as possible (remote branch is truth: local branches are transient)", so "no guard keeps `git/ticket-exit` from committing or pushing"; the PR receipt repeats it under `limitations:`). No topic states the behavior or the decision. Add after the "only publishes" sentence, for example: "If `branch:` and `base:` name the same branch, the exit treats it as the ticket branch and commits and pushes code straight to the base. No guard checks for this, by owner decision (2026-12-16), so never record the base as `branch:`." Qualify the README sentence the same way.

## 3. README megalaunch link is relative, so it is broken on PyPI

Target: `README.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1415

- shard: ks-25
- class: stale
- target: README.md
`docs/contexts/coga-dev/packaging/SKILL.md:139-142` says README.md is the PyPI long description (`pyproject.toml:9`, `readme = "README.md"`), PyPI does not resolve relative links, and "every README link must be an absolute GitHub URL". `README.md:85` ("Plan for long jobs") breaks that rule with `[megalaunch](src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md#sessions)`, added by commit `8252ea645` (#1408). It is the only non-absolute file link in the README. Fix: change the target to `https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md#sessions`. The packaging topic is correct and needs no edit.
Also reported by ca-02 (merged):
  - shard: ca-02
  - class: drift
  - target: README.md
  - area: coga-dev/packaging
`docs/contexts/coga-dev/packaging/SKILL.md:139-142` requires every README link to be an absolute GitHub URL, because `pyproject.toml` ships `README.md` as the PyPI long description and PyPI does not resolve relative links. `README.md:85` links megalaunch as `(src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md#sessions)`, the only relative link in the file. Replace the target with `https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md#sessions`.

## 4. Codebase source map describes two format-migration workers; the bridge runs three

Target: `docs/contexts/coga-dev/codebase/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1417, https://github.com/FastJVM/coga/pull/1419

- shard: ks-26
- class: stale
- target: docs/contexts/coga-dev/codebase/SKILL.md
- area: coga-dev/codebase
The source map says `format_bridge.py` "detects stale workflows, `in_progress` tickets and unmigrated ledgers, runs the two packaged migration workers", and that `migration_files.py` records "the two format workers' file changes". The current code detects every removed status (`in_progress`, `draft`, `paused`) and has three workers: `migrate-in-progress`, `migrate-removed-statuses` and `migrate-recurring-state` (`src/coga/format_bridge.py:11-14` and the worker list at `:310-312`); all three import `record_changes` from `migration_files` (`bootstrap/migrate-removed-statuses/ticket.py:36`). The paragraph on temporary migration command tickets also lists `migrate-step-scripts`, `migrate-in-progress` and `migrate-recurring-state` but omits `migrate-removed-statuses`, which is shipped at `src/coga/resources/templates/coga/bootstrap/migrate-removed-statuses/`. Fix: say "tickets with a removed status" and "the three packaged migration workers" / "the format workers' file changes", and add `bootstrap/migrate-removed-statuses` (draft/paused, per `coga/lifecycle`) to the command-ticket list. In the same edit, the `run_state.py` bullet's consumer "recurring clone" is out of date: recurring work now runs in a temporary linked worktree (`src/coga/recurring_checkout.py:1-11`), as the same topic says further down; write "the recurring worktree".
Also reported by ca-01 (merged):
  - shard: ca-01
  - class: drift
  - target: docs/contexts/coga-dev/codebase/SKILL.md
  - area: coga-dev/codebase
`docs/contexts/coga-dev/codebase/SKILL.md:116-120` says `format_bridge.py` "detects stale workflows, `in_progress` tickets and unmigrated ledgers, runs the two packaged migration workers" and that `migration_files.py` "records the two format workers’ file changes". The code has three workers: `src/coga/format_bridge.py:341-345` queues `migrate-in-progress`, `migrate-removed-statuses` and `migrate-recurring-state`, and `detect` (`src/coga/format_bridge.py:122-125`) also collects `draft` / `paused` tickets. `migrate-removed-statuses/ticket.py:36,143` uses `migration_files.record_changes` like the other two. The owning topic `coga/git/format-migration` already says "Three local migrations". Replace with: "It detects stale workflows, live tickets with a removed status (`in_progress`, `draft`, `paused`) and unmigrated ledgers, runs the three packaged migration workers (`migrate-in-progress`, `migrate-removed-statuses`, `migrate-recurring-state`), and hands Git to ..."; and "`migration_files.py` records the three format workers’ file changes in ...". The line numbers in `format_bridge.py` are approximate; the symbols are `_migrate` and `detect`.
Also reported by ca-01 (merged):
  - shard: ca-01
  - class: drift
  - target: docs/contexts/coga-dev/codebase/SKILL.md
  - area: coga-dev/codebase
`docs/contexts/coga-dev/codebase/SKILL.md:105-106` says "Launch, megalaunch, recurring clone, and validate consume it". No recurring clone exists: `src/coga/recurring_checkout.py` `run_in_worktree` (starts at line 210) opens `launch_tmp_scope` and runs `git worktree add --detach` inside it. The same topic at lines 134-136 already calls it "the temporary recurring worktree". Replace "recurring clone" with "the recurring worktree".

## 5. Gotchas topic says `cli.py` eagerly imports every command module; imports are now lazy

Target: `docs/contexts/coga-dev/codebase/gotchas/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1415, https://github.com/FastJVM/coga/pull/1419

- shard: ks-29
- class: stale
- target: docs/contexts/coga-dev/codebase/gotchas/SKILL.md
- area: coga-dev/codebase
"Native Windows imports and writes" (gotchas/SKILL.md:147) says "`cli.py` eagerly imports every command module, so a single top-level `fcntl`, `pty`, `termios`, `tty` or `select` import anywhere on that path breaks the whole CLI on Windows." The code no longer does this: `src/coga/cli.py:36-45` keeps built-ins in `_LAZY_COMMANDS`, whose comment says modules import on first use, "so `coga <command>` loads only that command's dependencies; listing them all (top-level `--help`, an unknown command) imports everything", and `_load_command` (`cli.py:72-74`) calls `importlib.import_module` on demand. Checked by importing `coga.cli` alone: the only `coga.*` modules loaded were aliases, argv, atomicio, cli, config and ticket. Replace the claim: an unguarded POSIX-only import now breaks the commands whose module chain reaches it, plus top-level `coga --help` and the unknown-command path (`cli.py:119-122`), which load every built-in. A Windows smoke check of one command therefore no longer proves the others import; use `coga --help`. Only an unguarded import in a module `cli.py` itself imports at top level still breaks every command. Keep the guard advice, and mark the "35 `ModuleNotFoundError`s" probe as a test-collection result or drop it.

## 6. Editing gotchas list an "assist freeze" that no longer exists

Target: `docs/contexts/coga-dev/codebase/gotchas/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1415, https://github.com/FastJVM/coga/pull/1419

- shard: ca-01
- class: drift
- target: docs/contexts/coga-dev/codebase/gotchas/SKILL.md
- area: coga-dev/codebase
`docs/contexts/coga-dev/codebase/gotchas/SKILL.md:64-66` lists "bump's step advance, the assist freeze, and `coga owner`" as writers that validate a prospective ticket before writing. There is no assist write to validate: `src/coga/launch.py:1902-1903` only sets `COGA_ASSIST_AGENT` in the child environment, and `src/coga/pr_assist.py:19-26` only reads that variable. `docs/contexts/coga-dev/internals/agent-spawn/SKILL.md:74-75` states that launch does this "without recording an assist on the ticket". None of the `ticket_override=` call sites in `src/coga/` is an assist freeze. Delete "the assist freeze, " so the list reads "launch preparation, bump's step advance, and `coga owner` do this."

## 7. current-direction's "Last updated" date predates the decisions it lists

Target: `docs/contexts/coga-dev/current-direction/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1425

- shard: ks-04
- class: stale
- target: docs/contexts/coga-dev/current-direction/SKILL.md
- area: coga-dev/current-direction
- owner: local
Line 8 says `Last updated: 2026-11-25.`, but the same file carries later in-force entries: the 2026-12-09 four-status decision (line 148), Dream retiring canceled tickets on 2026-12-18 (line 131), `merge-prs` on 2026-12-19 (line 208), and its recurring job's removal on 2026-12-21 (line 216). Git shows six commits touching the file on 2026-12-21 and 2026-12-22 (latest `8252ea645`), and none corrected the header. A reader using the header to judge freshness would wrongly assume the December decisions are absent. Delete the line: every entry already carries its own date, no other topic under `docs/contexts/` or the packaged contexts has such a header, and a hand-kept date drifts again. Low severity, one-line fix; fold it into any other PR touching this file.

## 8. current-direction still lists "no automatic publication" as in force, with no session-publish amendment

Target: `docs/contexts/coga-dev/current-direction/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1425

- shard: ks-16
- class: stale
- target: docs/contexts/coga-dev/current-direction/SKILL.md
- area: coga-dev/current-direction
Under "In force", the plain-Git decision says "No control branch, automatic publication, sweep, locks or `coga sync`" (lines 23-24) and "with no lock or mutex of any kind" (lines 28-29). Its two 2026-11-25 amendments (lines 34-53) cover only `enter:`/`exit:` step scripts and `coga sync <ticket>`. Current behavior goes further. When the outermost `coga` process ends, `src/coga/cli.py:420-435` (`_run_with_session`) runs the `[session] exit` script, default `git/session-exit` (`src/coga/config.py:133`), which publishes every pending `coga/tasks/` and `coga/log/` change to the base. `coga sync` with no argument does the same on demand. Publishers are serialized by `<git common dir>/coga-session-publish.lock`, and log writes by `logfile.log_write_lock` (`src/coga/logfile.py:91`). The packaged topic `coga/git/session-publish` describes this correctly. The reversal was an owner decision: `coga/tasks/simplify/log/README.md`, "Owner decisions (2026-12-04)", says "Session end publishes everything the session left", and the done ticket `simplify/log/4-publish-session-logs-at-session-end` records the 2026-12-08 "the remote is the truth" rule. It landed in #1343, whose file list does not include current-direction. Fix: add a third amendment to that bullet, for example "**Amended 2026-12-04 (owner):** when the outermost `coga` process ends, the kernel runs the `[session] exit` script, which publishes pending ticket state and logs to the base; the remote is authoritative (2026-12-08). The kernel itself still does no Git work. This reverses v1/03's ban on automatic publication. Landed in #1343; contract: coga/git/session-publish." Link the contract topic instead of restating its rules. Also qualify the lock sentence: publishing and log appends now take locks, while the accepted absence of a one-session-per-checkout guard still stands. The "Last updated" finding (ks-04) touches the same file and can share the PR.

## 9. Launch marker is not the last line when an interview kickoff is merged into the prompt

Target: `docs/contexts/coga-dev/internals/compose/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1419

- shard: ks-14
- class: stale
- target: docs/contexts/coga-dev/internals/compose/SKILL.md
- area: coga-dev/internals
Line 47 says "The very last line of every spawned prompt is `coga-launch: <uuid>`", and `src/coga/resources/templates/coga/bootstrap/contexts/coga/prompt-composition/SKILL.md:39` says "The last line of every spawned prompt" is that marker. Since `prompt_flag` support landed, an agent without a `discussion` template gets the interview kickoff appended after the marker: `spawn_agent_session` ends the prompt with the marker line (`src/coga/launch.py:1940`), then `_agent_command_parts` sends `prompt + (kickoff or "")` as one message (`src/coga/launch.py:1783`). `coga/configuration` ("Adding another agent") already says that message has "the interview's kickoff token as its last line", so the shipped topics disagree. Usage capture is unaffected: `usage._has_marker_line` matches a whole line anywhere in the message. Fix both sentences: the marker is the last line of the composed prompt; for a guided interview with an agent that has no discussion template, the kickoff token follows it on its own line. The compose page's prompt-cache reasoning still holds. `docs/contexts/coga-dev/internals/activity-capture/SKILL.md` ("ends the prompt with the line") describes the pre-merge prompt and can stay.

## 10. Compose internals name a helper that does not exist (`_without_html_comments`)

Target: `docs/contexts/coga-dev/internals/compose/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1419

- shard: ca-02
- class: drift
- target: docs/contexts/coga-dev/internals/compose/SKILL.md
- area: coga-dev/internals
`docs/contexts/coga-dev/internals/compose/SKILL.md:110` credits HTML comment stripping in `_prompt_text` to `_without_html_comments`. No such symbol exists under `src/`: `_prompt_text` calls the shared `without_html_comments` (`src/coga/compose.py`, imported from `coga.taskfile`; defined at `src/coga/taskfile.py:381`), which line 81 of the same page already names correctly. Replace `` `_without_html_comments` (a non-fenced line `` with `` `taskfile.without_html_comments` (a non-fenced line `` and leave the rest of the sentence unchanged.

## 11. Microkernel topic says stateless completion waits for its audit line to reach control; it is a local append

Target: `docs/contexts/coga-dev/microkernel/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1419

- shard: ks-28
- class: stale
- target: docs/contexts/coga-dev/microkernel/SKILL.md
- area: coga-dev/microkernel
"Settled orchestration boundary" (the Slack paragraph) says stateless command completion is `mark done` on a `bootstrap/<name>` ref, "run in the agent's own supervised process and gated on its audit line reaching control". No such gate exists. `_finish_stateless_command` in `src/coga/commands/mark.py` calls `append_log(cfg, ref.id_slug, actor, STATELESS_DONE_LOG)` and then immediately `emit_done_marker(...)`, with no Git or publication check between them. The user topic already says so: `coga/cli` "Stateless command completion" (`src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md`) states "A local append completes the audit." Fix: replace the clause with "and signalled once its audit line is appended to the local session log", keeping the rest of the 2026-11-17 owner decision. The same outdated claim is in the `_finish_stateless_command` docstring ("only once the audit line is confirmed on control ... a publication miss keeps the line, exits 75, and leaves the session open"), which the code below it does not do; correct it in the same PR.
Also reported by ca-02 (merged):
  - shard: ca-02
  - class: drift
  - target: docs/contexts/coga-dev/microkernel/SKILL.md
  - area: coga-dev/microkernel
`docs/contexts/coga-dev/microkernel/SKILL.md:117-120` says `mark done` on a `bootstrap/<name>` ref is "gated on its audit line reaching control". `_finish_stateless_command` only calls the local `append_log` and then `emit_done_marker` (`src/coga/commands/mark.py:201-203`); it checks no publication and has no exit-75 path. `append_log` writes a local file only (`src/coga/logfile.py:174-184`), and the shipped CLI contract says "A local append completes the audit" (`src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md`, "Stateless command completion"). Replace "gated on its audit line reaching control" with "signalled only after its audit line is appended locally". The docstring of `_finish_stateless_command` carries the same stale claim ("confirmed on control ... a publication miss keeps the line, exits 75, and leaves the session open") and should be corrected in the same PR.

## 12. Microkernel topic and AGENTS.md still describe pending command placements; none remain

Target: `docs/contexts/coga-dev/microkernel/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1419

- shard: ks-28
- class: stale
- target: docs/contexts/coga-dev/microkernel/SKILL.md
- area: coga-dev/microkernel
The topic says "Existing command heads awaiting that decision are recorded under 'Open command placements' below", but that section reads "All command placements reviewed for v1 have been settled" above a table with a header and no rows. `AGENTS.md` ("Keep core minimal — the microkernel rule") repeats the outdated state in every agent's always-loaded instructions: "Existing command heads with unresolved placement remain in the package pending review; [coga-dev/microkernel](...#open-command-placements) owns their classification status and the parked cleanup tickets that settle them." There are no listed heads and no parked cleanup tickets there. Fix: remove the empty table and the "awaiting that decision" sentence, state in one line that the v1 review is settled and a new unresolved placement would be recorded here, and drop or reword the AGENTS.md sentence to point at the settled-placement sections. Also adjust the frontmatter description ("open command placement decisions"), and if the heading is renamed, update the AGENTS.md anchor.
Also reported by ks-29 (merged):
  - shard: ks-29
  - class: stale
  - target: docs/contexts/coga-dev/microkernel/SKILL.md
  - area: coga-dev/microkernel
The "Open command placements" section (microkernel/SKILL.md:49-54) says "All command placements reviewed for v1 have been settled" above a header-only table, but two surfaces still say otherwise. "The microkernel rule" in the same file (lines 15-16) says "Existing command heads awaiting that decision are recorded under 'Open command placements' below." Root `AGENTS.md:27` says "Existing command heads with unresolved placement remain in the package pending review" and that the topic owns "their classification status and the parked cleanup tickets that settle them"; no such heads or tickets are listed, and `coga/tasks/v1/microkernel/README.md` (opening section) records the table as empty and the group's children as finished. The peer review of `v1/microkernel/15-lifecycle-verbs-to-ticket-operations` noticed the header-only table and left it. Fix both in one PR: drop the "awaiting that decision" sentence and the empty table; keep the `## Open command placements` heading with its one settled sentence, or rename it and update the `AGENTS.md` anchor plus the mentions in `docs/contexts/coga-dev/current-direction/SKILL.md:72` and the group README. In `AGENTS.md`, replace the last sentence of that paragraph with one saying v1 command placements are settled and `coga-dev/microkernel` records each boundary and its reason. Also drop "open command placement decisions" from the topic's `description:` (line 3).

## 13. Testing topic says all Windows exclusions use windows_skip, but many do not

Target: `docs/contexts/coga-dev/testing/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1415

- shard: ca-03
- class: drift
- target: docs/contexts/coga-dev/testing/SKILL.md
- area: coga-dev/testing
Line 102 states "All Windows exclusions use `conftest.windows_skip(reason)`." The helper exists (tests/conftest.py:54), but Windows exclusions also use `pytest.mark.skipif` directly, for example tests/test_run_state.py:272 and :385, tests/test_session_exit.py:300, :700, :716, :808, :852 and :865, tests/test_format_bridge.py:390 and :444, tests/test_launch_script.py:524 and :1337, tests/test_ticket_enter_exit.py:454 and :996, tests/test_open_pr.py:179, tests/test_usage.py:1876 and tests/test_launch.py:4805. Someone listing exclusions by grepping for `windows_skip` misses them. Replacement for the bold sentence: "**Mark new Windows exclusions with `conftest.windows_skip(reason)`.** Some existing tests still use `pytest.mark.skipif` on `os.name` or `sys.platform` directly, so search for both when listing exclusions." The reviewer may prefer to convert those tests and keep the rule as written.

## 14. changing-coga says `coga validate` does not check aliases; it does

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/changing-coga/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1415

- shard: ks-27
- class: stale
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/changing-coga/SKILL.md
- area: coga/changing-coga
"How do I add a command?", step 2 (lines 100-101) ends: "A bad alias stops the CLI at startup; `coga validate` does not check aliases." `src/coga/validate.py:1414-1461` (`_check_recurring_aliases`, called from `_check_recurring_templates` at line 1482) does check them: it reports `bad-alias` for an expansion that cannot be split, and `broken-recurring-alias` (severity error) when a `recurring launch <name>` alias names a job with no local or packaged definition. The second case matters to a reader, because startup does not catch it: `aliases.validate_aliases` (`src/coga/aliases.py:93-116`) only checks the name collision, the split, emptiness and the first token. `tests/test_recurring_state.py:236,268` cover the validate check, which `skills/01` (PR #1324) made independent of `jobs.toml`. A `launch bootstrap/<name>` target is still checked by neither. Fix: replace the last clause with: "`coga validate` also reports a `recurring launch <name>` alias whose job has no definition. Neither checks that a `launch bootstrap/<name>` target exists." Low severity, wording only.
Also reported by ca-04 (merged):
  - shard: ca-04
  - class: drift
  - target: src/coga/resources/templates/coga/bootstrap/contexts/coga/changing-coga/SKILL.md
  - area: coga/changing-coga
  - owner: local
`changing-coga/SKILL.md:100-101` says "A bad alias stops the CLI at startup; `coga validate` does not check aliases." The validator does: `src/coga/validate.py:1414` `_check_recurring_aliases` (called at `src/coga/validate.py:1482`) iterates `cfg.aliases` and emits `broken-recurring-alias` errors for an alias whose `recurring launch <name>` target has no definition (`validate.py:1450-1457`), plus `bad-alias` for an unparseable expansion (`validate.py:1426`). `tests/test_recurring_state.py:236` and `:268` pin the first. Replace the clause after the semicolon so the sentence reads: "A bad alias stops the CLI at startup. `coga validate` additionally reports an alias to `recurring launch <name>` whose job has no definition (`broken-recurring-alias`); it does not check `launch` targets."

## 15. Configuration topic's tailored-error list omits `default_status` and local launch limits

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1409, https://github.com/FastJVM/coga/pull/1415, https://github.com/FastJVM/coga/pull/1421, https://github.com/FastJVM/coga/pull/1422, https://github.com/FastJVM/coga/pull/1424

- shard: ks-21
- class: stale
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md
- area: coga/configuration
- owner: local
"Unknown keys fail loud" (`SKILL.md:219-228`) enumerates the known-but-removed or misplaced keys that raise a tailored error before the generic unknown-key check. Two current cases are missing. `src/coga/config.py:383-390` rejects `default_status` in either `coga.toml` or `coga.local.toml` with its own message (every new ticket is `active`; delete the line); the key was removed by commit 086a6c509. `src/coga/config.py:1529-1530` rejects `liveness_interval`, `session_limit` and `megalaunch_task_budget` under `[launch]` in `coga.local.toml` with "is team policy; set it in coga.toml". No shipped topic mentions `default_status`; only the local `docs/contexts/coga-dev/codebase/SKILL.md:69-71` does, so an adopting repo upgrading an old config finds nothing in the owning topic. Fix: add two bullets, "`default_status` in either file (removed; every new ticket is `active`, delete the line)" and "the `[launch]` limit keys in `coga.local.toml` (team policy, set them in `coga.toml`)". The topic is already over the size threshold, so keep them to one line each.

## 16. configuration says `-h` under a built-in is a config-free help request

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1409, https://github.com/FastJVM/coga/pull/1415, https://github.com/FastJVM/coga/pull/1421, https://github.com/FastJVM/coga/pull/1422, https://github.com/FastJVM/coga/pull/1424

- shard: ca-04
- class: drift
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md
- area: coga/configuration
- owner: local
`configuration/SKILL.md:19-21` says two invocations read neither config file: "`coga --version`, and `--help`/`-h` under a built-in command". Only `--help` qualifies. `src/coga/cli.py` `_needs_no_config` delegates to `command_help_requested`, and `src/coga/argv.py:7-12` `help_requested` matches only the exact token `--help`. No command sets `help_option_names`, so `-h` is not a help option at all: running this checkout's CLI with `launch -h` loads config, then fails with "No such option: -h". Replace "`--help`/`-h` under a built-in command" with "`--help` under a built-in command".

## 17. Step procedures still cited by their pre-move refs (`code/implement`, `code/peer-review`, `code/design`, `code/review-design`)

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1426

- shard: ks-18
- class: stale
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md
- area: coga/git
The step procedures moved to contexts named `coga/steps/code/{design,implement,peer-review,review-design,self-qa}` and `coga/steps/direct/body` (commit `de15d942a`, "Fold skills into contexts so Coga composes only docs"). Shipped topics still name them by the old skill refs, which resolve to nothing: `bootstrap/contexts/` has no `code/` namespace, and `bootstrap/workflows/code/` holds only `agent-merge`, `design-then-implement`, `with-review` and `with-self-review`. Under `src/coga/resources/templates/coga/bootstrap/contexts/coga/`: `git/SKILL.md:48` (`code/peer-review` records the final reviewed head); `workflows/SKILL.md:174` (`code/implement` on its already-satisfied path); `tickets/authoring/interview/SKILL.md:217` (`code/review-design`) and `:238-239` (`code/design`, twice); `steps/code/design/SKILL.md:10` (`code/implement`). The same prefix is used on nearby lines for real workflow refs such as `code/with-review`, so a reader looks for a workflow that does not exist. Fix: prefix each with `coga/steps/`. Leave `direct/body` alone where it names the workflow (`bootstrap/workflows/direct/body.md` exists), but in `workflows/SKILL.md:174` it names the procedure, so use `coga/steps/direct/body` there. The Retro runbook's `code/implement` is already covered by ks-05's adjacent-bug finding. Low severity, wording only; one PR for all of them. No open ticket covers it (searched open `coga/tasks` tickets for the old refs).

## 18. session-publish says every argument-parsing failure skips publication

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/session-publish/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1414, https://github.com/FastJVM/coga/pull/1417, https://github.com/FastJVM/coga/pull/1426

- shard: ca-05
- class: drift
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/git/session-publish/SKILL.md
- area: coga/git
`git/session-publish/SKILL.md:25-26` says "Even a command rejected during argument parsing skips session publication." The code does this only for `coga recurring`. `src/coga/cli.py:420-435` (`_run_with_session`) runs the session exit in a `finally` after any `SystemExit`, and `_session_exit_wanted` (`src/coga/cli.py:410`) excludes by command name, not by parse result; its docstring limits the case to "recurring work (including argument errors before the runner starts)". Evaluating the function directly gives True for `coga create --bogus` and False for `coga recurring --bogus`. The sentence also conflicts with the topic's own line 18 ("after a normal return, an error or an interrupt"). Replace the sentence with: "Even a `coga recurring` command rejected during argument parsing skips session publication."

## 19. coga-important topic omits megalaunch script failures, which post there for ordinary tickets

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/important/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1407

- shard: ks-15
- class: stale
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/important/SKILL.md
- area: coga/notifications
The topic (lines 27-36) says unattended machine failures reach `coga-important` "when the only ticket is a generated recurring run that no human treats as their queue", and its list of routed events names no megalaunch event. The code also routes megalaunch script failures there for ordinary human-owned tickets: `src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py:1659` calls `run_script_phase(..., failure_important=True)`, and `src/coga/launch_script.py` (`run_script_phase`, the `exit_code != 0 and not stateless` branch) posts "script failed" with `important=failure_important`. `coga/notifications/producers` line 20 already says "important when the caller sets `failure_important` (recurring and megalaunch)", so two shipped topics disagree. Fix: add to the "Raising an alert" list that a `ticket.py` or workflow step script exiting non-zero under `coga megalaunch` is also important, including on an ordinary ticket, and loosen the "only ticket is a generated recurring run" condition and the closing "An alert has no ticket" sentence (lines 72-73) to match. An attended `coga launch` of the same script stays on flow. In the same PR, correct `docs/contexts/coga-dev/internals/notifications/SKILL.md:56-57`, which attributes the important route only to "recurring runs". This describes current behavior; if the owner thinks megalaunch should not use important, that is a code change instead.
Also reported by ca-02 (merged):
  - shard: ca-02
  - class: drift
  - target: docs/contexts/coga-dev/internals/notifications/SKILL.md
  - area: coga-dev/internals
`docs/contexts/coga-dev/internals/notifications/SKILL.md:55-57` says a non-zero `ticket.py` post is "important only when the launch passed `script_failure_important`, as recurring runs do". The value that decides it is the `failure_important` argument of `run_script_phase` (`src/coga/launch_script.py:196`, used at `:316`). Megalaunch calls `run_script_phase` directly with `failure_important=True` (`src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py:1658-1659`) without `script_failure_important`, so its failures go to important too, as the shipped `coga/notifications/producers` table states ("recurring and megalaunch"). Replace the parenthetical with: "(important only when the caller passes `failure_important=True`: megalaunch does so directly, and recurring runs through launch's `script_failure_important`)".

## 20. `coga/init` and README say init creates agent links; it no longer does

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1415, https://github.com/FastJVM/coga/pull/1424

- shard: ks-23
- class: stale
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md
- area: coga/init
Lines 8-9 say `coga init` "creates the `coga/` workspace, a local identity, and the agent discovery links." README.md:171-173 repeats it: "Init writes Coga files and local agent links" and, for a clone, "init sets up your local identity and agent links." No link code remains: `src/coga/commands/init.py` contains no `symlink` call, and `_do_init` (from line 876) writes only the scaffold, `coga.local.toml`, the ignore blocks and the `CLAUDE.md`/`AGENTS.md` guides (`_write_agent_guides`, line 1200). The clone path `_setup_initialized_clone` (line 810) writes only `coga.local.toml`. Verified by running the current source's `coga init --user tester` non-interactively in an empty scratch Git repo: it created `coga/`, `.gitignore`, `CLAUDE.md` and `AGENTS.md`, with no symlink, `.claude` or `.codex`. The links existed to expose skills, which were folded into contexts (`de15d942a`). Fix the topic: init creates the `coga/` workspace, the local identity and the `CLAUDE.md`/`AGENTS.md` guides. Fix README the same way, and say that in a clone init sets only the local identity. In the same README section, lines 175-176 say "if exactly one supported CLI is present, init offers to make it your default agent." There is no such offer: `print_agent_scan` (line 473) "asks nothing", and the only `typer.confirm` in the file (line 438) is for installing `git` or `gh`. Init instead comments out the `[agents.*]` tables of CLIs it did not find, so the first remaining table is the default, as `coga/init` "Agent CLIs" already says correctly.
Also reported by ca-05 (merged):
  - shard: ca-05
  - class: drift
  - target: src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md
  - area: coga/init
`init/SKILL.md:8-9` says `coga init` "creates the `coga/` workspace, a local identity, and the agent discovery links." Init creates no links. `src/coga/commands/init.py:1031` calls `_write_agent_guides` (`init.py:1197-1215`), which writes regular `CLAUDE.md` and `AGENTS.md` files at the project root when missing and never overwrites an existing one; the comment at `init.py:277-281` explicitly rejects a symlink. Replace the sentence with: "It creates the `coga/` workspace, a local identity, and the `CLAUDE.md` and `AGENTS.md` agent guides at the project root when they are missing."
Also reported by ca-09 (merged):
  - shard: ca-09
  - class: drift
  - target: README.md
  - area: coga/init
README.md:171-173 says "Init writes Coga files and local agent links" and "In a clone that already uses Coga, init sets up your local identity and agent links." No link step exists in `src/coga/commands/init.py`. Fresh init calls `_write_agent_guides` (init.py:1031, defined at 1200), which writes ordinary `CLAUDE.md` and `AGENTS.md` files at the project root when missing. The clone path, `_setup_initialized_clone` (from init.py:810), writes only `user` in `coga.local.toml`; `coga init --help` says the same ("On a clone of an already-initialized repo this is all init writes"). Replace README.md:171-173 with: "Init writes Coga files and, when missing, `CLAUDE.md` and `AGENTS.md` guides at the project root. Commit the shared files when ready if you use Git. In a clone that already uses Coga, init only records your local identity." The packaged owner `src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md:8-9` ("the agent discovery links") carries the same stale term and should be fixed in the same PR.
Also reported by ca-09 (merged):
  - shard: ca-09
  - class: drift
  - target: README.md
  - area: coga/init
README.md:176-177 says "In an interactive terminal, if exactly one supported CLI is present, init offers to make it your default agent." There is no such offer: `print_agent_scan` (src/coga/commands/init.py:474) "Asks nothing and writes nothing", and the only `typer.confirm` in the file (init.py:438) is for installing supporting tools. When at least one supported CLI is found, `_configure_agent_tables` (init.py:564) comments out the `[agents.*]` tables of the missing CLIs without a prompt, so the first remaining table becomes the default. `coga/init` "Agent CLIs" describes this correctly. Replace the sentence with: "In an interactive terminal, init detects the supported CLIs and, if it finds at least one, comments out the config tables of those it did not find, so a single installed CLI becomes your default agent."

## 21. `coga/launch` says refusals exit 2, but a recorded step-exit failure exits 1

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1417, https://github.com/FastJVM/coga/pull/1419, https://github.com/FastJVM/coga/pull/1422

- shard: ks-13
- class: stale
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md
- area: coga/launch
"Options and exits" ends with "Refusals exit 2. A nonzero agent or script exit propagates." (line 188 area). Launch refuses a ticket holding a `## Step exit failure` record with exit 1: `src/coga/launch.py:437-438` (`_bail(f"Cannot launch ...", exit_code=1)`), and the chain stop before the next step does the same at line 1197. `tests/test_step_scripts.py:264` asserts exit 1 for the relaunch, so the code is deliberate and the prose is wrong. Fix: "Refusals exit 2, except a recorded step `exit` failure, which exits 1." Low severity, one line; fold it into another PR touching this topic.
(ks-13 citation corrections, not new findings: in the `coga/launch` exit-code finding, the sentence is at line 190 and the test assertion at `tests/test_step_scripts.py:261`. In the sandboxes finding, the diff of `91c688048` confirms it removed the peer-review step's "Do not start another `codex review`, `codex exec`, or interactive Codex through your shell tools" and its pointer to `coga/sandboxes`.)
Also reported by ca-05 (merged):
  - shard: ca-05
  - class: drift
  - target: src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md
  - area: coga/launch
`launch/SKILL.md:190` says "Refusals exit 2. A nonzero agent or script exit propagates." A launch refused because the ticket records an earlier `exit` script failure exits 1: `src/coga/launch.py:438` is `_bail(f"Cannot launch {self.ref.id_slug}: {failure}", exit_code=1)`, and `tests/test_step_scripts.py:260-261` asserts that code for `coga launch`. No script runs in that launch, so the propagation sentence does not cover it. Replace the bullet with: "Refusals exit 2, except that a recorded `exit` script failure refuses the launch with exit 1. A nonzero agent or script exit propagates."

## 22. Scheduling topic cites a `## Template errors` section and a `problems:` field that no longer exist

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1407, https://github.com/FastJVM/coga/pull/1412

- shard: ks-07
- class: stale
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md
- area: coga/recurring
In "Failures and exit code", lines 106-109 say a template that cannot be scanned or created "(`## Template errors`: unloadable, malformed or unmigrated state, failed create) logs `failed (<reason>)` and is named on stderr, in the alert and in `problems:`." Nothing in current `src/coga/` writes a `## Template errors` heading or a `problems:` field; a grep finds only this topic and a historical docstring at `src/coga/recurring_runner.py:312`. A scan error now reaches stderr (`recurring.scan_due`), the scan table as `skip (error: ...)` (`recurring_runner.scan_rows`), the `run <period> failed (<reason>)` outcome line, and the `recurring scan skipped N template(s)` alert (`recurring_runner._report_scan`). Fix: drop the `## Template errors` label, keeping the parenthetical list of causes, and replace "in the alert and in `problems:`" with "in the scan table and in the alert".
(ks-07 line-number correction, not a new finding: in the `coga init` inactivity finding, the quoted sentence is at lines 13-14 of that SKILL.md, not 15-16.)
Also reported by ca-06 (merged):
  - shard: ca-06
  - class: drift
  - target: src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md
  - area: coga/recurring
`recurring/scheduling/SKILL.md:105-109` says a template that cannot be scanned or created "(`## Template errors`: unloadable, ...)" is "named on stderr, in the alert and in `problems:`". Both names belonged to the sweep run record that commit `ff7b3bb7d` deleted (it removed the `- problems: N` and `## Template errors` renderers); no code under `src/coga/` writes either now. Today the error goes to stderr (`src/coga/recurring.py:989,993,1013,1088`), the alert (`src/coga/recurring_runner.py:531-535`), the scan table (`scan_rows`) and the outcome line. Replace the sentence with: "A template that cannot be scanned or created (unloadable, malformed or unmigrated state, failed create) logs `failed (<reason>)` and is named on stderr, in the scan table and in the alert."

## 23. Script-tickets says every stateless child defers interrupts; read-only dispatch does not

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1406, https://github.com/FastJVM/coga/pull/1419

- shard: ks-14
- class: stale
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md
- area: coga/script-tickets
"Stateless command help and interrupts" (lines 71-75) says that while a stateless child runs, the parent installs no-op SIGINT/SIGBREAK handlers, "waits without killing it", and forwards SIGTERM once. `src/coga/launch_script.py:265-267` passes `defer_interrupt=not read_only`, with the comment "A command handles its own Ctrl-C; a read-only report does not". So under `coga launch --read-only bootstrap/<name>` (a stateless target, used by the shipped report aliases) the parent installs no handlers, and Ctrl-C makes it kill the child and propagate the interrupt (`src/coga/process_relay.py:23-26` and `66-70`). Stateful `ticket.py` and step scripts take the same non-deferring path, which the topic does not mention. The read-only section of `coga/launch` says nothing about interrupts, and `coga/megalaunch` and `coga/edge-code` cite this section as the owner. Fix: limit the paragraph to ordinary (not read-only) stateless commands and their `--help` runs, and add one sentence: for read-only dispatch and stateful script phases the parent installs no handlers, so Ctrl-C kills the child and stops the launch.

## 24. script-tickets says supervised completion credits the derived agent; code credits the spawned one

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1406, https://github.com/FastJVM/coga/pull/1419

- shard: ca-06
- class: drift
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md
- area: coga/script-tickets
`script-tickets/SKILL.md:106-107` says "a supervised agent completion uses the derived agent only when `COGA_EXPECTED_TASK` matches". `completion_identity` (`src/coga/commands/common.py:78-82`) credits `COGA_EXPECTED_AGENT`, the agent the supervisor actually spawned, and uses the derived operator only when that variable is empty; `src/coga/task_env.py:62-66` states the reason (an `--agent` override can run someone other than the derived operator), and launch sets it at `src/coga/launch.py:1100-1104`. Replace the clause with: "a supervised agent completion credits the agent the supervisor spawned (`COGA_EXPECTED_AGENT`, else the derived agent), and only when `COGA_EXPECTED_TASK` matches and the step is agent-held."

## 25. `coga ticket` authoring edits are published at session end, not left local

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1411, https://github.com/FastJVM/coga/pull/1415

- shard: ca-07
- class: drift
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/SKILL.md
- area: coga/tickets
- owner: local
`coga/tickets/authoring/SKILL.md:78-79` says "New tickets, edits and the interview audit stay local for the operator's Git workflow." Code reality: `coga ticket` expands to `launch bootstrap/ticket --` (`src/coga/aliases.py`, `DEFAULT_ALIASES`), which has no `--read-only` and is not excluded by `_session_exit_wanted` (`src/coga/cli.py:391-417`), so the outermost process runs the session exit, which commits and pushes changed files under `coga/tasks/` and `coga/log/`. `coga/git/session-publish/SKILL.md:10-13` states the same for new tickets and hand edits under `coga/tasks/`. Contexts and workflows the interview creates are not published (`session-publish/SKILL.md:37-39`). Replace the sentence with: "The authoring command itself commits nothing. When the outermost `coga` process ends, the [session publish](../../git/session-publish/SKILL.md) pushes the new and edited tickets and the interview audit to the base, including edits retained after a validation failure. Contexts or workflows the interview created stay local for the operator's Git workflow."

## 26. Ticket and session logs are merged at session publish

Target: `src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1410, https://github.com/FastJVM/coga/pull/1411

- shard: ca-07
- class: drift
- target: src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md
- area: coga/usage
- owner: local
`coga/usage/SKILL.md:36-37` says "A ticket log and a session log each have one writer and are never merged." Code reality: when the remote copy of a log has lines the checkout lacks, `reconcile` calls `_merge_log` (`src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/session_publish.py:396`, called from `reconcile` at 449ff), which keeps the remote log and appends the local additions. This applies to any `events.log` or file under `coga/log/`, and it exists because two checkouts can append to one ticket's log. `coga/git/session-publish/SKILL.md` ("The remote is the truth", log bullet) documents the merge. Replace the bullet with: "Each ticket has its own log and each session its own log. When two checkouts appended to the same log, the session publish keeps the remote copy and appends the local additions, counting each event once ([session publish](../git/session-publish/SKILL.md))."

## 27. ticket-enter README cites a `coga/git` "Session publish" section that moved

Target: `src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/README.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1417

- shard: ks-19
- class: stale
- target: src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/README.md
Lines 20-22 send the reader to (`coga/git`, "Session publish") for the publish base. `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md` has no such section: its headings are Checkout policy, Ticket Git record, Branch to merge and Logs (lines 23, 35, 53, 107), and line 18 only links to the child topic. The publish-base contract is in `coga/git/session-publish` (the "**The remote is the truth.**" and "**publish base**" paragraphs). Replace the citation with `coga/git/session-publish`, the ref the sibling `session-exit/README.md` already uses.

## 28. shipped coga.toml says the idle gate measures human commits; it measures ticket-log activity

Target: `src/coga/resources/templates/coga/coga.toml`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1409, https://github.com/FastJVM/coga/pull/1415

- shard: ca-06
- class: drift
- target: src/coga/resources/templates/coga/coga.toml
- area: coga/recurring
The `[recurring]` comment at `src/coga/resources/templates/coga/coga.toml:100-102` says "Recurring sweeps skip scheduled jobs once no human has committed for `idle_days` days". No commit is read: `check_activity` (`src/coga/recurring_activity.py:26-48`) takes the latest event in the ticket, retired and session logs, excluding `recurring/` and `autofix/` refs, as `coga/recurring/scheduling/inactivity` correctly documents. A repo with recent commits but no ticket events is therefore skipped, contrary to the comment. Replace the first sentence with: "Recurring sweeps skip scheduled jobs once the event logs show no ticket activity (recurring and autofix tickets excluded) for `idle_days` days (default 14), except templates with `run_when_inactive: true`; `0` disables the gate." Found while checking the owned `inactivity` topic, which needs no change.

## 29. Dream still routes `github-*` validator kinds that no code emits

Target: `src/coga/resources/templates/coga/recurring/dream/ticket.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1407

- shard: ks-02
- class: stale
- target: src/coga/resources/templates/coga/recurring/dream/ticket.md
- area: coga/recurring
- owner: local
Dream's Phase 6 list of machine-local validator kinds names `github-*` (`src/coga/resources/templates/coga/recurring/dream/ticket.md:551-552`), and so does `src/coga/resources/templates/coga/recurring/dream/validate-drift/README.md:113-114`. The validator has no such kinds: `src/coga/validate.py` contains no `github` string at all. Commit `1099f14c3` ("Checkpoint plain Git workflow migration") removed both emitters (`kind="github-git-branch-state-only-drift"` and `kind=f"github-{result.name}"`). Fix: drop `github-*` from both prose lists, keeping `missing-user`, `unset-secret-env` and `slack-*`, which are still emitted. In the same PR remove what only supports the dead family: the `kind.startswith("github-")` branch at `validate-drift/run.py:546`, the six `github-*` parameters in `tests/test_dream_validate_drift.py:333-338`, and the literal assertion in `tests/test_dream_worker_templates.py:169`. Low severity: nothing misroutes today, the text just describes a preflight that no longer exists.
Also reported by ca-09 (merged):
  - shard: ca-09
  - class: drift
  - target: src/coga/resources/templates/coga/recurring/dream/ticket.md
  - area: coga/recurring
dream/ticket.md:551-552 and dream/validate-drift/README.md:113-114 list `github-*` among the machine-local validator kinds. `src/coga/validate.py` has no `github-` kind: every `kind=` there is a literal, none starts with `github-`, and `coga validate --help` offers no Git/GitHub probe. In dream/ticket.md:551-552 replace "`missing-user`, `unset-secret-env`, `slack-*`,\n  `github-*` — describe" with "`missing-user`, `unset-secret-env`, `slack-*` — describe". In validate-drift/README.md:113-114 replace "(`missing-user`, `unset-secret-env`,\n`slack-*`, `github-*`)" with "(`missing-user`, `unset-secret-env`,\n`slack-*`)". Leftovers of the same removed probe for the reviewer to drop alongside: the `kind.startswith("github-")` branch in dream/validate-drift/run.py:546, its samples in tests/test_dream_validate_drift.py:333-338, and the "(Opt-in) Git/GitHub auth readiness" line in the src/coga/validate.py:34 docstring.

## 30. Dream's machine-local kind list omits `orphan-tmp` and `launch-work-dir`

Target: `src/coga/resources/templates/coga/recurring/dream/ticket.md`. Overlapping open PRs: https://github.com/FastJVM/coga/pull/1407

- shard: ks-01
- class: stale
- target: src/coga/resources/templates/coga/recurring/dream/ticket.md
- area: coga/recurring
Phase 6 of the Dream template (line 551) lists the validator kinds that describe the operator's machine and therefore get no ticket: `missing-user`, `unset-secret-env`, `slack-*`, `github-*`, plus a config-only `unresolvable-step-assignee`. The same list is repeated in `src/coga/resources/templates/coga/recurring/dream/validate-drift/README.md` ("Where `human-needed` goes", line 113). Two current machine-local kinds are missing. `src/coga/validate.py` `_check_run_state` emits `orphan-tmp` (under `--fix`, a warning for each failed launch-scratch deletion) and `launch-work-dir` (an unverifiable work directory, from `RunStateError`). `validate-drift/run.py` `classify_issue` classifies both `human-needed`; its `orphan-tmp` remediation says "It is machine-local ... Nothing to commit" and its `launch-work-dir` remediation asks the operator to verify the work directory. Read literally, the next Phase 6 bullet ("Group the remaining `human-needed` issues that need a committed-state decision by `kind`") leaves these two in neither group, or files a repo ticket for a condition on one machine. Fix: add `orphan-tmp` and `launch-work-dir` to the machine-local list in the Dream template, and make the README list match (or have the README name the class and link to Phase 6 instead of repeating the list). Owner search: grep of `coga/tasks/` for both kinds found no open ticket covering this; the open `apply-dream-2026-w52-doc-corrections-that-overlap` only mentions an `orphan-tmp` warning in a check receipt.
