---
title: Find and sort every bug in running a third agent (OpenCode)
status: active
owner: nicktoper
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
  - name: open-pr
    assignee: agent
    requires: pr
  - name: review
    assignee: owner
step: 7 (review)
agent: claude
---

## Description

Find the bugs that appear when Coga runs a third agent. The main output is a bug list: every scenario in the list below either passes or has a bug fixed here or filed as its own ticket. Use OpenCode with one of its own free models, which needs no OpenRouter key. Adding the config key and documenting how to add an agent support that goal; one successful launch is not enough.

One blocker is already known and is fixed first, because it hides every other bug. Coga passes the composed prompt as a positional argument, and OpenCode reads its positional as a directory to open, so every launch fails. OpenCode takes the prompt through `--prompt`, once, and has no flag for a system prompt. Coga therefore needs a config key naming the prompt flag, and must send the prompt and an interview kickoff as one message when the agent has no separate channel for the prompt.

Then work in rounds, all inside the `implement` step: run every scenario, log the bugs, fix the blockers, and run the whole list again. Stop after a full round with no new bug and no open blocker, or after round 3. If round 3 still found a new bug or left a blocker open, ask nicktoper.

### Acceptance criteria

Code:

- [x] `[agents.<name>]` accepts an optional string `prompt_flag`, default empty. A non-string fails config load with the same style of message as `launch_args`. With it unset, `claude` and `codex` argv are unchanged.
- [x] With `prompt_flag` set, an ordinary launch builds `<cli> [launch_args] [name_flag title] [session_id_flag id] <prompt_flag> <prompt>`.
- [x] When a discussion session has no `discussion` template (configured or built in), the kickoff is joined to the end of the prompt, on its own last line, and sent as one message. This holds with or without `prompt_flag`.
- [x] When a `discussion` template applies, the prompt still goes through it and the kickoff stays a separate message, preceded by `prompt_flag` when that is set.
- [x] POSIX and Windows order the arguments the same way, from the same function, for the same form of prompt (inline text or pointer). A Windows `.cmd` agent with a merged kickoff is not refused for a raw line break.
- [x] The `command:` line printed at launch does not print the prompt text, including when the kickoff is merged into it.
- [x] No code branches on the name `opencode`. `AGENT_CLIS`, the packaged tables, `DEFAULT_DISCUSSION_TEMPLATES` and `usage.parser_key_for_cli` still know two agents.
- [x] The new tests need no network, credential or installed OpenCode.

Registry parity:

- [x] A test in `tests/test_dependencies.py` fails, naming the fix, unless the packaged live `[agents.*]` names in file order equal `[a.name for a in AGENT_CLIS]`, each table's `cli` equals its name, and each table's `file` is in `init._AGENT_GUIDE_FILES`. A missing `agents`, `cli` or `file` gives that repair message, not a `KeyError`.
- [x] Temporarily adding `AgentCLI("gizmo")` makes that test, run by node ID, fail with its missing-table message. Report the output in the PR; do not commit the record.
- [x] The comment above `AGENT_CLIS` no longer says a new agent is one edit. It says the packaged table must follow the record and that the parity test enforces it. The `AgentCLI` docstring's `cli`-equals-name paragraph points at the test.

Bug hunt, following "Scenarios" and "Rounds" in Context:

- [x] `bugs.md`, beside this ticket, records every scenario in every round as pass, bug or not run, with a reason for each "not run", plus the OpenCode version, model, date and tested commit of each round.
- [x] Every bug in `bugs.md` has reproduction steps, expected result, actual result, and an outcome: fixed here (with its test), or the slug of its ticket.
- [x] The last round ran the full list and found no new bug and no open blocker. If round 3 does not reach that, nicktoper decided what happens next and the decision is recorded.
- [x] If argument building, spawning, supervisor or config code changes after the last round, including in `peer-review`, the affected scenarios (at least 1, 2 and 7) are run again and recorded in `bugs.md` with the new commit.
- [x] `live-setup.sh` builds everything the scenarios need with one `source`, and never uses a hosted Git remote.
- [x] Every bug not fixed here has its own launchable ticket: description, workflow, and a link back to its reproduction copied into the body.

Handoffs and docs:

- [x] A test loads three agents with the snippet's `peer` values and resolves `other-agent` as claude → codex, codex → claude, opencode → claude.
- [x] `coga/configuration` explains how to add an agent end to end, with OpenCode as the worked example and its limits listed. The other docs named in Context are updated.
- [x] nicktoper has the `coga.local.toml` snippet from Context, with a note to apply it only once their installed Coga includes `prompt_flag`.
- [x] `python -m pytest` and `coga validate --json` pass.

### Proposed shape

