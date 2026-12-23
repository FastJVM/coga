---
title: Cap unattended recurring sessions at 2 h by default
status: active
owner: nicktoper
created: 2026-12-22 11:44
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
agent: claude
---

## Description

Give each unattended recurring agent session a default session limit of
7,200 s. The owner decided this on 2026-12-22.

**Launch only after PR #1408 has merged** (ticket
`idle-timeout-kills-an-agent-that-is-waiting-on-its`). It supplies the
liveness check, the wrap-up request and the renamed settings. If
`session_limits.resolve_session_limit` is not on `main`, stop and tell the
owner.

Why now: before #1408, a recurring agent that goes quiet is stopped at
900 s. After it, an agent that keeps answering the check is never stopped,
so one stuck job can hold up the rest of the sweep indefinitely.

Done means an unattended recurring run on POSIX with no override passes a
7,200 s limit to both the direct and the delegated launch, an environment
or config value still wins (including an explicit `0` to disarm it),
interactive and native Windows runs still get no default limit, tests cover
those cases (config `0` and environment `0` separately), megalaunch still
gets no default session limit, and the recurring defaults in the docs say so.

## Context

### Decided policy

| Recurring run | Liveness interval | Session limit |
|---|---|---|
| Unattended, POSIX | 900 s (unchanged) | 7,200 s (new) |
| `--interactive` | none (unchanged) | none (unchanged) |
| Native Windows | unsupported (unchanged) | none (unchanged) |

- The limit is per agent session. A run with several agent steps gets a
  fresh two hours for each. Megalaunch's hour is different: a budget per ticket
  per run. Do not add one here.
- The wrap-up request comes with any armed limit, at 6,600 s here. It needs
  no recurring-specific code. Blocking is wanted:
  `recurring_runner._block_if_unfinished` already blocks an unfinished run
  and notifies the owner, so for a direct run the wrap-up only adds a
  handoff. A delegated run (`resolve-conflicts`) is asked only for a progress
  report (`launch._wrap_request`), and the runner blocks it at the limit.
- Work longer than two hours is resumed by a human with `coga launch`, or its
  repo raises `[launch].session_limit`.
- Windows gets no default because a limit there is a hard kill with no
  wrap-up. Megalaunch makes the same exception for its budget.

### Where to change it (names as of PR #1408)

- `recurring_runner` resolves both limits together, just before it calls
  the direct launch or `_run_delegated_task`. The liveness default there,
  `_RECURRING_LIVENESS_INTERVAL_SECONDS`, is the pattern to follow.
- `session_limits.resolve_session_limit(cfg)` takes no default. Megalaunch
  calls it too and must keep getting no default from it, since megalaunch
  has its own task budget.
- `Config.launch_session_limit` is `None` both when the key is absent and
  when it is `0`. A default needs to tell those apart, as
  `launch_liveness_interval_present` does for the interval. `config._parse_launch`
  sets that flag.
- The `resolve_session_limit` docstring says no caller arms an implicit cap.
  Update it.
- Tests: `tests/test_recurring.py`, beside
  `test_recurring_session_limit_resolution` and
  `test_recurring_launch_interactive_leaves_limits_unarmed`. The first asserts
  there is no default, and its `_timeout_cfg` stub needs the presence flag.
- Docs: `coga/configuration` (`[launch]` keys and their defaults), the
  `[launch]` comment in the package `coga.toml` template (its sample
  `session_limit = 0` would disarm the new default if uncommented, so change
  the value too), and any
  `coga/recurring` topic that states the defaults. These are editing
  targets under `src/coga/resources/templates/coga/`, so they are not
  attached.

### Evidence

Committed usage records since 2026-09-01 show 17 Dream sessions. Four ran
over an hour: 5,252 s (09-14), 3,609 s (09-21), 5,599 s (10-19, finished) and
4,513 s (10-26, timed out). The five in December took 1,232 to 1,674 s. The
records do not say which were interactive. The owner chose 2 h over 1 h
because all of these fit before the wrap-up at 6,600 s. The cost is that a
stuck job can hold up the sweep for longer.

### Out of scope

The check, wrap-up and stop reporting themselves, megalaunch's budget, and
per-job limits in recurring templates.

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

pr: https://github.com/FastJVM/coga/pull/1409
branch: coga/decide-liveness-check-and-session-limit-for-recu
base: main
remote: origin
reviewed: 4a0d7c9e634b5294442b9ee56bd66dbff45ab17a

## Implement handoff

- The owner approved the plan in session. `resolve_session_limit` takes an
  optional `default=None`, unlike its two siblings, so megalaunch and any
  repo-local copy of its script keep working unchanged. Tradeoff: a new caller
  that forgets the default silently gets no limit.
- `session_limit` in `[launch]` is shared, so setting it also caps megalaunch
  sessions. The `coga.toml` template comment says so.
