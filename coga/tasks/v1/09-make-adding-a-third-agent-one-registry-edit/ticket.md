---
title: Prove and document a third agent (OpenCode)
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
step: 3 (review-design)
agent: claude
---

## Description

Prove that Coga can take a third agent by adding a real one and running it, instead of only checking that the config files agree. Use OpenCode with one of its own free models, which needs no OpenRouter key. Where Coga does not work with it, fix Coga. Then document how to add an agent, and leave the working setup available to nicktoper.

One Coga change is needed. Coga passes the composed prompt as a positional argument, and OpenCode reads its positional as a directory to open, so every launch fails. OpenCode takes the prompt through `--prompt`, once, and has no flag for a system prompt. Coga therefore needs a config key naming the prompt flag, and must send the prompt and an interview kickoff as one message when the agent has no separate channel for the prompt.

### Acceptance criteria

Code:

- [ ] `[agents.<name>]` accepts an optional string `prompt_flag`, default empty. A non-string fails config load with the same style of message as `launch_args`. With it unset, `claude` and `codex` argv are unchanged.
- [ ] With `prompt_flag` set, an ordinary launch builds `<cli> [launch_args] [name_flag title] [session_id_flag id] <prompt_flag> <prompt>`.
- [ ] When a discussion session has no `discussion` template (configured or built in), the kickoff is joined to the end of the prompt, on its own last line, and sent as one message. This holds with or without `prompt_flag`.
- [ ] When a `discussion` template applies, the prompt still goes through it and the kickoff stays a separate message, preceded by `prompt_flag` when that is set.
- [ ] POSIX and Windows produce the same argv from the same function. A Windows `.cmd` agent with a merged kickoff is not refused for a raw line break.
- [ ] The `command:` line printed at launch does not print the prompt text, including when the kickoff is merged into it.
- [ ] No code branches on the name `opencode`. `AGENT_CLIS`, the packaged tables, `DEFAULT_DISCUSSION_TEMPLATES` and `usage.parser_key_for_cli` still know two agents.
- [ ] The new tests need no network, credential or installed OpenCode.

Registry parity:

- [ ] A test in `tests/test_dependencies.py` fails, naming the fix, unless the packaged live `[agents.*]` names in file order equal `[a.name for a in AGENT_CLIS]`, each table's `cli` equals its name, and each table's `file` is in `init._AGENT_GUIDE_FILES`. A missing `agents`, `cli` or `file` gives that repair message, not a `KeyError`.
- [ ] Temporarily adding `AgentCLI("gizmo")` makes that test, run by node ID, fail with its missing-table message. Report the output in the PR; do not commit the record.
- [ ] The comment above `AGENT_CLIS` no longer says a new agent is one edit. It says the packaged table must follow the record and that the parity test enforces it. The `AgentCLI` docstring's `cli`-equals-name paragraph points at the test.

Live proof, run by nicktoper with the commands in Context and recorded on the blackboard:

- [ ] A ticket launched with OpenCode on a free model receives its full prompt, creates `hello.txt`, and runs `coga bump` itself. `events.log` credits the bump to `agent:opencode`, the session closes on its own, no "saw no done signal" warning appears, and the ticket stops at its owner step.
- [ ] `coga chat --agent opencode` opens and answers a question.
- [ ] `coga ticket --agent opencode` opens with the bare-kickoff greeting, and `coga ticket "<title>" --agent opencode` with the new-ticket greeting.

Handoffs and docs:

- [ ] A test loads three agents with the snippet's `peer` values and resolves `other-agent` as claude → codex, codex → claude, opencode → claude.
- [ ] `coga/configuration` explains how to add an agent end to end, with OpenCode as the worked example and its limits listed. The other docs named in Context are updated.
- [ ] nicktoper has the `coga.local.toml` snippet from Context, with a note to apply it only once their installed Coga includes `prompt_flag`.
- [ ] `python -m pytest` and `coga validate --json` pass.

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
8. **Docs**, then the live test, then the PR.

