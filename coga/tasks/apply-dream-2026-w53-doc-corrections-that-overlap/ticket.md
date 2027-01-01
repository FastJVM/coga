---
title: Apply Dream 2026-W53 doc corrections that overlap open PRs
status: active
owner: nicktoper
created: 2026-12-29 17:17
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

Filed by Dream run recurring/dream, period 2026-W53, Phase 6 (proposal-ownership rule). Each finding below is a doc correction checked against the code at commit 9489095eb. An open PR also edits its target file and its diff does not carry the fix, so Dream opened no overlapping proposal. Apply each item after the named PRs merge or close, rechecking it against the merged text. The evidence and suggested wording for every item are in `findings.md` beside this ticket; read the item there before editing.

PR numbers are https://github.com/FastJVM/coga/pull/<n>. `<pkg>` is `src/coga/resources/templates/coga`.

1. `coga sync <ticket>` and step exit can overwrite a remote ticket edit without a conflict check. File: <pkg>/bootstrap/contexts/coga/git/step-scripts/SKILL.md. Overlaps #1405, #1417.
2. `git/ticket-exit` pushes code to the base when `branch:` equals `base:`, and the owner declined a guard. File: <pkg>/bootstrap/contexts/coga/git/step-scripts/SKILL.md. Overlaps #1405, #1417.
3. README megalaunch link is relative, so it is broken on PyPI. File: README.md. Overlaps #1415.
4. Codebase source map describes two format-migration workers; the bridge runs three. File: docs/contexts/coga-dev/codebase/SKILL.md. Overlaps #1417, #1419.
5. Gotchas topic says `cli.py` eagerly imports every command module; imports are now lazy. File: docs/contexts/coga-dev/codebase/gotchas/SKILL.md. Overlaps #1415, #1419.
6. Editing gotchas list an "assist freeze" that no longer exists. File: docs/contexts/coga-dev/codebase/gotchas/SKILL.md. Overlaps #1415, #1419.
7. current-direction's "Last updated" date predates the decisions it lists. File: docs/contexts/coga-dev/current-direction/SKILL.md. Overlaps #1425.
8. current-direction still lists "no automatic publication" as in force, with no session-publish amendment. File: docs/contexts/coga-dev/current-direction/SKILL.md. Overlaps #1425.
9. Launch marker is not the last line when an interview kickoff is merged into the prompt. File: docs/contexts/coga-dev/internals/compose/SKILL.md. Overlaps #1419.
10. Compose internals name a helper that does not exist (`_without_html_comments`). File: docs/contexts/coga-dev/internals/compose/SKILL.md. Overlaps #1419.
11. Microkernel topic says stateless completion waits for its audit line to reach control; it is a local append. File: docs/contexts/coga-dev/microkernel/SKILL.md. Overlaps #1419.
12. Microkernel topic and AGENTS.md still describe pending command placements; none remain. File: docs/contexts/coga-dev/microkernel/SKILL.md. Overlaps #1419.
13. Testing topic says all Windows exclusions use windows_skip, but many do not. File: docs/contexts/coga-dev/testing/SKILL.md. Overlaps #1415.
14. changing-coga says `coga validate` does not check aliases; it does. File: <pkg>/bootstrap/contexts/coga/changing-coga/SKILL.md. Overlaps #1415.
15. Configuration topic's tailored-error list omits `default_status` and local launch limits. File: <pkg>/bootstrap/contexts/coga/configuration/SKILL.md. Overlaps #1409, #1415, #1421, #1422, #1424.
16. configuration says `-h` under a built-in is a config-free help request. File: <pkg>/bootstrap/contexts/coga/configuration/SKILL.md. Overlaps #1409, #1415, #1421, #1422, #1424.
17. Step procedures still cited by their pre-move refs (`code/implement`, `code/peer-review`, `code/design`, `code/review-design`). File: <pkg>/bootstrap/contexts/coga/git/SKILL.md. Overlaps #1426.
18. session-publish says every argument-parsing failure skips publication. File: <pkg>/bootstrap/contexts/coga/git/session-publish/SKILL.md. Overlaps #1414, #1417, #1426.
19. coga-important topic omits megalaunch script failures, which post there for ordinary tickets. File: <pkg>/bootstrap/contexts/coga/important/SKILL.md. Overlaps #1407.
20. `coga/init` and README say init creates agent links; it no longer does. File: <pkg>/bootstrap/contexts/coga/init/SKILL.md. Overlaps #1415, #1424.
21. `coga/launch` says refusals exit 2, but a recorded step-exit failure exits 1. File: <pkg>/bootstrap/contexts/coga/launch/SKILL.md. Overlaps #1417, #1419, #1422.
22. Scheduling topic cites a `## Template errors` section and a `problems:` field that no longer exist. File: <pkg>/bootstrap/contexts/coga/recurring/scheduling/SKILL.md. Overlaps #1407, #1412.
23. Script-tickets says every stateless child defers interrupts; read-only dispatch does not. File: <pkg>/bootstrap/contexts/coga/script-tickets/SKILL.md. Overlaps #1406, #1419.
24. script-tickets says supervised completion credits the derived agent; code credits the spawned one. File: <pkg>/bootstrap/contexts/coga/script-tickets/SKILL.md. Overlaps #1406, #1419.
25. `coga ticket` authoring edits are published at session end, not left local. File: <pkg>/bootstrap/contexts/coga/tickets/authoring/SKILL.md. Overlaps #1411, #1415.
26. Ticket and session logs are merged at session publish. File: <pkg>/bootstrap/contexts/coga/usage/SKILL.md. Overlaps #1410, #1411.
27. ticket-enter README cites a `coga/git` "Session publish" section that moved. File: <pkg>/bootstrap/workflows/_scripts/git/ticket-enter/README.md. Overlaps #1417.
28. shipped coga.toml says the idle gate measures human commits; it measures ticket-log activity. File: <pkg>/coga.toml. Overlaps #1409, #1415.
29. Dream still routes `github-*` validator kinds that no code emits. File: <pkg>/recurring/dream/ticket.md. Overlaps #1407.
30. Dream's machine-local kind list omits `orphan-tmp` and `launch-work-dir`. File: <pkg>/recurring/dream/ticket.md. Overlaps #1407.

