---
title: Session publish refuses mergeable state on a stale branch
status: active
owner: nicktoper
created: 2026-12-18 19:09
agent: claude
contexts:
- coga/git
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
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
step: 2 (peer-review)
---

## Description

On a checkout whose branch has fallen behind the base (typically a ticket
branch whose PR already merged), session publish (`git/session-exit`,
`session_publish.conflicts`) refuses state that could be published safely, and
the only recovery is a manual stash/switch/reapply. Separately, it would recreate the log of a
ticket the base has retired. This is related to
`session-publish-refuses-a-carried-ticket-on-its-ow`, which covers the branch's
*own* carried ticket. This ticket covers *other* tickets' state and the
merged-branch case.

### Observed (solarmonero, 2026-12-18)

Checkout on `coga/tolaunch-62-…`. PR #113 merged and 62 marked done on 12-15.
`HEAD` = `345845c4` (12-14). `origin/main` had moved on. Every outermost
command failed at session exit, including `coga sync` and a `coga launch` of
an unrelated ticket (which `ticket-enter` also refused for being on a ticket
branch):

```
session-exit: nothing was pushed:
  coga/tasks/a53/63-…/ticket.md (changed on the remote since this checkout's HEAD);
  coga/tasks/tolaunch/62-…/events.log (the remote log has lines this checkout lacks).
```

None of the three affected paths was a real conflict:

1. **`a53/63/ticket.md`, non-log path.** On 12-17 the base's only change was
   adding a `created:` line, through the migration session. The local edit, a
   step bump and a spec rewrite, already contained that same line. A three-way
   merge with base = `HEAD`'s copy would be clean (local is a superset).
   `conflicts()` refuses because `theirs != head.get(rel)`.
2. **`tolaunch/62/events.log`, log path.** `HEAD` had 12 lines. Local was
   `HEAD` + 6 lines also on the base + 2 new lines (12-18). The base was `HEAD` +
   those 6 + 11 more (through "task done"). Neither copy is a prefix of the
   other, so the prefix rule refuses. Lines are append-only and timestamped, so
   appending the local-only lines to the base's copy is safe.
3. **`a53/54/events.log`, not reported.** 54 had been retired on the base
   (`coga/log/retired/a53/54-a53-readiness.log`; directory gone). Local had one
   appended Slack line. The base has no copy, so the log rule
   (`theirs is None → publish`) would have recreated a stray
   `coga/tasks/a53/54-…/events.log` on the base if 1 and 2 had not blocked.

Manual recovery that worked: copy the changed files out,
`git checkout -- coga/tasks`, `git switch main && git pull --ff-only`, copy
63's files back, append 62's two new lines, drop 54's line, `coga sync`.
Every step was mechanical, so the tool could do it.

### Cause

`session_publish.py` `conflicts()` treats any base change since `HEAD` as a
conflict for non-log paths, and accepts only a strict prefix extension for
logs. It never attempts a merge. Nothing checks whether a log path belongs to a
ticket the base has retired. `coga sync` (no argument) leaves a feature branch
for the base only after a successful publish, so it cannot help in the case
where publish fails *because* the branch is stale.

### Done when

