---
title: recurring for token usage per users
status: active
owner: nicktoper
created: 2026-12-08 16:47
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
agent: claude
---

## Description

Add per-user token usage to Coga's recurring usage reporting, so the team can
see weekly who spent how many tokens, on which agents and models.

### Today

The weekly `coga/recurring/usage-report` job posts token totals split by agent
and by model. Usage records (`coga.usage.UsageRecord`) name the agent, model
and tokens but no person, so usage is not attributed to anyone. The `user` in
the report header is only the person whose checkout ran the job.

### Done when

- Every new usage record carries a `user` field. First match wins:
  1. delegated recurring run: the owner of the recurring run;
  2. `coga ticket` authoring session: the configured `user` of the launching
     checkout, whatever ticket is being edited;
  3. any other recurring run, by sweep or by hand: the run ticket's owner;
  4. attended session, including stateless ones such as `coga chat`: the
     configured `user`;
  5. anything else (for example megalaunch): the ticket's owner.

  When the owner is empty, use the configured `user`.
- Older records without the field are reported as `(unattributed)`, never
  guessed.
- The existing weekly `usage-report` post gains a per-user breakdown: for each
  user, the four token categories (input, cache write, cache read, output) and
  a total, then the same for each agent/model pair under that user, one line
  per row. The `(unattributed)` row is shown when it has any session. User
  totals add up to the report's overall total. `--json` carries the same data;
  its shape is the implementer's choice.
- `coga usage` accepts `--by user` and `--user <name>` (exact match), in text
  and `--json` output. `--user "(unattributed)"` selects records without a user.
- Tests cover attributed, unattributed, recurring, delegated recurring and
  other unattended records.
- The topics and templates listed under Context are updated in the same PR.

## Context

### Decisions (nicktoper, 2026-12-22)

- Extend the existing `usage-report` job; do not add a second recurring job.
- Names and per-person token counts are posted to the channel the report
  already uses. This is intended.
- Keep the `coga usage` command. It is already an alias for the
  `bootstrap/usage` ticket, so extend that ticket's `ticket.py`.
- This reverses the "per-person attribution" out-of-scope line in the
  `coga-dev/usage-report/post` topic. Remove that line; the other exclusions
  there still stand.

### Where the code is

- `coga.usage`: `UsageRecord` (`to_json`, `from_json`), `capture_session`,
  `rollup` and `_group_key`. `rollup` groups by one key and rejects unknown
  `by` values; the report needs a user split and agent/model within user.
  `_group_key` labels missing values `(unknown)`, so `user` needs its own
  `(unattributed)` label.
- `from_json` reads named keys and ignores others. Earlier optional fields
  such as `exit_kind` were added without raising `USAGE_SCHEMA`, and old
  records read back as null. Do the same for `user`.
- `launch.spawn_agent_session` is the shared spawn path and the only caller of
  `capture_session`. It has `cfg.current_user`, the ticket and
  `launch_context` (`compose.LaunchContext`: `attended`, `megalaunch` or
  `recurring`). Its callers are `coga launch`,
  `bootstrap/megalaunch/ticket.py` and `bootstrap/ticket/ticket.py`; the last
  sets `stateless_identity`, which identifies an authoring session.
- Identify a recurring run by `ref.directory == "recurring"`, as `launch.py`
  already does for its owner gate. `launch_context` is not enough: a direct
  `coga launch recurring/<name>` and `coga recurring launch --interactive`
  are both `attended`.
- Delegated recurring runs are the trap. The spawned session's ref and ticket
  are the `bootstrap/<name>` target's, with no `recurring` directory and no
  run owner. Both delegation entries go through
  `recurring_runner._run_delegated_task`, which holds the run's ticket. Pass
  its owner from there through `launch.launch_with_before_spawn`,
  `launch._launch` and `launch._LaunchInvocation` to `spawn_agent_session`.
  Background, cited rather than attached: `coga/recurring/delegation`
  (`src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/delegation/SKILL.md`).
- `src/coga/resources/templates/coga/bootstrap/usage/ticket.py` holds the
  `coga usage` options (`BY_CHOICES`) and table.
- `coga/recurring/usage-report/report.py` holds `build_report`, `Report` and
  `render`. It is the only copy; `ticket.py` beside it posts the text.
- Tests: `tests/test_usage.py`, `tests/test_usage_report.py`, and
  `tests/test_launch.py`, which already asserts captured usage fields.

### Topics to update in the same PR

Cited, not attached, because this ticket edits them. Read each before
changing the matching code.

- `coga/usage`:
  `src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md`
  ("The read API").