Tests to add or extend: `tests/test_config.py` (key accepted, wrong type refused, local overlay); `tests/test_launch.py` (argv with the flag, merged kickoff with and without the flag, template plus flag, console line, `spawn_agent_session` end to end with a fake run); `tests/test_repl_supervisor_nt.py` or `tests/test_launch.py` (Windows plan with a merged kickoff on a `.cmd` agent); `tests/test_ticket.py` (authoring with a `prompt_flag` agent); and a peer-resolution test beside the existing `resolve_other_agent` tests. Existing expectations for `claude` and `codex` must not change.

### Out of scope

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
- Reading a file outside the repo stops on a permission question. This affects prompts over `launch._MAX_PROMPT_ARG_BYTES`, which Coga delivers as a pointer to a temp file. An `opencode.json` rule fixed it: `{"permission": {"external_directory": {"/tmp/coga-*/**": "allow"}}}`. OpenCode's current permissions page describes a V2 that allows this by default; 1.18.9 does not.

### Free models and their data terms

From <https://opencode.ai/docs/zen/> on 2026-12-26, read through a page summary, so nicktoper should confirm on the page:

- `opencode/deepseek-v4.1-flash-free`: zero retention, no training. **Used in the snippet and the live test.**
- `opencode/nemotron-3.5-lightning-free`: trial use only, logged, used to improve NVIDIA products; no personal or confidential data.
- Several others (`big-pickle`, `iceman-free`, `flint-v1.1-free`) say data may be used to improve the model.

All are offered for a limited time and the list changes; `opencode models opencode` prints the current one.

### Live test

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

The `claude` and `codex` peers are required: with three types configured, `bump.resolve_other_agent` refuses an `other-agent` step whose main agent has no `peer`. The design step confirmed that these values resolve correctly. If a table already exists in the file, add the key to it instead of repeating the header.

### Decisions already made

- Confirmed by nicktoper on 2026-12-26: Coga ships the general support and docs, while the agent stays in nicktoper's `coga.local.toml`. The cost is that `coga init` will not detect OpenCode. Registry parity stays in this ticket.
- Keep the packaged tables hand-written, because their comments matter and `init._configure_agent_tables` edits the file in place.
- No credential is needed. If a fallback model needs a key, never put it in the repo, ticket or logs.

### Documentation to update

- `src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md`: add `prompt_flag` to the key table, and an "Adding another agent" section after "Choosing an agent". Cover the local table, how to tell which prompt flag a CLI needs, checking that its shell inherits `COGA_*`, setting `peer` on every type, and verifying with a small ticket. Limits to list: the prompt appears as the first chat message, so chat and interview sessions start with a model reply and are titled from the prompt; usage is unknown; `coga init` does not detect the agent; oversized prompts need the permission rule above; free models change, and prompts carry repo content to the provider.
- `src/coga/resources/templates/coga/coga.toml`: explain `prompt_flag` in the key comments.
- `src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/interview/SKILL.md`: the kickoff wording.
- `docs/contexts/coga-dev/internals/agent-config/SKILL.md` and `docs/contexts/coga-dev/internals/agent-spawn/SKILL.md`: the key, the argv shape, and who positions the kickoff.
- `docs/contexts/coga-dev/codebase/SKILL.md`: one sentence on the registry and its parity test.

`coga/coga.toml` cites a `coga/agents` topic that no longer exists; a separate `_v2` ticket covers that pointer, so do not recreate the topic.

<!-- coga:blackboard -->

## Dev

branch: coga/v1-09-make-adding-a-third-agent-one-registry-edi
base: main
remote: origin

## Open Questions

For nicktoper at `review-design`:

1. **Data terms.** Is `opencode/deepseek-v4.1-flash-free` acceptable? The live test sends only a disposable repo's content, but keeping the snippet afterwards sends real repo content to that provider. Recommended: yes for the live test, after checking the Zen page; decide separately for real work.
2. **Prompt as the first chat message.** OpenCode has no system-prompt flag, so `coga chat` and `coga ticket` open with the whole composed prompt visible and an immediate model reply. Recommended: accept and document it. The alternative, injecting it through OpenCode's config, needs a second mechanism in Coga for one agent.
3. **Windows.** Recommended: argv tests only, with the docs saying OpenCode was run live on Linux only.

## Design notes

