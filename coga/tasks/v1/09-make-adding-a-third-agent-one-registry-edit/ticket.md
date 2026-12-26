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
step: 1 (design)
agent: claude
---

## Description

Prove that Coga can take a third agent by adding a real one and running it, instead of only checking that the config files agree. Use OpenCode with one of its own free models, which needs no OpenRouter key. Where Coga does not work with it, fix Coga. Then document how to add an agent, and leave the working setup available to nicktoper.

Done when:

- A real Coga ticket launched with the third agent on a free OpenCode model receives its full prompt, does a small piece of work, and runs `coga bump` itself; the bump is credited to that agent and the session closes on its own.
- `coga chat` and `coga ticket` also open correctly with that agent, including the interview's kickoff message.
- Any Coga change needed for this is general (configuration, not a special case on the agent's name) and has tests that need neither network nor a credential.
- A test fails, naming the fix, unless the packaged `[agents.*]` tables match `AGENT_CLIS`.
- The docs explain how to add an agent end to end, using this one as the worked example, including what does not work.
- nicktoper has the exact `coga.local.toml` snippet for keeping the agent, and existing `claude`/`codex` reviewer handoffs still work with it enabled.

### Registry parity (settled by the earlier design)

- Keep the packaged tables hand-written, because their comments matter and `init._configure_agent_tables` edits the file in place. Do not generate them.
- Add the parity test in `tests/test_dependencies.py`: live packaged table names, in file order, equal `[a.name for a in AGENT_CLIS]`; each table's `cli` equals its name; each table's `file` is in `init._AGENT_GUIDE_FILES`.
- Handle a missing `agents`, `cli` or `file` explicitly, so the failure gives the repair message and not a bare `KeyError`.
- Check by hand that adding `AgentCLI("gizmo")` fails this test: run it by node ID and report its missing-table message. Other tests in `tests/test_init.py` also break on an added record, which proves nothing about parity.
- Correct the comment above `AGENT_CLIS`, which claims a new agent is one edit and never mentions the packaged table. Point the `AgentCLI` docstring's `cli`-equals-name paragraph at the parity test.

### Out of scope

- Generating `[agents.*]` tables from the registry.
- Parsing the third agent's transcripts for usage. Unknown usage is acceptable; document it.
- `init._INIT_IGNORE`'s literal `.claude`/`.codex` entries: a CLI name does not determine its state directory.

## Context

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, draft cleanup, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal draft has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: draft                          # CLI state: draft, active, in_progress, paused, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    agent: codex                           # Optional configured main agent; activation supplies the default if absent.
    contexts:                              # Optional facts to include in every launch; attach only what is needed.
      - service/retries
    skills:                                # Optional ticket-wide procedures, in addition to workflow step skills.
      - infra/testing-conventions
    workflow: code/with-review             # Draft reference or null; live tickets have the frozen mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts, skills, and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow must be selected before activation. Creation with --workflow, or
activation of a draft reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      steps:
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                    # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
There is no execution-mode field: a sibling ticket.py supplies a script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents activation while it is empty. Actual
values live below the extensions marker comment in the YAML header. Preserve
them; do not invent extension fields or change their definitions in config.

Machine-owned fields: delegate freezes a recurring parent's bootstrap/<name>
target; period_generation identifies its materialized run. Both belong only on
period tasks directly under tasks/recurring/. launch_generation is megalaunch's
session claim. Preserve these fields; do not add or clear them yourself.

BLACKBOARD (BELOW THE FENCE)
Keep current decisions and their reasons, verification, next actions, and
blockers here. Update current values in place instead of appending stale copies.

Optional ## Dev: branch: <name> when created; pr: <full /pull/ URL> when opened;
worktree: <path> only for a sandbox clone. One field per line, notes on separate
lines, omit unknown values. For multiple owned branches, the first branch is
the workflow branch.

Optional ## PR: one fenced YAML mapping of PR-preparation receipts (title,
author, head/base OIDs, review depth, files, review, checks). Record only actual
implementation and evidence, never placeholders; coga/pr-publication/
preparation owns the fields and the publishing workflow the review rules.

Optional ## Blockers and ## Blocker reminders are CLI-maintained. Preserve
blocker IDs, timestamps, actor names, resolved answers, and reminder fingerprints
with last_reminded timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

### Findings from authoring (2026-12-26)