1. **Config** (`src/coga/config.py`). Add `prompt_flag: str = ""` to `AgentType` and to `_ALLOWED_AGENT_KEYS`. Validate and pass it through in `_parse_agents`, as `launch_args` is.
2. **Argv** (`src/coga/launch.py`). Give `_agent_command_parts` and `build_agent_command` a `kickoff: str | None = None` parameter, and make `_agent_command_parts` the only place that positions it:
   - With a discussion template: `[cli, launch_args, discussion tokens]`, then `[prompt_flag, kickoff]` if there is a kickoff.
   - Without one: `[cli, launch_args, name, session id, prompt_flag, prompt + kickoff]`.

   Split `prompt_flag` with `shlex`, as `name_flag` is, and omit it when empty.
3. **Callers** (`src/coga/launch.py`). Remove the separate kickoff appends in `spawn_agent_session` (`cmd.append(kickoff)`) and in `_plan_windows_agent_command` (`parts_for`), and pass `kickoff` down instead.
4. **Joining.** Concatenate with no added separator. `spawn_agent_session` always ends the prompt with the launch marker and a newline, and `_prompt_pointer` ends with its own separator (U+2028 for Windows batch files). The kickoff therefore starts its own line, and a batch pointer gains no raw newline.
5. **Console line.** In `_format_agent_command_for_console`, replace the prompt wherever it occurs inside a token, not only when the token equals it. This also stops Codex discussion launches from printing the full prompt inside `developer_instructions=`.
6. **Interview text.** `coga/tickets/authoring/interview` says "Your first user turn is a kickoff token". Add that, for an agent without a separate system prompt, the token is the last line of the first message.
7. **Parity test and comments**, as listed above.
8. **Scenario setup.** Extend `live-setup.sh` so one `source` per round builds the disposable repo with the tickets and workflows the scenarios need.
9. **Rounds**, as described in Context.
10. **Docs**, using what the rounds showed, then the PR.

Tests to add or extend: `tests/test_config.py` (key accepted, wrong type refused, local overlay); `tests/test_launch.py` (argv with the flag, merged kickoff with and without the flag, template plus flag, console line, `spawn_agent_session` end to end with a fake run); `tests/test_repl_supervisor_nt.py` or `tests/test_launch.py` (Windows plan with a merged kickoff on a `.cmd` agent; call `launch._plan_windows_agent_command` directly, because the `_parts_for` helper in `tests/test_repl_supervisor_nt.py` appends a kickoff itself); `tests/test_ticket.py` (authoring with a `prompt_flag` agent); and a peer-resolution test beside the existing `resolve_other_agent` tests. Existing expectations for `claude` and `codex` must not change.

### Out of scope

- A separate loop ticket. Coga workflows only move forward and recurring jobs run on a calendar, so the rounds live in this ticket.
- Fixing non-blocking bugs here. They get tickets.
- Live runs on Windows or macOS. Windows gets argument tests only, and the docs say OpenCode was run live on Linux only.
- Shipping OpenCode in `AGENT_CLIS` or a packaged table, or having `coga init` detect it.
- Generating `[agents.*]` tables from the registry.
- Parsing OpenCode's transcripts for usage. Unknown usage is acceptable; document it.
- Making `coga chat` and `coga ticket` agent-agnostic (v1/08). This ticket uses `--agent`.
- Delivering the prompt to OpenCode as a system prompt through its config or environment variables.
- `init._INIT_IGNORE`'s literal `.claude`/`.codex` entries: a CLI name does not determine its state directory.

## Context

### OpenCode behaviour, tested in the design step (2026-12-26, version 1.18.9, Linux)

These ran in a scratch directory with synthetic prompts, on `opencode/nemotron-3.5-lightning-free` unless noted.

- `opencode -m <model> --prompt "<text>"` opens the interactive screen and submits the prompt by itself. Newlines survive.
- The agent's shell commands inherit the environment it was launched with, so no equivalent of Codex's `--no-daemon` is needed. `opencode/deepseek-v4.1-flash-free` passed the same check.
- Under Coga's own `repl_supervisor.run_with_done_marker`, an agent-run `emit_done_marker` closed the session: outcome `done`, exit 0, no process left behind.
- A 112 KB prompt arrived whole.
- A prompt ending in `Begin (new ticket)` produced the right greeting, so merging the kickoff works.
- Reading a file outside the repo stops on a permission question. This affects prompts over `launch._MAX_PROMPT_ARG_BYTES` (120,000 bytes), which Coga delivers as a pointer to a temp file.
- That file sits directly in the shared temp directory (for example `/tmp/coga-<slug>-<random>.md`), and OpenCode asks for its parent directory, `/tmp/*`. An earlier draft suggested allowing `/tmp/coga-*/**`; that rule does not match. Do not recommend allowing all of `/tmp`. Document the permission question as a limit.

### Free models and their data terms