- `coga-dev/internals/activity-capture`:
  `docs/contexts/coga-dev/internals/activity-capture/SKILL.md` ("Record
  schema" and "Capture point and gates").
- `coga-dev/usage-report/post`:
  `docs/contexts/coga-dev/usage-report/post/SKILL.md` ("Content" and the
  out-of-scope paragraph).
- `coga-dev/internals/agent-spawn`:
  `docs/contexts/coga-dev/internals/agent-spawn/SKILL.md` (per-caller spawn
  parameters), if `spawn_agent_session` gains one.
- `coga/workflows/usage-report/post.md` (`## post` lists the report's splits).
- `coga/recurring/usage-report/ticket.md` (says usage is not attributed per
  person) and `src/coga/resources/templates/coga/bootstrap/usage/ticket.md`
  (lists the groupings).

### Expect

- Early reports are mostly `(unattributed)`.
- Recurring usage mostly lands on one person, because the repo's `owner` runs
  the sweep and a template without an owner takes its creator's name.

### Out of scope

- Dollar figures, budgets and plan comparison.
- Backfilling or rewriting old records.
- Removing or renaming `coga usage`.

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
    status: draft                          # CLI state: draft, active, paused, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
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
      enter: git/ticket-enter              # Optional step scripts: run.py before each step,
      exit: git/ticket-exit                #   and after each step change.
      steps:
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                      # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
A workflow run: selects a script for its step. A sibling ticket.py supplies the default script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents activation while it is empty. Actual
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

Optional ## Blockers and ## Blocker reminders are CLI-maintained. Preserve
blocker IDs, timestamps, actor names, resolved answers, and reminder fingerprints
with last_reminded timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/recurring-for-token-usage-per-users
base: main
remote: origin

## Implement handoff

- Plan and Slack row layout (labelled lines, not aligned columns) approved by nicktoper in session.
- Attribution lives in `launch._usage_user`; `delegated_run_owner` is None unless the session is a delegated run.
- An ownerless delegated run is refused by validation before spawn, so its fallback is tested at `launch_with_before_spawn`.
- No remaining work known; peer review is next.

## PR

```yaml
title: Attribute agent usage per user in records, report and coga usage
author: claude
author_evidence: Implement session ran Claude (Opus 5.6) under coga launch.
head: 0f0a4f252c86de7a607af80b054a54a78e487e71
base: c68c4f1f76c551d0bd32576299ab0b6e5d6c4e18
depth: deep
rationale: No independent review yet; changes a persisted record and the shared spawn path.
implementation: Usage records gain an optional user, chosen at spawn by the ticket's five ordered rules.
  The weekly report adds a per-user split with agent/model rows, and coga usage gains --by user and --user.
deviations: None from the ticket. rollup gains an internal agent/model grouping that coga usage --by does
  not offer.
limitations: Existing records show as (unattributed). No real agent session or Slack post was run. Native
  Windows and macOS checks are deferred to release.
files:
  coga/recurring/usage-report/report.py: Add the By user split and its JSON.
  coga/recurring/usage-report/ticket.md: Describe the split; drop the no-attribution statement.
  coga/workflows/usage-report/post.md: List the new split.
  docs/contexts/coga-dev/internals/activity-capture/SKILL.md: Own the user field and its attribution rules.
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: Document the delegated_run_owner parameter.
  docs/contexts/coga-dev/usage-report/post/SKILL.md: Document the split; remove the out-of-scope line.
  src/coga/launch.py: Pick the attributed user and carry the delegated run owner to the spawn.
  src/coga/recurring_runner.py: Pass the delegated run's owner.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md: Document --by user and --user.
  src/coga/resources/templates/coga/bootstrap/usage/ticket.md: List the user grouping and filter.
  src/coga/resources/templates/coga/bootstrap/usage/ticket.py: Add --by user and --user.
  src/coga/usage.py: Store user; group and filter by it; agent/model pairs.
  tests/test_format_bridge.py: Supply the new required delegation argument.
  tests/test_launch.py: Cover attribution for every launch kind; update stubs.
  tests/test_usage.py: Cover the stored field, grouping and exact filter.
  tests/test_usage_report.py: Cover the split, its sums and the unattributed row.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: The peer-review step follows.
checks:
- command: PYTHONPATH=$PWD/src TERM=dumb .venv/bin/python -m pytest -q <every tests/test_*.py, split by
    file into 8 parallel processes>
  status: passed
  head: 0f0a4f252c86de7a607af80b054a54a78e487e71
  base: c68c4f1f76c551d0bd32576299ab0b6e5d6c4e18
  detail: 3371 passed, 27 skipped in 97s; Pop!_OS 24.04, Python 3.12.12 (3.11 not run). Run on the uncommitted
    tree, identical to the committed one outside coga/tasks.
- command: PYTHONPATH=$PWD/src .venv/bin/python coga/recurring/usage-report/report.py
  status: passed
  head: 0f0a4f252c86de7a607af80b054a54a78e487e71
  base: c68c4f1f76c551d0bd32576299ab0b6e5d6c4e18
  detail: Rendered last week from the live logs; the user total equals the overall total.
- command: PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --json --task recurring-for-token-usage-per-users
  status: passed
  head: 0f0a4f252c86de7a607af80b054a54a78e487e71
  base: c68c4f1f76c551d0bd32576299ab0b6e5d6c4e18
  detail: ok_count 1, no issues.
```
