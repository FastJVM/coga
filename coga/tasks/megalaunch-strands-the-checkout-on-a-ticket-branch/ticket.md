---
title: Megalaunch strands the checkout on a ticket branch when a step leaves non-ticket
  files dirty
status: active
owner: nicktoper
created: 2026-12-04 21:05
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

When a workflow's `exit` script fails, record Git's actual error so the failure can be diagnosed later, and stop one failed ticket from blocking every later megalaunch. This ticket captures evidence; it does not prevent the failure. A follow-up ticket reads what was captured and decides whether to fix the cause.

Three changes:

1. **Capture the error.** Today the ticket's `## Step exit failure` section says only `exit script 'git/ticket-exit' failed (exit 1)`; Git's message, which names the blocking files, appears only in the terminal. Put that message in the section and in the ticket's `events.log`. The log line matters most: a successful `coga sync <ticket>` clears the section, and the follow-up needs the evidence weeks later. Also log two failures in megalaunch itself: it cannot return to the start branch after a ticket, and it refuses to start because of the checkout's branch or changes. Start all these log lines with one fixed, searchable prefix, cap their length, and redact credentials in remote URLs, because the logs are pushed.
2. **Skip instead of stopping.** When a sweep reaches a ticket that already carries a `## Step exit failure` section, and has launched nothing for it in this run, report it under a new outcome, `skipped-exit-failure`, with the recorded failure and recovery hint, then continue with the next ticket. This applies to the bare sweep, `--pick` and the dependency drain. Like other skips it does not make megalaunch exit non-zero, but the summary must show it. A failure that happens during the run still stops the queue and leaves the checkout in place for recovery.
3. **Document it.** Say that a process outliving its step must write outside the tracked tree until it finishes, because `git/ticket-exit` commits everything outside Coga state.

Done means tests show that: a `git switch` refused by a dirty tracked file leaves Git's message and the file name in both the section and `events.log`; the log line survives a successful `coga sync`; both megalaunch failures leave a log line; and a sweep whose first ticket is `active` with an old failure section reports it skipped and launches the second. The three docs listed under Context match the new behavior.

## Context

### What happened

In solarmonero on 2026-12-04, `core/46-memory-organization` started a detached benchmark of about 6 hours writing under `results/`, then ran `coga block`. `git/ticket-exit` committed and pushed the partial output, the benchmark kept rewriting those files, and `git switch main` refused. The queue stopped with the checkout on the ticket branch, and later runs refused to start. Once the checkout was back on `main` and the ticket was unblocked, the old failure section stopped the next sweep too, with nothing launched. (While still blocked, a bare sweep reports it as `skipped-unresolved-blocker`.)

Reproduced on 2026-12-23 against current `main` in a disposable copy, using the real exit script and a `pre-push` hook that appends to a just-committed file. That hook is a deterministic stand-in for the background writer and suits the regression test; the `te` fixture in `tests/test_ticket_enter_exit.py` provides the repo and remote.

PR #1353 (2026-12-11) already made the refusal on a `coga/*` branch name the dirty files and a recovery. Leave that message alone.

### Where the code is

`src/coga_edge/megalaunch.py` no longer exists; megalaunch is `ticket.py` in `src/coga/resources/templates/coga/bootstrap/megalaunch/`.

