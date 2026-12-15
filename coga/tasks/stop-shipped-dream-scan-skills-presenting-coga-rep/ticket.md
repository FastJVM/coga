---
title: Stop shipped Dream scan skills presenting Coga repo paths as this repo
status: done
owner: nicktoper
created: 2026-11-30 09:56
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
agent: claude
---

## Description

Filed by Dream recurring/dream 2026-W49 (run 20261130T173331Z), Phase 2 knowledge scan shard ks-17, finding F41 (class stale).

Two shipped skills cite paths that exist only in the Coga source checkout as facts about the reader's repo: src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/knowledge-scan/SKILL.md l.87-91 and contract-audit/SKILL.md l.54-56. The paths are coga/skills/clarity/ ("the live case") and "In this repo the excluded trees are the google-agents-cli-* packs". Client repos have neither tree. Rewrite these as generic examples (an install-url skill with .coga-source.json and no github-repo key; a GitHub-managed pack), or qualify them as "in the Coga source repo". This is the same defect class that stop-the-shipped-bootstrap-import-skill-presenting fixed for bootstrap/import (PR #1297). That ticket's notes recorded these two passages as an out-of-scope follow-up for the next Dream run.

PR #1302 landed first. The owner waived the landing order for `fix-stale-doc-references-left-by-the-plain-git-mig` on 2026-12-02. Its separate edit to the Phase 4 passage remains on its own ticket.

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

pr: https://github.com/FastJVM/coga/pull/1315
branch: coga/stop-shipped-dream-scan-skills-presenting-coga-r
base: main
remote: origin
reviewed: 3a08f0aaf6c7432aa986417f4e3b653f903ad62a


The blackboard is a notepad to be written to often as the human and agent works through a task.
## Implementation notes

- PR #1302 is in the base. The owner waived the landing order for
  `fix-stale-doc-references-left-by-the-plain-git-mig`, which is blocked on
  publication of its own base. Its Phase 4 `source: done` hunk is separate
  from the scan membership examples.
- Chose the generic-example rewrite over "in the Coga source repo"
  qualification: shipped skills should not carry source-repo anecdotes.
- Peer review traced `install_url_skill` through staging and confirmed it
  copies the original `SKILL.md` back into place. The review correction makes
  both examples conditional on `metadata.github-repo` and describes
  `local_adaptation_notes` as a place to document any local changes.
- Out of scope, left as is: `recurring/skill-update/ticket.md` l.92 mentions
  `clarity` as a historical anecdote ("as happened to `clarity`"). This is
  the same class but milder, so a future Dream run can file it if wanted.
  `docs/contexts/coga-dev/current-direction` cites `google-agents-cli-*`, which is
  correct there because coga-dev contexts describe this repo.

## PR

```yaml
title: Stop shipped Dream scan skills presenting Coga repo paths as this repo
author: claude
author_evidence: >-
  Implement session ran as Claude (claude-opus-5-5) under coga launch
  4897824f-6d15-4d1b-8ab7-bec48ce4bc16. Codex wrote the follow-up wording
  correction during peer review.
head: 3a08f0aaf6c7432aa986417f4e3b653f903ad62a
base: 82fafe071b1b7ab179e6663a697898d900ce7a95
depth: skim
rationale: >-
  The two packaged skill passages now give examples that apply in adopting
  repos. Review verified the examples against the installer and the existing
  scan rule. The owner waived the landing order for a separate Phase 4 edit.
implementation: >-
  Knowledge scan and contract audit illustrate their membership rule with a
  URL-installed skill whose frontmatter lacks metadata.github-repo and a
  GitHub-managed vendor documentation pack. They describe local adaptation
  notes as optional content in the URL provenance record.
deviations: >-
  PR #1302 is in the reviewed base. The owner explicitly waived the landing
  order for fix-stale-doc-references-left-by-the-plain-git-mig. Its Phase 4
  hunk is separate and its ticket remains blocked on publication of its base.
limitations: >-
  The suite used Python 3.12.12 because the installed Python 3.11 lacks pytest.
  Native Windows and macOS verification is deferred to release.
files:
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/contract-audit/SKILL.md: >-
    Explain inclusion of a URL skill without the GitHub marker and give a
    generic example of an excluded documentation pack.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/knowledge-scan/SKILL.md: >-
    Explain how Dream keeps a URL skill without the GitHub marker in the
    corpus and excludes GitHub-managed documentation packs.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 3a08f0aaf6c7432aa986417f4e3b653f903ad62a
  base: 82fafe071b1b7ab179e6663a697898d900ce7a95
  detail: >-
    Codex reviewed Claude's implementation separately. In resumed launch
    a9334234-1f5c-4fc3-87af-06cb6446dc3d, Codex wrote and rechecked the final
    wording correction, then reviewed the full rebased diff. Checked Dream's
    Phase 2 and 3 entry points and their scan membership rule. A local probe
    with a stubbed gh runner and downloader exercised install_url_skill with
    and without metadata.github-repo. Both installs preserved the original
    SKILL.md and the URL provenance, and gh_skill_repo classified each by its
    frontmatter. The corrected examples match those results. No unresolved
    review findings.
checks:
  - command: git diff --check 82fafe071b1b7ab179e6663a697898d900ce7a95...HEAD
    status: passed
    head: 3a08f0aaf6c7432aa986417f4e3b653f903ad62a
    base: 82fafe071b1b7ab179e6663a697898d900ce7a95
    detail: "The diff contains the two packaged skill files and has no whitespace errors."
  - command: >-
      TMPDIR="$review_tmp" TERM=dumb PYTHONPATH="$PWD/src" .venv/bin/python
      -m pytest -q -p no:cacheprovider
    status: passed
    head: 3a08f0aaf6c7432aa986417f4e3b653f903ad62a
    base: 82fafe071b1b7ab179e6663a697898d900ce7a95
    detail: >-
      Codex peer review on Pop!_OS 24.04 LTS (Linux), Python 3.12.12.
      3303 passed, 29 skipped, 0 failed in 202.22s. The review_tmp directory
      was created under /tmp with tempfile.TemporaryDirectory and cleaned
      after the run.
  - command: coga validate --json --task stop-shipped-dream-scan-skills-presenting-coga-rep
    status: passed
    head: 3a08f0aaf6c7432aa986417f4e3b653f903ad62a
    base: 82fafe071b1b7ab179e6663a697898d900ce7a95
    detail: "One valid ticket and zero issues."
```

## Blockers

- [x] [2026-12-02 12:05] [agent:codex] id=20261202T120538 Land `fix-stale-doc-references-left-by-the-plain-git-mig` first, or explicitly waive the landing order so peer review can correct both URL-install examples and verify the resulting head.
  resolved: [2026-12-02 12:41] [human:nicktoper] The owner explicitly waived the landing order. The prerequisite remains blocked on publication of its base, and its Phase 4 hunk is separate. Continue peer review and correct both URL-install examples on this ticket branch.
