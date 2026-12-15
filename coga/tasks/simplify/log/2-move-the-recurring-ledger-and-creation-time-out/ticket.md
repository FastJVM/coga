---
title: 2 Move the recurring ledger and creation time out of the audit log
status: done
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
agent: claude
---

## Description

Two pieces of correctness state were read from `coga/log.md` and must survive the log no longer being shared.

**The recurring serviced-period ledger has already moved.** Commit `e18db97f4` (2026-12-04, "Rebuild recurring on copied run tickets and template state") moved it into the `## Recurring` / `serviced_period:` section of the template's repo state ticket: a full local definition, or a state-only carrier at `coga/recurring/<name>/ticket.md`. `git/recurring-exit publish-state` publishes it. The symbols this ticket was filed against (`read_serviced_ledger`, `parse_serviced_period_entries`, `format_serviced_log`, `recurring_runner._append_forced_reused_log`) no longer exist, and neither does the bounded-read test. The only remaining log reader is `recurring.LegacyLedger`, a migration guard. It refuses a template whose old `created|reused … for <period>` lines were never migrated, and it reads nothing when `coga/log.md` is absent. The owner decided (design session, 2026-12-05) that this half is **verify only**: prove with tests that the readers work without the log, correct the stale inventory, and leave `LegacyLedger` in place as a guard over the frozen legacy log. Ticket 5's general migration absorbs it.

**Creation time is the real work.** `logfile.first_activity_map` (the earliest log line per ref) is still the only source of a ticket's creation time. It feeds `service_order.service_order`, which sets megalaunch's drain order (`coga_edge.megalaunch._tasks_in_service_order`) and `coga status --order-by created` (`bootstrap/status/ticket.py`). Once ticket 3 moves events into per-ticket logs, and whenever a ticket is moved, so that its log lines keep the old ref, this source breaks. Creation time becomes a kernel frontmatter field, `created:`, written once by `create.create_task`. Readers prefer it and fall back to the log for tickets created before this change, until ticket 5 backfills them.

### Acceptance criteria

- [ ] `create.create_task`, and so every creation path (`coga create`, `coga ticket`, recurring run materialization, `bootstrap/retire`, recurring autofix, `coga_edge.recurring_publication`), writes `created: YYYY-MM-DD HH:MM`. The value is local time at minute precision, the same format and clock as `logfile.append_log`. It is placed right after `owner:` and parses as a plain YAML string (unquoted).
- [ ] `created` is a canonical kernel key: it is in `ticket.CANONICAL_TICKET_KEYS` and `validate.OPTIONAL_TASK_KEYS`, so it renders above the extensions marker, is never reported as `orphan-extension`, and `[ticket.fields.created]` is refused as a canonical-name collision by `config.py`'s existing reserved-name check.
- [ ] `coga validate` accepts an absent `created`. It reports an error (new kind `invalid-created`) when the value is not a string matching `^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$` that `datetime.strptime(..., "%Y-%m-%d %H:%M")` accepts.
- [ ] A new shared helper gives the creation-time map: it uses each ref's `created:` when that value is valid, and falls back to `logfile.first_activity_map` only for refs without one. It reads the log at most once, and only when some ref needs the fallback. Megalaunch and `coga status --order-by created` both use it, and neither imports `first_activity_map` any more.
- [ ] With `coga/log.md` deleted, megalaunch's queue order and `coga status --order-by created` follow `created:` and keep numbered sub-directory blocks (test).
- [ ] When a ticket has `created:` and also has log lines, `created:` wins (test). A ticket with neither still sorts last (existing `_NO_TIMESTAMP` behavior, test).
- [ ] With `coga/log.md` absent, `recurring.scan_due` still skips a template whose `serviced_period:` covers the current period, and `LegacyLedger(cfg).refs` is empty without raising (tests in `tests/test_recurring.py`).
- [ ] Existing tests still pass, notably `tests/test_service_order.py`, `tests/test_megalaunch.py`, `tests/test_status.py`, `tests/test_log_retention.py::test_all_existing_history_readers_and_service_order_are_unchanged`, `tests/test_recurring.py` and `tests/test_packaging.py`. Fix any exact-frontmatter assertion broken by the new line by adding the expected `created:` line, never by dropping the check.
- [ ] Docs change in the same PR: `coga/tickets` (frontmatter validation and who writes what), the ticket template guide `src/coga/resources/ticket.md`, `coga/megalaunch` "Order", and the `service_order` and `logfile.first_activity_map` docstrings. Also correct the reader table in `coga/tasks/simplify/log/README.md` so it lists the ledger row as moved, with `LegacyLedger` as a migration guard only.
- [ ] `coga validate --json` is clean on this repo, and `python -m pytest` passes.

