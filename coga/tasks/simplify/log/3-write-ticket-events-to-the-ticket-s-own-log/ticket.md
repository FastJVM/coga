---
title: 3 Write ticket events to the ticket's own log
status: active
owner: nicktoper
contexts:
- coga-dev/principles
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

Every ticket event today lands in the shared `coga/log.md`, so the file is
always dirty, is carried across every branch switch and is merged line by line
at publish time. This ticket gives each ticket its own append-only log,
`<ticket dir>/events.log`, which travels with the ticket's other attachments in
the step-exit commit: no carry special case, no line merge. A ticket's log
outlives the ticket: deleting or retiring it first moves `events.log` to
`coga/log/retired/<ref>.log`. Readers collate all log files so `coga show`,
`coga usage`, `coga status` and idle detection report what they reported
before. Group decisions and ticket order: `coga/tasks/simplify/log/README.md`.

Interim boundary with ticket 4: a line whose ref has no ticket directory
(bootstrap targets, `system`, recurring sweep lines) still goes to the shared
`coga/log.md`, which ticket 4 replaces with the session log. Every reader
therefore treats `coga/log.md` as one more input (legacy plus that fallback).

### Acceptance criteria

- [ ] `logfile.append_log(cfg, ref, ...)` appends to
      `<tasks dir>/<ref>/events.log` when `<tasks dir>/<ref>/ticket.md` is a
      file inside the tasks dir, and to `coga/log.md` otherwise. No ticket
      event for a live ticket is written to `coga/log.md`.
- [ ] Recurring sweep lines (`recurring_runner._log_outcome` and
      `recurring`'s "deleted finished run left by an earlier completion") are
      written to the shared log explicitly, never to an open run's
      `events.log`, although the run's ref is also `recurring/<name>`.
- [ ] Appending never fuses onto an unterminated last record: when the target
      file is non-empty and does not end in LF, one LF is written first.
      Existing bytes are never rewritten.
- [ ] `delete_task.run_delete_task` moves every `events.log` in the deleted
      tree (the ticket and any nested child ticket, each under its own ref) to
      `coga/log/retired/<ref>.log` before removing the directory, appending
      when that file already exists (recurring runs reuse `recurring/<name>`).
      A failed move aborts the deletion with `DeleteTaskError` and deletes
      nothing.
- [ ] `coga retire` (done), `coga delete`, `coga run delete-task`,
      recurring-promote, `recurring._discard_partial_run` and the recurring
      leftover cleanup all retire logs, because they all go through
      `run_delete_task`. Recurring-promote writes its "promoted to recurring
      template" line before the deletion so it lands in the retired log.
- [ ] `git/ticket-exit` publishes `<task>/events.log` with the ticket, even
      when the repo's `.gitignore` matches `*.log`; `commit_code` never
      commits it to the code branch (it is under the excluded tasks path).
- [ ] `git/recurring-exit` publishing a `done` run's removal publishes the
      run's retired log in the same commit, and `publish-state --remove`
      publishes the retired log of each removed leftover.
- [ ] Prefix backstop: every publish that stages a ticket log or retired log
      (`publish_ticket`, `publish_recurring_run`, `publish_recurring_state`)
      refuses with `TicketGitError` when the base's copy of that file is not a
      byte prefix of the local copy (a missing local file counts as empty).
      Nothing is pushed and local state is untouched.
- [ ] Readers collate: `last_activity_map`, `views.last_updated_map`,
      `task_log_lines`, `iter_log_messages`, `usage.load_records` and
      `coga_edge.phone_home`'s movement count read ticket logs, retired logs,
      session logs (`coga/log/*.log`, empty until ticket 4) and `coga/log.md`,
      parsing each file separately.
- [ ] Equivalence test: a fixture `coga/log.md` split by ref into per-ticket
      `events.log` files (plus one retired ticket) gives the same
      `coga show` lines, the same `coga usage` rollup, the same `coga status`
      updated column and the same `check_activity` result as the unsplit log.
- [ ] A deleted ticket's usage records still appear in `coga usage`.
- [ ] `check_activity` sees activity whose only line is in a retired log.
- [ ] Round trip: ticket-enter → code change → `coga bump` → ticket-exit with
      no later appends leaves `git status --porcelain -- coga/` empty and the
      base holding the ticket's `events.log`. (Lines written after the final
      exit stay dirty; ticket 4 publishes them.)
