---
title: A spinner behind a question stops the liveness check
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

An agent that keeps animating its screen while it waits on a permission question never looks quiet, so Coga never sends the liveness check. An unattended queue then waits for the whole ticket budget (one hour by default) instead of about three minutes.

## Context

Found in the [OpenCode bug hunt, B2](../../v1/09-make-adding-a-third-agent-one-registry-edit/bugs.md#b2-a-spinner-behind-a-permission-question-stops-the-liveness-check)
on 2026-12-26 with OpenCode 1.18.9 on Linux.

### Reproduction

1. Configure OpenCode as in `coga/configuration`, "Adding another agent".
2. Attach a context over 120,000 bytes to a ticket, so the prompt becomes a
   pointer to a file in `/tmp` and OpenCode asks permission to read it.
3. Run `COGA_REPL_LIVENESS_INTERVAL=30 coga megalaunch <dir>` and leave the
   permission question open.

Expected: a liveness check after 30 quiet seconds, and a stop about two
minutes later if nobody answers. Actual: no check for as long as we watched
(over two minutes). The spinner beside `Read /tmp/...` writes about 1 KB per
second, and `repl_checks.Watch.output` resets the quiet timer on any output.

What still works: the ticket budget. With `COGA_MEGALAUNCH_TASK_BUDGET=80` the
wrap-up request arrived, the ticket was blocked with a resume command, and the
queue went on to the next ticket.

### Design question

Decide what counts as progress. Ignoring output that only redraws the same
cells is one option; it must not stop an agent that is really working behind
a spinner. Do not branch on an agent's name.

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

pr: https://github.com/FastJVM/coga/pull/1422
branch: coga/bugs-a-spinner-behind-a-question-stops-the-liven
base: main
remote: origin
reviewed: 524f0b07fb1b45f151985eb91cd827f675e23bac

## Implementation evidence

Captured raw PTY output on 2026-12-26 (40x120, direct CLI runs, synthetic prompts):

- OpenCode 1.18.9 at a permission question: only braille spinner glyphs at one
  cell (`ESC[9;6H ... ⠦`), about 800 bytes/s. No letter or digit once drawn.
- OpenCode during a silent `sleep 60`: the same spinner plus a `■⬝` bar. Also
  no letter or digit for the whole wait.
- Claude and Codex during a silent `sleep 35`: letters or digits at least
  every 1-2 s (repainted verb, elapsed seconds).

Only output that prints a letter or digit (`str.isalnum`, after
removing escapes, including ones split across reads) resets the quiet clock.
No screen model, no agent names. Claude and Codex behave as before.

Owner approved this rule on 2026-12-26, with its tradeoff: a silent OpenCode
command longer than the quiet interval (900 s unattended) now gets a check.
One Esc does not interrupt the command, so the check may go unanswered and
stop the session after 120 s. Documented in `coga/launch` and
`coga/configuration`. Rejected: a separate longer limit for animation, and
documentation only.

Before the rebase, Claude tested 996209354b5abb126f8b9d2d38053b0a392b45f8
against 4d83cb8d6a3941f9f7f0294e0848e16265ff0d3b on Pop!_OS 24.04 with
Python 3.12.12. With COGA_* unset, `TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider <shard files>`
covered every tests/**/test_*.py file in eight shards (3415 passed, 27 skipped,
0 failed in 86s). `coga validate --task bugs/a-spinner-behind-a-question-stops-the-liveness-che --json`
reported 1 ok and no issues.

At that revision Claude also ran OpenCode 1.18.9 through `run_with_done_marker`,
12 s interval, 85 s session cap. The permission question appeared at 13.5 s, the
check was typed at 25.8 s and OpenCode answered at 32.4 s. The Esc dismissed the
question. Not run live: the full `coga megalaunch` reproduction, and an
unanswered check on OpenCode (a spinner-only child covers that in
`tests/test_repl_supervisor.py`).

## Peer review

The configuration guide promised a stop for an unanswered permission
question, but the live run above showed the agent can answer after Esc.
The launch guide also implied a command ending during the reply window
would time out. Codex corrected both descriptions in 524f0b07f to match
the existing grace period. Git range-diff confirmed that the implementation
patch was unchanged after rebasing onto origin/main.

With a simulated clock and 20 spinner frames per second, Esc went out at
30 s, Enter at 34.5 s and the unanswered check timed out at 154.5 s. An
answer at 40 s deferred the next Esc to 70 s. Numeric output, human input
and disabled checks also behaved as expected.

## PR

```yaml
title: Send the liveness check when only a spinner is moving
author: claude
author_evidence: >-
  Claude Code (Claude Opus 5.6) implemented the change. Codex clarified
  the timeout wording during peer review.
head: 524f0b07fb1b45f151985eb91cd827f675e23bac
base: 4fad708c15f6b5ef7c34d18b71c9f8bfdc6b1b4a
depth: skim
rationale: >-
  The Linux suite and real PTY tests cover both an unanswered check and a
  successful reply. Review the tradeoff for long silent commands that show
  only a spinner.
implementation: >-
  The POSIX supervisor resets the quiet timer when PTY output prints a
  letter or digit outside terminal escapes. Symbol-only animation, such as the OpenCode spinner
  behind a permission question, is quiet. It buffers split escapes
  and counts an unfinished escape over 4096 characters as activity.
deviations: >-
  None.
limitations: >-
  A command that shows only a symbol spinner for longer than the liveness
  interval is checked and can be stopped if the agent cannot answer. An
  animation that repaints words behind a question still counts as activity.
  The full megalaunch reproduction was not run live. Native Windows and macOS
  verification is deferred to release.
files:
  docs/contexts/coga-dev/internals/agent-spawn/SKILL.md: >-
    Describe the activity rule in the supervisor internals.
  src/coga/repl_checks.py: >-
    Add the letter-or-digit test and use it for the quiet timer.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: >-
    Replace the old OpenCode limitation with the new behavior and its tradeoff.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: >-
    Define what counts as activity for quiet checks.
  tests/test_repl_checks.py: >-
    Cover captured spinner output, split reads, real text, titles and unreadable escapes.
  tests/test_repl_supervisor.py: >-
    Cover a spinner-only child stopped by an unanswered check through a real PTY.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 524f0b07fb1b45f151985eb91cd827f675e23bac
  base: 4fad708c15f6b5ef7c34d18b71c9f8bfdc6b1b4a
  detail: >-
    Codex (GPT-6) reviewed the full rebased diff against origin/main in a
    separate session from Claude's implementation. Traced launch, recurring
    and megalaunch into the POSIX watcher. Checked split UTF-8 and escapes,
    input, reply matching, timeout and wrap-up precedence. No persistent
    data or configuration changes. Codex wrote and self-reviewed only the
    documentation correction explaining when the session stops.
    No unresolved findings.
checks:
  - command: |-
      unset ${!COGA_@}
      export TERM=dumb PYTHONPATH="$PWD/src" PIP_NO_CACHE_DIR=1
      mapfile -t files < <(find tests -name 'test_*.py' | LC_ALL=C sort)
      SECONDS=0
      for i in {0..7}; do
        shard=()
        for ((j=i; j<${#files[@]}; j+=8)); do shard+=("${files[j]}"); done
        "$TMPDIR/review311/bin/python" -m pytest -q -p no:cacheprovider "${shard[@]}" >"$TMPDIR/check-$i.log" 2>&1 &
        pids+=("$!")
      done
      fail=0
      for i in {0..7}; do wait "${pids[i]}" || fail=1; tail -6 "$TMPDIR/check-$i.log"; done
      echo "time=$SECONDS"
      exit "$fail"
    status: passed
    head: 524f0b07fb1b45f151985eb91cd827f675e23bac
    base: 4fad708c15f6b5ef7c34d18b71c9f8bfdc6b1b4a
    detail: >-
      3415 passed, 27 skipped, 0 failed in 255s. All 91 test files in eight shards on Linux
      (Pop!_OS 24.04, Python 3.11.15). Created the scratch environment with
      `uv --no-cache venv --python python3.11 "$TMPDIR/review311"` and
      `uv --no-cache pip install --python "$TMPDIR/review311/bin/python" -r pyproject.toml --extra test`.
  - command: >-
      PYTHONPATH="$PWD/src" "$TMPDIR/review311/bin/python" "$TMPDIR/check_clock.py"
    status: passed
    head: 524f0b07fb1b45f151985eb91cd827f675e23bac
    base: 4fad708c15f6b5ef7c34d18b71c9f8bfdc6b1b4a
    detail: >-
      5 passed, 0 skipped, 0 failed in 0.331s on Pop!_OS 24.04, Python 3.11.15.
      Scratch Watch simulation at 20 frames/s verified a 30s quiet interval,
      120s grace after Enter, restart on reply, human input, numeric output
      and disabled checks.
  - command: |-
      unset ${!COGA_@}
      PYTHONPATH="$PWD/src" "$TMPDIR/review311/bin/python" "$TMPDIR/check_reply.py"
    status: passed
    head: 524f0b07fb1b45f151985eb91cd827f675e23bac
    base: 4fad708c15f6b5ef7c34d18b71c9f8bfdc6b1b4a
    detail: >-
      1 passed, 0 skipped, 0 failed in 7.63s on Pop!_OS 24.04, Python 3.11.15.
      A synthetic child on a real PTY received one challenge during spinner
      output, answered it, printed progress and exited naturally.
  - command: >-
      PYTHONPATH="$PWD/src" "$TMPDIR/review311/bin/python" -m coga.cli validate --task bugs/a-spinner-behind-a-question-stops-the-liveness-che --json
    status: passed
    head: 524f0b07fb1b45f151985eb91cd827f675e23bac
    base: 4fad708c15f6b5ef7c34d18b71c9f8bfdc6b1b4a
    detail: >-
      1 ok, 0 issues in 0.778s on Pop!_OS 24.04, Python 3.11.15.
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 524f0b07fb1b45f151985eb91cd827f675e23bac
    base: 4fad708c15f6b5ef7c34d18b71c9f8bfdc6b1b4a
    detail: >-
      No whitespace errors.
```