### Proposed shape

1. **`src/coga/ticket.py`**: add `"created"` to `CANONICAL_TICKET_KEYS`. Add `CREATED_FORMAT = "%Y-%m-%d %H:%M"`, a `parse_created(value: Any) -> datetime | None` that returns `None` for absent or invalid values, and a raw `Ticket.created` property that mirrors `delegate`. Keeping the format next to the key makes it the single source for the writer, the validator and the reader.
2. **`src/coga/create.py`, `create_task()`**: when building `fm`, insert `fm["created"] = datetime.now().strftime(CREATED_FORMAT)` right after `owner`. Do not copy it from a template body or frontmatter: `recurring._create_at_slug` passes selected fields only, so a run gets its own materialization time.
3. **`src/coga/validate.py`**: add `"created"` to `OPTIONAL_TASK_KEYS`. In `_check_frontmatter_schema()`, emit `Issue(kind="invalid-created", severity="error")` when the key is present and `parse_created` returns `None`, or when the raw value is not a `str`. A YAML-parsed `datetime`, such as an ISO stamp a person typed, fails with a message naming the expected format.
4. **`src/coga/service_order.py`**: add `creation_times(cfg: Config, refs: Sequence[TaskRef]) -> dict[str, datetime]`. It reads each ref's ticket, skipping a `TicketError` the way other readers do, and uses `parse_created(ticket.created)`. It collects the refs still missing and, only if there are any, calls `logfile.first_activity_map(cfg)` once to fill them. Export it in `__all__`. Update the module docstring's "Age" rule to "the `created:` field, falling back to the first `coga/log.md` line for tickets that predate it".
5. **Callers**: `coga_edge/megalaunch.py` `_tasks_in_service_order()` becomes `refs = list_tasks(cfg); return service_order(refs, creation_times(cfg, refs))`; drop the `first_activity_map` import. In `bootstrap/status/ticket.py`, replace `first_activity_map(cfg)` with `creation_times(cfg, refs)` under `order_by == "created"`, and drop the import.
6. **`src/coga/logfile.py`**: keep `first_activity_map` unchanged, including its earliest-line-of-any-kind semantics, so the fallback orders exactly as today. Change its docstring to say it is the legacy fallback for tickets without `created:`.
7. **Tests**:
   - `tests/test_create.py` (or wherever `create_task` frontmatter is asserted): `created` is present, well-formed and near now.
   - `tests/test_service_order.py`: unit tests for `creation_times`. A field beats the log, a missing field falls back, an absent log does not raise, and the log is not read when every ref has `created`.
   - `tests/test_megalaunch.py` and `tests/test_status.py`: ordering with the log deleted.
   - `tests/test_validate*.py`: valid, absent, malformed string and YAML-datetime cases.
   - `tests/test_recurring.py`: dedupe and `LegacyLedger` with the log deleted.