From <https://opencode.ai/docs/zen/> on 2026-12-26, read through a page summary, so nicktoper should confirm on the page:

- `opencode/deepseek-v4.1-flash-free`: zero retention, no training. **Used in the snippet and the live test.**
- `opencode/nemotron-3.5-lightning-free`: trial use only, logged, used to improve NVIDIA products; no personal or confidential data.
- Several others (`big-pickle`, `iceman-free`, `flint-v1.1-free`) say data may be used to improve the model.

All are offered for a limited time and the list changes; `opencode models opencode` prints the current one.

### Scenarios

Run each with OpenCode in the disposable repo. Expected results are in the right column; anything else is a bug.

| # | Scenario | Expected |
| --- | --- | --- |
| 1 | `coga launch write-hello` | Creates `hello.txt`, runs `coga bump` itself, bump credited to `agent:opencode`, session closes on its own, no "saw no done signal" warning, stops at the owner step |
| 2 | Prompt delivery, checked on scenario 1's session | The received message equals the composed prompt through its final `coga-launch:` marker. `opencode export <session>` may give the received text. A created file alone does not prove this |
| 3 | A ticket with two OpenCode steps in a row | The second session starts by itself and sees the first one's blackboard notes |
| 4 | `other-agent` handoffs, OpenCode to Claude and Claude to OpenCode (give Claude `peer = "opencode"` for the second) | Each launches the right agent and credits it |
| 5 | A ticket that must run `coga block`, then `coga unblock <slug> --answer ...` and a relaunch | Blocks with its reason, session closes, the relaunch uses the answer |
| 6 | `coga chat --agent opencode` | Opens, answers one question, exits cleanly |
| 7 | `coga ticket --agent opencode`, with no target, a new title and an existing slug | Opens with the matching greeting each time |
| 8 | `coga megalaunch --agent opencode` over a directory of two tickets, with `default_agent = "claude"` so a broken `--agent` shows | OpenCode runs both in order and the summary is correct. `--agent` covers only the first launched step of each ticket |
| 9 | `coga recurring launch <name> --agent opencode`, on a tiny agent-backed job made by the setup script | Runs in its temporary worktree, finishes its period and pushes the result to the local remote |
| 10a | A prompt over 120,000 bytes, attended | One permission question, then the full prompt is read |
| 10b | The same prompt through megalaunch with a short `COGA_REPL_LIVENESS_INTERVAL`, followed by a second ticket | The stalled session is stopped with a clear reason and the queue continues to the second ticket |
| 11 | Unknown model name; `opencode` not on `PATH`; quitting OpenCode before the bump | A clear error or warning, ticket state unchanged, no process left behind |
| 12a | A long ticket with a short `--session-limit` | The wrap-up request reaches OpenCode, which writes a handoff and runs `coga block` |
| 12b | The same, on a ticket that keeps the agent from answering (for example a long foreground `sleep`) | Coga stops the session at the limit, with a clear reason and no process left behind |
| 12c | A short `--liveness-interval` on a ticket that leaves the agent idle | The check reaches OpenCode, its reversed-code answer is recognised, and the session continues. An unanswered check stops the session after 120 seconds. Terminal output resets the quiet timer, so if OpenCode's screen animates while idle, the check may never fire: that is a bug to log |
| 13 | `coga usage`, `coga status` and `coga validate --json` after the runs | OpenCode sessions are counted in the `unknown` column and add nothing to token totals; no new validation issue |
| 14 | A `direct/body` ticket | OpenCode finishes it with `coga mark done` and the session closes |
| 15 | A ticket whose title and description contain quotes and start with a dash | Launches normally and the text arrives unchanged |
| 16 | Ctrl-C during a session | Same outcome as with Claude: terminal usable, ticket state intact, no process left behind |

These are known limits, not bugs: unknown usage, the prompt showing as the first chat message, `coga init` not detecting OpenCode, and the permission question in scenario 10. A poor answer from the free model is a bug only if Coga caused it; retry once, then note it.

### Rounds

An agent cannot run `coga launch` from inside a launch, so nicktoper starts each round. The implementer first commits the code, then asks nicktoper to run this from their own terminal, followed by the scenario commands in order:

```bash
source /home/n/Code/coga/coga/tasks/v1/09-make-adding-a-third-agent-one-registry-edit/live-setup.sh /home/n/Code/coga
```

`source` keeps the branch's `coga` first on `PATH` and turns off OpenCode's import of `~/.claude` for that shell. Give nicktoper one short copy-paste list per round, with the exact seconds for scenarios 10b and 12. Wait in the session while a round runs; use `coga block` only if nicktoper asks to pause. Scenarios 6, 7, 10a, 11 and 16 need someone at the keyboard. Read `events.log`, the session logs and the created files yourself instead of asking nicktoper to report them. Scenario 4 also uses nicktoper's Claude account.

