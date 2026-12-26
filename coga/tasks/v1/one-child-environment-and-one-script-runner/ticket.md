---
title: One child environment and one script runner
status: active
owner: nicktoper
created: 2026-12-25 15:14
agent: claude
contexts:
- coga-dev/principles
- coga/script-tickets
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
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
    assignee: owner
step: 4 (review)
---

## Description

Coga is hackable by design, so the code a person must read to change how it
runs things has to stay small. Today three functions in `launch_script.py`
start scripts through six code paths, and five places keep their own copy of
the list of session variables to remove from a child's environment. Adding a
variable means finding every copy. Leave one runner and one list, with no
change in behavior.

This is the first of two tickets. `v1/04-script-or-agent-one-executor-model-and-one-launch`
builds the single launch loop on top of it.

### Acceptance criteria

- [ ] `task_env.py` owns the names of every variable that identifies a Coga
  session: `TASK_ENV_KEYS`, plus a new `SUPERVISOR_ENV_KEYS` holding
  `COGA_SUPERVISED`, `COGA_DONE_SENTINEL` and `COGA_EXPECTED_TASK`,
  `_STEP` and `_AGENT`. `repl_supervisor` imports the constants from there.
- [ ] `task_env.clear_launch_env(env)` removes both groups in place, and
  `task_env.clear_task_env(env)` removes only `TASK_ENV_KEYS`. Neither touches
  `COGA_SESSION_ROOT`, `COGA_SESSION_ID` or `COGA_SESSION_NESTED`: they tell a
  nested `coga` command that it is nested.
- [ ] No copy of the list is left. `rg -n "in \(?\*?TASK_ENV_KEYS" src` matches
  only `task_env.py`, and
  `rg -n "COGA_SUPERVISED|EXPECTED_(TASK|STEP|AGENT)_ENV"` finds nothing in
  `launch_script.py`, megalaunch's `ticket.py` or close-merged's `ticket.py`.
- [ ] Everything `launch_script.py` starts goes through
  `process_relay.run_foreground_child`. The file contains no `subprocess.run`
  or `subprocess.Popen`, and `_relay_stderr` is gone from it. `format_bridge.py`
  starts scripts of its own; leave it alone, because it is temporary and goes
  away after 2027-01-31.
- [ ] Failure evidence is unchanged: a failing stateful script still leaves its
  redacted last traceback, or last line, in `events.log`, and an `exit` script's
  standard error still reaches its `on_stderr` callback line by line. `enter`
  and the session exit script still write straight to the terminal.
- [ ] Interrupt behavior is unchanged for each kind of script, as listed under
  Proposed shape. A test covers Ctrl-C on a stateful script: the child is not
  left running, and the launch or megalaunch run stops rather than moving on.
- [ ] No test asserts less than before. Tests change only for moved names and
  the new return type.
- [ ] The PR reports `git diff --stat` for `src/coga`. Production lines go down.
- [ ] `python -m pytest` passes and `coga validate --json` reports no errors.

### Proposed shape

**Environment.** Keep the two credential policies in `config.py` as they are.
`build_launch_env` resolves the ticket's secrets. `step_script_env` resolves
nothing and removes the credentials of an outer launch. They are different on
purpose, so do not merge them behind one builder. Every child environment is
then built in the same order: choose the base, `clear_launch_env`, apply task
metadata if there is a target, add the caller's own extras.

| Site | Base | Clears | Then adds |
| --- | --- | --- | --- |
| `launch_script.run_script_phase` | `build_launch_env` | both | task metadata, empty `COGA_DONE_SENTINEL`, `COGA_SCRIPT_TASK`, tmp; `COGA_INVOCATION_CWD` if stateless; `COGA_SCRIPT_READ_ONLY` if read-only |
| `launch_script.run_launch_hook` | `step_script_env` | both | task metadata, tmp |
| `session.session_exit_env` | `step_script_env(None)` | both | `COGA_COGA_OS_ROOT`, tmp |
| `launch_script.run_bootstrap_script_help` | `os.environ` | both | `COGA_SCRIPT_HELP`, tmp; `PYTHONIOENCODING` on Windows |
| megalaunch `invoke_ticket_authoring` | `os.environ` | both | `COGA_AUTHORING_EXISTING_TARGET` |
| close-merged `mark_done` | `os.environ` | both | nothing |
| `recurring_checkout.detach_from_invoker` | `os.environ` itself | task only | nothing |