- No `coga/recurring` topic states the defaults; none needed a change.

## Peer review

- Confirmed #1408 on main. The rebase brought in ticket state only.
  `git range-diff` showed the same implementation patch at `4a0d7c9e6`.
- Both launch paths forward the resolved limit to each agent spawn. The
  existing supervisor reserves 600 seconds for wrap-up. Megalaunch still
  calls the resolver without a default.
- Pushed the same patch with a lease on the implementation head. Peer review
  passed. Native Windows and macOS checks are deferred to release.

## PR

```yaml
title: Cap unattended recurring sessions at 2 h by default
author: claude
author_evidence: "The implementation session used Claude Code (Claude Opus 5.6)."
head: 4a0d7c9e634b5294442b9ee56bd66dbff45ab17a
base: 8fe6675f36ea2feb9f6e2416b8cb369d07b28f40
depth: skim
rationale: >-
  The runner changes one default. The full suite and simulated deadlines
  cover both launch paths. Review the shared setting before overriding it
  because a configured session limit also applies to megalaunch.
implementation: >-
  Unattended recurring agents on POSIX get 7,200 seconds per session.
  Environment values take precedence over shared config. An explicit zero
  in either disables the cap. Interactive runs, native Windows and
  megalaunch keep their previous defaults.
deviations: "None. The resolver still accepts a call without a default."
limitations: >-
  The deadline was simulated without waiting two hours. Windows policy was
  simulated on Linux. Native Windows and macOS runs are deferred to release.
  Python 3.11 was not tested in this review.
files:
  src/coga/config.py: "Record whether session_limit is present in config."
  src/coga/recurring_runner.py: "Supply the default for unattended POSIX runs."
  src/coga/session_limits.py: "Resolve env, then config, then the caller's default."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: "Document the recurring defaults."
  src/coga/resources/templates/coga/coga.toml: "Update the comment and sample value."
  tests/test_config.py: "Cover the presence flag."
  tests/test_megalaunch.py: "Cover megalaunch getting no default session limit."
  tests/test_recurring.py: "Cover precedence, both launch paths, interactive and Windows."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 4a0d7c9e634b5294442b9ee56bd66dbff45ab17a
  base: 8fe6675f36ea2feb9f6e2416b8cb369d07b28f40
  detail: >-
    Codex independently reviewed the full eight-file diff against origin/main
    with no overlap with Claude's implementation session. Traced config parsing,
    direct and delegated spawns, per-session deadlines, timeout handling and
    megalaunch budget isolation. No findings or code corrections.
checks:
  - command: >-
      mkdir "$TMPDIR/peer" && export PYTHONPATH="$PWD/src" TERM=dumb && time ls -S tests/test_*.py | xargs -P5 -n1 sh -c 'd="$TMPDIR/peer/${1##*/}"; mkdir "$d" && TMPDIR="$d" .venv/bin/python -m pytest -q -p no:cacheprovider "$1" >"$d/result" 2>&1' sh
    status: passed
    head: 4a0d7c9e634b5294442b9ee56bd66dbff45ab17a
    base: 8fe6675f36ea2feb9f6e2416b8cb369d07b28f40
    detail: "On Pop!_OS 24.04 LTS with Python 3.12.12, all 91 test files ran in 83.227 s. 3,372 passed, 27 skipped, 0 failed."
  - command: >-
      PYTHONPATH="$PWD/src:$PWD/tests" TERM=dumb .venv/bin/python -m pytest -q -p no:cacheprovider -p conftest "$TMPDIR/test_default.py"
    status: passed
    head: 4a0d7c9e634b5294442b9ee56bd66dbff45ab17a
    base: 8fe6675f36ea2feb9f6e2416b8cb369d07b28f40
    detail: "On Pop!_OS 24.04 LTS with Python 3.12.12, 2 passed, 0 skipped, 0 failed in 0.71 s. A scratch variant of test_timeout_reason_survives_period_launch removed the explicit override and drove Watch with simulated time. Both paths wrapped at 6,600 s and blocked with the timeout reason at 7,200 s."
  - command: >-
      PYTHONPATH=$PWD/src TERM=dumb .venv/bin/python -m coga.cli validate --json > "$TMPDIR/peer-validate.json"
    status: passed
    head: 4a0d7c9e634b5294442b9ee56bd66dbff45ab17a
    base: 8fe6675f36ea2feb9f6e2416b8cb369d07b28f40
    detail: "No errors. Other tickets had 48 obsolete key warnings and two large blackboard warnings."
  - command: >-
      git diff --check origin/main...HEAD
    status: passed
    head: 4a0d7c9e634b5294442b9ee56bd66dbff45ab17a
    base: 8fe6675f36ea2feb9f6e2416b8cb369d07b28f40
    detail: "No whitespace errors."
```