For how these paths should behave, read `coga/launch`, `coga/megalaunch`, `coga/recurring` and `coga/git` (cited, not attached).

After each round, sort every new bug:

- **Blocker:** it stops another scenario from running, or loses or corrupts ticket state. Fix it here with a test, then run the full list again.
- **Anything else:** file it with `coga create "bugs/<title>" --workflow code/with-review --description "..."`, then edit the ticket body to add the reproduction (`--description` refuses `## ` headings). Check `coga/tasks/bugs/` first so a bug found twice gets one ticket. It counts as known in later rounds.

A fix must work for any agent, with no branch on the name `opencode`. If a blocker needs a design change beyond `prompt_flag`, ask nicktoper before building it. Delete each disposable repo once its evidence is in `bugs.md`.

`live-setup.sh` currently covers scenario 1 only. It was rehearsed up to launch, without the `prompt_flag` line, which the current code rejects. Extend it to add a local bare `origin` and push `main` (`recurring_checkout.run_in_worktree` refuses a repo with no remote), commit and push a small agent-backed job under `coga/recurring/` (the shipped agent jobs clean up whole repos or open PRs), and generate the oversized context for scenario 10. The two-step workflow is deliberate: `direct/body` finishes with `coga mark done`, which would not prove a bump.

### Snippet for nicktoper

Apply to `coga/coga.local.toml` only after this change is merged and the installed Coga includes it; an older Coga rejects the unknown key `prompt_flag` and every command fails. Agents do not edit that file.

```toml
[agents.claude]
peer = "codex"

[agents.codex]
peer = "claude"

[agents.opencode]
cli = "opencode"
file = "AGENTS.md"
launch_args = "-m opencode/deepseek-v4.1-flash-free"
prompt_flag = "--prompt"
peer = "claude"
```

The `claude` and `codex` peers are required: with three types configured, `bump.resolve_other_agent` refuses an `other-agent` step whose main agent has no `peer`. The design step confirmed that these values resolve correctly. If a table already exists in the file, add the key to it instead of repeating the header. The two peer-only tables extend complete `claude` and `codex` tables in `coga/coga.toml`; if either is commented out there, its overlay also needs `cli` and `file`.

### Decisions already made

- Confirmed by nicktoper on 2026-12-26: Coga ships the general support and docs, while the agent stays in nicktoper's `coga.local.toml`. The cost is that `coga init` will not detect OpenCode. Registry parity stays in this ticket.
- Confirmed by nicktoper on 2026-12-26: finding bugs is the deliverable. Blockers are fixed here and other bugs get their own tickets, so the PR stays small but some bugs may be open when this ticket closes.
- `opencode/deepseek-v4.1-flash-free` is accepted for the disposable repo only. Using it on real repo content is a separate decision for nicktoper.
- The composed prompt showing as OpenCode's first message is accepted and documented. Injecting it through OpenCode's config would need a second mechanism for one agent.
- Use a `prompt_flag` key rather than ending `launch_args` with `--prompt`: that puts the title and session flags between the flag and its value, and cannot carry a kickoff.
- Merging the kickoff applies to every agent without a discussion template, because a CLI cannot be assumed to accept two positionals.
- Keep the packaged tables hand-written, because their comments matter and `init._configure_agent_tables` edits the file in place.
- No credential is needed. If a fallback model needs a key, never put it in the repo, ticket or logs.

### Documentation to update

- `src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md`: add `prompt_flag` to the key table, and an "Adding another agent" section after "Choosing an agent". Cover the local table, how to tell which prompt flag a CLI needs, checking that its shell inherits `COGA_*`, setting `peer` on every type, and verifying with a small ticket. Limits to list: the prompt appears as the first chat message, so chat and interview sessions start with a model reply and are titled from the prompt; usage is unknown; `coga init` does not detect the agent; prompts over 120,000 bytes stop on a permission question, so they need someone present; any other limit or open bug the rounds found; free models change, and prompts carry repo content to the provider.
- `src/coga/resources/templates/coga/coga.toml`: explain `prompt_flag` in the key comments.
- `src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/interview/SKILL.md`: the kickoff wording.
- `docs/contexts/coga-dev/internals/agent-config/SKILL.md` and `docs/contexts/coga-dev/internals/agent-spawn/SKILL.md`: the key, the argv shape, and who positions the kickoff.
- `docs/contexts/coga-dev/codebase/SKILL.md`: one sentence on the registry and its parity test.

`coga/coga.toml` cites a `coga/agents` topic that no longer exists; a separate `_v2` ticket covers that pointer, so do not recreate the topic.

<!-- coga:blackboard -->

## Dev

