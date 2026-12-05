---
title: 4 Design Git handling of ticket state
status: active
owner: nicktoper
contexts:
- coga-dev/principles
- coga/git
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    skills:
    - code/design
    assignee: agent
  - name: evaluate-design
    skills:
    - code/review-design
    assignee: other-agent
  - name: review-design
    skills: []
    assignee: owner
  - name: implement
    skills:
    - code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    skills:
    - code/peer-review
    assignee: other-agent
  - name: push-and-open-pr
    skills: []
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    skills:
    - code/address-pr-comments
    assignee: owner
step: 3 (review-design)
agent: claude
---

## Description

Coga's audit log, `coga/log.md`, is one shared file in the working tree. Every command appends to it directly, so it is always dirty. It has to be carried across every branch switch (`ticket_git.TicketPaths.carried`, `switch_carrying`, megalaunch's `_restore_live_state`/`_merged_log`) and merged line by line at publish time (`ticket_git.merged_log`, `fast_forward_base`'s prefix check). Lines that no step exit publishes (bootstrap launches, usage, `script exited`, a ticket's last lines) stay uncommitted indefinitely. That is the main source of the frictions listed under Context, and it is why `simplify/9`'s line-merge design drew the evaluator's heaviest pushback.

Owner decision (2026-12-04): the log is for reporting and bug detection, so local appends are **transient**. Commands write to a local buffer. The buffer is merged into the shared log after each step and when the session ends. "There can be only one ticket in a repo [checkout at a time], so we can use a `log.pending`." Unpublished lines therefore live in one Git-ignored file, `<coga root>/log.pending`. Nobody writes `coga/log.md` in the working tree any more. Publishing only ever **appends** captured lines on top of the remote tip's log, so there is nothing to merge, nothing to carry, and nothing dirty.

### Acceptance criteria

- [ ] **Buffer.** `coga.logfile.append_log` appends the same encoded line it writes today, but to `<coga root>/log.pending` (new `coga.paths.pending_log_path`), never to `log.md`. The packaged `.gitignore` managed block (`src/coga/resources/templates/coga/.gitignore`) ignores `log.pending` and `log.pending.*`. This repo's `coga/.gitignore` gets the same lines, through `coga init`'s managed-block refresh or by hand in the same PR.
- [ ] **Readers see both.** Every log reader reads the committed log followed by the pending buffer(s). A new `coga.logfile.read_log_bytes(cfg) -> bytes` returns `log.md` + any `log.pending.flushing-*` capture files (oldest first) + `log.pending`. Readers that use it instead of `log_path` directly:
  - `last_activity_map`, `first_activity_map`, `iter_log_messages`, `task_log_lines`;
  - `iter_log_messages_reverse` (pending first, newest-first, then `log.md`);
  - `usage.load_records`;
  - `recurring`'s paused-provenance scan (the function that opens `log_path(cfg)` and matches `paused|created`);
  - `coga_edge.phone_home`.
  
  The serviced-period ledger, megalaunch ordering, `coga status` and `coga show` therefore see a line the moment it is written. That holds before publication, and on a branch as well.
