---
title: 3 Write ticket events to the ticket's own log
status: active
owner: nicktoper
created: 2026-12-04 22:45
contexts:
- coga-dev/principles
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
  - name: push-and-open-pr
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
step: 7 (review)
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
      regular file inside the tasks dir with no symlinked path component, and
      to `coga/log.md` otherwise. No ticket event for a live ticket is written
      to `coga/log.md`. An existing `events.log` that is a symlink or not a
      regular file makes the append raise `OSError` naming it, rather than
      writing through the link or falling back.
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
      Retirement is resumable, not transactional: each log is appended
      (skipped when the destination already ends with the source bytes), then
      unlinked, one at a time. A failure raises `DeleteTaskError` before any
      `rmtree`. Logs already moved stay moved, the rest and every other file
      stay in place, and a retry finishes with each record exactly once.
      A retired destination with a symlinked component refuses.
- [ ] `coga retire` (done), `coga delete`, `coga run delete-task`,
      recurring-promote, `recurring._discard_partial_run` and the recurring
      leftover cleanup all retire logs, because they all go through
      `run_delete_task`. Recurring-promote writes its "promoted to recurring
      template" line before the deletion so it lands in the retired log, and
      its attachment copy skips `events.log` in the source ticket and in every
      nested ticket directory, so no source history lands in the template.
- [ ] `git/ticket-exit` publishes `<task>/events.log` with the ticket, even
      when the repo's `.gitignore` matches `*.log`; `commit_code` never
      commits it to the code branch (it is under the excluded tasks path) and
      never commits anything under `coga/log/` (a new exclusion).
- [ ] Log accounting on publish (one rule for `publish_ticket`,
      `publish_recurring_run` and `publish_recurring_state`). For every
      `events.log` the base holds under a ticket directory the commit touches:
      if the local tree keeps that ticket, the base bytes must be a prefix of
      the local live log. If the ticket leaves the base (removed, or replaced
      by a new instance at the same path), the base bytes must occur in the
      projected retired log for its ref, which is staged in the same commit.
      The projected retired log is the local retired log plus any live log
      still waiting to be retired, using retirement's own rule. Every staged
      retired log must also extend the base's copy as a prefix. On any
      violation the publisher raises `TicketGitError` naming the file, before
      pushing anything.
- [ ] Command boundary for that refusal: in `publish_*` nothing is pushed and
      no local file changes. `git/ticket-exit` checks the ticket's log against
      the fetched base before it commits or pushes the code branch, so a
      prefix refusal there also leaves the code branch unpushed. A refusal
      after that point (the base moved between check and publish) leaves the
      code push standing and is recorded as `## Step exit failure` for
      `coga sync`, as any publish failure is today.
- [ ] A `done` recurring run's exit publishes the removal plus its projected
      retired logs (the run and each nested ticket) without touching local
      files. Only after the push does `_delete_run` retire them locally, which
      produces exactly the published bytes. A rejected push followed by
      `coga sync` with no new events publishes the same commit. A divergent
      nested live log on the base refuses. A retry whose earlier push landed
      but whose local deletion did not succeeds with nothing new to push.
- [ ] Reused recurring path: `_publish_recurring_state` always passes
      `--remove` for a removed leftover, and `_publish` keeps it even when the
      path exists again. When the base's run at that path is an earlier
      instance (its `events.log` is not a prefix of the local one), any
      publisher replaces the base's run tree with the local run tree, nested
      tickets included, and stages the archived history (accounting rule
      above). Both runs' histories are readable from a fresh clone.
- [ ] Carry: every pending change under `coga/log/` (modified, untracked or
      ignored) is carried by `TicketPaths.carried`, the recurring publishers'
      `CarriedPaths`, and megalaunch `return_to_start_branch`, whose untracked
      listing also includes ignored `events.log` and `coga/log/` files.
      `fast_forward_base` reaches the pushed commit on a recurring template's
      first and second firing, and after an ordinary `coga delete` or
      `coga retire`, when the incoming base holds the same retired bytes (new
      or appended).