- `ticket_git.run_op` (under `bootstrap/workflows/_scripts/git/_lib/`) lets Git write straight to the terminal, so its exception holds only the exit code. `launch_script.run_hook_script` does not capture the script's output either, so `step_scripts.run_exit_script` has only the exit code to record.
- `run_hook_script` is shared by `enter`, `exit` and the session exit. Output must stay visible in the terminal as it is now.
- `step_scripts.exit_failure` reads the message back as the second blank-line-separated block of the section, and `run_exit_script` joins the message onto one line. A multiline Git error must survive that round trip.
- `logfile.append_log` accepts raw multiline text and writes one line to the ticket's `events.log`.
- In megalaunch, `_launch_chain` checks `exit_failure` before each step and returns `failed` with `stops_run=True`. That is the check to change, only while `launched` is false. `_chain_stop_result` handles a failure during the run and keeps stopping. `_launch_until_stop` turns a failed return to the start branch into a stopping result without logging it.
- `MegalaunchOutcome` is a fixed set. A new value also touches `MegalaunchRun.counts`, `render_run_summary` and `_drain_post_text`. Callers use the `skipped-` prefix to keep skips out of the `--max-tasks` budget.
- `_drain_satisfied_blockers` calls `_release_for_launch` before `_launch_chain` checks `exit_failure`. Check for an old failure before the release, so a skipped ticket stays blocked with its asks intact.
- `launch_script._run_teeing_stderr` already relays and captures stderr, but without a traceback it keeps only the last line. Reused unchanged, it would lose the filenames.
- `test_exit_failure_blocks_relaunch_until_manual_recovery` asserts `failed == 1` for a picked ticket and must change.

### Docs to update in the same PR

Under `src/coga/resources/templates/coga/bootstrap/contexts/coga/`: `megalaunch/SKILL.md` (the skip, and what still stops the queue), `workflows/SKILL.md` (what the failure record holds), and `git/step-scripts/SKILL.md` (long-running output, and its statement that `coga sync <ticket>` writes no audit line, since a failed sync now logs). Cited, not attached, because this ticket edits them.

### Out of scope

- Detecting background writers or files that change during the handoff, and refusing the handoff because of them.
- Continuing a sweep from a separate worktree after a failure.
- Any automatic recovery of the checkout.
- Logging `enter` script failures.
- Refusing a start branch with uncommitted code. If someone switches to `main` by hand with dirty code, the next ticket's exit can commit it. That risk exists today, and skipping makes it easier to reach; accepted here.

The repo's rule is to fail loudly on rare cases, not add code to work around them. One background-writer incident is known so far. The follow-up, `decide-whether-to-prevent-megalaunch-strandings-fr`, revisits this with evidence.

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

The recurring runner writes delegate on materialized period tickets. It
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

pr: https://github.com/FastJVM/coga/pull/1413
reviewed: 02bd52f6b48cc7222cfac7b2d0450f53266bfa89
branch: coga/megalaunch-strands-the-checkout-on-a-ticket-bran
base: main
remote: origin

## Handoff (implement)

- Owner approved the plan in session, including losing Git's push progress meter during `exit` scripts.
- Search `checkout-failure:` in `events.log` files and `coga/log/` for the follow-up ticket's evidence.

## Peer review

Codex approved the rebased head below. The original implementation is 5f6c48bef. Review corrections are 6b2cd8456 (failed scripted bump), 9f0dd405b (live partial lines), and 02bd52f6b (drain snapshot). All four patches survived the rebase unchanged, and the remote ticket branch matches HEAD. The Ctrl-C probe used a file as evidence because an interrupted stdout print was unreliable.

## PR

