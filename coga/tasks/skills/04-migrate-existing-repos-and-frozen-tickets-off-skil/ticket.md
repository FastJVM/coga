---
title: Migrate existing repos and frozen tickets off skills
status: active
owner: nicktoper
contexts:
- coga-dev/principles
- coga/workflows
- coga/edge-code
- coga/context-layout
- coga/tickets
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
step: 1 (design)
agent: claude
---

## Description

Ship a packaged, repeatable migration so any Coga repo can move from the
skills kernel to the contexts-only kernel (skills/03) with one command,
without an attended session.

### Why the scope changed (owner decision, 2026-12-11)

skills/03 merged (#1352) before this migration existed, so it broke every
repo still on `skills:`. On 2026-12-11 an attended session migrated all
local repos and checkouts by hand (admin, case-report, demo-hackathon,
fastCI, magicator, multiply, patents, solarmonero, tablet, thinkpick, and
the claude/ and codex/ checkouts). What remains is the reusable tool, for
repos outside that set and for anyone upgrading later.

### What the job must do

The hand migration did these steps; the job must reproduce them:

- **Ticket frontmatter and frozen workflows** (live and recurring tickets):
  `skills:` becomes `contexts:` with the mapping
  `code/{implement,peer-review,design,review-design,self-qa,address-pr-comments}`
  → `coga/steps/code/*`, `direct/body` → `coga/steps/direct/body`,
  `bootstrap/ticket` → `coga/tickets/authoring/interview`. Drop
  `code/open-pr`, `coga/blockers/remind`, `coga/skill-management`. Drop empty
  `skills: []`.
- **Repo-authored skills** under `coga/skills/<ref>/` move to the contexts
  root at the same ref. Third-party and Google bundles, `_template` (including
  ignored starters, which still trip "Unsupported directory"), and stale copies
  of packaged skills are removed. A customized copy of a packaged skill becomes
  a local override under the new ref and is reported.
- **Skill-backed step scripts** move to `coga/workflows/_scripts/<ref>/`
  (`SKILL.md` → `README.md`; `script_skill_library` → `script_library`).
- **Local workflows** that name step skills are rewritten; when a frozen
  ticket still names a retired step section (for example `## open-pr`), keep it
  in the local workflow.
- **Agent links**: `.claude/skills/coga`, `.codex/skills/coga` and
  `coga/.agent-skills/` are removed.
- **AGENTS.md** prose that points at `coga/skills/` is reported for a human
  edit, not rewritten.

### Design questions

- Packaging: a `bootstrap/migrate-*` one-time job beside its owner (see
  simplify/12 for once-per-repo runs), not core code.
- Idempotence, dry-run, and a report of every file changed.
- Ref collisions when a skill ref equals an existing context ref.
- Whether `coga validate` should name the job when it finds `coga/skills/` or
  `skills:` keys.
- Overlap with `migrate-in-flight-branch-tickets-after-step-script`.

### Done when

- Running the job on a fixture repo with ticket skills, frozen step skills,
  local skills, a customized packaged skill, skill-backed scripts, an ignored
  `_template` and agent links leaves `coga validate` clean and every active
  ticket launchable.
- A second run changes nothing.
- The error for `coga/skills/` and for `skills:` keys names the job.

### Series (owner decisions, 2026-12-03)

Coga stops managing skills. A composed skill is already identical to a
composed context (`compose.py` `_skill_layers` vs the context loop: whole
`SKILL.md` inline, only the layer title differs), and linked files are read
on demand because links never load content: that is the progressive
disclosure we want. Nothing in Coga needs a native agent skill. No installed
third-party skill in this repo (`google-agents-cli-*` x7, `clarity`,
`anthropic/skill-creator`, `competition-testing/hands-on-trial`) is attached
by any ticket or workflow. No recurring skill-update job replaces the
current one.

1. `skills/01-remove-the-skill-manager-and-the-skill-update-job`
2. `skills/02-delete-dead-and-google-bundled-skills-and-move-cog`
3. `skills/03-fold-skills-into-contexts-so-coga-composes-only-do`
4. `skills/04-migrate-existing-repos-and-frozen-tickets-off-skil`
   (03 merged first; repos were migrated by hand on 2026-12-11, and 04
   now ships the repeatable job).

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

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.