pr: https://github.com/FastJVM/coga/pull/1420
branch: coga/v1-09-make-adding-a-third-agent-one-registry-edi
base: main
remote: origin
reviewed: 44f744f5e69837f7799666811b9cf8bfc20a0d7f

## Handoff

- Codex approved and pushed `44f744f5e` on 2026-12-26. The rebase preserved
  both Claude patches. The only change under src, tests or docs since round 2
  is the configuration guide. No runtime change triggered a live rerun.
- `bugs.md` covers two full rounds. B1 was fixed in `e1eb44af7`. B2–B5 have
  tickets with reproductions. B5 is the silent fallback seen in both rounds
  of scenario 11, reclassified in review because a warning was expected.
  No new issue in round 2 and no open blocker.
- Review corrected the guide and scenario 10a instructions to use "Allow
  once" per read. "Allow always" can cover the shared temp directory.
- Grant, 2026-12-26: nicktoper allowed the implementing agent to run the
  scenario launches in disposable repos. Only synthetic data was approved.
- After merge, apply the snippet in Context only when the installed Coga
  accepts `prompt_flag`. The disposable repo reversed Claude's peer for
  scenario 4. The snippet's three peers have their own regression test.
- Native Windows and macOS verification is deferred to release.

## PR

```yaml
title: Support prompt flags and keep terminal replies from suppressing liveness checks
author: claude
author_evidence: >-
  Claude Code (claude-opus-5-6) implemented both runtime changes and ran the
  live rounds. Codex corrected the configuration guide during peer review.
head: 44f744f5e69837f7799666811b9cf8bfc20a0d7f
base: 37a01e18a8ba714966e18372185ed57800d7ae8d
depth: deep
rationale: >-
  Review the shared command builder and terminal input filtering closely.
  They affect every agent and determine whether Coga can send a liveness
  check or wrap-up request while protecting a human draft.
implementation: >-
  Adds optional prompt_flag and uses one argument builder for POSIX and
  Windows. Interview kickoffs share the prompt message unless a discussion
  template supplies separate context. The console hides embedded prompts.
  Terminal replies and mouse reports no longer create a draft. A registry
  test checks packaged tables, order, CLI names and guide files. OpenCode
  stays a local example. The two live rounds are recorded in the ticket's
  bugs.md, with no new bug or open blocker in round 2.
deviations: >-
  The hunt required a supervisor fix beyond prompt_flag. The owner allowed
  the implementer to run the disposable launches in tmux. Review corrected
  oversized prompt permission guidance and filed the previously observed
  silent model fallback as a scenario 11 failure.
limitations: >-
  OpenCode 1.18.9 ran live on Linux only. Windows has command planning tests.
  Native Windows and macOS checks are deferred to release. Four non-blocking
  issues remain filed under bugs/ covering spinner activity, exit banner
  overlap, the missing CLI diagnostic and silent model fallback. Check model
  and data terms before using real content.
files:
  docs/contexts/coga-dev/codebase/SKILL.md: "Name the registry and its parity test."
  docs/contexts/coga-dev/internals/agent-config/SKILL.md: "Document the prompt_flag key."
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: "Document the argv shape and who positions the kickoff."
  src/coga/config.py: "Parse and validate prompt_flag."
  src/coga/dependencies.py: "Comments only; say what a new agent record also needs."
  src/coga/launch.py: "Position prompt and kickoff in one function and hide the prompt on the console line."
  src/coga/repl_checks.py: "Stop reading terminal replies and mouse reports as a human draft (bug B1)."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: "Add the key and the Adding another agent section."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: "State what does not count as a draft."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/interview/SKILL.md: "Say where the kickoff token is in a merged message."
  src/coga/resources/templates/coga/coga.toml: "Explain prompt_flag beside the other keys."
  tests/test_commands.py: "Resolve other-agent with three configured agents."
  tests/test_config.py: "Cover the prompt_flag default, overlay and type check."
  tests/test_dependencies.py: "Enforce registry and packaged table parity."
  tests/test_launch.py: "Cover argv order, merged kickoff, Windows plans and the console line."
  tests/test_repl_checks.py: "Cover terminal replies, mouse reports and Alt+P."
  tests/test_ticket.py: "Cover guided authoring with a prompt_flag agent."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 44f744f5e69837f7799666811b9cf8bfc20a0d7f
  base: 37a01e18a8ba714966e18372185ed57800d7ae8d
  detail: >-
    Codex reviewed the full 17-file diff against origin/main independently
    of Claude's implementation session and self-checked the documentation
    correction. Traced config overlays, peer routing, authoring and ordinary
    launches, pointer fallback, redaction and supervisor input. Verified 48
    POSIX/Windows argv comparisons and four fragmented reports with an
    existing draft. Checked both scenario tables and follow-up reproductions.
    No unresolved must-fix finding.
checks:
  - command: >-
      export PATH="$TMPDIR/review311/bin:$PATH" PYTHONPATH="$PWD/src" TERM=dumb PIP_CACHE_DIR="$TMPDIR/review-pip"; ls -S tests/test_*.py | xargs -n 12 -P 8 python -m pytest -q -p no:cacheprovider
    status: passed
    head: 44f744f5e69837f7799666811b9cf8bfc20a0d7f
    base: 37a01e18a8ba714966e18372185ed57800d7ae8d
    detail: >-
      Linux Pop!_OS 24.04 LTS, Python 3.11.15. All 91 test files across
      eight processes. 3399 passed, 27 skipped, 0 failed in 127.158 seconds.
  - command: >-
      export PATH="$TMPDIR/review311/bin:$PATH" PYTHONPATH="$PWD/src" TERM=dumb PIP_CACHE_DIR="$TMPDIR/review-pip"; coga validate --json
    status: passed
    head: 44f744f5e69837f7799666811b9cf8bfc20a0d7f
    base: 37a01e18a8ba714966e18372185ed57800d7ae8d
    detail: >-
      Linux Pop!_OS 24.04 LTS, Python 3.11.15. 154 OK, 0 errors and three
      existing warnings on other tickets in 0.533 seconds. Task validation
      also passed with no issues.
  - command: >-
      PYTHONPATH="$PWD/src" "$TMPDIR/review311/bin/python" -c 'from coga import dependencies as d; import pytest; d.AGENT_CLIS += (d.AgentCLI("gizmo"),); assert pytest.main(["-q", "-p", "no:cacheprovider", "tests/test_dependencies.py::test_packaged_agent_tables_match_the_registry"]) == pytest.ExitCode.TESTS_FAILED'
    status: passed
    head: 44f744f5e69837f7799666811b9cf8bfc20a0d7f
    base: 37a01e18a8ba714966e18372185ed57800d7ae8d
    detail: >-
      Linux Pop!_OS 24.04 LTS, Python 3.11.15. One expected failure in 0.14s
      with an in-memory record only. AssertionError: AGENT_CLIS names ['gizmo']
      but the packaged coga.toml has no live [agents.<name>] table for it; add
      one to /home/n/Code/coga/src/coga/resources/templates/coga/coga.toml
  - command: git diff --stat de13dd84b HEAD -- src tests docs/contexts
    status: passed
    head: 44f744f5e69837f7799666811b9cf8bfc20a0d7f
    base: 37a01e18a8ba714966e18372185ed57800d7ae8d
    detail: >-
      Only coga/configuration changed since the implementer's round 2 at
      de13dd84bb7d1790d01772499130031fcb0478a8. No launch, config parsing,
      supervisor or test changes. Review relied on the recorded live results.
  - command: git diff --check origin/main...HEAD && bash -n "$COGA_TASK_DIR/live-setup.sh"
    status: passed
    head: 44f744f5e69837f7799666811b9cf8bfc20a0d7f
    base: 37a01e18a8ba714966e18372185ed57800d7ae8d
    detail: "Clean diff and valid scenario setup script syntax."
```