- **Non-log paths:** when the base changed a path since `HEAD`, try a
  three-way merge (base = `HEAD`'s blob, ours = working copy, theirs = tip) and
  publish the result when it is clean. Write the merged bytes back to the
  working file too. Refuse only on a textual conflict, as today. Ticket
  frontmatter may need a structured merge or a conservative fallback to
  refusal. Decide and document which.
- **Logs:** when neither copy is a prefix of the other but both extend a
  common prefix (normally `HEAD`'s copy), publish theirs + our lines that are
  not in theirs, in order. Refuse only if our copy drops or rewrites a line the
  base has.
- **Retired/deleted tickets:** refuse, and name the path, when publishing a
  path under a ticket directory whose `ticket.md` the base no longer has (or that
  has a retired log), instead of recreating it. Say that the ticket was retired
  and the local lines can be discarded.
- **Merged/stale branch:** when `HEAD` is an ancestor of the base tip and the
  branch is not the base, `coga sync` (no argument, from a shell) carries
  the Coga state over to the base: switch with the state preserved, merge as
  above, publish. Refuse with a single clear message only on a real conflict.
  The refusal names the branch as merged/stale and gives the exact command
  sequence, instead of "bring origin/main's version in, reapply".
- The module docstring and `coga/git` "Session publish" describe the new
  rules. Regression tests cover cases 1–3 and the merged-branch sync, each with
  a real-conflict counterpart that still refuses and pushes nothing.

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

branch: coga/session-publish-refuses-mergeable-state-on-a-sta
base: main
remote: origin

## Decisions (implement)

- **Merge base.** `HEAD`'s entry, used only when the merge-base commit of
  `HEAD` and the tip holds the same entry. Without that guard, an unpushed
  local commit on the base would be silently reverted by the merge
  (`test_an_unpushed_local_commit_on_the_base_is_named_as_the_cause` keeps
  refusing). On a merged or stale branch the merge base is `HEAD`, so the
  guard always passes.
- **Ticket frontmatter: structured merge per top-level field**, body by
  `git merge-file`. A plain text merge conflicts on observed case 1, where
  the local `step:` edit sits next to the base's added `created:` line
  (verified). A field changed by both sides differently refuses. A
  conservative rule (result must equal one side's frontmatter) was
  rejected: it would refuse the common migration case, where the base adds
  `created:` and the local edit lacks it.
- **Logs.** Both copies must extend `HEAD`'s copy (empty when absent). The
  lines each side added after their common prefix must be disjoint. The
  result is theirs plus our tail.
- **Retired ticket.** The nearest ticket directory above the path has
  `ticket.md` in `HEAD` and not in the tip, and the local entry is not a
  deletion. This refuses and gives `rm -f -- <path>`. It names the retired
  log when the tip has one.
- **Merged or stale branch sync.** Implemented as publish (merge against
  `HEAD`), then the existing `--leave` switch, not as switch, then merge,
  then publish. The outcome is the same, because publication is built from
  the remote tip either way, and it avoids a stash-and-carry dance. A
  refusal there says "`<branch>` is merged or stale" and gives
  `git show <remote>/<base>:<p> > <p>` (or `rm -f`) per path, then
  `coga sync`, then reapply. A test runs those exact steps.
- **Write-back.** Happens after the push, only while the working file
  still holds its snapshot. A log that grew keeps its new tail. Any other
  file that changed gets a warning and keeps its own bytes.

## Sibling PR overlap

`session-publish-refuses-a-carried-ticket-on-its-ow` (at review, unmerged)
replaces `head` with `publish_base.bases(...)` in the same functions and adds
its own `_refusal`. This branch names the mapping `bases` (built from `head`
in `publish_session`) so that whichever merges second swaps in
`publish_base.bases`, drops the merge-base guard for carried entries (their
base is not `HEAD`) and merges the two refusal messages. Expect a textual
conflict in `session_publish.py`, `coga/git` "Session publish" and
`tests/test_session_exit.py`. The publish-base fix also covers the known
limitation below.

## PR

```yaml
title: Merge stale-branch Coga state at session publish instead of refusing
author: claude
author_evidence: "Claude Opus 5.5 implemented 546a813c0 in the implement step."
head: 546a813c0c25e670e9b8a321e6819a16d723d2ea
base: 878b2919d3e761586913f7816d10126f396218b8
depth: deep
rationale: >-
  Changes publication semantics: the publisher now writes merged bytes to
  the remote and to working files, where it used to refuse. A wrong merge
  silently corrupts ticket state, so the merge rules deserve a careful read.
implementation: >-
  reconcile() replaces conflicts(). It refuses paths of tickets the tip
  retired. It merges diverged logs as theirs plus our tail. For other
  paths it three-way merges with HEAD as base, guarded by the merge-base
  commit, with ticket.md frontmatter merged per field. write_back() puts
  merges in the working files. A refusal on a merged or stale branch names
  it and gives exact commands, and `coga sync` then publishes and leaves.
deviations: >-
  The stale-branch sync publishes first and then switches through the
  existing --leave path, rather than switching first. The result is the
  same.
limitations: >-
  A text body merge refuses when both sides added identical lines and the
  local side appended more right after them, because git merge-file treats
  that as a conflict. So a hand edit to ticket.md on a ticket branch after
  its final step exit usually still refuses, as documented. The sibling
  publish-base PR fixes that case. Native Windows and macOS checks are
  deferred to release.
files:
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/session_publish.py: "reconcile/merge helpers, retired-ticket check, stale-branch refusal message, write_back."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/run.py: "Report merged paths."
  src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/README.md: "Describe the merge and retired rules."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Session publish and coga sync contract for merges, retired tickets and merged branches."
  tests/test_session_exit.py: "Cases 1-3, stale base, merged-branch sync, each with a refusing counterpart."
review:
  reviewer: none
  kind: none
  status: pending
  detail: "peer-review is the next workflow step."
checks:
  - command: .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 546a813c0c25e670e9b8a321e6819a16d723d2ea
    base: 878b2919d3e761586913f7816d10126f396218b8
    detail: "3192 passed, 27 skipped in 225s (Linux, Python 3.12.12)."
  - command: python -m pyflakes src/coga/resources/templates/coga/bootstrap/workflows/_scripts/git/session-exit/*.py tests/test_session_exit.py
    status: passed
    head: 546a813c0c25e670e9b8a321e6819a16d723d2ea
    base: 878b2919d3e761586913f7816d10126f396218b8
    detail: "No findings."
  - command: "revert session_publish.py and run.py to HEAD~1, then .venv/bin/python -m pytest -q tests/test_session_exit.py"
    status: passed
    detail: "The 9 new tests fail against the old publisher (44 others pass), so they exercise the change."
```
