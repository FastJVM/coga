---
title: OpenCode silently falls back on an unknown model
status: active
owner: nicktoper
created: 2026-12-26 14:46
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

An invalid model in launch_args can send a composed prompt to a different model without warning. Investigate the CLI fallback and how operators can detect it before sharing repo content. Keep Coga independent of agent names.

## Context

Found in both rounds of the [OpenCode bug hunt, scenario 11](../../v1/09-make-adding-a-third-agent-one-registry-edit/bugs.md#b5-opencode-silently-falls-back-on-an-unknown-model)
on 2026-12-26 with OpenCode 1.18.9 on Linux.

### Reproduction

1. Use a disposable repo with synthetic content only. The hunt's
   `live-setup.sh` defines a `badmodel` type with `cli = "opencode"`,
   `prompt_flag = "--prompt"` and `launch_args = "-m opencode/no-such-model"`.
2. Run `coga launch bad-model --agent badmodel` in that repo.
3. Check the model under the input box and quit.

Expected a clear refusal or warning before sending the prompt to another
model. OpenCode silently used Big Pickle. Its data terms can differ from
those of the intended model. Coga passes the model name through to the CLI.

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

branch: coga/bugs-opencode-silently-falls-back-on-an-unknown-
base: main
remote: origin

## Findings (2026-12-26, OpenCode 1.18.9, Linux)

TUI opened in an empty scratch repo with no prompt, so nothing was sent;
the model was read under the input box.

| Setup | Model shown |
| --- | --- |
| `-m opencode/deepseek-v4.1-flash-free` | DeepSeek V4.1 Flash |
| `-m opencode/no-such-model` | Big Pickle, no warning |
| config `model` set to `opencode/no-such-model` | Big Pickle, no warning |
| bad `-m`, provider and model whitelist naming DeepSeek | DeepSeek V4.1 Flash |
| bad `-m`, whitelist naming only the bad model | "No provider selected" |

- The fallback is OpenCode's. Coga passes `launch_args` through correctly.
- `--prompt` submits by itself, so looking under the input box detects the
  fallback only after sending. `opencode models` detects it before.
- The whitelist is OpenCode config: `enabled_providers: ["opencode"]` plus
  `provider.opencode.whitelist: ["deepseek-v4.1-flash-free"]`. It limits the
  fallback to approved models. With it, `opencode models` lists only those.
- Not tested: sending a prompt in the "No provider selected" state.
- The whitelist fits in the agent table with no code change: `cli = "env"`
  and `OPENCODE_CONFIG_CONTENT='...' opencode -m ...` in `launch_args`.
  Coga's config parser and `build_agent_command` built the argv, which was run
  directly with a harmless two-line prompt in an empty repo. Both the right
  and the bad `-m` were answered by DeepSeek.

## Decisions (nicktoper, 2026-12-26)

- Docs only, no Coga preflight key: it would add config and launch code for a
  rare case. Put the whitelist in the `coga.toml` agent table.

## Handoff

- Implemented in `59c434ff7`, on top of merged PR #1420. One guide changed.
- No full `coga launch` was run: the base prompt forbids it inside a session.
- Operators must apply the new table themselves; existing tables keep the
  silent fallback.
- After the rebase, main gained only a ticket-state commit for this ticket
  (`e20d534ca`), published when `coga validate` ran outside the session env.

## PR

```yaml
title: Whitelist OpenCode models in the third-agent example
author: claude
author_evidence: >-
  Claude Code (claude-opus-5-6) implemented this in the implement session.
head: 59c434ff7c17fe1df87eabc7e84023b64267a4d5
base: 72ab80df22728e8d1f557bcf0e97ee9e5e12019d
depth: skim
rationale: >-
  One guide changes and no runtime code. Read the example table and its
  tradeoffs: env needs POSIX and hides Coga's missing-CLI message.
implementation: >-
  The OpenCode example now runs through env and passes a provider and model
  whitelist in OPENCODE_CONFIG_CONTENT, so an unknown model can only fall
  back to a listed one. The guide explains why and says to check model names
  with opencode models.
deviations: >-
  None. The owner chose documentation over a launch preflight.
limitations: >-
  Coga does not enforce the whitelist. OpenCode 1.18.9 was tested on Linux
  only, by running the argv Coga builds and not through coga launch. Sending
  a prompt when the whitelist matches no real model was not tested. The suite
  ran on Python 3.12, not the 3.11 floor. Native Windows and macOS checks are
  deferred to release.
files:
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: "Add the whitelist to the example table and explain the fallback."
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Peer review is the next workflow step.
checks:
  - command: >-
      ls -S tests/test_*.py | env <unset COGA_* and SLACK_*> TERM=dumb PYTHONPATH="$PWD/src" xargs -n 6 -P 8 .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 59c434ff7c17fe1df87eabc7e84023b64267a4d5
    base: 72ab80df22728e8d1f557bcf0e97ee9e5e12019d
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.12.12. 3407 passed, 27 skipped, 0 failed in
      89 seconds across eight processes. Each process wrote to its own log.
  - command: PYTHONPATH="$PWD/src" .venv/bin/python -m coga.cli validate --json
    status: passed
    head: 59c434ff7c17fe1df87eabc7e84023b64267a4d5
    base: 72ab80df22728e8d1f557bcf0e97ee9e5e12019d
    detail: Exit 0. Warnings only, on other tickets.
```