- [ ] **Flush script.** A new packaged step script, `git/log-flush` (`src/coga/resources/templates/coga/bootstrap/skills/git/log-flush/{SKILL.md,run.py}`, listed in `tests/required_package_resources.txt`), publishes the buffer:
  1. Take an exclusive lock, `<coga root>/log.pending.lock` (`coga.oscompat.lock_fd`, wait ≤ 60 s, then fail loud). `append_log` takes the same lock around its open/write/close, so a write is never split from its file.
  2. If `log.pending` is empty and no capture file exists, exit 0 with no network call.
  3. **Capture.** `os.replace(log.pending, log.pending.flushing-<flush id>)`, where the flush id is a fresh UUID. Release the lock, so new appends start a new `log.pending`.
  4. Outside a Git work tree, or with no remote: append each capture file to `log.md` locally, delete it, and report. Coga works without Git.
  5. Otherwise resolve `remote` and `base` the way `git/recurring-enter` does: `## Dev`'s `base:`/`remote:` when a ticket env is present, else the remote default branch per `recurring_checkout._expected_base`. Fetch with the explicit refspec `recurring_checkout.fetch_and_compare` uses. Build a temporary index from `<remote>/<base>` with `log.md` = tip log + every capture file's bytes in order. Commit with message `coga: audit log` and a trailer `Coga-Flush: <id>` per capture file, parent the tip, and push `<oid>:refs/heads/<base>`.
  6. A push rejected as non-fast-forward rebuilds from a fresh fetch (at most 3 attempts). The commit is a pure function of the tip and the captures.
  7. **Idempotent retry.** Before publishing a capture file, look for its `Coga-Flush: <id>` trailer in `<remote>/<base>`'s recent history (`git log --grep`, bounded to the last 200 commits). If it is there, the earlier push landed, so delete the capture without publishing it again. This resolves "pushed but the client saw a failure" without line-identity heuristics.
  8. On success, delete the capture files. Then catch the local base up: on `<base>`, `git merge --ff-only <commit>` when local is an ancestor (`log.md` is never dirty now, so no carry is needed). On another branch, `update-ref refs/heads/<base>` when local is an ancestor and it is not checked out elsewhere. Otherwise warn and leave it. A catch-up warning does not fail the flush.
  9. On any other failure, leave the capture files in place (readers still see them; the next flush retries them first). Print `log-flush: <cause>; audit lines left unpublished — run \`coga sync\` to retry` and exit 1, or 2 for unexpected errors.
- [ ] **Step exits include the buffer.** `git/ticket-exit` and `git/recurring-exit` capture the buffer (steps 1–3 and 7 above) and include the captured lines in the commit `publish_ticket` already builds. Each step change still produces one commit. Captured lines from other refs ride along, because lines are tagged by ref. `publish_ticket` drops `merged_log` and appends the captures to the tip log instead. On failure the captures stay for the next flush.
- [ ] **No more log carry.** `TicketPaths.carried` no longer includes `log_rel`. `fast_forward_base` loses its log prefix check and its pending-line re-append. `git/ticket-enter`'s carry exclusions stop special-casing the log. `git/ticket-exit` `commit_code` keeps excluding `log.md`, as a guard. `coga_edge.megalaunch.return_to_start_branch` drops `log_rel` from its specs, and `_restore_live_state`/`_merged_log` drop their log branch.
- [ ] **Session-end flush.** `coga.cli.main` runs `git/log-flush` once after the dispatched command finishes (normal return, `SystemExit` or exception), but only when **the outermost `coga` process for this repo** sees a non-empty `log.pending` or a capture file. The check is a `stat`, so a session with no new lines spawns nothing.
  - "Outermost" uses `simplify/9`'s marker: the first process sets `COGA_SESSION_ROOT=<resolved repo root>`, and a child with the same value skips. A launched agent's `coga bump` does not flush; the launching `coga launch` flushes after its usage line. That makes the launcher the named publisher of lines written after a ticket's final exit (usage, `script exited`, lines on `done`/`canceled` tickets).
  - The script resolves local-first like every step script. It runs with `cwd=` the host repo root and `COGA_COGA_OS_ROOT` set, with no ticket env. A flush failure makes an otherwise successful command exit with the flush's code.
