---
title: Fold skills into contexts so Coga composes only docs
status: active
owner: nicktoper
contexts:
- coga-dev/principles
- coga-dev/microkernel
- coga/knowledge
- coga/prompt-composition
- coga/workflows
- coga/context-layout
- coga/skill-management
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    skills:
    - code/design
    assignee: agent
  - name: evaluate-design
    skills:
    - code/review-design
    assignee: other-agent
  - name: review-design
    skills: []
    assignee: owner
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
step: 1 (design)
agent: claude
---

## Description

Coga keeps one kind of composed knowledge: docs attached as contexts.
Remove the skill concept from the kernel.

### Shape to design (design step decides details)

- **Attachment**: ticket `skills:` and workflow step `skills:` go away.
  Ticket-level procedure docs attach via `contexts:`. Step procedure lives in
  the workflow: an inline `## <step>` section (already composed for a
  skill-less step), or a shared step doc the step names, so `code/implement`
  (used by 4 workflows) and `code/address-pr-comments` (5) keep one owner.
  The design picks: shared step docs, or fewer `code/*` workflows.
- **Progressive disclosure**: the composed layer must give the doc's path
  so the agent can resolve its relative links and open them on demand.
  Verify whether rendering shows it today; add it if not.
- **Step scripts**: `run:`, `enter:`, `exit:` stop resolving through skill
  directories. The seven `run.py` scripts (`git/ticket-enter`,
  `git/ticket-exit`, `git/recurring-enter`, `git/recurring-exit`,
  `git/push-and-open-pr`, `git/open-branch`, `code/merge-pr`) move beside the
  workflows (e.g. `workflows/_scripts/<ref>/run.py`), local-first like
  today.
- **Bundled step skills move into workflows**: `code/*`, `direct/body`,
  `coga/blockers/remind`. Dream's skills (`bootstrap/dream/*`,
  `retro/done-ticket`) move beside the Dream template; `bootstrap/ticket`
  into the `bootstrap/ticket` command ticket. Extract the ownership facts in
  `scan-protocol` (Repo identity, Rule A, Rule B) into a context, probably
  `coga/context-layout`.
- **Remove**: skill resolution (`resolve_skill_path`, missing-skill
  messages), `_skill_layers`, the `coga/.agent-skills/` view
  (`agent_skills.py`) and `init`'s `.claude/skills/coga` / `.codex/skills/coga`
  links, `bootstrap/skills/`, the `coga/skills/` layout entry, and
  `coga/skill-management`.
- `coga/knowledge`: fact vs procedure stays as an authoring convention for
  docs, not a mechanism.

### Out of scope

Migrating existing repos and frozen tickets: 04. 03 may keep a read-compat
shim (e.g. `skills:` read as contexts, old script refs resolved) only as
04 specifies.

### Done when

- No `skills` concept in `src/coga/` beyond what 04's compat requires.
- Every shipped workflow composes its step procedure without a skill ref.
- Suite green; `coga validate` clean on this repo after 04's migration.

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
   (lands with or right after 03; 03 must not break a repo before 04's
   migration exists).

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