```yaml
title: Record Git's error when an exit script fails and skip old failures in megalaunch
author: claude
author_evidence: >-
  Claude Code (Opus 5.6) implemented the change. Codex added three corrections during peer review.
head: 02bd52f6b48cc7222cfac7b2d0450f53266bfa89
base: 15417c1e3c33fdbff4a60e0e2730985a65279a26
depth: deep
rationale: >-
  Inspect when the queue continues and which diagnostics reach tracked logs.
  The stderr relay also serves script phases, and Codex reviewed its own corrections.
implementation: >-
  Failed exits keep Git's multiline error in the blackboard and a searchable checkout-failure:
  event that survives sync. Megalaunch also logs refused starts and failed returns.
  Sweeps, picks and dependency drains skip old failures without spending a launch slot
  or answering blocked asks. A new exit failure stops the queue, including when a script
  propagates a failed bump without an enter hook.
deviations: "None. Capturing the exit script's stderr keeps the Git helper unchanged."
limitations: >-
  Exit hooks use a pipe, so Git loses its push progress meter and terminal colours as accepted.
  Only the last 4,000 characters of cleaned stderr are kept. Refused starts and failed returns
  during interruption use the session log. Recovery stays manual. Native Windows and macOS
  checks are deferred to release.
files:
  src/coga/launch_script.py: "Relay flushed bytes immediately and collect complete lines for diagnostics."
  src/coga/step_scripts.py: "Record and parse multiline exit failures and append the durable log event."
  src/coga/text.py: "Remove URL credentials before truncation."
  src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py: "Log checkout errors, skip old failures and stop on new ones."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Explain skips, stops and log locations."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Describe the failure record and retention."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md: "Explain background output and failed sync logging."
  tests/test_megalaunch.py: "Keep blocked asks intact for partial and complete dependency satisfaction."
  tests/test_step_scripts.py: "Cover live output, redaction, truncation, picked skips and failed scripted bumps."
  tests/test_ticket_enter_exit.py: "Exercise Git refusal, sync, sweep continuation and checkout logs."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 02bd52f6b48cc7222cfac7b2d0450f53266bfa89
  base: 15417c1e3c33fdbff4a60e0e2730985a65279a26
  detail: >-
    Codex reviewed the full rebased diff independently of Claude's implementation session.
    Reproduced and fixed delayed stderr prompts and a queue continuation after a failed scripted bump.
    Checked the drain against the same revision as the asks. Re-reviewed all three corrections
    and compared all four patches across rebase. No outstanding findings.
checks:
  - command: >-
      ls -S tests/test_*.py | xargs -P 10 -n 1 bash -c 'd=$(mktemp -d "$TMPDIR/peer.XXXXXX") && TMPDIR="$d" PYTHONPATH="$PWD/src" TERM=dumb .venv/bin/python -m pytest -q -rfE -p no:cacheprovider "$0" > "$TMPDIR/${0##*/}.out" 2>&1'
    status: passed
    head: 02bd52f6b48cc7222cfac7b2d0450f53266bfa89
    base: 15417c1e3c33fdbff4a60e0e2730985a65279a26
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.12.12. All 91 files, 3,362 passed, 27 skipped, 0 failed in 110.69s."
  - command: >-
      PYTHONPATH=$PWD/src TERM=dumb "$TMPDIR/review311/bin/python" -m pytest -q -rfE -p no:cacheprovider tests/test_step_scripts.py tests/test_ticket_enter_exit.py tests/test_megalaunch.py -k 'exit_failure or scripted_bump or relays_partial or refused_switch or failed_return or refuses_to_start'
    status: passed
    head: 02bd52f6b48cc7222cfac7b2d0450f53266bfa89
    base: 15417c1e3c33fdbff4a60e0e2730985a65279a26
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.11.15 in a disposable venv with test extras. 11 passed, 166 deselected, 0 skipped, 0 failed in 20.55s."
  - command: PYTHONPATH=$PWD/src .venv/bin/python "$TMPDIR/check_interrupt.py"
    status: passed
    head: 02bd52f6b48cc7222cfac7b2d0450f53266bfa89
    base: 15417c1e3c33fdbff4a60e0e2730985a65279a26
    detail: >-
      Linux Pop!_OS 24.04 LTS, Python 3.12.12. Disposable process-group SIGINT probe.
      The child waited 80 ms and wrote its cleanup file before the relay returned 130
      in 10 of 10 trials, 0 skipped, 0 failed in 5.75s.
  - command: PYTHONPATH=$PWD/src TERM=dumb .venv/bin/coga validate --task "$COGA_TASK_SLUG"
    status: passed
    head: 02bd52f6b48cc7222cfac7b2d0450f53266bfa89
    base: 15417c1e3c33fdbff4a60e0e2730985a65279a26
    detail: "Linux Pop!_OS 24.04 LTS, Python 3.12.12. One task passed in 0.38s."
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 02bd52f6b48cc7222cfac7b2d0450f53266bfa89
    base: 15417c1e3c33fdbff4a60e0e2730985a65279a26
    detail: "No whitespace errors."
  - command: Native Windows and macOS full suites
    status: not-run
    detail: "Deferred to release under the repository verification policy."
```
