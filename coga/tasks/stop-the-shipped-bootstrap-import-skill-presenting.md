---
title: Stop the shipped bootstrap-import skill presenting Coga's own skills as the
  user's repo
status: in_progress
owner: nicktoper
workflow:
  name: code/with-review
  steps:
  - name: open-branch
    skills: []
    assignee: agent
    requires: branch
    run: git/open-branch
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
step: 5 (review)
agent: claude
---

## Description

Filed by Dream recurring/dream, period 2026-W48 (run 20261125T175534Z), Phase 6 disposition of Phase 2/3 findings.

G40 (ks-16): src/coga/resources/templates/coga/bootstrap/skills/bootstrap/import/SKILL.md l.104/133/151-156/167 is a shipped skill. Its examples present the Coga source repo's own installed skills as 'this repo': coga/skills/clarity, the google-agents-cli-* packs, and marketing/write-post. An adopting repo has none of them, so the guidance reads as fact about the user's checkout. Rewrite them as generic examples (an install-url skill, a github-managed pack, a repo-authored skill), or move the Coga-specific notes to a coga-dev topic. Acceptance: the shipped skill names no Coga-repo-only path as the reader's repo, and tests/test_packaging.py passes.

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
## Dev

pr: https://github.com/FastJVM/coga/pull/1297
branch: coga/stop-the-shipped-bootstrap-import-skill-presenti-355269
base: main
remote: origin
reviewed: 055aa97fefd86b30d050730ae5bdcb57eec0b2b0


## Implement notes

- Rewrote five passages of the shipped `bootstrap/import` SKILL.md (old
  l.104/133/151-152/156/167) that cited Coga-repo-only paths as "this repo":
  gh-managed pack -> generic "pack installed from a GitHub repository";
  `coga/skills/clarity/.coga-source.json` worked example -> inline generic
  `include` allowlist; flat-import examples -> `name: example-skill`;
  `marketing/write-post` -> `coga/skills/<team>/<task>/`. Remaining "this repo"
  uses (l.34, 82, 180, 186, 205) mean the reader's repo and stay.
- Follow-up (out of scope, same defect class): shipped Dream scan skills
  `bootstrap/dream/scan/contract-audit/SKILL.md` l.54-56 and
  `bootstrap/dream/scan/knowledge-scan/SKILL.md` l.87-91 also cite
  `coga/skills/clarity/` and `google-agents-cli-*` as live cases. Not filed as
  a ticket from this session; a reviewer or next Dream run should pick it up.

## Review handoff

- After fetching origin, the recorded parent branch was present locally at
  `bd519862fec64ab25afc87e8e03efd9d7cd8098b` and had no remote ref. The
  checkout also contains pre-existing edits to other tickets. The stacked
  PR requires its parent on origin and a checkout free of unrelated edits.
- The symlink failure reproduced on an export of the recorded base at
  `bd519862fec64ab25afc87e8e03efd9d7cd8098b`. On Pop!_OS 24.04 LTS with
  Python 3.11.15, `"$review_root/venv/bin/python" -m pytest -q tests/test_config.py::test_layout_context_artifact_symlink_rejected`
  from that export with `TERM=dumb`, `PYTHONPATH="$PWD/src"`, and
  `TMPDIR="$review_root/pytest"` produced 1 failure in 0.51s. The only
  changed file in the reviewed diff is the packaged import skill.

## PR

```yaml
title: Use generic examples in the shipped bootstrap/import skill
author: claude
author_evidence: >-
  The implementation session ran on Claude Opus 5.5 and authored commit
  055aa97fe.
head: 055aa97fefd86b30d050730ae5bdcb57eec0b2b0
base: bd519862fec64ab25afc87e8e03efd9d7cd8098b
depth: deep
rationale: >-
  The diff changes one shipped skill. Packaging and the Python 3.12 full
  suite passed. The Python 3.11 full suite reported a config symlink failure
  that also reproduces on the recorded base.
implementation: >-
  Uses generic examples for a URL import with a pruning allowlist, a
  GitHub-managed pack, and a repo-authored skill.
deviations: >-
  The stacked review uses the recorded parent branch
  coga/restore-coga-init-contracts-and-a-delete-topic-t-e6d46b.
limitations: >-
  Native Windows and macOS verification is deferred to release. The implement
  notes identify similar examples in the Dream scan skills.
files:
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/import/SKILL.md: >-
    Uses examples that apply to adopting repositories.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 055aa97fefd86b30d050730ae5bdcb57eec0b2b0
  base: bd519862fec64ab25afc87e8e03efd9d7cd8098b
  detail: >-
    Codex reviewed the full committed diff in a separate session from the
    Claude implementation. Verified the generic examples against the skill
    management contract, installer, and authoring workflow. Approved the
    existing head after reproducing the Python 3.11 failure on the base.
checks:
  - command: '"$review_root/venv/bin/python" -m pytest tests/test_packaging.py -q'
    status: passed
    head: 055aa97fefd86b30d050730ae5bdcb57eec0b2b0
    base: bd519862fec64ab25afc87e8e03efd9d7cd8098b
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.11.15. 43 passed in 15.05s. Ran in a
      disposable virtual environment with TERM=dumb, PYTHONPATH="$PWD/src",
      and TMPDIR="$review_root/pytest".
  - command: '"$review_root/venv/bin/python" -m pytest -q'
    status: failed
    head: 055aa97fefd86b30d050730ae5bdcb57eec0b2b0
    base: bd519862fec64ab25afc87e8e03efd9d7cd8098b
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.11.15. 3259 passed, 30 skipped, and
      test_layout_context_artifact_symlink_rejected failed in a 206.76s run.
      Ran with TERM=dumb, PYTHONPATH="$PWD/src", and TMPDIR="$review_root/pytest".
      The same failure reproduced on the recorded base.
  - command: .venv/bin/python -m pytest -q
    status: passed
    head: 055aa97fefd86b30d050730ae5bdcb57eec0b2b0
    base: bd519862fec64ab25afc87e8e03efd9d7cd8098b
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.12.12. 3260 passed and 30 skipped in 172.94s.
      Ran with TERM=dumb, PYTHONPATH="$PWD/src", and TMPDIR="$review_root".
  - command: git diff --check bd519862fec64ab25afc87e8e03efd9d7cd8098b...HEAD
    status: passed
    head: 055aa97fefd86b30d050730ae5bdcb57eec0b2b0
    base: bd519862fec64ab25afc87e8e03efd9d7cd8098b
    detail: "The committed diff passed Git's whitespace check."
```