## Superseded designs

### 2026-12-26 — Parity test only, no third agent

Superseded by: adding and running a real third agent, fixing Coga where needed, and documenting it.
Reason: nicktoper redirected the ticket. The parity test is kept as one part of the new scope.

Adding a third agent CLI to coga was meant to take three separate edits: its record in the agent registry that `coga init` scans (`coga.dependencies.AGENT_CLIS`), its label pair in `init._AGENT_SKILL_DIRS`, and a hand-written `[agents.*]` table in the packaged `coga.toml`. v1/20 merged the scan's display names and binaries into one registry.

Investigation (design step): the second edit no longer exists. `_AGENT_SKILL_DIRS` and all per-agent skill-dir wiring went away in de15d942a ("Fold skills into contexts so Coga composes only docs"), so no code under `src/coga/` maps agents to skill directories any more. What remains is the packaged `[agents.*]` tables. Nothing ties them to the registry: if someone adds an `AgentCLI` record and no table, `init._configure_agent_tables` silently skips that agent (`test_configure_agent_tables_skips_a_found_agent_with_no_packaged_table` covers this). The agent then shows as found in the scan but can never be declared or become the default, and no test fails.

Decision: use a parity test, not generation. The packaged tables are mostly explanatory comments: the `peer` semantics under `[agents.claude]` and the `--no-daemon` rationale under `[agents.codex]`. Generating the tables would either drop those comments or move them into Python strings. `_configure_agent_tables` also edits the shipped file in place (it comments out the tables of agents that weren't found), so the file must stay a hand-authored artifact. A test that fails with a message naming the missing table turns the registry record into the single place an agent is decided. The table becomes a checked consequence of that record, not an independent edit that can drift.

Done when adding an agent is decided by one registry record: no skill-dir wiring exists (confirmed above), and a test fails unless the packaged `[agents.*]` tables match `AGENT_CLIS` exactly.

#### Acceptance criteria

- [ ] A new test in `tests/test_dependencies.py` parses the packaged `src/coga/resources/templates/coga/coga.toml` with `tomllib`. It asserts that the names of its live `[agents.*]` tables, in file order, equal `[a.name for a in AGENT_CLIS]`. So there is no table without a record and no record without a table, and the first table (the shipped default, which `Config.default_agent` resolves first) is `AGENT_CLIS[0]`.
- [ ] The same test (or a sibling) asserts that every packaged table's `cli` equals its table name. This is the invariant `AgentCLI`'s docstring says the scan depends on: `print_agent_scan` scans PATH for `agent.name`.
- [ ] The same test (or a sibling) asserts that every packaged table's `file` is in `coga.commands.init._AGENT_GUIDE_FILES`. Otherwise a new agent's guide file (say `GEMINI.md`) would never be written by `_write_agent_guides` or removed by `coga uninstall`.
- [ ] Each assertion's failure message names the fix, for example "AGENT_CLIS has 'gizmo' but the packaged coga.toml has no [agents.gizmo] table".
- [ ] Temporarily adding `AgentCLI("gizmo")` to `AGENT_CLIS` makes the new test fail. The implementer checks this by hand and reports the run in the PR. It is not a committed test.
- [ ] The comment above `AGENT_CLIS` in `src/coga/dependencies.py` is corrected. It currently claims "a fourth agent is one edit here", which is wrong about the count, and it never mentions the table. It should say that one record decides an agent, that the record's packaged `[agents.<name>]` table (with its comments) must follow, and that the parity test enforces this. The `AgentCLI` docstring's `cli == name` paragraph points at that test.
- [ ] `docs/contexts/coga-dev/codebase/SKILL.md` (the `dependencies.py` entry) gains one sentence saying the registry decides the agent and the parity test enforces the packaged tables. No other topic restates it.
- [ ] `python -m pytest tests/test_dependencies.py tests/test_init.py` passes, and so does the full `python -m pytest`.

#### Proposed shape

1. In `tests/test_dependencies.py`, add `test_packaged_agent_tables_match_the_registry`. Locate the packaged file the same way `tests/test_init.py`'s `_PACKAGED_COGA_TOML` does (a path under `src/coga/resources/templates/coga/coga.toml`), or through `coga.commands.update.packaged_template_root()` if that is cleaner. Read `parsed["agents"]`, a dict in file order, because tomllib keeps insertion order. Compare its keys to `[a.name for a in AGENT_CLIS]`. Then loop over the tables to check `cli == name` and `file in init._AGENT_GUIDE_FILES`. Import `_AGENT_GUIDE_FILES` from `coga.commands.init`, as `coga.commands.uninstall` already does.
2. Edit the comment above `AGENT_CLIS` and the `AgentCLI` docstring in `src/coga/dependencies.py` (prose only, no behavior change).
3. Add one sentence to `docs/contexts/coga-dev/codebase/SKILL.md`.
4. No change to `src/coga/resources/templates/coga/coga.toml`: it already matches the registry (claude, then codex; `cli` equals the name; files `CLAUDE.md`/`AGENTS.md`).

#### Out of scope

- Generating `[agents.*]` tables from the registry, or moving their comments into code (rejected above).
- `launch.DEFAULT_DISCUSSION_TEMPLATES`. It is a fallback keyed on the CLI basename for older repos whose `coga.toml` predates the `discussion` key. A new agent ships `discussion` in its packaged table, so it needs no entry there.
- `usage.parser_key_for_cli` and the per-provider transcript parsers. Usage parsing is real per-agent code, not a registry fact; an unparsed agent reports unknown usage.
- `init._INIT_IGNORE`'s literal `.claude`/`.codex` entries (see Open Questions).
- Adding any third agent.

#### Open Questions

1. **Parity test vs generation.** The design picks a parity test because the packaged tables are mostly explanatory comments and `_configure_agent_tables` edits the file in place. Is a checked table acceptable as "one registry edit", or do you want generation even at the cost of those comments?
2. **`init._INIT_IGNORE` lists `.claude` and `.codex` literally.** A third agent's state dir (say `.gizmo`) present before `coga init` would mark the repo as filled and suppress onboarding-ticket seeding. Leave this out of scope (recommended: it is a rare edge, and agent state-dir names don't follow from the registry name), or add an optional `state_dir` to `AgentCLI` and derive the set from it?

