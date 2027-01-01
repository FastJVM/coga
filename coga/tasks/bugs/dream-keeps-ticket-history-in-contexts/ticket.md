---
title: Dream keeps ticket history in contexts
status: active
owner: nicktoper
created: 2026-12-31 07:14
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

Retro, Dream's knowledge-extraction phase, leaves ticket history in durable contexts. When a done ticket is due for deletion, it pins every reference to that ticket to a commit permalink, even where the topic does not need the reference. It also adds the ticket's own results and dated status notes as if they were lasting facts. Readers of the context then pay tokens for history that does not help them.

### What happened

Seen on 2026-12-31 in [magicator2 PR #1172](https://github.com/manycore-com/magicator2/pull/1172), a Dream knowledge PR. The owner asked why it explained ticket-dependent details when the tickets will move soon. Next to useful rules, it had:

- long pinned links to the source ticket in two topics, only to say which ticket wrote a test suite;
- one ticket's outcome added to a general rule ("none of the 11 older classes was subsumed, so all were kept");
- a dated status that expires with the next good weekly run ("No scheduled week has yet run the classes that sort after ...").

Also seen the same day in [magicator2 PR #1174](https://github.com/manycore-com/magicator2/pull/1174): Dream found a mistake in the plan of an open ticket, `inject-and-rewire`, and named that ticket in the PR body. It wrote the fact in a context and left the ticket's plan wrong. The owner asked why it was not simply fixed or written in a ticket. The ticket was corrected and the PR closed.

### Cause

Both points are in `src/coga/resources/templates/coga/recurring/dream/retro-done-ticket.md`:

- "Inbound references" allows one repair only: "Repoint every real reference to a commit permalink", and "Leave everything else in the sentence as it is". Removing a reference that is only provenance is not an option.
- The extraction rules do not apply the `coga/knowledge` rule that topics describe only the current model, with what changed and why left to the archive or commit history.

For the second case, Retro has no route from a finding to an existing open ticket: it writes contexts, or follow-ups for new tickets.

### Suggested fix

- In "Inbound references", first ask whether the reader needs the ticket. If the reference only says where a fact or file came from, remove it, and the sentence too when it is only history. Pin a permalink only when the topic relies on something that exists only in the ticket.
- In the extraction rules, keep the rule and drop the ticket's own outcome, counts and dates. Send temporary status or a known breakage to a follow-up ticket. Take care not to weaken "Unresolved adjacent bugs", which requires evidence to be kept for unfixed bugs.
- When a finding corrects the plan of an existing open ticket, send it to that ticket. Write a context only if the fact is also useful outside that ticket. Decide how the edit is made: Retro runs in an isolated checkout, so it may have to hand the finding to its caller, as it does for follow-ups.
- Update the matching text in `recurring/dream/ticket.md` and the paragraph on Retro in `coga/knowledge`, which both say references are repointed to permalinks.

### Done when

- Retro's instructions say when to remove a ticket reference and when to pin it, and the PR body template can report removed references as well as repointed ones.
- The instructions exclude ticket outcomes and temporary status from contexts.
- The instructions say what to do with a finding that corrects an open ticket.
- `recurring/dream/ticket.md` and `coga/knowledge` agree with them.

## Context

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

pr: https://github.com/FastJVM/coga/pull/1440
reviewed: 629113e08ceb872acf418f0a34c2f9e484585c9a
branch: coga/bugs-dream-keeps-ticket-history-in-contexts
base: main
remote: origin

## Handoff (implement)

Decisions:
- Retro asks first whether the reader needs the ticket: provenance-only
  references are removed, needed ones are pinned. The reference-pin PR and its
  `pin-references` receipt keep their names, even when all repairs are removals.
- Unfixed defects still go to contexts with full evidence. Only temporary
  status moves to a follow-up (or is dropped when it clears by itself).
- Corrections to open tickets reuse the `follow-up` receipt with a
  `corrects: <open-slug>` line. Dream Phase 6 edits the ticket body in its
  recurring worktree, which recurring publication already publishes. With a
  live checkout or a change of intent it files a `brief-for-human` ticket
  instead, since a rebase conflict would fail the whole recurring run. This is
  the one exception to "Dream does not edit another ticket's body".
- Done sources can now have follow-ups, so they can also take `pending-delete`.

## Peer review

Codex reviewed Claude's implementation and fixed two gaps in 629113e08.
A one-off plan correction can now get through the knowledge scan even
when it teaches no reusable fact. A pending deletion requires a correction
outcome, since an existing ticket can still carry the wrong plan.

## PR

```yaml
title: Keep ticket history out of contexts in Dream's Retro
author: claude
author_evidence: >-
  Claude Code (Claude Opus 5.6) implemented the change. Codex added the
  correction in 629113e08 during peer review.
head: 629113e08ceb872acf418f0a34c2f9e484585c9a
base: dcfb24d5a3d53cd230644d5b13e64a4b4fa3d2f3
depth: deep
rationale: >-
  Inspect when Dream edits an open plan and what must survive before a
  source is deleted. The recurring run publishes those ticket edits directly.
  The failed check below records a test harness issue. The full rerun passed.
implementation: >-
  Retro removes provenance links, pins only indispensable ticket evidence
  and keeps outcomes and transient status out of contexts. Unfixed bugs
  retain their evidence. Dream routes actionable status to follow-ups.
  It corrects an open plan in the recurring worktree when the change
  preserves intent and the ticket has no live checkout. Otherwise it
  files or reuses a brief for the owner.
deviations: >-
  Aligned the live-link warning and discovery topic. Updated the knowledge
  scan and its protocol so even a single plan error reaches Phase 6.
limitations: >-
  Tests check prompt text and CLI behavior. No live Dream run exercised
  agent judgment or concurrent edits. Native Windows and macOS verification
  is deferred to release.
files:
  src/coga/inbound_refs.py: "Tell users when to remove a link and when to pin it."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/knowledge/SKILL.md: "Summarize Retro's reference policy."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/discovery/SKILL.md: "Align the guidance for direct deletion warnings."
  src/coga/resources/templates/coga/recurring/dream/retro-done-ticket.md: "Define extraction, link repair, PR reporting and follow-up receipts."
  src/coga/resources/templates/coga/recurring/dream/scan/knowledge-scan.md: "Allow a single incorrect plan to produce a correction."
  src/coga/resources/templates/coga/recurring/dream/scan/scan-protocol.md: "Distinguish a correction target from an existing owner."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Carry corrections through Dream and gate pending deletions on their outcomes."
  tests/test_dream_retro_template.py: "Check the rules and handoff across the packaged prompts."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 629113e08ceb872acf418f0a34c2f9e484585c9a
  base: dcfb24d5a3d53cd230644d5b13e64a4b4fa3d2f3
  detail: >-
    Codex reviewed the full rebased diff independently of the Claude
    implementation session, then self-reviewed its own follow-up commit.
    Traced link handling, evidence preservation, scan and Retro handoffs,
    fallback filing and deletion gates. No unresolved findings.
checks:
  - command: |
      TERM=dumb PYTHONPATH=$PWD/src PIP_CACHE_DIR="$TMPDIR/review-pip" "$TMPDIR/review-311/bin/python" - <<'PY'
      from pathlib import Path
      import os, signal, subprocess, sys, time
      assert signal.getsignal(signal.SIGINT) == signal.default_int_handler
      start = time.monotonic()
      bins = [[] for _ in range(12)]
      for path in sorted(Path("tests").rglob("test_*.py"), key=lambda p: -p.stat().st_size):
          min(bins, key=lambda b: sum(p.stat().st_size for p in b)).append(path)
      jobs = []
      for i, files in enumerate(bins):
          tmp = Path(os.environ['TMPDIR']) / f'qa-{i}'
          tmp.mkdir()
          log = tmp / "out"
          with log.open("w") as out:
              job = subprocess.Popen([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *files],
                  env=dict(os.environ, TMPDIR=str(tmp)), stdout=out, stderr=subprocess.STDOUT)
          jobs.append((job,log))
      codes = [job.wait() for job, log in jobs]
      for job, log in jobs:
          print(log, log.read_text().splitlines()[-1])
      print(f"{time.monotonic()-start:.2f}s")
      sys.exit(max(codes))
      PY
    status: passed
    head: 629113e08ceb872acf418f0a34c2f9e484585c9a
    base: dcfb24d5a3d53cd230644d5b13e64a4b4fa3d2f3
    detail: >-
      Linux, Pop!_OS 24.04 LTS, Python 3.11.15. Full rerun of 92 modules with
      normal SIGINT handling in 12 shards. 3674 passed, 27 skipped, 0 failed in 332.95s.
  - command: |
      export TERM=dumb PYTHONPATH="$PWD/src" PIP_CACHE_DIR="$TMPDIR/review-pip"
      files=(tests/test_*.py)
      pids=()
      for i in {0..7}; do
        shard=()
        for ((j=i; j<${#files[@]}; j+=8)); do shard+=("${files[j]}"); done
        mkdir -p "$TMPDIR/review-$i"
        TMPDIR="$TMPDIR/review-$i" "$TMPDIR/review-311/bin/python" -m pytest -q -p no:cacheprovider "${shard[@]}" > "$TMPDIR/review-$i.log" 2>&1 &
        pids+=($!)
      done
      rc=0
      for i in {0..7}; do
        wait "${pids[i]}" || rc=1
        tail -n 4 "$TMPDIR/review-$i.log"
      done
      echo "Elapsed ${SECONDS}s for ${#files[@]} files"
      exit "$rc"
    status: failed
    head: 629113e08ceb872acf418f0a34c2f9e484585c9a
    base: dcfb24d5a3d53cd230644d5b13e64a4b4fa3d2f3
    detail: >-
      Linux, Pop!_OS 24.04 LTS, Python 3.11.15. All 92 test modules in
      eight shards. 3673 passed, 27 skipped, 1 failed in 421s. Bash background
      jobs inherited ignored SIGINT and the Ctrl-C test timed out. Superseded
      by the complete rerun with normal signal handling.
  - command: 'TERM=dumb PYTHONPATH=$PWD/src "$TMPDIR/review-311/bin/python" -m pytest -q -p no:cacheprovider tests/test_launch_script.py::test_ctrl_c_on_a_stateful_script_stops_the_launch'
    status: passed
    head: 629113e08ceb872acf418f0a34c2f9e484585c9a
    base: dcfb24d5a3d53cd230644d5b13e64a4b4fa3d2f3
    detail: "Foreground retry on Pop!_OS 24.04 LTS, Python 3.11.15. 1 passed, 0 skipped, 0 failed in 2.07s."
  - command: 'TERM=dumb PYTHONPATH=$PWD/src "$TMPDIR/review-311/bin/python" -m coga.cli validate --json'
    status: passed
    head: 629113e08ceb872acf418f0a34c2f9e484585c9a
    base: dcfb24d5a3d53cd230644d5b13e64a4b4fa3d2f3
    detail: >-
      Linux, Pop!_OS 24.04 LTS, Python 3.11.15. 61 OK, no errors.
      One unrelated empty-description warning on add-a-default-agent-in-toml.
  - command: 'TERM=dumb PYTHONPATH=$PWD/src "$TMPDIR/review-311/bin/python" -m coga.cli validate --task "$COGA_TASK_SLUG" --json'
    status: passed
    head: 629113e08ceb872acf418f0a34c2f9e484585c9a
    base: dcfb24d5a3d53cd230644d5b13e64a4b4fa3d2f3
    detail: "Linux, Pop!_OS 24.04 LTS, Python 3.11.15. 1 OK, no issues."
  - command: git diff --check origin/main...HEAD
    status: passed
    head: 629113e08ceb872acf418f0a34c2f9e484585c9a
    base: dcfb24d5a3d53cd230644d5b13e64a4b4fa3d2f3
    detail: "No whitespace errors."
```