- [ ] Recurring preflight (`recurring_checkout.prepare_checkout`): a tracked
      or untracked ticket log or `coga/log/` file is carried, not refused.
      The rule, using bytes: local must extend HEAD's copy, and the result is
      whichever of local and incoming extends the other. Anything else refuses
      with "both checkouts appended to `<path>`". A late event on an unrelated
      ticket plus an incoming base commit still lets the sweep run and keeps
      the line.
- [ ] `retro/done-ticket` ("Delete processed sources on the base") adds each
      deleted source's `coga/log/retired/<ref>.log` (with `git add -f`) to the
      deletion commit.
- [ ] Reader inputs per command:
      - all files (`coga/log.md`, `coga/log/*.log` sessions, retired, every
        ticket's `events.log`): `last_activity_map` (`check_activity`),
        `usage.load_records`, and phone-home's movement count.
      - `task_log_lines(cfg, ref)` (`coga show`): the ticket's own
        `events.log`, plus its lines in `coga/log.md` (legacy lines until
        ticket 5, and recurring sweep lines until ticket 4). The two are
        stable-sorted by timestamp, with `coga/log.md` first on a tie. A legacy
        continuation line stays with its event. It reads no session or
        retired log. A live ticket's lines never go to a session log, and a
        reused recurring ref's retired log belongs to earlier runs.
      - `coga status`: see the I/O budget criterion below.
      - `coga/log.md` only: `iter_log_messages` (whose readers, `LegacyLedger`
        and `migrate_recurring_state`, look for legacy ledger lines, which
        never existed elsewhere), `first_activity_map`, and `trim_log`.
      Each file is parsed separately.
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
- [ ] `coga status` I/O budget, tested at
      `bootstrap/status/ticket.py::render_status` by recording which log
      files are opened. It reads only the listed tickets' own `events.log`
      plus `coga/log.md` once for the updated column. It reads `coga/log.md`
      once more only for `--order-by created` when a listed ticket lacks
      `created:` (`service_order.creation_times`), and once more only for the
      recurring footer when a template has no `## Recurring` section
      (`LegacyLedger`). It never reads retired logs, session logs or an
      unlisted ticket's log.
- [ ] Mixed-source tests, kept separate from the equivalence test: one ref
      with lines in `coga/log.md`, a session log, its retired log and its live
      log gives the timestamp-ordered usage rollup and activity, and
      `coga show` lists only its `coga/log.md` and live lines. A session-log
      fixture line
      appears in usage and activity. A file named `events.log` in an
      attachment directory without `ticket.md` contributes nothing.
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
3. **Retirement** (`logfile`). `retired_bytes(dest: bytes, live: bytes) ->
   bytes`: `dest` unchanged when it already ends with `live` (or `live` is
   empty), else `dest` + LF-if-needed + `live`. Retirement and the
   publishers' projected retired log both use it.
   `ticket_logs_under(cfg, task_dir) -> list[tuple[str, Path]]`: `(ref,
   path)` for each regular, non-symlink `events.log` whose directory holds a
   regular `ticket.md`, refs from `ref_tag_for_path`.
   `retire_ticket_logs(cfg, task_dir) -> list[Path]`: for each, check that the
   destination has no symlinked component, write `retired_bytes` to it with
   an atomic replace, then unlink the source. Return the destinations.
   `delete_task.run_delete_task` calls it before `shutil.rmtree`, turning
   `OSError` into `DeleteTaskError`. In
   `bootstrap/recurring-promote/promotion.py`, move the "promoted to recurring
   template" `append_log` before `run_delete_task`, and make the attachment
   copy skip `events.log` beside any `ticket.md` (a `copytree` ignore
   callback for nested directories).
4. **Collation** (`logfile`). Add `log_files(cfg) -> list[Path]` in a fixed
   order: `coga/log.md`, sorted `coga/log/*.log`, sorted
   `coga/log/retired/**/*.log`, then sorted ticket logs (`events.log` beside a
   regular `ticket.md`; symlinks skipped and reported by `coga validate`).
   Each file is read and split on its own (`log_lines` / `parse_events`), so
   a file without a trailing LF can never fuse with the next file's first
   line.
   - `last_activity_map(cfg)`: across `log_files`, keep the **maximum**
     timestamp per ref. Across files, a later line is not always a later
     time.
   - `last_activity_for(cfg, refs)` (new): `coga/log.md` once plus each ref's
     own `events.log`; maximum per ref. `views.last_updated_map` uses it.
   - `task_log_lines(cfg, ref)`: events for the ref from `coga/log.md` and
     the ticket's own `events.log`, stable-sorted by timestamp with ties in
     that order. Legacy continuation lines
     travel with their event, and an untimestamped opaque line takes its
     preceding event's time in the same file.
   - `iter_log_messages(cfg)` is unchanged and stays on `coga/log.md`. Its
     docstring says why: legacy ledger lines exist only there. This keeps
     `coga status`'s recurring footer off the collated set.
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
   - New `_stage_ticket_tree(env, parent, *, task_rel, tasks_rel, logs_rel,
     top, keep_local: bool)`, the single implementation of the accounting
     criterion. It lists the base's `events.log` blobs under `task_rel`
     (`ls-tree -r`, beside a `ticket.md`) and reads them as bytes
     (`cat-file blob`). It decides whether the base holds an earlier instance
     (root log not a prefix of the local root log). When removing or
     replacing, it runs `rm -r --cached` on the tree, then adds the local
     tree: `_task_files` for an ordinary ticket, or the whole local run tree
     with nested tickets on replacement. Each leaving log's bytes must occur
     in `retired_bytes(local retired, local live or b"")`. That projected
     retired blob is staged with `hash-object -w` + `update-index` after its
     own prefix check against the base's retired blob. Kept logs go through
     the prefix check and are staged with `add -f`.
     `publish_ticket`, `publish_recurring_run` and `publish_recurring_state`
     all stage through it. A helper `check_ticket_log(paths, remote, base)`
     runs the same check read-only. `ticket-exit` calls it after fetching,
     before `commit_code`.
   - `recurring-exit` `exit_()`: publishes the removal from local state
     (projected retired logs), then `_delete_run`. It does not retire before
     publishing, so a failed push leaves every local file as it was for
     `coga sync`.
   - `recurring_runner._publish_recurring_state` drops its
     `ref.path.exists()` filter. `recurring_publication._publish` keeps every
     `--remove` leaf and passes it with `keep_local=<path exists>`.
   - Carry: `pending_log_paths(top, logs_rel)` lists modified, untracked and
     ignored files under `coga/log/` (`diff --name-only HEAD` plus
     `ls-files --others` without `--exclude-standard`). `TicketPaths.carried`
     and the `CarriedPaths` that `recurring_publication._publish` builds
     include them, plus every `events.log` and retired path the commit staged.
     `commit_code` adds `:(top,literal,exclude)<logs_rel>`. Megalaunch
     `return_to_start_branch` adds the same paths, and ignored `events.log`
     files, to its untracked selection.
   - `git_carry.carry_log_bytes(before, working, incoming) -> bytes`
     implements the byte rule from the preflight criterion.
     `recurring_checkout._carried_changes` exempts tracked ticket logs and
     `coga/log/` files, and `_plan_carry` / `_fast_forward` carry them, along
     with untracked or ignored ones the incoming commit adds, through it.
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
   The design review adds these cases, each named in a criterion above:
   - Retirement: failure injected on the second ticket and between append
     and unlink; after a retry, compare the original archive prefix, every
     source path and the final record counts.
   - Reused path: an already-published leftover in
     `tests/test_recurring_enter_exit.py::test_blocked_run_publishes_nested_tree_then_unblock_and_launch_delete_it`,
     with both histories read back from a fresh clone.
   - Recurring exit: a rejected push followed by sync with no new events, a
     divergent nested live log, and a missing local archive.
   - Fast-forward: the first and second firing, and ordinary
     delete/retire.
   - Preflight: a late event on an unrelated ticket plus an incoming
     commit.
   - The status I/O budget, the mixed-source `coga show`, the session-file
     fixture and the stray `events.log` attachment.
   - Symlinked `events.log` and a symlinked retired destination.
   - Promote of a ticket with nested children whose logs must not reach the
     template.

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
- Interim limitation until ticket 4: a late line on another ticket leaves its
  tracked `events.log` dirty. A `git switch` that changes that file refuses,
  as Git does for any dirty tracked file. Only the current ticket's log and
  `coga/log/` are carried.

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

pr: https://github.com/FastJVM/coga/pull/1342
reviewed: 513c6ee3a438b29cbde8ad8376487a5e5b0ff52e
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

## Owner decisions (implement step, 2026-12-07)

- The owner chose to resolve the evaluator's must-fix items in the spec during
  implement, not to send the ticket back to design. Each item maps to the
  criteria as follows:
  1. "Reused recurring path" and "Log accounting on publish".
  2. "A `done` recurring run's exit" and "Command boundary".
  3. "Carry" and the `retro/done-ticket` criterion.
  4. The resumable retirement in the `run_delete_task` criterion.
  5. "Recurring preflight".
  6. "Reader inputs per command", the status I/O budget and the mixed-source
     tests.
  7. The symlink rules in the writer and retirement criteria, ticket-log
     discovery limited to directories with `ticket.md`, and the promote copy
     exclusion.
- Open questions, answered with the defaults:
  - Sweep lines go to the shared log via `append_shared_log`.
  - Retention for the new logs is a follow-up.
  - The paused-provenance scan drops out of scope.
- `coga show` reads only the ticket's `events.log` plus `coga/log.md`
  (owner, 2026-12-07). The owner added to `coga-dev/principles` that work is
  transient until it reaches the remote, which item 2's design follows.
- `iter_log_messages` stays on `coga/log.md` (reversing the original shape).
  Its only readers look for legacy ledger lines, and keeping it there keeps
  `coga status` off the collated set.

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

## PR

```yaml
title: Write ticket events to the ticket's own events.log
author: claude
author_evidence: >-
  Claude Code (claude-opus-5-5) implemented the change with two Claude subagents. Codex authored the corrections
  and regression tests in peer review.
head: 513c6ee3a438b29cbde8ad8376487a5e5b0ff52e
base: da69c8f60027d2b8c673d53b0be619ab1648027e
depth: deep
rationale: >-
  Changes where every ticket event is stored and how a Git push accounts for history across removal, replacement
  and retry. Inspect the publication and byte-carry changes before merging.
implementation: >-
  Live events travel with the ticket. Deletion archives the entire ticket tree. Publishers verify live
  and retired bytes before pushing. Recurring exit can retry a rejected removal and recover after a successful
  push followed by local cleanup failure. Reports read the files needed for each command.
deviations: >-
  Owner decisions recorded on the blackboard: coga show reads only the ticket's events.log plus its coga/log.md
  lines; retention is a follow-up; the paused-provenance scan is dropped; a new principle states work
  is transient until it reaches the remote.
limitations: >-
  Ticket 4 owns publication of late events. Until then an unrelated dirty ticket log can prevent a branch
  switch. Reuse detection follows the ticket's root-log prefix rule. The group README reader-table edit
  is present in the working tree for the separate base handoff. Native Windows and macOS verification
  is deferred to release.
files:
  README.md: >-
    History bullet names ticket and retired logs.
  docs/contexts/coga-dev/internals/activity-capture/SKILL.md: >-
    Documentation names where events are written and read.
  docs/contexts/coga-dev/internals/notifications/SKILL.md: >-
    Documentation names where events are written and read.
  docs/contexts/coga-dev/internals/spool-merge/SKILL.md: >-
    Documentation names where events are written and read.
  docs/contexts/coga-dev/patterns/SKILL.md: >-
    Documentation names where events are written and read.
  docs/contexts/coga-dev/principles/SKILL.md: >-
    Owner-approved principle: work is transient until it reaches the remote.
  scripts/clean-install/container.sh: >-
    Release and build checks read the ticket's events.log as well as coga/log.md.
  src/coga/commands/init.py: >-
    Guide line covers events.log.
  src/coga/delete_task.py: >-
    Retire every ticket log in the tree before removing it.
  src/coga/git_carry.py: >-
    Compare event logs as bytes and retain the longer compatible history.
  src/coga/logfile.py: >-
    Route events, preserve line boundaries, retire logs resumably and collate each reader's inputs. Retirement
    and publication require a complete inventory.
  src/coga/movement_cursor.py: >-
    Accept movements collated from every log file.
  src/coga/notification/__init__.py: >-
    Docstrings name the ticket log.
  src/coga/paths.py: >-
    Name events.log, coga/log/ and retired log paths.
  src/coga/recurring.py: >-
    Recurring deletion line goes to the shared log.
  src/coga/recurring_checkout.py: >-
    Recurring preflight carries pending and untracked event logs across the fast-forward.
  src/coga/recurring_runner.py: >-
    Sweep outcomes go to coga/log.md; always publish removed runs.
  src/coga/resources/prompt.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/address-pr-comments/ticket.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/blackboard/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: >-
    New Logs section owns the ticket-log, retired-log and accounting contract.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/knowledge/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/period-task/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/prompt-composition/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/inactivity/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/sandboxes/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/recurring-promote/promotion.py: >-
    Log before retiring; keep ticket logs out of the template.
  src/coga/resources/templates/coga/bootstrap/show/ticket.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/show/ticket.py: >-
    coga show reads the ticket's events.log and its coga/log.md lines.
  src/coga/resources/templates/coga/bootstrap/skills/code/address-pr-comments/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/skills/code/implement/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/skills/code/open-pr/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/skills/git/push-and-open-pr/run.py: >-
    Dirty check exempts pending coga/log/ files.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-exit/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/skills/git/recurring-exit/run.py: >-
    Push removal before local retirement and catch up the local base when a prior push already landed.
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-enter/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-enter/run.py: >-
    Restore pending coga/log files saved by ticket-enter's rebase snapshot.
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-exit/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-exit/run.py: >-
    Check the ticket log against the base before pushing code; keep coga/log/ off code commits.
  src/coga/resources/templates/coga/bootstrap/skills/retro/done-ticket/SKILL.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/bootstrap/status/ticket.py: >-
    Determine which tickets are displayed before opening their event logs or consulting the creation-time
    fallback.
  src/coga/resources/templates/coga/recurring/phone-home/ticket.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/recurring/trim-log/operations.md: >-
    Documentation names where events are written and read.
  src/coga/resources/templates/coga/recurring/trim-log/ticket.md: >-
    Documentation names where events are written and read.
  src/coga/taskfile.py: >-
    Docstring names events.log.
  src/coga/usage.py: >-
    Usage reads every log file.
  src/coga/validate.py: >-
    Report a linked or non-regular events.log as a ticket-log error.
  src/coga/views.py: >-
    coga status reads only the listed tickets' logs plus coga/log.md.
  src/coga_edge/megalaunch.py: >-
    Carry ignored ticket and retired logs when returning to the start branch.
  src/coga_edge/phone_home.py: >-
    Movement count reads every log file.
  src/coga_edge/recurring_publication.py: >-
    Publish removals with log accounting and carry pending logs.
  src/coga_edge/ticket_git.py: >-
    Share one accounting check between pre-push and publication. Preserve nested and unpublished history,
    carry retired files and date removal commits reproducibly.
  src/coga_edge/validate_drift.py: >-
    Classify the new ticket-log validator kind for Dream.
  tests/conftest.py: >-
    Helpers reading shared, ticket, retired and collated logs.
  tests/fixtures/seeded-repo/coga/tasks/blackboard-state-cleanup/events.log: >-
    Seeded fixture holds one ticket log beside the legacy log.md.
  tests/test_authoring.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_clean_install_harness.py: >-
    Fake coga writes the ticket's events.log.
  tests/test_code_implement_skill.py: >-
    Implement skill excludes coga/log/**.
  tests/test_commands.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_create.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_edge_distribution.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_init.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_launch.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_launch_restart.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_launch_script.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_log_retention.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_logfile.py: >-
    Routing, symlink refusal, LF rule, resumable retirement, collation and show ordering.
  tests/test_mark.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_megalaunch.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_migrate_in_progress.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_notification_messages.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_open_pr.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_owner.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_recurring.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_recurring_activity.py: >-
    Activity from retired, ticket and session logs.
  tests/test_recurring_enter_exit.py: >-
    Exercise reused and unpublished run histories, exact retry commit identity, local catch-up and staged
    and unstaged byte carry.
  tests/test_recurring_shims.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_smoke.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_step_scripts.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_telemetry.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_ticket_enter_exit.py: >-
    Cover pre-push archive refusal, ignored logs, rebase recovery and fast-forward after both ordinary
    delete and retire.
  tests/test_ticket_logs.py: >-
    Promote retires ticket logs and keeps them out of the template.
  tests/test_upstream_coga.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_usage.py: >-
    Retired usage survives; each log read once.
  tests/test_usage_report.py: >-
    Expectations read ticket events from events.log or the retired log.
  tests/test_views.py: >-
    Exercise split and mixed histories, hidden rows and the creation-time and recurring-footer log read
    budgets.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 513c6ee3a438b29cbde8ad8376487a5e5b0ff52e
  base: da69c8f60027d2b8c673d53b0be619ab1648027e
  detail: >-
    Codex independently reviewed Claude's implementation against the base and reproduced seven defects
    in disposable repositories. After owner confirmation Codex fixed them and reviewed its own corrections
    on this head. No other reviewer assessed the corrections. Reconciled patch equivalence and verified
    the final diff and Linux suite.
checks:
- command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
  status: passed
  head: 513c6ee3a438b29cbde8ad8376487a5e5b0ff52e
  base: da69c8f60027d2b8c673d53b0be619ab1648027e
  detail: >-
    Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 3237 passed, 27 skipped in 217.95s (0:03:37).
- command: cd coga && ../.venv/bin/coga validate --json
  status: passed
  head: 513c6ee3a438b29cbde8ad8376487a5e5b0ff52e
  base: da69c8f60027d2b8c673d53b0be619ab1648027e
  detail: >-
    122 OK, 0 errors and 67 pre-existing warnings.
- command: bash -n scripts/clean-install/container.sh && git diff --check origin/main...HEAD
  status: passed
  head: 513c6ee3a438b29cbde8ad8376487a5e5b0ff52e
  base: da69c8f60027d2b8c673d53b0be619ab1648027e
  detail: >-
    Shell syntax and the committed diff whitespace checks passed.
```

## Peer review handoff

Codex independently reviewed Claude's original head `0dfec5af8`. Its suite passed (3,225 passed, 27 skipped) but disposable Git and status checks exposed seven defects. The owner authorized the corrections. Codex authored and reviewed the fixes.

- Replaced runs now publish both child histories even when the bytes match. Removed leftovers publish their own archived subtree even if the tree was never on the base. Ticket-exit checks the same retired prefixes before pushing code.
- Recurring preflight preserves the exact index and working bytes. Divergent line endings refuse. Rebase restores pending retired files, and ordinary delete and retire can catch up when the base already has matching archive bytes.
- A rejected removal followed by sync produces the original commit OID. If the push landed before local retirement failed, retry catches up HEAD and the next sweep can run.
- Status opens only displayed tickets' logs. Tests count both conditional shared-log reads and check mixed-source usage, activity and show results.
- The group reader table in `coga/tasks/simplify/log/README.md` has its implementation-step edit ready for the separate base handoff. Other pre-existing local edits were preserved. A range-diff verified both patches after rebasing and the ancestry merge retained the published implementation branch without a force push.