8. **Fixtures**: give at least one `tests/fixtures/seeded-repo/coga/tasks/**/ticket.md` a `created:` so the seeded smoke path exercises the field. Leave the others without it so the fallback stays exercised.
9. **Docs** (same PR):
   - `coga/tickets` SKILL.md "Frontmatter validation": `created:` is set once by the create path, CLI-owned, never rewritten, optional on older tickets until the migration backfills it, and its format is enforced by validate.
   - `src/coga/resources/ticket.md` guide FRONTMATTER example: a `created:` line commented "Set by `coga create`; CLI-owned."
   - `coga/megalaunch` "Order": "Oldest first by `created:` (falling back to the first `coga/log.md` line for older tickets)".
   - Check `coga/tickets/authoring` for a sentence that lists what `coga create` writes.
   - The group README reader table.

### Out of scope

- Backfilling `created:` on existing tickets from the log, and making `created` required. Both belong to ticket 5's migration. Validate must not warn on an absent `created` here, because every existing ticket would warn.
- Removing `LegacyLedger`, `unmigrated_templates`, `MIGRATION_HINT` or `coga_edge.migrate_recurring_state` (tickets 5 and 6).
- Any further change to where the serviced period lives or how `git/recurring-exit` publishes it.
- Other log readers: `last_activity_map` and the `updated` column, `recurring_activity.check_activity`, paused provenance, `usage`, `task_log_lines`, phone-home and trim-log (ticket 3 onward).
- Time zones. `created:` uses the same local clock as the log. Making both unambiguous is a separate decision.
- A `created:` on recurring template parents (`coga/recurring/<name>/ticket.md`) or bootstrap tickets. `service_order` only orders `list_tasks` refs.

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

- Ledger, as it is now: `src/coga/recurring_state.py` `read_serviced_period()` / `write_serviced_period()` read and write `## Recurring` / `serviced_period:` in `parent_state_path(cfg, name)`. `recurring.serviced_period()` wraps the read, and `recurring.scan_due()` and `list_templates()` compare it with `period_key_at_least()`. `recurring.create_template()` calls `write_serviced_period` after a run is fully created. `git/recurring-exit/run.py publish-state` (via `coga_edge.recurring_publication.publish_state`) publishes the state ticket.
- Remaining log reader on that side: `recurring.LegacyLedger.refs` iterates `logfile.iter_log_messages`, which returns nothing when `log_path(cfg)` is not a file. Its consumers are `serviced_period()`, `unmigrated_templates()` (used by `coga_edge.trim_log`) and the validate check that imports `LegacyLedger` in `src/coga/validate.py`. Ledger lines are tagged `recurring/<name>`, which is also a period ticket's ref, so `_LEGACY_LEDGER_RE` tells them apart by message.
- `coga/recurring` SKILL.md already documents `## Recurring` and "Upgrading from the log ledger", and `coga/git` "Recurring step scripts" already says the runner publishes template state. Re-read both and change them only if something is stale.
- Creation time, as it is now: `logfile.first_activity_map(cfg)` → `service_order.service_order(refs, created)`. Callers are `coga_edge/megalaunch.py` `_tasks_in_service_order()` and `src/coga/resources/templates/coga/bootstrap/status/ticket.py` (the `order_by == "created"` branch). `service_order._age` sorts refs missing from the map last.
- Every ticket creation goes through `src/coga/create.py` `create_task()`, which builds `fm` in canonical order, writes it, then calls `append_log(... "created (status=…)")` and `assert_task_valid`. Its callers are `create_draft` (`coga create`, `coga_edge.authoring`), `recurring._create_at_slug`, `recurring_autofix`, `bootstrap/retire/ticket.py` and `coga_edge.recurring_publication`.
- Frontmatter schema: `ticket.CANONICAL_TICKET_KEYS` decides render placement. `config.py` reserves `CANONICAL_TICKET_KEYS | REJECTED_TICKET_KEYS` against `[ticket.fields.*]`. `validate.OPTIONAL_TASK_KEYS` plus `_check_frontmatter_schema()` decide what counts as an orphan extension.
- Format check: PyYAML safe-loads `created: 2026-12-05 22:41` as a `str` (YAML timestamps need seconds) and `yaml.safe_dump` writes it back unquoted. An ISO stamp with `T…Z` would load as a `datetime`.
- `tests/test_log_retention.py::test_all_existing_history_readers_and_service_order_are_unchanged` calls `first_activity_map` directly and must keep passing. That is why `first_activity_map` stays unchanged.