- [ ] **Megalaunch** calls the same flush after each queue item's `_launch_until_stop` returns. A failure is reported in that item's result and does not stop the queue.
- [ ] **`coga sync` with no argument** runs `git/log-flush` and exits with its code. `coga sync <ticket>` is unchanged; its exit script flushes as above.
- [ ] **Legacy dirty log.** When the working `log.md` differs from `HEAD:log.md`, `git/log-flush` and the two exit scripts refuse before publishing. The error names `python -m coga_edge.migrate_pending_log`, a one-off migration that moves the appended suffix (working text beyond `HEAD`'s, when `HEAD`'s is a prefix) into `log.pending` and restores `log.md` from `HEAD`. Any other difference is reported and left for a human. `coga validate` warns `dirty-audit-log` in the same state.
- [ ] **Trim.** `log_retention`/`coga_edge.trim_log` keep operating on `log.md` only. Because no one appends to the working `log.md` any more, `replace_log`'s concurrent-append race and its "changed before trimming" refusal no longer apply to Coga's own writers.
- [ ] **Tests.**
  - `tests/test_logfile.py`: append goes to pending; `read_log_bytes` ordering; the reverse iterator spans both files.
  - New `tests/test_log_flush.py` (bare-remote clones as in `tests/test_ticket_enter_exit.py`):
    1. A flush publishes and the tree is clean.
    2. Retry after a push that landed (simulate by pushing, then failing before deleting the capture) does not duplicate.
    3. Non-fast-forward rebuild against a competing publisher.
    4. Two concurrent flushers do not lose or duplicate lines.
    5. An append during a flush lands in the next `log.pending`.
    6. No remote / not a work tree appends locally.
    7. Legacy dirty `log.md` refusal, then migration.
    8. A narrow fetch refspec, using the fixture from `test_sweep_fetches_the_base_outside_the_default_refspec`.
  - `tests/test_ticket_enter_exit.py`: a branch round trip leaves `git status` empty under `coga/` with no log carry; the step-exit commit contains the captured lines.
  - A CLI test: an agent's nested `coga bump` does not flush; the outer launch does, and its usage line is published. A `coga chat`-style bootstrap launch publishes its lines.
  - Recurring: the serviced-period ledger is still read correctly before and after a flush.
- [ ] **Docs, same PR.**
  - `coga/git`: "Shared audit log", "Branch to merge", "Branch step scripts" carry text, a new "Log flush" subsection, and `coga sync` without an argument.
  - `coga/lifecycle`, `coga/usage`, `coga/recurring` (ledger reads include pending), `coga/megalaunch`, `coga/cli`.
  - The `coga.logfile` and `coga.taskfile` docstrings.
  - `coga-dev/codebase`.
  - The `.gitignore` template.

### Proposed shape

1. **Kernel (no Git).**
   - `coga/paths.py`: `pending_log_path(cfg)`.
   - `coga/logfile.py`: lock + `append_log` to pending, and `read_log_bytes` used by every reader listed above.
   - `coga/cli.py` `main()`: the outermost-process check and the post-dispatch flush call. It runs the script through a small ticket-free runner factored out of `launch_script.run_launch_hook`; `simplify/9` proposed the same `run_session_exit`, so share it if 9 lands first.
   - `commands/sync.py`: make the argument optional.
2. **Edge, `coga_edge/ticket_git.py`.**
   - `capture_pending(paths) -> list[Capture]` (id, file).
   - `publish_ticket(..., captures)` appends captures to the tip log instead of `merged_log`.
   - `flush_published(captures, remote, base)` implements the trailer check.
   - `fast_forward_base` is simplified.
   - Delete `merged_log` and `log_lines_for` once `coga_edge.migrate_step_scripts` no longer needs them. If it still does, keep them private to that module.
3. **Packaged skills.** Add `git/log-flush/{SKILL.md,run.py}`. Edit `git/ticket-exit/run.py`, `git/recurring-exit/run.py` and `git/ticket-enter/run.py`.
4. **`coga_edge/megalaunch.py`.** Drop the log carry and add the per-item flush.
5. **`coga_edge/migrate_pending_log.py`.** The one-off migration, plus the `coga validate` warning in `coga/validate.py`.
6. **Order:** kernel buffer + readers (tests green with no publisher) → `log-flush` script → exit scripts and carry removal → CLI hook and `coga sync` → megalaunch → migration → docs.

### Out of scope