`run_hook_script` then stops clearing variables, because both of its callers
hand it a clean environment. `apply_task_env` calls `clear_task_env`. It must
not clear the supervisor group: an agent's environment keeps the
`COGA_EXPECTED_*` values that name its own session.

An empty `COGA_DONE_SENTINEL` is not the same as an unset one. Empty says that
nobody is waiting for a completion signal. Keep it for the script phase.

**Runner.** Extend the existing function rather than adding a module:

    def run_foreground_child(argv, *, cwd, env, on_stderr=None,
                             defer_interrupt=False) -> int

It returns the exit code with `128 + N` normalization. The second value of
today's tuple is unused by every caller. `on_stderr` relays standard error to
the terminal live and passes on whole lines, which is `_relay_stderr` moved.
The traceback and redaction logic in `_run_teeing_stderr` stays in
`launch_script.py` as the line callback.

`defer_interrupt` selects between the two behaviors that exist today:

- **True**, for a stateless command script, its `--help`, and guided authoring
  started by megalaunch. The child handles Ctrl-C, the parent waits, and
  SIGTERM is forwarded once.
- **False**, for a stateful script, an `enter` or `exit` script, and read-only
  dispatch. The parent installs no signal handlers. On `KeyboardInterrupt` it
  gives the child 0.25 s, kills it and re-raises. On any other exception,
  including the `SystemExit` that launch's own handlers raise, it kills the
  child at once and re-raises. Megalaunch depends on this: if a
  stateful script absorbed Ctrl-C, the queue would go on to the next ticket.

Today's `defer_interrupt=False` branch has no callers, so it can be redefined.

### Out of scope

- The step loops, launch options and megalaunch's chain. Those are v1/04.
- What a script may do, exit codes, and the meaning of any `COGA_*` variable.
- The done signal. It stays (owner decision, 2026-12-25).
- `push-and-open-pr` and `merge-pr`, which set an empty sentinel for one
  nested command. That is not a scrub.

## Context

Facts checked against `main` at df1d2c678 on 2026-12-25.

- The five copied lists are in `launch_script.run_script_phase`,
  `launch_script.run_hook_script`, `launch_script.run_bootstrap_script_help`,
  and the packaged `megalaunch/ticket.py` (`invoke_ticket_authoring`) and
  `close-merged/ticket.py` (`mark_done`). `session.session_exit_env` and
  `recurring_checkout.detach_from_invoker` clear only `TASK_ENV_KEYS`.
- The six script paths are three in `run_script_phase` (stateless, read-only,
  stateful), two in `run_hook_script` (with and without `on_stderr`), and one
  in `run_bootstrap_script_help`.
- `repl_supervisor.emit_done_marker` treats an unset sentinel and an empty one
  differently, which is why the table above keeps the empty value.
- Packaged edge scripts may import `src/coga/`; nothing in `src/coga/` may
  import a file under `resources/templates/` (AGENTS.md, microkernel rule).
- `coga-dev/internals/agent-spawn` (`docs/contexts/coga-dev/internals/agent-spawn/SKILL.md`)
  is cited, not attached: read "Order inside one call" for why the spawn keeps
  the `COGA_EXPECTED_*` values. Update it if a named function moves. Also check
  `coga-dev/codebase` for the module descriptions.

Tests most affected: `tests/test_launch_script.py`, `tests/test_env_isolation.py`,
`tests/test_step_scripts.py`, `tests/test_session_exit.py`,
`tests/test_megalaunch.py`.

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, stale notes, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal stub has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: active                         # CLI state: active, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
    agent: codex                           # Optional configured main agent; launch supplies the default if absent.
    contexts:                              # Optional knowledge to include in every launch; attach only what is needed.
      - service/retries
    workflow: code/with-review             # Bare reference or null; launch freezes it into the mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow and a non-empty Description must be in place before launch.
Creation with --workflow, or launching with a bare reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      enter: git/ticket-enter              # Optional step scripts: run.py before each step,
      exit: git/ticket-exit                #   and after each step change.
      steps:
        - name: implement                  # Ordered step name.
          contexts:                        # Optional procedure contexts for this step; else its inline section.
            - coga/steps/code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                      # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