<!-- coga:blackboard -->

## Design decisions (2026-12-05, owner present)

- The ledger half has already been done by `e18db97f4`. Owner chose **verify only**: tests with the log absent and an inventory fix. `LegacyLedger` stays as a migration guard until ticket 5.
- `created:` format: owner chose **log-style local time** (`YYYY-MM-DD HH:MM`). It is a plain YAML string, compares directly with the log fallback during the transition, and ticket 5 can copy the log value verbatim. Tradeoff accepted: it is ambiguous across time zones, as the log already is.
- Fallback keeps `first_activity_map`'s earliest-line-of-any-kind semantics (not "first `created` line"), so ordering of existing tickets does not change.

## Must-fix resolutions (2026-12-06, owner confirmed at implement)

1. `Ticket.parse` also catches `ValueError` from YAML construction (e.g. `created: 2026-02-30`) and raises `TicketError`, so validate reports `bad-frontmatter` and continues. Loaded strings go raw (no strip) to `parse_created`: exact regex plus `strptime`.
2. `validate_drift.classify_issue`: `invalid-created` → human review (original timestamp unknown; Dream does not guess).
3. Group README inventory fix goes in a separate commit pushed to `main`; shipped docs stay in the implementation PR.
4. Validate receipt: zero errors and no new warnings relative to the 66-warning baseline.
- Recommendations accepted too: megalaunch help/docstring, "sorts last" qualified, ticket-5 backfill note.

## Open Questions

- An adopter that already declares `[ticket.fields.created]` will now get a config error from the canonical-name reservation. The spec accepts this as a loud failure. Should ticket 5's migration mention it?

## Evaluator review

The ledger is ready for verification only. `recurring.serviced_period` reads template state first, and `logfile.iter_log_messages` returns immediately when the log is absent. The creation-time helper also has two confirmed consumers. Resolve the following points at owner review before implementation.

### Must fix

1. **Define the parse-failure boundary for `invalid-created`.** With the checkout's `Ticket.parse`, unquoted `created: 2026-02-30` raises `ValueError` inside PyYAML. The proposed schema check never sees the field, and `validate._check_one_task` catches only `TicketError`. Require a regression case through validation and a structured diagnostic that lets the scan continue. Decide whether YAML construction failures may report `bad-frontmatter` or must retain the field-specific kind. For successfully loaded strings, pass the raw value to the shared parser. `Ticket.delegate` strips whitespace, so copying that accessor would let the ordering reader accept a quoted, padded timestamp that validation rejects.
2. **Specify Dream's response to the new issue.** `tests/test_dream_validate_drift.py::test_classifier_explicitly_covers_every_emitted_validator_kind` enumerates kinds from the validator source. Adding `invalid-created` alone fails that test. Include `src/coga_edge/validate_drift.py::classify_issue` in scope. Human review is an appropriate disposition when the original timestamp is unknown.
3. **Give the inventory correction a publication path.** The frozen workflow's `git/ticket-exit/run.py::commit_code` excludes the entire tasks tree. Its base publisher takes only the current ticket directory and log lines. The required group README is outside that directory. Following `coga/git` (“Branch to merge”), deliver the inventory change in a separate base commit and keep the shipped documentation in the implementation PR. Update the same-PR criterion to reflect that split.
4. **Define a passing repository validation receipt.** Before implementation, `.venv/bin/coga validate --json` exited 0 with 66 existing warnings (55 obsolete keys, eight unfrozen workflows and three empty descriptions). Require zero errors and no new warnings relative to the baseline. A literal zero-issue requirement would pull unrelated ticket repairs into this change.

### Recommendations