Notes. Items 1 and 2 are facts from done tickets kept on disk only because their branches are unmerged (`session-publish-refuses-a-carried-ticket-on-its-ow`, `v1/close-tickets-whose-pr-merged`). #1431 and #1432 also edit `current-direction` (items 7 and 8), and #1428 also edits `coga/configuration` (items 15 and 16). For item 17, #1434 already fixed every file except `coga/git` and `<pkg>/bootstrap/contexts/coga/workflows/SKILL.md` (#1417). For item 19, #1433 already fixed `internals/notifications`; only the `coga/important` part remains. Items 7 and 8 have ready wording in commit df62d0fd2, and item 17's `coga/git` part in commit 6009cf298.

Done when every item is applied or recorded as no longer true. Verify with `coga validate --json` and `python -m pytest`.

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

## Dev

pr: https://github.com/FastJVM/coga/pull/1438
reviewed: 6b000918945eaf85fed9e90cb145eb8a40288260
branch: coga/apply-dream-2026-w53-doc-corrections-that-overla
base: main
remote: origin

## Implementation

All overlapping PRs merged 2026-12-30 except #1405 (open draft, checked
2027-01-01). Each item was rechecked against the merged code on `b79334b1f`.

- Applied: items 3 through 30, in `8dd66c686` (rebased to `89d75085d`). None had become obsolete.
- Not applied: items 1 and 2, because the ticket says to wait for #1405. They
  moved, with their evidence, to
  `apply-dream-2026-w53-step-scripts-corrections-afte`. That ticket is active,
  so a megalaunch run before #1405 settles will only block on it.

## Peer review

Codex checked #1405 on 2027-01-01. It remains an open draft. Both findings
and their evidence are in the follow-up ticket above for session publication.
The ticket-enter rebase onto `6410e20c8` preserved the implementation patch
(`git range-diff`). Three review commits corrected the Windows import examples
(`436dad52c`), prompt file versus interview message (`6d9236bf2`) and which
megalaunch script failures trigger an alert (`6b0009189`). The remote branch
matches the reviewed head after a push with an explicit lease on `8dd66c686`.

Claude's earlier Linux run at `8dd66c6862d4bd9d1f96773368791de5d3816136`
on `b79334b1f710898c9af1fd57bc1aa9ce1b07afdb` used Pop!_OS and Python
3.12.12. Eight processes ran `python -m pytest -q -p no:cacheprovider @<ids>`
with 3665 passed, 27 skipped and 0 failures in 65s. `coga validate --json`
reported 60 OK and the same unrelated warning. The working tree passed
`git diff --check` before commit.

## PR