- **Moving or renaming tickets.** The global log still tags lines with the old slug. Give it its own ticket.
- **Publishing drafts created by `coga create`**, and other non-log `coga/` state at session end. That is `simplify/9`'s remaining scope, which this design shrinks to tickets only (see Open Questions).
- **Diverged local `main`** from hand-committed ticket state. Once the log stops being committed by hand, the remaining cause is hand-committed tickets, which belongs to `simplify/9`.
- **Per-ticket log files** and splitting the existing 4,129-line `coga/log.md`. Its format and contents are unchanged.
- **Changing trim-log retention.**

## Context

### Code map (verified 2026-12-04)

- `src/coga/logfile.py`:
  - `append_log` is the single writer: O_APPEND to `log_path(cfg)`, returns the encoded line.
  - Readers: `last_activity_map`, `first_activity_map` (megalaunch oldest-first order via `coga.service_order`, plus `coga status --order-by created`), `iter_log_messages`, `iter_log_messages_reverse`, `task_log_lines` (`coga show`).
  - `replace_log` is used by trim through `coga.log_retention`.
- Direct `log_path` readers outside `logfile`:
  - `coga.usage.load_records`;
  - `coga.recurring`'s paused-provenance scan (opens `log_path(cfg)` and matches `paused|created`);
  - `coga_edge.phone_home` (`log_path(cfg).read_bytes()`);
  - `coga_edge.trim_log`;
  - `coga_edge.megalaunch.return_to_start_branch` (log as a carried path).
  
  `coga.movement_cursor` and `coga.log_retention` parse bytes they are handed.
- Writers (all through `append_log`): `create`, `mark`, `bump`, `commands.mark`, `commands.owner`, `commands.init`, `launch`, `launch_script`, `usage.append_record`, `notification.slack`, `coga_edge.slack`, `recurring`, `recurring_runner`, `coga_edge.megalaunch`, `coga_edge.phone_home`, `coga_edge.migrate_in_progress`, `bootstrap/unblock/ticket.py`, `bootstrap/recurring-promote/promotion.py`. Changing `append_log` covers them all.
- `src/coga_edge/ticket_git.py`:
  - `TicketPaths.carried` includes `log_rel`.
  - `publish_ticket` builds one commit in a temp index from `<remote>/<base>` and merges the log with `merged_log(base, local, slug)`, which publishes only this slug's lines (deduplicated by set membership).
  - `fast_forward_base` refuses when the working log is not a prefix extension of the local base's, then re-appends pending lines after the merge.
  - All of that machinery exists only because the working `log.md` is written directly.
- `git/ticket-exit/run.py` `commit_code` excludes `tasks_rel` and `log_rel` from code commits. `git/ticket-enter/run.py` special-cases `log_rel` in its carry. `git/recurring-exit/run.py` calls `publish_ticket` + `fast_forward_base`.
- `coga.recurring_checkout.fetch_and_compare` fetches `+refs/heads/<base>:refs/remotes/<remote>/<base>` explicitly; use it for the narrow-refspec case. `_expected_base` resolves the remote default branch.
- `coga.oscompat.lock_fd` / `unlock_fd` provide a cross-platform OS file lock that is released on process death. `lock_fd(fd, blocking=...)` has no timeout: `blocking=True` waits forever, `blocking=False` raises `BlockingIOError`. The 60 s bound is a poll loop over `blocking=False` in the caller.
- `coga.step_scripts.run_exit_script` runs a workflow `exit:` after a step change. `coga.launch_script.run_launch_hook` runs a hook but requires a `TaskRef`, so a ticket-free runner must be factored out of it.
- The `coga/.gitignore` managed block comes from `src/coga/resources/templates/coga/.gitignore`.

### Problems observed (2026-12-04)