#### Design notes

- `_AGENT_SKILL_DIRS` was removed in de15d942a; `git log -S_AGENT_SKILL_DIRS -- src` confirms it.
- The remaining hardcoded agent names outside the registry are `launch.DEFAULT_DISCUSSION_TEMPLATES` (a legacy fallback), `usage.parser_key_for_cli` (real per-agent code), `init._INIT_IGNORE`, and `init._AGENT_GUIDE_FILES`. The guide-file set gets the parity check; the rest are out of scope (see Description).

#### Evaluator review

**Ready for owner review.** No must-fix findings for the stated parity test. The requirements compose under Description and fit one test-and-documentation PR. The packaged tables already match in order, CLI and guide. Order matters twice. `src/coga/commands/init.py::_configure_agent_tables` checks the rewritten names against registry order, and `src/coga/config.py::Config.default_agent` takes the first table when no override is set. `tests/test_init.py::test_configure_agent_tables_declares_what_the_scan_found` already checks that the shipped override stays unset.

#### Optional recommendations

1. Correct “no test fails” to “no test directly checks registry/table parity.” Appending `AgentCLI("gizmo")` in memory broke three existing tests in `tests/test_init.py`. Two scan tests expect Codex last and `test_configure_agent_tables_configures_an_agent_added_to_the_registry` adds gizmo again. Even inserting a distinct name before Codex broke `test_agent_scan_still_prints_when_every_cli_is_found`, which supplies only two binaries. Run the negative check by the new test's node ID and report its missing-table message. An unrelated failure proves nothing about parity.
2. Keep the proposed scope. One registry decision still means authoring a table and, for a new guide basename, extending `init._AGENT_GUIDE_FILES` shared with `src/coga/commands/uninstall.py`. Init rewrites the repo copy after `copy_fresh_templates`, so preserving the annotated template is a maintenance choice. Leave `_INIT_IGNORE` separate since a CLI name does not specify its state directory. A future third-agent change also needs to address ambiguous peers when all three are live (`src/coga/bump.py::resolve_other_agent`).
3. Use explicit checks or `.get()` for missing `agents`, `cli` and `file` so a bare `KeyError` cannot bypass the requested repair message.