```yaml
title: Apply 28 Dream W53 doc corrections after their blocking PRs merged
author: claude
author_evidence: >-
  Claude Code (Opus 5.6) implemented the changes. Codex made three documentation
  corrections during peer review.
head: 6b000918945eaf85fed9e90cb145eb8a40288260
base: 6410e20c81f8941a2cb3d4e8d2c85154c72d026a
depth: skim
rationale: >-
  The full Linux suite and checks against the implementation cover these
  documentation changes and the removal of a validator case that cannot
  occur today. Review the split of the two Git findings pending PR #1405.
implementation: >-
  Applies findings 3–30 across the README, AGENTS.md, developer and shipped
  topics, docstrings and Dream. Removes the obsolete github-* drift rule
  and samples. Dream now lists orphan-tmp and launch-work-dir as machine-local.
deviations: >-
  Items 1 and 2 await draft PR #1405 in follow-up ticket
  apply-dream-2026-w53-step-scripts-corrections-afte. Item 13 documents
  existing skipif uses. Item 23 distinguishes enter and exit scripts.
limitations: >-
  Native Windows and macOS checks are deferred to release. Linux used Pop!_OS
  24.04 LTS and Python 3.12.12. The Python 3.11 interpreter lacked pytest.
files:
  AGENTS.md: 'Item 12: v1 command placements are settled.'
  README.md: 'Items 3 and 20: absolute megalaunch link; init writes agent guides, not links,
    and offers no default agent.'
  docs/contexts/coga-dev/codebase/SKILL.md: 'Item 4: three migration workers, and the recurring
    worktree instead of a clone.'
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: 'Items 5 and 6: lazy command imports and POSIX-only examples,
    no assist freeze.'
  docs/contexts/coga-dev/current-direction/SKILL.md: 'Items 7, 8 and 12: drop the hand-kept
    date, add the session-publish amendment, and stop citing the removed placements table.'
  docs/contexts/coga-dev/internals/compose/SKILL.md: 'Items 9 and 10: launch appends the marker after composition and before a merged kickoff. Name the shared comment helper.'
  docs/contexts/coga-dev/microkernel/SKILL.md: 'Items 11 and 12: stateless completion follows
    a local append; no open placements.'
  docs/contexts/coga-dev/testing/SKILL.md: 'Item 13: some Windows exclusions use skipif directly.'
  src/coga/commands/mark.py: 'Item 11: docstring described a publication gate the code does
    not have.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/changing-coga/SKILL.md: 'Item
    14: validate reports broken recurring aliases.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: 'Items
    15 and 16: two missing tailored errors; only --help skips config.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: 'Item 17: current
    peer-review step ref.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/session-publish/SKILL.md: 'Item
    18: recurring skips publication even on parse errors.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/important/SKILL.md: 'Item 19:
    megalaunch reports ticket.py and workflow run: failures on important.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md: 'Item 20: init
    writes agent guides, not links.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: 'Item 21: a recorded
    exit failure refuses with exit 1.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/prompt-composition/SKILL.md: 'Item
    9: distinguish the prompt file from the interview message.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md: 'Item
    22: where a template error is actually reported.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md: 'Items
    23 and 24: which children defer interrupts; credit goes to the spawned agent.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/SKILL.md: 'Item
    25: authoring edits publish at session end.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md: 'Item 26: session
    publish merges logs.'
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: 'Item 17:
    current step procedure refs.'
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/ticket-enter/README.md: 'Item
    27: cite coga/git/session-publish.'
  src/coga/resources/templates/coga/coga.toml: 'Item 28: the idle gate reads ticket activity,
    not commits (comment only).'
  src/coga/resources/templates/coga/recurring/dream/ticket.md: 'Items 29 and 30: current machine-local
    validator kinds.'
  src/coga/resources/templates/coga/recurring/dream/validate-drift/README.md: 'Items 29 and
    30: same list.'
  src/coga/resources/templates/coga/recurring/dream/validate-drift/run.py: 'Item 29: remove
    the unreachable github-* branch.'
  src/coga/validate.py: 'Item 29: docstring listed a removed Git/GitHub probe.'
  tests/test_dream_validate_drift.py: 'Item 29: drop samples of kinds nothing emits.'
  tests/test_dream_worker_templates.py: 'Items 29 and 30: assert the new kind list.'
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 6b000918945eaf85fed9e90cb145eb8a40288260
  base: 6410e20c81f8941a2cb3d4e8d2c85154c72d026a
  detail: >-
    Codex (GPT-6) reviewed the full 30-file diff against the findings and
    current code in a separate session from Claude. I checked emitted validator
    kinds, notification routing, interrupt handling and completion identity,
    and exercised help, parse errors and both interview argument layouts.
    I wrote and self-checked the three wording fixes for items 5, 9 and 19.
    No unresolved findings in items 3–30.
checks:
- command: >-
    python -m pytest -q -p no:cacheprovider @"$TMPDIR/ids"
  status: passed
  head: 6b000918945eaf85fed9e90cb145eb8a40288260
  base: 6410e20c81f8941a2cb3d4e8d2c85154c72d026a
  detail: >-
    Pop!_OS 24.04 LTS, Python 3.12.12, checkout .venv/bin first on PATH,
    PYTHONPATH=$PWD/src and TERM=dumb. Collected all 3692 distinct IDs with
    python -m pytest --collect-only -q -p no:cacheprovider. Eight concurrent
    processes each ran every eighth ID from a different offset in a separate
    TMPDIR. 3665 passed, 27 skipped, 0 failed in 80.64s.
- command: coga validate --json
  status: passed
  head: 6b000918945eaf85fed9e90cb145eb8a40288260
  base: 6410e20c81f8941a2cb3d4e8d2c85154c72d026a
  detail: >-
    Same Linux environment. Exit 0 in 0.44s, 61 OK, 0 errors and one
    unrelated empty-description warning on add-a-default-agent-in-toml.
- command: coga --help
  status: passed
  head: 6b000918945eaf85fed9e90cb145eb8a40288260
  base: 6410e20c81f8941a2cb3d4e8d2c85154c72d026a
  detail: "Same Linux environment. Top-level help loaded the built-ins and rendered in 0.47s."
- command: git diff --check origin/main...HEAD
  status: passed
  head: 6b000918945eaf85fed9e90cb145eb8a40288260
  base: 6410e20c81f8941a2cb3d4e8d2c85154c72d026a
  detail: "No whitespace errors across the full reviewed diff."
```