- 2026-12-26: Chose a `prompt_flag` key over ending `launch_args` with `--prompt`. The workaround puts title and session flags between the flag and its value, and cannot carry a kickoff.
- Merging the kickoff applies to any agent without a discussion template, not only those with `prompt_flag`: two positionals is not a shape a CLI can be assumed to accept.
- `live-setup.sh` is a ticket attachment for the implement step's live test. Not yet run with `prompt_flag`.

## Evaluator review

The shared launcher change and registry check fit one PR. The body sections compose correctly and the frozen workflow includes owner review. Resolve these two issues before implementation.

### Must fix

1. **Correct the oversized-prompt permission guidance.** In `src/coga/launch.py`, `spawn_agent_session` calls `compose.write_prompt_file` without a destination. That creates e.g. `/tmp/coga-write-hello-<random>.md` directly under `oscompat.system_tmpdir()`, outside the launch scratch directory. See `tests/test_run_state.py::test_coga_temp_users_resolve_to_system_tmpdir`. OpenCode 1.18.9's [read tool](https://github.com/anomalyco/opencode/blob/v1.18.9/packages/opencode/src/tool/read.ts) calls [assertExternalDirectoryEffect](https://github.com/anomalyco/opencode/blob/v1.18.9/packages/opencode/src/tool/external-directory.ts) on a file, which requests its parent directory plus `/*`. The proposed `/tmp/coga-*/**` rule misses `/tmp/*`. Document the attended permission prompt and avoid granting access across shared temp. Require a real Coga pointer test above 120,000 bytes before promising an unattended workaround. The 112 KB probe exercised inline delivery.
2. **Define what proves full receipt.** The description in `live-setup.sh` supplies both the file contents and the bump instruction. A launch missing everything after that description can still meet every observable check. Have the owner compare the received message through its final `coga-launch:` marker with the expected prompt and record the result, or explicitly scope live proof to task execution and verify exact delivery in the fake `spawn_agent_session` test.

### Optional recommendations

- Define platform parity as identical argument ordering for the same prompt representation. `src/coga/repl_supervisor_nt.py::plan_agent_command` resolves argv[0] and always substitutes a pointer for batch files. Test `launch._plan_windows_agent_command` directly since the `_parts_for` helper in `tests/test_repl_supervisor_nt.py` appends a separate kickoff itself.
- Label the peer snippet as extending two complete tables. Interactive `commands/init.py::_configure_agent_tables` can comment one out, leaving a peer-only overlay without the `cli` and `file` required by `config._parse_agents`. The noninteractive probe retains both.

### Evidence

Checked the packaged tables against `AGENT_CLIS` and `_AGENT_GUIDE_FILES`, matched the script's agent tables to the snippet, and reproduced the Codex console disclosure with synthetic text. No live agent run in this step. [OpenCode's model list and privacy terms](https://opencode.ai/docs/console/models/#privacy) list the selected free model and do not list it among retention/training exceptions as of 2026-12-26. The three owner decisions above remain open.

Baseline `1cec85d29c08ed81efa348e1bc0c5a6f4a379b4f`, Pop!_OS 24.04 LTS, Python 3.12.12. Script syntax and scoped validation passed. Pytest had 15 passed, 0 skipped, 0 failed in 0.83s.

```bash
bash -n "$COGA_TASK_DIR/live-setup.sh"
PYTHONPATH="$PWD/src" .venv/bin/python -m pytest -q \
  tests/test_run_state.py::test_coga_temp_users_resolve_to_system_tmpdir \
  tests/test_launch.py::test_build_command_discussion_falls_back_when_template_unset \
  tests/test_launch.py::test_argv_prompt_pointer_repeats_launch_marker \
  tests/test_repl_supervisor_nt.py::test_plan_gives_a_batch_agent_the_unicode_separated_pointer \
  tests/test_ticket.py::test_ticket_agent_override_codex_gets_kickoff \
  tests/test_commands.py::test_other_agent_uses_declared_peer_with_three_agents \
  tests/test_config.py::test_agent_launch_args_local_empty_string_clears_shared tests/test_dependencies.py
.venv/bin/coga validate --task "$COGA_TASK_SLUG" --json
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