- [ ] `coga status` reads only the listed tickets' own `events.log` files plus
      `coga/log.md` once; it never globs the whole tasks tree or reads retired
      logs.
- [ ] Docs in the same PR (see Proposed shape, step 8); `python -m pytest`
      and `coga validate --json` pass.

### Proposed shape

1. **Paths** (`src/coga/paths.py`). Add `TICKET_LOG_NAME = "events.log"`,
   `ticket_log_path(task_dir) -> Path`, `logs_dir(cfg)` (`coga/log`) and
   `retired_log_path(cfg, ref) -> Path` (`coga/log/retired/<ref>.log`; a
   slash-qualified ref makes subdirectories). `log_path` stays as the legacy
   and fallback file.
2. **Writer** (`src/coga/logfile.py`). `append_log` resolves its target with a
   new `_log_target(cfg, ref)`: `tasks_dir(cfg) / ref` when it holds
   `ticket.md` and resolves inside the tasks dir, else `log_path(cfg)`. Add a
   sibling `append_shared_log(cfg, ref, actor, message)` that always writes
   `log_path(cfg)`. Both share one `_append_line(path, line)` that opens
   `O_APPEND`, checks the last byte and writes a leading LF when needed. Switch
   `recurring_runner._log_outcome` and the leftover-deletion line in
   `recurring` (the `append_log` after `run_delete_task` in the
   finished-leftover helper) to `append_shared_log`. Update the module
   docstring.
3. **Retirement** (`logfile.retire_ticket_logs(cfg, task_dir) -> list[Path]`).
   Walk `task_dir` for `events.log` files whose directory holds `ticket.md`,
   derive each ref with `ref_tag_for_path`, append the bytes (with the LF
   rule) to `retired_log_path`, then unlink the source. Return the retired
   paths. `delete_task.run_delete_task` calls it before `shutil.rmtree`.
   Order is append, then unlink, then rmtree, so a failed rmtree cannot
   duplicate lines on retry. In
   `bootstrap/recurring-promote/promotion.py`, move the "promoted to recurring
   template" `append_log` before `run_delete_task`.
4. **Collation** (`logfile`). Add `log_files(cfg) -> list[Path]` in a fixed
   order: `coga/log.md`, sorted `coga/log/*.log`, sorted
   `coga/log/retired/**/*.log`, sorted `coga/tasks/**/events.log`. Each file
   is read and split on its own (`log_lines` / `parse_events`), so a file
   without a trailing LF can never fuse with the next file's first line.
   - `last_activity_map(cfg)`: across `log_files`, keep the **maximum**
     timestamp per ref. Across files, a later line is not always a later
     time.
   - `last_activity_for(cfg, refs)` (new): `coga/log.md` once plus each ref's
     own `events.log`; maximum per ref. `views.last_updated_map` uses it.
   - `task_log_lines(cfg, ref)`: `coga/log.md` lines for the ref (keeping
     legacy continuation lines, as today), then the retired log for the ref,
     then the ticket's whole `events.log` in file order.
   - `iter_log_messages(cfg)`: yields across `log_files` in that order. Its
     callers (`recurring.LegacyLedger`, `coga_edge.migrate_recurring_state`)
     build sets or keep a maximum period, so they don't depend on cross-file
     order. Document that only order within a file is guaranteed.
   - Delete `iter_log_messages_reverse`. It has had no production caller
     since `e18db97f4` removed the paused-provenance scan. Move its
     missing-trailing-newline test intent to a collation test (a file without
     a final LF followed by another file).
   - `first_activity_map` stays reading `coga/log.md` only. It is the legacy
     `created:` fallback, and every ticket created after ticket 2 has
     `created:`.