- **Diverged `main` blocks megalaunch.** Ticket-state commits made locally on `main` (tickets filed in a `coga chat` session) were unpushed while a recurring Dream run pushed `recurring/dream: ticket state` to `origin/main`. `coga megalaunch simplify` then failed at `git merge --ff-only refs/remotes/origin/main`, exit 2. Fixed by hand with `git rebase origin/main`.
- **No way to move or rename a ticket.** After `mv`-ing three drafts into `simplify/`, their `created` lines still name the old slugs, body cross-references needed fixing by hand, and megalaunch ordering lost their history. Out of scope here.
- **`coga/log.md` left dirty.** Launches append to it and nothing commits it (`v1/05-launch-on-a-stale-feature-branch-leaves-projected`, `simplify/9`). **This ticket's subject.**
- **Tickets created outside a workflow stay untracked.** Owned by `simplify/9`.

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
## Dev

branch: coga/simplify-4-design-git-handling-of-ticket-state
base: main
remote: origin


## Design decisions (owner, attended design session 2026-12-04)

- The log is for reporting and bug detection, so local lines are transient and are merged after each step: "let's just have a local log per ticket and we'll merge after each step... no merge conflict and it's easy and clear".
- One buffer per checkout rather than one per ticket: "technically there can be only one ticket in a repo so we can use a log.pending". Events that belong to no ticket use the same buffer.
- Lines written after a ticket's last exit: "flush" (the outermost process flushes when it ends).
- Unanswered, so the spec's defaults apply: no per-ticket log files; the existing `coga/log.md` stays as it is; ticket moves are out of scope.

## Open Questions

1. **`simplify/9` scope.** This ticket takes over 9's log publishing. 9 still covers publishing `coga create` drafts and other ticket edits at session end. Should 9 shrink to that and reuse this ticket's session-end hook and runner, or be canceled and folded in here?
2. **Config key.** The spec hardcodes the ref `git/log-flush`, resolved local-first so a repo can override it. A non-Git repo needs no override because the script handles that case. Should there be a `[log] flush` key instead?
3. **Exit code.** A failed flush makes an otherwise successful command exit non-zero ("fail loud"), with the lines kept in capture files. Is that acceptable, or should it only warn?
4. **Commit volume.** Every session that writes a line (including `coga chat`, `coga create`, recurring sweeps) produces a `coga: audit log` commit on `main`. Is that acceptable, or should the session-end flush be skipped when a step exit already published in the same process?
5. **Branch-local readers.** On a ticket branch, the working `log.md` is the branch's older copy, so `coga show`/`status` there miss lines published elsewhere since the branch was cut (pending lines are still seen). Accept, or have readers prefer `<remote>/<base>:log.md`?

## Evaluator review

**Revise before implementation.** The single pending buffer addresses the owner's dirty-checkout problem. The required sections compose, and the frozen `code/design-then-implement` workflow places the decision with the owner. The following cases change what operators and other Coga commands would observe.

### Must fix before implementation, in priority order

1. **A normal trim would trigger the legacy-log refusal.** `src/coga_edge/trim_log.py` (`trim`, `main`) replaces the working log and immediately bumps. The packaged `trim-log/run` workflow invokes `git/recurring-exit` on that bump. Removing even one expired event produces a legitimate difference from HEAD that the suffix migration cannot accept. Likewise, in a Git repo without a remote, the proposed local append makes the *second* flush see a dirty log of Coga's own making. Specify who owns the compacted bytes, when the guard applies, and how a later remote publication preserves a trim. Exercise a trim that removes an event through its real exit, and two successive local-only flushes. Keep the retention policy intact.

2. **Define publication ownership and the retry guarantee.** Releasing the append lock after rename lets a second flusher pick up the first flusher's capture. A ticket exit and a standalone flush can select the same file. A fresh UUID alone also gives readers no capture order. Specify how publishers claim or serialize captures while appends continue, and what establishes their order across restarts. Every publishing path needs the same receipt, including `ticket_git.publish_ticket`, which currently creates only a subject, and every rebuild must check the newly fetched tip. A successful push followed by 201 unrelated commits defeats the proposed receipt window. A local append followed by a crash before unlink has no Git receipt at all. Bind an unresolved capture to its publication destination, or specify how a ticket exit targeting a different base from the session default recovers it. Give the owner an explicit choice of recovery guarantee for ambiguous cases. Test delayed retry, interrupted local publication and overlapping exit/sync using identical audit lines.