- OpenCode 1.18.9 is installed on nicktoper's machine. OpenCode is the agent CLI; the model comes from its built-in `opencode` provider.
- **The default launch shape fails.** `launch._agent_command_parts` passes the prompt as a positional argument. OpenCode's positional is a project directory: `opencode "please say hello"` exits with "Failed to change directory to …/please say hello". Its help lists `--prompt` for the prompt and `-m provider/model` for the model.
- **A config-only workaround looks partial (untested).** `launch_args` ending in `--prompt` would sit directly before the prompt on an ordinary launch. It cannot cover `coga ticket`, because `launch.spawn_agent_session` appends the kickoff as another positional, and `launch._plan_windows_agent_command` does the same on Windows. Design should choose a general config key for how a prompt is passed and cover both paths.
- OpenCode's help shows no flag for appending a system prompt, which is what `discussion` relies on for the other two agents. Design must decide how chat and interview sessions carry the composed prompt.
- Not yet checked: whether `--prompt` submits by itself, and whether the agent's shell commands inherit the `COGA_*` launch variables. Without those variables bumps are credited to a human and the session does not close; Codex needed `--no-daemon` for this reason.
- **A third agent breaks reviewer handoffs unless `peer` is set.** With three types configured, `bump.resolve_other_agent` refuses an `other-agent` step whose main agent has no `peer`. The snippet must set `peer` for `claude` and `codex` as well. Shipping a third packaged table would cause the same failure in fresh repos where all three tables stay enabled.
- `usage.parser_key_for_cli` knows only `claude` and `codex`, so any other CLI reports unknown usage.
- **Free models work without a key (tested 2026-12-26).** `opencode run -m opencode/nemotron-3.5-lightning-free` ran a shell command and returned its output, with no `OPENCODE_API_KEY` set and no OpenCode or OpenRouter credential stored. `opencode/mimo-v2.5-free` failed once with a server error. This tested headless `run`, not the interactive session Coga launches. List current models with `opencode models`; they change, may be rate limited, and their data terms need checking before sending repo content. OpenRouter is an optional fallback that would need a key.

### Decisions and prerequisites

- Confirmed by nicktoper on 2026-12-26: Coga ships the general support and docs, while the agent itself stays in nicktoper's `coga.local.toml`. `AGENT_CLIS` and the packaged tables stay at two agents, which avoids the peer failure in other repos. The cost is that `coga init` will not detect OpenCode. Registry parity stays in this ticket; no split.
- No credential is needed for the live test. At the review-design gate, nicktoper accepts the chosen free model's data terms. If a fallback needs a key, never put it in the repo, ticket or logs.
- Run the live test in a disposable repo with its own config, not in this one. That keeps this repo's content away from a free provider and leaves this ticket's reviewer routing alone. An agent inside a launch cannot run `coga launch`, so design must give nicktoper the exact commands to run and say what evidence to record.
- Agents do not edit this repo's `coga.local.toml`. Give nicktoper the snippet to apply only after the change is merged and their installed Coga has it: `config._ALLOWED_AGENT_KEYS` rejects unknown keys, so a new key breaks config load on an older Coga.

### Questions for design

- Which commands prove chat and authoring? `bootstrap/orient` pins `agent: claude`, so `coga chat` currently needs `--agent`; v1/08 covers making the built-ins agent-agnostic.
- With no system-prompt flag, may the composed prompt be the first user message, and how is the kickoff combined with it?
- Is Windows covered by argv tests only, or also live?

### Documentation to update

Read these when editing them; they are not attached. `docs/contexts/coga-dev/internals/agent-config/SKILL.md` owns how agent config is resolved, and `docs/contexts/coga-dev/internals/agent-spawn/SKILL.md` covers spawning. The user topic is `src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md`, whose key table must list any new key; the comments in the packaged `src/coga/resources/templates/coga/coga.toml` explain each key and need the same update. `docs/contexts/coga-dev/codebase/SKILL.md` gains one sentence on the registry and its parity test. `coga/coga.toml` cites a `coga/agents` topic that no longer exists, and a separate `_v2` ticket covers that pointer; prefer extending `coga/configuration` over recreating the topic.

<!-- coga:blackboard -->

## Dev

branch: coga/v1-09-make-adding-a-third-agent-one-registry-edi
base: main
remote: origin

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