- Update the shipped help in `src/coga_edge/megalaunch.py::megalaunch` and the module docstring. Both currently say the first log entry determines age. `tests/test_megalaunch.py::test_megalaunch_help_describes_drain_order` already covers that help text.
- Qualify “sorts last” to match `service_order.service_order`. An undated top-level ticket sorts after dated groups. An undated `v2/1-schema` still runs before dated `v2/2-migrate` inside their block. Preserve that case in the ordering test.
- Record the backfill decision for ticket 5. Its Description currently selects the first *created* event. This ticket's fallback selects the minimum timestamp of *any* event. An older non-creation event, or a retained log without a creation event, can change a ticket's rank at backfill.

Baseline verification passed all 11 cases in `tests/test_service_order.py`, `tests/test_recurring.py::test_scan_due_recognizes_serviced_period` and the Dream classifier coverage test above.

## Implementation handoff (2026-12-06)

- Implementation commit `3817add79` on the branch; all acceptance criteria met. `created:` is placed after `owner:`. Nothing else in the code rewrites it, and recurring runs get their own materialization time.
- The README inventory fix and ticket 5's backfill rule landed on `main` as `cb224381d` (must-fix 3). Ticket 5 step 3 now backfills from the earliest log line of any kind, which matches the fallback.
- No existing exact-frontmatter assertion broke, so no existing test needed a `created:` line.
- `coga/tickets/authoring` has no sentence listing what `coga create` writes. Left unchanged.
- Still open: the `[ticket.fields.created]` adopter collision question above (for ticket 5).

## Peer review

The owner approved both review fixes. Fresh init now stamps the copied
`coga-build` ticket at materialization. Recurring promotion drops the source
task's `created` before writing the template. Both regression assertions
failed on the implementation head and passed with the fixes. A second check
used the installed CLI and package scaffolds in a disposable directory:
after deleting the log, the onboarding ref still had its creation time;
promoting a new task produced a template with no `created` key.

The published feature commit remains an ancestor of the reconciled branch.
Codex reviewed Claude's implementation independently and wrote both review
corrections. Verification receipts for the approved head follow.

## PR