3. **Specify what a reader sees when publication succeeds.** Deleting a capture *before* fast-forward creates a window in which neither local file contains the event. On a ticket branch, a diverged base, or when another worktree holds the base, that window can last indefinitely. This loses even an event created in this checkout. During capture a reader can enumerate no captures, then open the newly rotated empty buffer. `recurring.read_serviced_ledger` uses this view to decide whether work has already run, and `usage.load_records` counts occurrences. Decide the supported visibility on each checkout and how a reader gets a consistent snapshot through rotation, publication and failed catch-up. Test observations during those operations and after a successful flush on an unchanged feature branch. Preserve the bounded tail read of `logfile.iter_log_messages_reverse` and `tests/test_recurring.py::test_read_serviced_ledger_bounds_its_read_to_the_log_tail` when defining the common reader.

4. **Define which CLI invocation owns the flush.** The presence of an old buffer would make a read-only `status`, `show`, or `recurring list` fetch and push. The packaged `coga/launch` section “Read-only command dispatch” expressly excludes an exit sweep, including on refusal. `commands.recurring.list_recurring` invokes that mode in process. A failed argumentless `sync` leaves captures that its own finalizer would immediately retry. Conversely, fresh `commands.init._do_init` writes onboarding history in its target, while `cli.main` can start with no config or with another repo's config. Specify hook eligibility, target root, and precedence of an existing command failure. Test read-only with leftover work and no subprocess publication, one attempt per explicit sync, and init with a separate target. Resolve hook ownership with `simplify/9`, whose current criteria also claim CLI dispatch, argumentless sync and megalaunch.

5. **Protect pre-upgrade checkouts and staged state.** `git/ticket-exit/run.py::commit_code` uses `git add -A` excluding the tasks and tracked log paths. Existing adopters and older ticket branches may have neither new ignore rule. A normal exit could then commit the pending log, captures or lock to a code branch and remove a pending file from the checkout on switch. Package template edits only cover new scaffolds (`commands.init._do_init`). Define an upgrade path or an independent exclusion before branch operations, and check an old branch with the old ignore file. For migration, distinguish working bytes, index and HEAD, preserve partially staged edits, and specify how a repeat after interruption avoids duplicating the suffix. Check staged-only changes, an unborn HEAD and an interrupted migration.

6. **Preserve audit bytes and record boundaries.** `ticket_git.git` uses text-mode subprocesses. Routing a Git blob through it can normalize CRLF or reject invalid UTF-8. `logfile.parse_events` and the packaged trim-log ticket protect opaque and incomplete bytes. A literal concatenation after a tip lacking a final LF fuses its last record with the first pending event. Define the boundary rule for both readers and publishers, including safe refusal if necessary. Test a tip containing CRLF, invalid bytes and an unterminated final record, then verify the published blob and the first new event.

### Optional recommendations and verification

Keep the Git predicate for validation with the publication policy and share its result with the diagnostic. Preserve the existing stop-on-rejection contract for ticket state, or explicitly define its conflict rule if adding retries there. A standalone log-only rebuild has no ticket content to overwrite. For megalaunch, inject a flush failure in the first of two items and preserve a pre-existing `stops_run` if checkout recovery also failed.

Three existing contract tests passed with the repo virtualenv: `test_iter_log_messages_reverse_handles_a_missing_trailing_newline`, `test_read_serviced_ledger_bounds_its_read_to_the_log_tail`, and `test_trim_preserves_an_append_after_planning`. These exercise current behavior. The new publication and interruption cases above are acceptance tests for the implementation.
