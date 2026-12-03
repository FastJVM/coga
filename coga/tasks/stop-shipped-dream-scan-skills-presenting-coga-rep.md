---
title: Stop shipped Dream scan skills presenting Coga repo paths as this repo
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

Filed by Dream recurring/dream 2026-W49 (run 20261130T173331Z), Phase 2 knowledge scan shard ks-17, finding F41 (class stale).

Two shipped skills cite paths that exist only in the Coga source checkout as facts about the reader's repo: src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/knowledge-scan/SKILL.md l.87-91 and contract-audit/SKILL.md l.54-56. The paths are coga/skills/clarity/ ("the live case") and "In this repo the excluded trees are the google-agents-cli-* packs". Client repos have neither tree. Rewrite these as generic examples (an install-url skill with .coga-source.json and no github-repo key; a GitHub-managed pack), or qualify them as "in the Coga source repo". This is the same defect class that stop-the-shipped-bootstrap-import-skill-presenting fixed for bootstrap/import (PR #1297). That ticket's notes recorded these two passages as an out-of-scope follow-up for the next Dream run.

Overlap: open PR https://github.com/FastJVM/coga/pull/1302 and the unpushed branch of fix-stale-doc-references-left-by-the-plain-git-mig both edit knowledge-scan/SKILL.md, and neither carries this fix. Apply after they land.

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

branch: coga/stop-shipped-dream-scan-skills-presenting-coga-r
base: main
remote: origin


The blackboard is a notepad to be written to often as the human and agent works through a task.
## Implementation notes

- Overlap check (2026-12-02): PR #1302 merged and is in base. The
  `fix-stale-doc-references-left-by-the-plain-git-mig` branch is unlanded
  (ticket blocked), but its knowledge-scan hunk is at l.146-155 (Phase 4 `source: done`
  wording), disjoint from this edit at l.84-96. Implementation proceeded on
  that basis. Peer review held advancement under the ticket's landing order.
- Chose the generic-example rewrite over "in the Coga source repo"
  qualification: shipped skills should not carry source-repo anecdotes.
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
  4897824f-6d15-4d1b-8ab7-bec48ce4bc16.
head: 5506775bffd8d9c1856f29937d7733facfa6a1bf
base: aeaa7d91f6ad564a756eb93df35c041d30b3b419
depth: deep
rationale: >-
  The rewrite removes the source-checkout examples. The wording still needs
  to make a URL-installed skill's inclusion conditional on its frontmatter,
  and the ticket's landing-order requirement is outstanding.
implementation: >-
  knowledge-scan and contract-audit no longer name coga/skills/clarity/ or the
  google-agents-cli-* packs as this repo's trees. They describe an install-url
  skill (.coga-source.json source_type url, no github-repo key) and a
  GitHub-managed vendor documentation pack generically.
deviations: >-
  Implementation applied the rewrite before the prerequisite ticket
  fix-stale-doc-references-left-by-the-plain-git-mig landed because its hunk
  is disjoint. During review PR #1302 was confirmed merged and in the reviewed
  base. The prerequisite ticket remained blocked and its branch was absent
  from origin. Review held advancement to honor the requested order.
limitations: >-
  recurring/skill-update/ticket.md still names clarity as a historical
  anecdote, which is out of scope. Native Windows/macOS verification is
  deferred to release. Python 3.11 is installed without pytest here, so the
  peer-review suite used the project environment's Python 3.12.12.
files:
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/contract-audit/SKILL.md: >-
    Replace clarity and google-agents-cli-* examples with generic ones.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/knowledge-scan/SKILL.md: >-
    Replace clarity and google-agents-cli-* examples with generic ones.
review:
  reviewer: codex
  kind: independent
  status: failed
  head: 5506775bffd8d9c1856f29937d7733facfa6a1bf
  base: aeaa7d91f6ad564a756eb93df35c041d30b3b419
  detail: >-
    Codex reviewed the full recorded-base diff in launch
    3e55c2b7-b5bb-41b4-976e-989815ac1cf3, separate from the Claude
    implementation session. Checked Dream's Phase 2 and 3 entry points, the
    scan membership rule, and the install-url implementation. Both skills
    present the absence of github-repo as a property of URL installation.
    install_url_skill preserves the upstream SKILL.md, so a URL install can
    carry metadata.github-repo and must still be excluded under the existing
    rule. Describe a URL-installed skill without the marker as the example
    and make local adaptations optional. Hold the correction and final review
    until the prerequisite lands or the owner changes the landing order.
checks:
  - command: python -m pytest -q -p no:cacheprovider
    status: passed
    head: 5506775bffd8d9c1856f29937d7733facfa6a1bf
    base: aeaa7d91f6ad564a756eb93df35c041d30b3b419
    detail: "Linux, Python 3.12: 3303 passed, 29 skipped in 202s."
  - command: git diff --check aeaa7d91f6ad564a756eb93df35c041d30b3b419...HEAD
    status: passed
    head: 5506775bffd8d9c1856f29937d7733facfa6a1bf
    base: aeaa7d91f6ad564a756eb93df35c041d30b3b419
    detail: "Codex peer review found no whitespace errors in the recorded-base diff."
  - command: >-
      TERM=dumb PYTHONPATH="$PWD/src" .venv/bin/python -m pytest -q -p
      no:cacheprovider --basetemp "$review_tmp/pytest"
    status: passed
    head: 5506775bffd8d9c1856f29937d7733facfa6a1bf
    base: aeaa7d91f6ad564a756eb93df35c041d30b3b419
    detail: >-
      Codex peer review on Pop!_OS 24.04 LTS (Linux), Python 3.12.12.
      3303 passed, 29 skipped, 0 failed in 223.82s. The review_tmp directory
      was allocated with mktemp -d /tmp/cgr.XXXXXX and cleaned after the run.
```

---

## Blockers

- [x] [2026-12-02 12:05] [agent:codex] id=20261202T120538 Land `fix-stale-doc-references-left-by-the-plain-git-mig` first, or explicitly waive the landing order so peer review can correct both URL-install examples and verify the resulting head.
  resolved: [2026-12-03 12:24] [human:nicktoper] Owner waived the landing order on 2026-12-02 (recorded in the ticket Description); proceed with peer review on the current head.