```yaml
title: Write created at ticket creation and order megalaunch and status by it
author: claude
author_evidence: >-
  Claude Opus 5.5 implemented the feature in session c894730b. Codex added the two
  owner-approved review fixes.
head: 517efb12f4b2cd346a5de80588ab0bf96fbcdd08
base: aec589e88302cdaa4f333dc9aa39164b1b1d2c4e
depth: skim
rationale: >-
  The full Linux suite and fresh-repo checks cover both creation paths, ordering with mixed
  ticket ages, promotion and recurring deduplication. Older tickets still depend on the
  legacy log for their age.
implementation: >-
  create_task writes created (local, minute precision) after owner. ticket.py owns
  CREATED_FORMAT, parse_created and the raw Ticket.created accessor. validate adds created
  as an optional canonical key with an invalid-created error, and Ticket.parse maps YAML
  date-construction ValueError to bad-frontmatter. service_order.creation_times prefers the
  field and reads first_activity_map at most once for refs without it. Megalaunch and status
  --order-by created use it. Dream classifies invalid-created as human-needed. Fresh init
  stamps the copied onboarding ticket. Promotion drops the task timestamp when it writes a
  template.
deviations: >-
  Per owner decision, the group README inventory fix and ticket 5's backfill rule went to
  main separately (cb224381d), because step exit excludes coga/tasks. The validate bar is
  zero errors and no warnings beyond the 66-warning baseline, not literally clean.
limitations: >-
  Older tickets still order by the log until ticket 5 backfills created. created uses the
  same zone-ambiguous local clock as the log. An adopter declaring [ticket.fields.created]
  now gets a config error.
files:
  src/coga/commands/init.py: "Stamp fresh onboarding tickets at scaffold materialization."
  src/coga/create.py: "Write created once in create_task, right after owner."
  src/coga/logfile.py: "Docstring marks first_activity_map as the legacy fallback."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Order section reads created first, log as fallback."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md: "Frontmatter validation documents created."
  src/coga/resources/templates/coga/bootstrap/recurring-promote/promotion.py: "Drop the source task’s creation time when writing a recurring template."
  src/coga/resources/templates/coga/bootstrap/recurring-promote/ticket.md: "Document the task-only fields that promotion drops."
  src/coga/resources/templates/coga/bootstrap/status/ticket.py: "Order by creation_times instead of first_activity_map."
  src/coga/resources/ticket.md: "Guide example shows the CLI-owned created line."
  src/coga/service_order.py: "Add creation_times and update the Age rule docs."
  src/coga/ticket.py: "Canonical created key, CREATED_FORMAT, parse_created, accessor, ValueError to TicketError."
  src/coga/validate.py: "created is optional, with an invalid-created error."
  src/coga_edge/megalaunch.py: "Drain order uses creation_times; help and docstring updated."
  src/coga_edge/validate_drift.py: "Classify invalid-created as human-needed."
  tests/fixtures/seeded-repo/coga/tasks/blackboard-state-cleanup/ticket.md: "Seeded smoke path carries a created field."
  tests/test_create.py: "created present, unquoted, after owner and near now."
  tests/test_init.py: "Verify the onboarding timestamp survives log removal."
  tests/test_megalaunch.py: "Drain order with the log deleted follows created and keeps numbered blocks."
  tests/test_recurring.py: "Exercise deduplication and the migration guard with no log, and verify promotion drops created."
  tests/test_service_order.py: "creation_times precedence, fallback, absent log and single read; undated numbered member."
  tests/test_status.py: "Order by created without a log, and the field beats log lines."
  tests/test_validate.py: "Valid, absent, malformed and impossible-YAML-date created cases."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 517efb12f4b2cd346a5de80588ab0bf96fbcdd08
  base: aec589e88302cdaa4f333dc9aa39164b1b1d2c4e
  detail: >-
    Codex (GPT-6) independently reviewed Claude’s implementation, traced creation and
    promotion, and reproduced two defects with the CLI. Codex wrote and reviewed both
    owner-approved fixes. Both regression assertions failed before the fixes and passed
    afterward. A fresh-repo CLI check also verified the packaged scaffold and promotion. The
    final diff has no outstanding findings.
checks:
  - command: "PYTHONPATH=$PWD/src TERM=dumb .venv/bin/python -m pytest -q -p no:cacheprovider"
    status: passed
    head: 517efb12f4b2cd346a5de80588ab0bf96fbcdd08
    base: aec589e88302cdaa4f333dc9aa39164b1b1d2c4e
    detail: >-
      Pop!_OS 24.04 LTS, Linux, Python 3.12.12. 3197 passed, 27 skipped, 0 failed in 203.49s.
      Native Windows and macOS checks are deferred to release.
  - command: "PYTHONPATH=$PWD/src TERM=dumb .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_init.py::test_init_records_onboarding_creation_at_runtime tests/test_recurring.py::test_promote_moves_task_into_a_valid_recurring_template"
    status: passed
    head: 517efb12f4b2cd346a5de80588ab0bf96fbcdd08
    base: aec589e88302cdaa4f333dc9aa39164b1b1d2c4e
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.12.12. Both regression tests passed in 0.46s.
  - command: ".venv/bin/coga validate --json"
    status: passed
    head: 517efb12f4b2cd346a5de80588ab0bf96fbcdd08
    base: aec589e88302cdaa4f333dc9aa39164b1b1d2c4e
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.12.12. Exit 0 with zero errors and 66 baseline warnings (55
      obsolete-key, 8 unfrozen-workflow, 3 empty-description).
```

## Dev

pr: https://github.com/FastJVM/coga/pull/1338
reviewed: 517efb12f4b2cd346a5de80588ab0bf96fbcdd08
branch: coga/simplify-log-2-move-the-recurring-ledger-and-cre
base: main
remote: origin