5. **Usage** (`src/coga/usage.py`). `load_records` iterates `log_files` and
   keeps its first-occurrence-by-message dedupe. Update the
   `append_record` / `load_records` docstrings.
   `recurring_activity.check_activity` keeps calling `last_activity_map`, so
   it now sees ticket and retired logs.
6. **Phone home** (`src/coga_edge/phone_home.py`). Movement count: the union
   of `movement_cursor.movements(raw)` over every file in `log_files`.
   Retiring moves bytes unchanged, so fingerprints stay stable and a retired
   movement is not counted again. Schema-1 migration (`movement_cursor.migrate`
   with offset and digest) still runs on `coga/log.md` bytes only. Refactor
   `movement_cursor.cursor` to take the legacy raw bytes plus the precomputed
   current set, or add a sibling. Leave `trim_log` and `log_retention` on
   `coga/log.md` only.
7. **Publication** (`src/coga_edge/ticket_git.py`).
   - `_task_files` always includes `<task_rel>/events.log` when it exists
     locally or in the index, even when it is ignored, so the carry
     (`TicketPaths.carried`) and `publish_ticket` both cover it. Stage it with
     `add -f`.
   - New `_stage_log(env, parent, rel, top)`: read the base blob as bytes
     (`git cat-file blob <parent>:<rel>`); refuse unless it is a prefix of the
     local bytes; then `hash-object -w` the local bytes and
     `update-index --cacheinfo`. `publish_ticket` uses it for the ticket's
     `events.log`. `publish_recurring_run` and `publish_recurring_state` take
     an extra `log_rels` list staged the same way.
   - `recurring-exit` `exit_()`: when `done`, call `retire_ticket_logs` before
     `publish_recurring_run(..., remove=True)` and pass the retired rels.
     `_delete_run` then finds no `events.log`. A failed push leaves the run
     directory and the retired file for the `coga sync` retry, which calls
     `retire_ticket_logs` again (a no-op, or it appends lines written since).
   - `coga_edge.recurring_publication._publish`: for each `--remove` leaf, add
     `retired_log_path(cfg, "recurring/<leaf>")` to `log_rels` when it exists.
   - Keep the existing `coga/log.md` merge (`merged_log`, `merged_log_refs`,
     `fast_forward_base`'s prefix check, megalaunch `_restore_live_state`) for
     fallback and legacy lines. Ticket 6 removes it.
8. **Docs, prompt and UI strings in the same PR**:
   - `coga/git`: rewrite "Shared audit log" as the log layout (ticket log,
     retired log, shared fallback until ticket 4, legacy file), the one-writer
     rule and the prefix backstop. Fix "Branch to merge" and the step-script
     bullets that say the exit publishes the ticket's `coga/log.md` lines.
   - `coga/usage`: the store, the read API, deletion, and retained history.
   - `coga/tickets`: `events.log` is a reserved, CLI-written attachment.
     Agents never edit it.
   - `src/coga/resources/prompt.md` ("The retained audit trail lives …") and
     `commands/init.py`'s generated guide line: neither the ticket's
     `events.log` nor `coga/log.md` may be edited.
   - The `bootstrap/show` rule title "log (from coga/log.md)".
   - Then grep shipped topics and `docs/contexts/coga-dev/` for claims this
     change makes false. Known: `coga/recurring` (the run's own lines),
     `coga/lifecycle`, `coga/architecture`, `coga/knowledge`,
     `coga/context-layout`, `coga/prompt-composition`, `coga/notifications`,
     `coga/megalaunch`, `coga-dev/internals/activity-capture`. Fix each
     sentence or link it to the owner; don't restate it.
   - Update the group README reader table: the paused-provenance scan is
     gone, and `iter_log_messages_reverse` is deleted.
9. **Tests**: `tests/test_logfile.py` (routing, LF rule, collation,
   retirement), `tests/test_usage*.py` (retired usage), the
   `recurring_activity` test (retired-only activity), ticket-exit and
   recurring-exit Git tests (events.log published, ignored `*.log`, prefix
   refusal, round-trip clean), and one `events.log` added to
   `tests/fixtures/seeded-repo/coga/tasks/` next to the legacy `log.md`.

### Out of scope

- Session logs, the session-end publish, and publishing lines written after a
  ticket's final exit (ticket 4). Until then those lines stay in the
  working tree, and fallback lines still go to `coga/log.md`.
- Migrating existing `coga/log.md` lines into ticket logs (ticket 5).
- Removing `merged_log`, `merged_log_refs`, the `coga/log.md` carry, the
  scaffold `merge=union`, `LegacyLedger` and `first_activity_map` (tickets 5
  and 6).
- Retention for ticket, retired or session logs. `trim_log` keeps trimming
  `coga/log.md` only.
- Rewriting the ref tags of a moved or renamed ticket (known follow-up).
- A lock or merge for two checkouts writing one ticket log. The prefix
  backstop only detects it.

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

### Group

Read `coga/tasks/simplify/log/README.md` first. It records the owner's decisions, the reader inventory and the ticket order. Cite code by module and symbol, not line numbers.

### Pointers

- `logfile.append_log` is the only writer. Every caller passes a ref. A ref with no ticket directory (bootstrap targets, `system`) goes to ticket 4's session log. Recurring ledger lines go to ticket 2's ledger, matched by message because `recurring/<name>` is also a period ticket's ref.
- Lines written after a ticket's final exit (usage, `script exited`, slack, owner, unblock) are published by ticket 4's session-end publish, not here. Leave them in `events.log`.
- The paused-provenance scan and idle detection change behavior. Test them on the collated view, including a period whose pause line is in a retired log.
- Preserve record boundaries: keep bytes opaque, and never fuse a line onto an unterminated last record (`logfile.parse_events`, `test_iter_log_messages_reverse_handles_a_missing_trailing_newline`).
- Collating many files must stay cheap for `coga status`. Read one ticket's log when the caller knows the ticket.
- Check that `git/ticket-exit` publishes `events.log` and that `commit_code` never commits it to the code branch.
- `coga/git` (cited: `src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md`) is edited here, so it is not attached.

### Codebase facts (verified 2026-12-07)

- **The paused-provenance scan no longer exists.** `e18db97f4` ("Rebuild
  recurring on copied run tickets and template state") deleted it, along with
  the only production use of `logfile.iter_log_messages_reverse`. That function
  is now used only by `tests/test_logfile.py` and one assertion in
  `tests/test_log_retention.py`. The pointer above that mentions the scan is
  stale.
- **Recurring "ledger" lines are history only now.** The serviced period
  lives in template state (ticket 2). What remains is
  `recurring_runner._log_outcome`, one `run <period> ok|failed|skipped` line
  per template, tagged `recurring/<name>`. The
  `recurring/<name>` run ticket lives at `coga/tasks/recurring/<name>/`, so
  its `id_slug` is the same tag. That is why sweep lines need an explicit
  shared-log writer, not ref routing. `publish-state --log-ref` then
  publishes them from `coga/log.md` through `merged_log_refs`, as it does
  today.
- **Publication already covers attachments.** `ticket_git.publish_ticket`
  stages `_task_files(paths, env)`: tracked plus untracked, non-ignored
  files in the task directory, excluding nested tickets. `TicketPaths.carried`
  uses the same selection for branch switches. Because of
  `--exclude-standard`, an adopter `.gitignore` matching `*.log` would drop
  `events.log` silently. Hence the explicit include.
- **`commit_code` in `git/ticket-exit/run.py`** excludes
  `:(top,literal,exclude)<tasks_rel>` and `<log_rel>`. `events.log` sits
  under `tasks_rel`, so it never reaches the code branch.
- **Recurring removal publishes before local deletion.** In
  `git/recurring-exit/run.py`, `exit_()` calls
  `publish_recurring_run(remove=True)` first (`git rm -r --cached` on the run
  directory) and `_delete_run` → `run_delete_task` only afterwards. Without
  step 7, the base would lose the run's `events.log` and get no retired copy.
- **All deletions go through `delete_task.run_delete_task`:** `coga retire`
  (done), `coga delete`, `recurring._discard_partial_run`, the
  finished-leftover cleanup in `recurring`, `recurring-promote`'s
  `promotion.py`, and `recurring_publication.retry_publication`. The only
  `shutil.rmtree` outside it on a task path is `_discard_partial_run`'s
  leftover branch, for a directory with no `ticket.md`.
- **Phone-home cursor** (`src/coga/movement_cursor.py`). Schema 2 stores
  `seen_movements`, a set of sha256 fingerprints of whole movement lines
  (`fingerprint`), so a union over files works. Schema 1 (`offset`/`digest`
  in `migrate`) describes a prefix of one file and must stay bound to
  `coga/log.md`.
- **`usage.load_records`** dedupes by decoded message text (originally for
  `merge=union` copies). Keep the dedupe: a crash between the append and
  the unlink in retirement can leave a record in two files.
- **`views.last_updated_map(cfg, refs)`** already receives the listed refs,
  so it can read each ticket's `events.log` directly (`ref.path`).
- **Order of `bump` and exit:** `bump.py` calls `append_log` for the
  transition before the exit step script runs, so the transition line is in
  `events.log` when ticket-exit publishes it.
- **Megalaunch** `_restore_live_state` copies every changed path under
  `tasks_rel` from the backup (live wins) and only union-merges `log_rel`.
  `events.log` is carried as an ordinary file. Check that its untracked
  listing does not drop an ignored `events.log`.

<!-- coga:blackboard -->

## Dev

branch: coga/simplify-log-3-write-ticket-events-to-the-ticket
base: main
remote: origin

## Design notes

- Design step 2026-12-07 (claude). The spec is under `## Description`
  (criteria, shape, out of scope), with codebase facts in `## Context`.
- Decision: a ref with no ticket directory falls back to `coga/log.md` until
  ticket 4. That keeps every reader's legacy input and the fallback in one
  file.
- Decision: delete `iter_log_messages_reverse`, which has no production
  caller. The owner can veto in review-design. The alternative is to
  generalize it to take a path, but nothing would use it.
- Decision: `last_activity_map` takes the maximum per ref, not the last line
  seen. Across files, the last line read is not the latest event.

## Open Questions

1. **Where do recurring sweep lines live?** The spec keeps
   `run <period> ok|failed|skipped` outcomes and "deleted finished run" in the
   shared log via `append_shared_log`. That leaves `publish-state`'s log
   handling unchanged and hands them to ticket 4's session log. Alternative:
   the template's own `coga/recurring/<name>/events.log`, published by
   `publish-state`. That gives a per-job history, but it adds a file to state
   carriers that `tests/test_packaging.py` would have to approve.
2. **Retention of the new logs.** `trim_log` keeps trimming only
   `coga/log.md`. Ticket logs go when the ticket is retired, but retired logs
   (especially `recurring/<name>.log`, which gains every run) grow without
   bound. Should this be a known follow-up alongside session-log retention,
   or in scope here?
3. **The paused-provenance scan named in this ticket no longer exists**
   (removed by `e18db97f4`). Confirm it simply drops out of scope.

## Evaluator review

Revise before implementation. The ticket body composes correctly and the frozen workflow gives the owner a design gate. The shared writer/reader in core and the Git publication work at the edge fit the existing boundaries.

### Must fix before implementation

1. **Preserve both runs when a recurring ref is reused.** In `src/coga/recurring.py`, `existing_run` deletes the leftover before its replacement runs. In `src/coga/recurring_runner.py`, `_publish_recurring_state` omits `--remove` when the path exists again. Consequently the proposed publisher can omit the old archive and check the replacement's first line against the previous run's remote log. Specify how to publish the previous run's full history, including nested tickets, while preserving an open replacement. Exercise this with an already-published leftover in `tests/test_recurring_enter_exit.py::test_blocked_run_publishes_nested_tree_then_unblock_and_launch_delete_it` and verify both histories from a fresh clone.
2. **Make completion retryable and check the live log before removing it remotely.** The proposed `git/recurring-exit/run.py::exit_` unlinks live logs before checking prefixes or pushing. After a rejected push, a second retirement can return no paths, so sync can publish the deletion without its archive. A remote-only suffix on the live log also escapes a check against the retired destination alone. Specify how retries recover every destination and how the fetched live bytes are checked before recursive removal. Test a rejected push followed by sync with no new events, a divergent nested live log, and a missing local archive. Define the scope of “nothing is pushed and local state is untouched” at the command boundary. Ordinary `git/ticket-exit/run.py::exit_` can already push the code branch and switch to base before calling `publish_ticket`.
3. **Carry retired paths through Git catch-up and keep them out of unrelated commits.** `src/coga_edge/ticket_git.py::fast_forward_base` clears only the carried paths before merging. Both `TicketPaths.carried` and `recurring_publication._publish` omit the new archive location. In a disposable Git check, a fast-forward refused both a new untracked archive and an appended tracked archive even when the incoming bytes exactly matched. Specify carry for both recurring publishers and verify local HEAD reaches the pushed commit on the first and second firing. Also cover ordinary deletion and retirement. `git/ticket-exit/run.py::commit_code` can sweep up a pending archive outside its two exclusions, while the shipped `retro/done-ticket/SKILL.md` (“Delete processed sources on the base”) limits the deletion commit to selected paths in a disposable checkout. Include each retired file in the owning deletion handoff, including under an adopter's `*.log` ignore rule.
4. **Define partial retirement failure.** Step 3 appends and unlinks one source at a time. If the second destination fails, the first source is already gone. If unlink fails after an append, retry can duplicate the history shown by `logfile.task_log_lines`. Specify rollback or an explicitly resumable partial result consistent with the deletion criterion. Inject a failure on the second ticket and between append and unlink. Compare the original archive prefix, all source paths and final record counts after retry.
5. **Keep recurring sweeps usable between tickets 3 and 4.** A late event on a published ticket dirties a tracked `events.log`. `src/coga/recurring_checkout.py::_carried_changes` refuses it before either a sweep or named launch starts. The existing `test_daily_sweep_runs_when_only_the_log_is_dirty_and_incoming_commits_touch_it` covers this operating condition for the shared file. Specify how a valid ticket-log append survives preflight and how divergent bytes are reported. Verify it with a late event on an unrelated ticket and an incoming base commit.
6. **Set the reader contract per command.** The all-files criterion conflicts with the bounded status criterion, and step 4 omits session files from `task_log_lines`. For a reused ref, a newer sweep outcome in the shared file would also display before older live events. Decide the expected show order for mixed sources and the inputs for each reader. Test the status I/O budget at `bootstrap/status/ticket.py::render_status`. Its recurring footer calls `list_templates`, which can read `LegacyLedger.refs` via `serviced_period` for a template without state. Changing `iter_log_messages` as proposed would then scan every log. Also account for `--order-by created` reading the legacy file again through `service_order.creation_times`. Test mixed shared/live/retired history and a session-file fixture separately from the split-by-ref equivalence test.
7. **Reserve the log at the filesystem boundary.** A ticket directory can own existing attachments, including symlinks (`tests/test_recurring.py::test_promote_preserves_sibling_symlinks_without_reading_their_targets`). Checking only the ticket directory leaves the log leaf and retired destination unchecked. Define handling of an existing unrelated attachment or linked path before writing, reading or archiving it. Limit ticket-log discovery to directories holding a ticket so a fixture named `events.log` in another attachment directory cannot contribute report data. In `bootstrap/recurring-promote/promotion.py::promote_task`, exclude owned log files from the template attachment copy, including nested copies. Moving the promotion message alone would still leave source history in the template.

### Optional recommendations

- Add the ignored-file fixture to `src/coga_edge/megalaunch.py::return_to_start_branch` coverage. Its separate `ls-files --others --exclude-standard` selection bypasses `TicketPaths.carried`; the context's open check has a concrete answer.
- Keep the group README update as a separate base handoff. It lives outside this ticket under `coga/tasks/`, which `commit_code` excludes and `publish_ticket` scopes to the current ticket.
- The source supports dropping the paused-provenance tests for the removed reader, retaining the missing-LF regression on collation, and deferring retention policy. The explicit shared writer for sweep outcomes also matches the current runner's publication boundary.
