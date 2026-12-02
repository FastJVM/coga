---
title: Record the Python 3.11 artifact symlink test failure as a known suite failure
  and fix it
status: active
owner: nicktoper
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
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
step: 2 (peer-review)
agent: claude
---

## Description

Filed by Dream recurring/dream 2026-W49 (run 20261130T173331Z), Phase 2 knowledge scan shard ks-17, finding F44 (class gap). Owner search found no open ticket.

tests/test_config.py::test_layout_context_artifact_symlink_rejected fails on Python 3.11.15 (Linux) on main-based bases and passes on 3.12. At least five in-flight tickets reproduced it on their recorded base to prove it unrelated, per their ## PR check receipts: stop-the-shipped-bootstrap-import-skill-presenting, decide-whether-coga-retire-runs-retro-on-canceled, report-an-unknown-or-directory-workflow-name-witho, correct-three-stale-doc-claims-that-pr-1279-also-e, and restore-coga-init-contracts-and-a-delete-topic-tha.

docs/contexts/coga-dev/testing/SKILL.md has a "Known suite failures" section ("rule these out before blaming the change under test") that does not list it. The Python 3.11 floor rule needs a green 3.11 run per release, so this also blocks release tagging. It is probably the interpreter-dependent symlink difference that the Symlink-loop rejection rule describes. Add a Known suite failures entry now. Then fix the test or the config check so it passes on 3.11.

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

branch: coga/record-the-python-3-11-artifact-symlink-test-fai
base: main
remote: origin


## Implement handoff

- Root cause: on Python 3.11, `Path.rglob("SKILL.md")` (literal final
  segment, `_PreciseSelector`) filters with `exists()`, which follows links,
  so a dangling `SKILL.md` symlink is never yielded and `load_config`
  admission (`src/coga/config.py`, the loop after `cfg` is built) never
  checked it. 3.12+ lists it. Real product gap on 3.11, not a test bug.
- Fix: new `coga.config._context_artifact_candidates` uses
  `os.walk(followlinks=False)`. Verified no interpreter (3.11/3.12/3.14)
  follows symlinked dirs in `rglob`, so enumeration is otherwise unchanged.
  A directory named `SKILL.md` is still listed and rejected as non-regular.
- Docs: `docs/contexts/coga-dev/testing/SKILL.md` gains a convention bullet
  (use `os.walk` for rejection enumeration) and a Known suite failures entry
  for bases before this fix.
- Not changed: `agent_skills.py:73` and `skill_manager.py:656` also
  `rglob("SKILL.md")`, but for discovery; dropping a dangling link there is
  harmless, so left alone.
- Rebase: `ticket-enter/run.py rebase` refused because another task's file
  (`coga/tasks/recurring/blocker-reminders/ticket.md`) was dirty; it had
  already moved this ticket and `coga/log.md` aside, and I restored them
  from `$COGA_TASK_DATA_DIR/rebase-saved/tmphqe31qyu`. No rebase needed:
  `git fetch` showed origin/main at the commit HEAD already sits on.

## PR

```yaml
title: List dangling SKILL.md links in context admission on Python 3.11
author: claude
author_evidence: Implement session ran on Claude Opus 5.5 under coga launch.
head: 465977024f8109643e3d99b73aa767a1b7903e02
base: 5c8a1231ecd2798e9230bb843b67e28cf030d69b
depth: skim
rationale: >-
  One enumeration helper in config admission plus docs; the existing
  regression test now passes on 3.11, and the full suite is green on 3.11
  and 3.12. Read the description for why os.walk matches rglob otherwise.
implementation: >-
  Replace contexts_dir.rglob("SKILL.md") in load_config with
  _context_artifact_candidates, an os.walk(followlinks=False) listing that
  includes dangling symlinks on every interpreter.
deviations: >-
  None. The ticket asked for a Known suite failures entry and a fix; both
  land, so the entry is scoped to bases that predate the fix.
limitations: >-
  Native Windows and macOS verification deferred to release. Other
  rglob("SKILL.md") discovery call sites are intentionally unchanged.
files:
  src/coga/config.py: Enumerate context artifacts with os.walk so 3.11 sees dangling SKILL.md links.
  docs/contexts/coga-dev/testing/SKILL.md: Add the os.walk convention and the Known suite failures entry.
review:
  reviewer: none
  kind: none
  status: not-run
  detail: Peer review is the next workflow step.
checks:
  - command: python -m pytest -q -p no:cacheprovider  # Python 3.12.12, .venv
    status: passed
    head: 465977024f8109643e3d99b73aa767a1b7903e02
    base: 5c8a1231ecd2798e9230bb843b67e28cf030d69b
    detail: 3303 passed, 29 skipped in 211s.
  - command: python -m pytest -q -p no:cacheprovider  # Python 3.11.15, uv venv
    status: passed
    head: 465977024f8109643e3d99b73aa767a1b7903e02
    base: 5c8a1231ecd2798e9230bb843b67e28cf030d69b
    detail: >-
      3303 passed, 29 skipped in 208s. Before the fix,
      test_layout_context_artifact_symlink_rejected failed here with
      DID NOT RAISE ConfigError.
  - command: coga validate --json
    status: passed
    head: 465977024f8109643e3d99b73aa767a1b7903e02
    base: 5c8a1231ecd2798e9230bb843b67e28cf030d69b
    detail: No errors; only pre-existing warnings on unrelated tickets.
```
