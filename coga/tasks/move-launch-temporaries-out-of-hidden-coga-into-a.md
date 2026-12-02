---
title: Move launch temporaries out of hidden .coga into a configurable work dir
status: draft
owner: nicktoper
contexts:
- coga-dev/principles
- coga/launch
- coga/configuration
workflow:
  name: code/design-then-implement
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
step: 1 (design)
---

## Description

Design principle (owner, restated 2026-12-01): **Coga is stateless. State
lives in Git only, and is surfaced.** Anything that must outlive a launch is
a tracked, human-readable file under the Coga root (ticket body, blackboard,
directory-form attachments, `coga/log.md`). Nothing durable goes in a hidden,
untracked or out-of-repo store. `coga-dev/patterns` already says this ("No
hidden state"), but `v1/no-weird-state-in-personal-dir` (shipped in
`ee01e9211`) contradicted it: it added `COGA_DATA_DIR` /
`COGA_TASK_DATA_DIR` under the hidden `<coga root>/.coga/data/`, and the base
prompt tells every agent to keep "durable unversioned state (keys, run
records, traces, evidence, caches)" there. Agents obeyed: the only contents
today are agent-invented `rebase-saved/` copies and an orient
`cleanup-backup-*` tarball, invisible to the owner. No Coga code or skill
reads or writes anything in it; `ensure_task_data_dir` only creates empty
dirs and `.coga-owner` records.

Launch temporaries also sit in a hidden directory
(`<coga root>/.coga/tmp/<token>`). Move them out to a configurable,
non-hidden work dir.

### Requirements

- **Remove the durable data area entirely.** Delete `COGA_DATA_DIR`,
  `COGA_TASK_DATA_DIR`, `ensure_task_data_dir`, the `data/` owner records and
  the `stale-state` / data-size reporting in `coga validate`, plus their
  entries in `TASK_ENV_KEYS`, launch, `launch_script`, `commands/ticket.py`,
  `recurring_clone` and tests. Do not replace it with another durable
  untracked store.
- **Only disposable scratch lives outside Git.** `TMPDIR`/`TMP`/`TEMP` point at
  a per-launch directory that is fully removed when the launch ends,
  including on failure.
- **Configurable work dir.** A new `[launch]` key (name settled in design, e.g.
  `work_dir`) sets the root. Default: the system temp dir. It is a machine
  property, so it is normally set in `coga.local.toml`.
- **Per-checkout directory keyed by path hash.** Layout
  `<work_dir>/coga-<repo-name>-<hash8>/<token>/`, hash over the resolved
  checkout path (unique, so linked worktrees never share or purge each
  other's tmp). The readable repo-name prefix keeps it legible; a small
  record inside names the full repo path so `coga validate` and the sweep can
  attribute it. No hidden directories.
- **Cleanup must actually work.** End-of-launch purge and the orphan sweep
  must remove read-only trees (pytest's `test_installed_wheel_init_and_0`
  leaves read-only files/dirs; today the purge fails with `Errno 13` and
  leftovers accumulate). Coordinate with
  `sweep-orphan-tmp-trees-that-contain-read-only-dire` rather than
  duplicating it.
- **Simplify `COGA_SYSTEM_TMPDIR`** where the default makes it redundant;
  Coga's own locks, prompt files and sentinels must still resolve to the
  system temp regardless of `work_dir`.
- **Existing `.coga/data/` and `.coga/tmp/`:** never deleted automatically.
  `coga validate` reports leftovers once so the owner can delete them.
- **State the principle where agents and devs read it, in the same PR:**
  - Base prompt `src/coga/resources/prompt.md`: replace "Unversioned state"
    with: durable state goes in the ticket (body, blackboard, attachments)
    and Git; `$TMPDIR` is disposable scratch only; no hidden or untracked
    durable stores; Git itself (reflog, branches) is the backup for rebases
    and cleanups. Keep the owner-grant rule for writes outside the repo.
  - `coga-dev/principles`: add "stateless; state in Git only, surfaced" as an
    explicit principle (it is currently only a rule of thumb in
    `coga-dev/patterns`).
  - Bundled contexts `coga/launch`, `coga/script-tickets`, `coga/init`,
    `coga/prompt-composition`, `coga/sandboxes`, `coga/configuration` (new
    key), `coga/architecture` if it mentions the data dir; plus
    `coga-dev/codebase`, `coga-dev/packaging`, `AGENTS.md` and the managed
    `.gitignore` comments.
  - Amend the "Location"/data-area design decisions in
    `v1/no-weird-state-in-personal-dir` so no later launch restores them.

Done means: with no config, a launched agent and a `ticket.py` phase see
`TMPDIR` under `<system tmp>/coga-<repo>-<hash8>/<token>/`, it is fully
removed at exit even with read-only files in it, setting the key moves it,
no `COGA_DATA_DIR`/`COGA_TASK_DATA_DIR` exists, nothing new is created in a
hidden directory, and the base prompt, principles and contexts state the
rule. Tests cover it.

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

The blackboard is a notepad to be written to often as the human and agent works through a task.
