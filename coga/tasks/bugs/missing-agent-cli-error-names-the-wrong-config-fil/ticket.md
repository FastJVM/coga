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
step: 2 (peer-review)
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

branch: coga/bugs-missing-agent-cli-error-names-the-wrong-con
base: main
remote: origin

## Implement handoff

The owner approved the `cli_source` plan in session. `AgentType.cli_source`
carries the file whose `cli` value won the merge, and every caller passes it to
`agent_cli_missing_message`. It defaults to `coga.toml` so tests that build
`AgentType` directly stay unchanged; `config._parse_agents`, the only
production constructor, always sets it. Next: independent review.

## PR

```yaml
title: Name the config file that set cli in the missing agent CLI error
author: claude
author_evidence: >-
  Implement session ran in Claude Code; see the implement handoff.
head: 7ca42343991a83b39566f6d9fd94ff8f8c6582bb
base: e593ac26599a034902690267131098c3fa44ac2b
depth: skim
rationale: >-
  Bounded diagnostics change with no change to when a launch refuses. The full
  Linux suite passed. Independent review has not happened yet.
implementation: >-
  Config parsing records which file supplied each agent's cli value, and the
  missing-CLI error names that file instead of always naming coga.toml.
deviations: >-
  None.
limitations: >-
  Linux and Python 3.12 only; Python 3.11 was not run because the available
  interpreter has no pytest. Native Windows and macOS verification is deferred
  to release. The error was exercised with a patched PATH lookup, not a real
  OpenCode install.
files:
  src/coga/config.py: >-
    Add AgentType.cli_source and set it from the existing key_sources record.
  src/coga/dependencies.py: >-
    Take the source file as an argument and name it in the error.
  src/coga/launch.py: >-
    Pass the source file at each missing-CLI check.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: >-
    Remove the known-limitation bullet that described this bug.
  src/coga/resources/templates/coga/bootstrap/ticket/ticket.py: >-
    Pass the source file at the authoring missing-CLI check.
  tests/test_config.py: >-
    Cover shared, local-only, and overlay sources, with and without a local cli.
  tests/test_dependencies.py: >-
    Pass the new argument and check a local source is named.
  tests/test_launch.py: >-
    Reproduce the ticket: exit 2, local file named, ticket unchanged.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: >-
    Independent review belongs to a later workflow step.
checks:
  - command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q
    status: passed
    head: 7ca42343991a83b39566f6d9fd94ff8f8c6582bb
    base: e593ac26599a034902690267131098c3fa44ac2b
    detail: >-
      3412 passed, 27 skipped in 269.93s; Pop!_OS 24.04 LTS, Python 3.12.12.
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --task bugs/missing-agent-cli-error-names-the-wrong-config-fil --json
    status: passed
    head: 7ca42343991a83b39566f6d9fd94ff8f8c6582bb
    base: e593ac26599a034902690267131098c3fa44ac2b
    detail: >-
      1 ok, no issues.
```
