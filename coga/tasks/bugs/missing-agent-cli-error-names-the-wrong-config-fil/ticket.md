---
title: Missing agent CLI error names the wrong config file
status: active
owner: nicktoper
created: 2026-12-26 14:37
agent: claude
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

When an agent declared only in coga.local.toml has a CLI that is not on PATH, the error tells the reader to edit coga.toml, which has no such table.

## Context

Found in the [OpenCode bug hunt, B4](../../v1/09-make-adding-a-third-agent-one-registry-edit/bugs.md#b4-the-missing-cli-error-names-the-wrong-config-file)
on 2026-12-26 with OpenCode 1.18.9 on Linux.

### Reproduction

1. Declare `[agents.opencode]` only in `coga/coga.local.toml`.
2. Run `coga launch <ticket>` with `opencode` not on `PATH`.

Expected: the error names the file that sets `cli`. Actual: "Agent CLI
'opencode' not found. Set `cli` in [agents.opencode] in coga.toml to your agent
CLI." The launch does refuse with exit 2 and leaves the ticket unchanged.

The text is `dependencies.agent_cli_missing_message`. `config._parse_agents`
already tracks which file supplied each key (`key_sources`).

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

pr: https://github.com/FastJVM/coga/pull/1424
branch: coga/bugs-missing-agent-cli-error-names-the-wrong-con
base: main
remote: origin
reviewed: a5ab918a9276f491658cdee15bd893593ffed903

## Implement handoff

The owner approved the `cli_source` plan in session. `AgentType.cli_source`
carries the file whose `cli` value won the merge, and every caller passes it to
`agent_cli_missing_message`. It defaults to `coga.toml` so tests that build
`AgentType` directly stay unchanged; `config._parse_agents`, the only
production constructor, always sets it.

## Peer review

Codex corrected two stale references to the shared file in the init and
agent-spawn topics. Guided authoring uses the shared diagnostic at preflight.
Its separate late spawn failure names only the executable and is unchanged.
With PATH=/nonexistent, prepare_agent_launch identified a local-only cli,
a shared cli with an unrelated local key, and an explicit local override
equal to the shared value.

Earlier Linux runs overlapped documentation edits. Each had 3412 passed,
27 skipped and 0 failed on Pop!_OS 24.04 LTS. Only the final checks below
are evidence for the reviewed head.

- Starting at `9e428aa9b3fedd70653a6d13f5a6d8146ad3f480`, Python 3.12.12,
  `TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q` ran in 324.26s.
- Starting at `6186ebc1110c2a0bc4c580ec2e9c269aedc84e04`, Python 3.12.12,
  `TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q` ran in 336.24s.
  Python 3.11.15 ran `TERM=dumb PYTHONPATH=$PWD/src "$TMPDIR/py311/bin/python" -m pytest -q` in 335.78s.

## PR

```yaml
title: Name the config file that supplied the missing agent CLI
author: claude
author_evidence: >-
  The implement session log identifies Claude Code. Codex corrected the init
  and agent-spawn documentation during peer review.
head: a5ab918a9276f491658cdee15bd893593ffed903
base: f3bdb497be865d3b0c683332d4ade38a70dc26c1
depth: skim
rationale: >-
  Only the diagnostic and guidance change. The Linux suite covers launch refusal
  and the merge cases. Check the compatibility note if you maintain a local
  copy of the ticket authoring script.
implementation: >-
  Each agent carries the source of its cli key through configuration merging.
  All six callers of the shared error formatter now identify that file, even
  when a local table overrides only another key.
deviations: >-
  None. CLI discovery, routing and the ticket format are unchanged.
limitations: >-
  A fork calling agent_cli_missing_message with two arguments must now pass
  agent.cli_source as the third. Source names follow the existing config
  labels, so a custom COGA_LOCAL_CONFIG path is reported as coga.local.toml.
  Native Windows and macOS verification is deferred to release.
files:
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: >-
    Explain how launch reports a missing executable at spawn.
  src/coga/config.py: >-
    Populate AgentType.cli_source from the existing per-key source record.
  src/coga/dependencies.py: >-
    Name the supplied configuration file in the diagnostic.
  src/coga/launch.py: >-
    Use the selected agent's source at all five missing-CLI checks.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: >-
    Remove the obsolete OpenCode limitation.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md: >-
    Point users to the file named by the initial CLI check.
  src/coga/resources/templates/coga/bootstrap/ticket/ticket.py: >-
    Pass the source at the guided authoring preflight.
  tests/test_config.py: >-
    Cover shared and local declarations and partial overlays.
  tests/test_dependencies.py: >-
    Check the table and filename independently of the executable name.
  tests/test_launch.py: >-
    Verify exit 2, the local filename, no spawn and an unchanged ticket.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: a5ab918a9276f491658cdee15bd893593ffed903
  base: f3bdb497be865d3b0c683332d4ade38a70dc26c1
  detail: >-
    Codex had no role in Claude's implementation session. I reviewed the full
    rebased diff, traced the merge and every formatter caller, and checked
    readiness with an empty search path. I corrected and rechecked the two
    documentation topics myself. No unresolved findings.
checks:
  - command: |-
      mkdir -p "$TMPDIR/final" && TMPDIR="$TMPDIR/final" TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q
    status: passed
    head: a5ab918a9276f491658cdee15bd893593ffed903
    base: f3bdb497be865d3b0c683332d4ade38a70dc26c1
    detail: >-
      3412 passed, 27 skipped, 0 failed in 332.31s on Pop!_OS 24.04 LTS, Python 3.12.12.
  - command: |-
      UV_PROJECT_ENVIRONMENT="$TMPDIR/py311" uv sync --no-cache --frozen --extra test --python "$(command -v python3.11)" --no-editable
      TERM=dumb PYTHONPATH=$PWD/src "$TMPDIR/py311/bin/python" -m pytest -q tests/test_config.py::test_agent_cli_source_is_the_file_that_set_cli tests/test_dependencies.py tests/test_launch.py::test_missing_cli_error_names_the_local_file_that_sets_it tests/test_launch.py::test_launch_still_reports_a_genuinely_missing_agent_cli
    status: passed
    head: a5ab918a9276f491658cdee15bd893593ffed903
    base: f3bdb497be865d3b0c683332d4ade38a70dc26c1
    detail: >-
      15 passed, 0 skipped, 0 failed in 0.35s on Pop!_OS 24.04 LTS, Python 3.11.15.
  - command: |-
      PATH=/nonexistent PYTHONPATH=$PWD/src .venv/bin/python - <<'PY'
      from pathlib import Path
      from coga.config import Config, _parse_agents
      from coga.launch import AgentPreparationError, prepare_agent_launch
      from coga.tasks import TaskRef
      from coga.ticket import Ticket
      table = {"opencode": {"cli": "opencode", "file": "AGENTS.md"}}
      for shared, local, source in [
          ({}, table, "coga.local.toml"),
          (table, {"opencode": {"name_flag": "-n"}}, "coga.toml"),
          (table, {"opencode": {"cli": "opencode"}}, "coga.local.toml"),
      ]:
          cfg = Config(Path.cwd(), "test", _parse_agents(shared, local), None, False)
          try:
              prepare_agent_launch(cfg, TaskRef("test", Path("test")), Ticket({}, ""), "opencode")
          except AgentPreparationError as error:
              print(error)
              assert f"[agents.opencode] in {source} " in str(error)
          else:
              raise AssertionError("expected missing CLI")
      PY
    status: passed
    head: a5ab918a9276f491658cdee15bd893593ffed903
    base: f3bdb497be865d3b0c683332d4ade38a70dc26c1
    detail: >-
      All three readiness refusals named the expected file with a real PATH lookup on Linux, Python 3.12.12.
  - command: |-
      git diff --check origin/main...HEAD
    status: passed
    head: a5ab918a9276f491658cdee15bd893593ffed903
    base: f3bdb497be865d3b0c683332d4ade38a70dc26c1
    detail: >-
      No whitespace errors.
  - command: |-
      PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --task bugs/missing-agent-cli-error-names-the-wrong-config-fil --json
    status: passed
    head: a5ab918a9276f491658cdee15bd893593ffed903
    base: f3bdb497be865d3b0c683332d4ade38a70dc26c1
    detail: >-
      One ticket validated with no issues.
```