A workflow run: selects a script for its step. A sibling ticket.py supplies the default script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents launch while it is empty. Actual
values live below the extensions marker comment in the YAML header. Preserve
them; do not invent extension fields or change their definitions in config.

The recurring runner writes delegate on recurring run tickets. It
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

Optional ## Blockers, ## Blocker reminders and ## Blocker checks are
CLI-maintained. Preserve blocker IDs, timestamps, actor names, resolved
answers, reminder fingerprints with last_reminded timestamps, and ask keys
with last_checked timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

pr: https://github.com/FastJVM/coga/pull/1418
reviewed: e302e3872340a9917210df588e880cb96d735939
branch: coga/v1-one-child-environment-and-one-script-runner
base: main
remote: origin

## Handoff

- Codex reviewed Claude's implementation and pushed the rebased branch with two corrections. The PR record covers both fixes and current verification. No unresolved findings.
- Interrupt tests set Python's default SIGINT handler because earlier in-process launches can leave the launch handler installed.
- Native Windows and macOS checks are deferred to release.

## PR

```yaml
title: "Centralize child environment cleanup and script execution"
author: claude
author_evidence: "Claude Code (Opus 5.6) implemented the refactor. Codex contributed the two review fixes\
  \ and regression tests."
head: e302e3872340a9917210df588e880cb96d735939
base: 5c55b7d59b51329d92a0ce749c85c0a525a5c910
depth: deep
rationale: "Every script launch depends on this code. Review how an interrupt stops the megalaunch queue\
  \ and how agent spawns retain the expected task, step and agent."
implementation: "task_env owns task and supervisor keys. Scripts clear both groups while agents retain\
  \ supervisor identity. The two credential policies are unchanged. All launch_script paths use run_foreground_child.\
  \ It defers console interrupts for stateless commands and help, and megalaunch uses the same policy\
  \ for guided authoring. Other callers propagate exceptions after child cleanup. Only the stderr relay\
  \ needs explicit Ctrl-C grace because Popen.wait provides its own.\n\n`git diff --stat` for `src/coga`\n\
  \n    src/coga/launch_script.py                          | 126 +++++----------------\n     src/coga/process_relay.py\
  \                          |  81 ++++++++++---\n     src/coga/recurring_checkout.py                \
  \     |   5 +-\n     src/coga/repl_supervisor.py                        |  33 ++----\n     .../coga/bootstrap/close-merged/ticket.py\
  \          |  12 +-\n     .../templates/coga/bootstrap/megalaunch/ticket.py  |  13 +--\n     src/coga/session.py\
  \                                |   5 +-\n     src/coga/task_env.py                               |\
  \  54 ++++++++-\n     8 files changed, 160 insertions(+), 169 deletions(-)"
deviations: "Three read-only tests now stub the shared runner. The unused termination flag disappeared\
  \ with the tuple return, and tests still verify one SIGTERM forward and handler restoration. New tests\
  \ cover interruption during cleanup and callbacks that evaluate to false."
limitations: "Native Windows and macOS verification is deferred to release. The new real-process runner,\
  \ launch and megalaunch interrupt tests skip Windows because they send POSIX signals to the parent and\
  \ probe the child PID. Mocked cleanup tests run on all platforms. The Python 3.11 run covered six affected\
  \ test modules."
files:
  docs/contexts/coga-dev/codebase/SKILL.md: "Describe what task_env and process_relay now own."
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: "Say why the spawn clears only the task group."
  docs/contexts/coga-dev/microkernel/SKILL.md: "Name the one scrub and the one runner in the source map."
  docs/contexts/coga-dev/testing/SKILL.md: "Name both groups a new launch-owned variable can join."
  src/coga/launch_script.py: "Start every child through run_foreground_child; drop its env lists and stderr\
    \ relay."
  src/coga/process_relay.py: "Run foreground children, relay complete stderr lines, and kill and reap\
    \ interrupted children even if the grace wait is interrupted."
  src/coga/recurring_checkout.py: "Use clear_task_env."
  src/coga/repl_supervisor.py: "Import the supervisor variable names from task_env."
  src/coga/resources/templates/coga/bootstrap/close-merged/ticket.py: "Use clear_launch_env."
  src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py: "Use clear_launch_env and the new\
    \ return type."
  src/coga/session.py: "Clear both groups for the session exit script."
  src/coga/task_env.py: "Own every session variable name and the two clearing helpers."
  tests/conftest.py: "Derive the suite's scrub from SUPERVISOR_ENV_KEYS."
  tests/test_authoring.py: "New return type."
  tests/test_env_isolation.py: "Cover both clearing helpers, including that COGA_SESSION_* survives."
  tests/test_launch_script.py: "Check the new runner interface, callback delivery, interrupted cleanup\
    \ and a real stateful launch."
  tests/test_megalaunch.py: "Ctrl-C on a stateful script ends the run before the next ticket."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: e302e3872340a9917210df588e880cb96d735939
  base: 5c55b7d59b51329d92a0ce749c85c0a525a5c910
  detail: "Codex reviewed the full base-to-head diff and traced all callers, identity and credential boundaries,\
    \ failure redaction and signal handling. Separate session from Claude. I wrote and self-reviewed corrections\
    \ 808dec5bd and e302e3872. Before the fixes a second SIGINT could leave a child running, the normal\
    \ wait could grant grace twice, and an empty callable collector lost stderr. Regression tests failed\
    \ before each fix and passed afterward. The real-process probe confirmed all four single and double\
    \ SIGINT cases reaped their children, with about 0.25 s for a single interrupt. No unresolved findings."
checks:
- command: "export PYTHONPATH=$PWD/src TERM=dumb\nfiles=(tests/test_*.py)\necho \"${#files[@]} test files\"\
    \nstart=$SECONDS\npids=()\nfor i in {0..7}; do\n    group=()\n    for ((j=i; j<${#files[@]}; j+=8));\
    \ do group+=(\"${files[j]}\"); done\n    .venv/bin/python -m pytest -q -p no:cacheprovider \"${group[@]}\"\
    \ >\"$TMPDIR/review-$i.log\" 2>&1 &\n    pids+=(\"$!\")\ndone\nfailed=0\nfor pid in \"${pids[@]}\"\
    ; do wait \"$pid\" || failed=1; done\ntail -n 2 \"$TMPDIR\"/review-*.log\necho \"$((SECONDS-start))\
    \ seconds\"\nexit \"$failed\""
  status: passed
  head: e302e3872340a9917210df588e880cb96d735939
  base: 5c55b7d59b51329d92a0ce749c85c0a525a5c910
  detail: "Pop!_OS 24.04 LTS, CPython 3.12.12. All 91 files in eight parallel groups. 3,373 passed, 27\
    \ skipped, 0 failed in 75 s."
- command: "PYTHONPATH=$PWD/src TERM=dumb \"$TMPDIR/py311/bin/python\" -m pytest -q -p no:cacheprovider\
    \ tests/test_launch_script.py tests/test_env_isolation.py tests/test_step_scripts.py tests/test_session_exit.py\
    \ tests/test_megalaunch.py tests/test_authoring.py"
  status: passed
  head: e302e3872340a9917210df588e880cb96d735939
  base: 5c55b7d59b51329d92a0ce749c85c0a525a5c910
  detail: "Pop!_OS 24.04 LTS, CPython 3.11.15. 346 passed, 0 skipped, 0 failed in 97.00 s."
- command: "PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --json"
  status: passed
  head: e302e3872340a9917210df588e880cb96d735939
  base: 5c55b7d59b51329d92a0ce749c85c0a525a5c910
  detail: "149 OK, zero errors and two unrelated large-blackboard warnings."
- command: "git diff --check origin/main...HEAD\ngit diff --stat origin/main...HEAD -- src/coga\nrg -n\
    \ \"in \\(?\\*?TASK_ENV_KEYS\" src\nrg -n \"COGA_SUPERVISED|EXPECTED_(TASK|STEP|AGENT)_ENV\" src/coga/launch_script.py\
    \ src/coga/resources/templates/coga/bootstrap/{megalaunch,close-merged}/ticket.py\nrg -n 'subprocess\\\
    .(run|Popen)|_relay_stderr' src/coga/launch_script.py"
  status: passed
  head: e302e3872340a9917210df588e880cb96d735939
  base: 5c55b7d59b51329d92a0ce749c85c0a525a5c910
  detail: "No whitespace errors. Production shrank by nine lines. Only task_env.py iterates TASK_ENV_KEYS.\
    \ Neither forbidden pattern was present."
```
