---
title: fix coga show
status: active
owner: nicktoper
created: 2026-11-23 23:11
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

`coga show <ticket>` is hard to read and leaves out what the owner wants to see.
Rewrite its report (`src/coga/resources/templates/coga/bootstrap/show/ticket.py`,
the command ticket's own `ticket.py`) so one call answers "where is this ticket,
what did it cost, and is it healthy", then shows the text.

### Problems today

- **Frontmatter is mangled.** The whole `ticket.md`, YAML header included, goes
  through `rich.markdown.Markdown`. Fields run together on one line, and `step:`
  and `agent:` end up inside the last workflow step.
- **The event log is last, and raw.** It sits below the whole ticket text
  (about 190-220 lines down on the two examples), and session records print as
  multi-KB JSON.
- **Token usage is missing**, although those records carry it.
- **No health check.** Show does not say whether the ticket validates.
- **Some text disappears.** Rich drops inline HTML, so an unquoted `<ref>` in
  the prose is silently lost.

### Layout (approved by the owner)

Sections in this order. Values are illustrative and shortened to fit here;
where this sketch and "Done when" differ, "Done when" wins.

```
━━ simplify/9-delete-the-one-shot-migrations… ━━━━━━━━━━━━
Title      9-Delete the one-shot migrations after migrating…
Status     blocked
Step       1 of 4, implement
Operator   claude (derived)
Owner      nicktoper
Agent      claude
Created    2026-12-07 11:54
Validation clean

Workflow   code/with-review   (enter git/ticket-enter, exit git/ticket-exit)
 ▶ 1 implement          agent         requires branch
   2 peer-review        other-agent
   3 push-and-open-pr   agent         requires pr, runs git/push-and-open-pr
   4 review             owner

━━ History ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
2026-12-17 12:05  nicktoper  launched (operator=claude, agent=claude)
2026-12-17 21:33  claude     blocked: Wait until 2027-01-31 (bridge expiry…
2026-12-17 21:33  system     session: claude, claude-opus-5-5, implement, done, 9h28m

━━ Usage ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
             sessions   input   output   cache read   cache write
implement           1      44     8.4k         1.3M          108k
claude, opus-5-5    1      44     8.4k         1.3M          108k
Total               1      44     8.4k         1.3M          108k

━━ Description ━━━  ━━ Context ━━━  ━━ Blackboard ━━━ (one after another)
```

### Done when

- **Header:** every frontmatter field in the file is shown on its own line or in
  the workflow table, including step `contexts`, ticket `contexts`, `secrets`
  references and extension fields. None is dropped or merged. The operator is
  shown as derived, and the current step is marked.
- **Field values:** every YAML shape is readable. `null` and empty values show as
  a dash, `false` and `0` show as themselves, lists show one item per line or
  comma-separated, and nested mappings and multi-line strings are indented under
  their field. No Python `repr` such as `{'x': 1}` or `datetime.date(…)` appears.
- **Validation:** findings from validating this ticket are listed in the header
  area, or it says clean. Findings do not change the exit code.
- **History:** every event is shown, oldest first, with time, actor and message.
  Messages wrap and are never cut, because `coga status` sends people here for
  the full blocker reason. A session record becomes one summary: agent, model,
  step, exit kind and elapsed time, leaving out any value the record lacks. A
  session that did not complete, or whose usage is unknown, also shows its
  outcome status and the recorded reason and failure text (`usage_reason`,
  `failure_exception`, `failure_output`), because no other report prints them.
- **Line breaks:** the log stores breaks inside a message as literal `\n` and
  `\r\n`. Show turns them into real line breaks, with continuation lines indented
  under the message. LF and CRLF versions of a ticket and its log give the same
  output, and no stray carriage return reaches the terminal.
- **Usage:** sessions and input, output, cache-read and cache-write tokens, per
  step, per agent and model, and overall. If some sessions have unknown usage,
  say how many, since the totals are then a minimum. Usage counts the same
  sessions History shows.
- **Text:** each `##` section and the blackboard get a visible header and their
  contents render as Markdown. A `##` inside a code fence is not a header.
  Unquoted `<ref>` text is visible. The ticket guide comment stays hidden; an inline
  comment in the middle of prose may show.
- **Empty sections:** no events, no usage or an empty blackboard each say so in
  one dim line. Body text before the first `##` is still shown.
- Output stays readable when piped and at 80 columns.
- Tests cover a live ticket with a frozen workflow and session records, a
  never-launched `active` ticket with `workflow: null`, a
  `bootstrap/<name>` target, malformed frontmatter, a failed or unknown-usage
  session, 80-column output, each field shape
  above, and CRLF ticket and log files. The docs listed under Context change in the same PR.

## Context

Reproduce with `coga show v1/08-make-coga-s-built-in-commands-agent-agnostic`
(frontmatter) and
`coga show simplify/9-delete-the-one-shot-migrations-after-migrating-e`
(raw JSON log).

### Use existing libraries

The owner asked whether Python code already does this. A search on 2026-12-22
found no library that displays YAML frontmatter as a header above rendered
Markdown; `madcatter`, built on Rich, only strips it. Add no dependency. Rich
(already required, `>=13`) supplies `Table`, `Rule` and `Markdown`, and Coga
already parses the rest:

- `Ticket.parse` / `read_ticket` for frontmatter, `taskfile.split_body` for the
  blackboard (`blackboard_required=False` for bootstrap targets), and
  `taskfile.without_html_comments` for the guide comment.
- `rich.markdown.Markdown.elements` can be overridden in a subclass, so `##`
  headings render as a `Rule` without splitting the text by hand. Parsing with
  markdown-it's `html` option off keeps `<ref>` visible. Both were tried on
  Rich 15 and work; Rich 13 is untested. `Markdown.__init__` builds its own
  parser, so the subclass replaces `parsed` and must enable tables and
  strikethrough again.
- `logfile.task_log_lines` returns encoded lines from the ticket's `events.log`
  and matching session logs; `logfile.parse_events` turns such lines into
  decoded `LogEvent`s. It takes bytes, so join the lines with `\n`, end with a
  newline and encode.
- CRLF files already parse correctly: `Ticket.read` normalises them, and
  `parse_events` accepts CRLF line endings. The visible bug is that show prints
  log lines still encoded, so a multi-line message shows `\n` as text. Use the
  decoded `LogEvent.message` and change any `\r\n` or `\r` in it to `\n`. An event it cannot parse has no timestamp: print it raw.
- `usage.UsageRecord.from_json` recognises a session record. Pass the records
  found in History to `usage.rollup` for the totals. Do not use
  `usage.load_records` here: it also reads retired logs, so a recreated
  `recurring/<name>` ticket would count sessions its History does not show.
  `rollup` groups by one key, so for agent plus model, filter the records by
  agent and roll up by model.
- `validate.validate_task(cfg, slug)` returns the findings, including config
  warnings such as a missing user. It resolves tasks only, so for
  `bootstrap/<name>` omit the validation line.

Bootstrap targets also have no derived operator and no live `events.log`, but
can have session-log lines.

### Constraints

- Keep the code beside its command ticket, in `ticket.py`. It may import shared
  core modules but not another report, and core must not import it.
- `coga show` runs read-only and must work with no configured user, TTY or
  network.
- A ticket whose frontmatter cannot be parsed should fail with the
  `TicketError` message and exit 2, following "fail loud". Today it prints the
  mangled file instead. Do not build a fallback renderer.
- Out of scope: new flags, JSON output, dollar costs, and changes to
  `coga status`, `coga usage` or the log format.

### Docs and tests to update

- `bootstrap/show/ticket.md` owns the report's behavior.
- `coga/tickets/authoring` describes `coga show`; `coga/usage` says it "still
  prints every line", which stops being literally true for session records.
  Read `coga/usage` ("The read API") before writing the usage section. These
  are cited, not attached, because the ticket edits them. All three live under
  `src/coga/resources/templates/coga/bootstrap/`.
- Existing tests are in `tests/test_views.py` (`render_show`),
  `tests/test_commands.py` (`test_show_*`) and `tests/test_cli.py`
  (`test_show_runs_without_user`). Several assert `ticket.md`, `event log` or
  `no log entries` in the output and need updating.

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
    status: draft                          # CLI state: draft, active, in_progress, paused, blocked, done, canceled.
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
      steps:
        - name: open-branch
          run: git/open-branch               # Local-first skill directory containing run.py.
          assignee: agent
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (open-branch)                    # One-based position plus name; CLI removes this on completion.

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

pr: https://github.com/FastJVM/coga/pull/1411
branch: coga/fix-coga-show
base: main
remote: origin
reviewed: 9422433b86658ec6cde6a03b32c4c29ad07d85a5

## Implement handoff

Claude's implementation commit 892fe0758 rebased unchanged as c9ce5f542.

- Owner confirmed in session (2026-12-23): a task without exactly one
  blackboard fence exits 2, like malformed frontmatter. No fallback renderer.
- **Deviation:** the Rich floor moved from `>=13` to `>=13.5` in
  `pyproject.toml` and `requirements.txt`. Rich 13.0 and 13.1 have no
  markdown-it and 13.2-13.3 have no Markdown tables; 13.4.0 failed to import
  `typing_extensions` in a clean venv. 13.5.0 is the lowest version tested that
  passes. No new dependency.
- `hyperlinks=False` prints link targets as `text (url)`, because Rich drops
  the URL when output is piped.
- Actor prefixes `human:` and `agent:` are stripped, as in the approved layout.
- Section titles too long for one line wrap above their rule; they are not cut.

## Peer review

Codex made four corrections after reviewing Claude's implementation.

- The owner approved shared fixes for mixed orphan keys, numeric steps and
  list-valued assignees. These now produce validation findings (d965f0ade).
  A scratch test caught a side effect where bump treated a numeric step
  as missing and restarted at step 1. Commit 9422433b8 makes it refuse
  before writing. The regression checks the ticket bytes.
- Nested workflow metadata uses the ordinary field renderer (a4f457a35).
  History keeps diagnostics without an outcome. Usage uses the event time
  because rollup otherwise drops sessions with invalid embedded timestamps
  even without date filters (ec4220dd4).
- The branch was rebased with ticket-enter and pushed with an explicit
  lease. Linux verification passed on 9422433b8. Native Windows and macOS
  verification is deferred to release.

## PR

```yaml
title: "Rewrite coga show as a readable ticket report"
author: claude
author_evidence: >-
  Claude Code (Claude Opus 5.6) implemented the report. Codex (GPT-6)
  contributed four follow-up fixes during peer review.
head: 9422433b86658ec6cde6a03b32c4c29ad07d85a5
base: f2e43f02a212c1e998c0c7368074c8d552c05929
depth: deep
rationale: >-
  Inspect the Rich Markdown overrides, the raised Rich version requirement
  and the shared changes to handling malformed ticket fields.
implementation: >-
  Show prints fields, validation, the marked workflow, decoded history and
  session token totals before the Markdown body and blackboard. It exits 2
  on parse errors or a task with the wrong fence count. Invalid routing values
  produce findings and a numeric step cannot restart a workflow through bump.
deviations: >-
  The minimum Rich version is now 13.5 for Markdown parsing and tables.
  No dependency was added. The owner approved fixes in shared code for mixed
  orphan keys, numeric steps and malformed assignees.
limitations: >-
  Native Windows and macOS tests are deferred to release. Python 3.11 with
  Rich 13.5 received focused tests. The full Linux run used Python 3.12.
  Color output was checked programmatically with a forced terminal.
files:
  pyproject.toml: "Require Rich 13.5 or newer."
  requirements.txt: "Keep the Rich version consistent."
  src/coga/bump.py: "Reject invalid routing inputs during operator resolution."
  src/coga/commands/bump.py: "Prevent a numeric step from resetting the workflow."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md: "Document refusal of numeric steps."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md: "Describe invalid routing diagnostics."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/SKILL.md: "Link to the report contract."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md: "Distinguish History from deduplicated usage."
  src/coga/resources/templates/coga/bootstrap/show/ticket.md: "Specify sections, session details and exit codes."
  src/coga/resources/templates/coga/bootstrap/show/ticket.py: "Implement the read-only report."
  src/coga/ticket.py: "Avoid applying a string pattern to a numeric step."
  src/coga/validate.py: "Report mixed orphan keys and non-string assignees."
  tests/test_commands.py: "Check show output and prevent bump from rewriting a numeric step."
  tests/test_show.py: "Exercise report content, compatibility and failure cases."
  tests/test_views.py: "Check section headings against a fenced fixture."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 9422433b86658ec6cde6a03b32c4c29ad07d85a5
  base: f2e43f02a212c1e998c0c7368074c8d552c05929
  detail: >-
    Codex (GPT-6) independently reviewed Claude's complete diff against
    origin/main with no implementation-session overlap. Traced alias dispatch,
    validation, routing, event decoding and rollup. Reproduced both examples
    and tested malformed inputs. Codex wrote and self-reviewed the four
    follow-up commits. No unresolved must-fix findings remain.
checks:
  - command: "TMPDIR=\"$TMPDIR/final\" TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q"
    status: passed
    head: 9422433b86658ec6cde6a03b32c4c29ad07d85a5
    base: f2e43f02a212c1e998c0c7368074c8d552c05929
    detail: "Pop!_OS 24.04 LTS Linux, Python 3.12.12, Rich 15.0.0. 3384 passed, 27 skipped, 0 failed in 440.56s."
  - command: "TERM=dumb PYTHONPATH=$PWD/src \"$TMPDIR/review311/bin/python\" -m pytest -q tests/test_show.py tests/test_views.py tests/test_commands.py::test_bump_refuses_numeric_step_without_resetting_it"
    status: passed
    head: 9422433b86658ec6cde6a03b32c4c29ad07d85a5
    base: f2e43f02a212c1e998c0c7368074c8d552c05929
    detail: "Pop!_OS 24.04 LTS Linux, Python 3.11.15, Rich 13.5.0. 49 passed, 0 skipped, 0 failed in 4.60s. Two Typer deprecation warnings."
  - command: "TERM=dumb COLUMNS=80 PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli show v1/08-make-coga-s-built-in-commands-agent-agnostic"
    status: passed
    head: 9422433b86658ec6cde6a03b32c4c29ad07d85a5
    base: f2e43f02a212c1e998c0c7368074c8d552c05929
    detail: "Marked step 3 of 7, separate fields and readable workflow. Piped output fits 80 columns."
  - command: "TERM=dumb COLUMNS=80 PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli show simplify/9-delete-the-one-shot-migrations-after-migrating-e"
    status: passed
    head: 9422433b86658ec6cde6a03b32c4c29ad07d85a5
    base: f2e43f02a212c1e998c0c7368074c8d552c05929
    detail: "Full blocker, one session summary and matching usage. Piped output fits 80 columns."
  - command: "PYTHONPATH=$PWD/src:$PWD/tests .venv/bin/python \"$TMPDIR/check_reports.py\""
    status: passed
    head: 9422433b86658ec6cde6a03b32c4c29ad07d85a5
    base: f2e43f02a212c1e998c0c7368074c8d552c05929
    detail: "Disposable review script rendered 146 tasks and 18 bootstrap targets with forced color at 80 columns. No overflow or stray carriage returns. Totals matched all 121 sessions parsed from the displayed logs."
  - command: "git diff --check origin/main...HEAD"
    status: passed
    head: 9422433b86658ec6cde6a03b32c4c29ad07d85a5
    base: f2e43f02a212c1e998c0c7368074c8d552c05929
    detail: "No whitespace errors."
  - command: "TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --task fix-coga-show"
    status: passed
    head: 9422433b86658ec6cde6a03b32c4c29ad07d85a5
    base: f2e43f02a212c1e998c0c7368074c8d552c05929
    detail: "Clean, one task checked."
```