Focused baseline on `564efcf8c6e30f3eb118eac57450002cd09849b3`, Linux Pop!_OS 24.04, Python 3.12.12. `.venv/bin/python -B -m pytest -p no:cacheprovider -q tests/test_dependencies.py tests/test_init.py -k 'agent_scan or configure_agent_tables or test_dependencies'` passed 26, 99 deselected. Both probes changed only the in-memory registry before test collection.

### 2026-12-26 — One live proof instead of a bug hunt

Superseded by: rounds over a fixed scenario list, with blockers fixed here and other bugs filed as tickets.
Reason: nicktoper said the deliverable is to detect all bugs. The earlier plan checked one ticket launch, one chat and two interviews. The `prompt_flag` change, parity test and docs carry over. The design evaluator's two must-fix findings (the `/tmp/coga-*/**` rule does not match; `hello.txt` does not prove full delivery) are folded into scenarios 2 and 10.

#### Live proof criteria

Live proof, run by nicktoper with the commands in Context and recorded on the blackboard:

- [ ] A ticket launched with OpenCode on a free model receives its full prompt, creates `hello.txt`, and runs `coga bump` itself. `events.log` credits the bump to `agent:opencode`, the session closes on its own, no "saw no done signal" warning appears, and the ticket stops at its owner step.
- [ ] `coga chat --agent opencode` opens and answers a question.
- [ ] `coga ticket --agent opencode` opens with the bare-kickoff greeting, and `coga ticket "<title>" --agent opencode` with the new-ticket greeting.

#### Live test

`live-setup.sh`, beside this ticket, builds a disposable repo with its own config. It was rehearsed up to launch, without the `prompt_flag` line, which the current code rejects. An agent cannot run `coga launch` from inside a launch, so once the code change is on this branch the implementer asks nicktoper to run, from their own terminal:

```bash
source /home/n/Code/coga/coga/tasks/v1/09-make-adding-a-third-agent-one-registry-edit/live-setup.sh /home/n/Code/coga
coga launch write-hello
cat hello.txt coga/tasks/write-hello/events.log
coga chat --agent opencode                      # ask one question, then exit
coga ticket --agent opencode                    # expect "new ticket or existing one?", then exit
coga ticket "Second probe" --agent opencode     # expect the new-ticket greeting, then exit
```

`source` keeps the branch's `coga` first on `PATH` and turns off OpenCode's import of `~/.claude` for that shell. Record on the blackboard: OpenCode version, model, date, the `events.log` lines, whether each session opened with the expected greeting, whether the first one closed on its own, and any warning. Delete the disposable repo afterwards.

The setup uses a two-step workflow because `direct/body` finishes with `coga mark done`, which would not prove a bump.
