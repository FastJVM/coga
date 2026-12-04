---
title: 7 Prepare recurring checkout and dedupe --all by repo identity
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
step: 1 (implement)
agent: claude
---

## Description

Make `coga recurring` and `coga recurring launch` bring the checkout to the remote base before anything is created, and make `coga recurring --all <path>` sweep each repository once even when several checkouts of it are found. Owner decisions 2026-12-04: one host, no worktree per sweep, pulling the base is enough. Done when the acceptance criteria below hold with tests, the suite passes and `coga validate` is clean.

### Acceptance criteria

- [ ] `coga recurring` and `coga recurring launch <name>` start by bringing
      the checkout to the remote base: on the base branch (same rule as
      `recurring_checkout.require_base_branch`), `git fetch <remote> <base>`,
      then fast-forward to `<remote>/<base>` **carrying the exempt dirt
      across**: a plain `git merge --ff-only` refuses whenever an incoming
      commit touches a locally modified `coga/log.md` (nearly every
      "ticket state" commit does). Reuse `coga_edge.ticket_git`'s carry
      helpers (`save_carried_files` / `clear_carried_changes` /
      `restore_carried_files`, which re-append pending log lines), as
      `fast_forward_base` does. Detached HEAD, a non-base
      branch, a base ahead of or diverged from the remote, or a failed
      fast-forward refuses with exit 2 before anything is created, as the
      current preflight does. Uncommitted changes under `coga/` refuse,
      **except** `coga/log.md` (ordinary commands append to it constantly;
      pending lines are carried by the next publish) and recurring template
      state files (`coga/recurring/<name>/ticket.md` blackboard regions the
      sweep itself writes). Only modifications to tracked files count;
      untracked files (new drafts from `coga create`) never refuse. The
      rule exists so a sweep never fast-forwards over, or publishes
      alongside, someone's uncommitted ticket edit. Other dirt does not
      refuse. A daily sweep on a
      checkout whose only dirt is `coga/log.md` must run (tested). The explicit fetch refspec in
      `recurring_checkout.fetch_and_compare` and its non-Git behavior are
      kept. No remote: branch check only. After a fast-forward that moved
      HEAD, configuration and the owner gate are re-read before scanning.
- [ ] `coga recurring --all <path>` computes a repo identity per discovered
      checkout and sweeps each identity at most once per invocation. The
      identity is the normalized URL of the base remote (relative local
      remotes resolved against the checkout); with no remote, the resolved
      Git common dir; for a non-Git workspace, its resolved path. A checkout
      whose preflight refuses is skipped with its reason and the next
      checkout of the same identity is tried; only a preflight refusal falls
      through. An identity with no usable checkout is reported as failed.
      The summary counts identities, not checkouts.
- [ ] Tests: refusal cases (detached, non-base, ahead, diverged, failed
      fast-forward, modified tracked `coga/` ticket), the `coga/log.md`-only
      dirt case **where the incoming commit also modifies `coga/log.md`**,
      an untracked draft that does not refuse,
      config re-read after a moving fast-forward, and `--all` dedupe with a
      dirty first clone plus two linked worktrees of one repo.
      `uv run pytest` passes and `coga validate` is clean.
- [ ] `--all` checks run once, in the parent: the parent loads config,
      runs `prepare_checkout`, then re-reads config and the owner gate if
      HEAD moved, and only then spawns `_run_repo_recurring`; the child
      skips its own prepare step (flag or env), keeping only its owner
      check as defense. A child refusal counts as that identity's failure
      and does not fall through. Only identities with no usable checkout
      send the Slack alert; skipped checkouts are printed, not alerted.
- [ ] Repo identity normalization handles `https://`, `ssh://` and
      scp-style `git@host:owner/repo` the same way (tested).
- [ ] Docs and messages: `coga/recurring` "Checkout policy", `coga/git`
      "Recurring step scripts" (today "local base equal or behind"),
      `coga-dev/internals/recurring-admission` (`--all`), the
      `recurring_checkout` module docstring ("neither ever moves a
      branch") and `sweep_preflight`'s refusal text ("fresh checkout or
      worktree") describe the new behavior: pull the base in place.

### Proposed shape

1. **Checkout and `--all`.** `recurring_checkout.sweep_preflight` gains the
   fast-forward and becomes `prepare_checkout(cwd) -> str | None`.
   `run_recurring_all_repos` groups `discover_coga_repos` results by
   `repo_identity(path)`: normalized URL of the base remote
   (`git remote get-url <remote>`, strip `.git`, scheme and credentials,
   lowercase host); no remote → resolved `git rev-parse --git-common-dir`
   (also dedupes linked worktrees). It runs `prepare_checkout` in the parent
   process per candidate and runs `_run_repo_recurring` for the first that
   passes. The in-memory `set` lives in that function only.

## Context

### Notes

- Sibling of `simplify/1-simplify-recurring-around-copied-run-tickets`;
  independent of it: it builds on whatever ledger is current (today's
  `coga/log.md` ledger or simplify/1's template blackboard) and touches
  neither. If simplify/6 has landed, `_run_repo_recurring` no longer passes
  `clone_only`; rebase onto whichever of 1/6 merged first. Owner decisions 2026-12-04: one host (the configured
  recurring owner, `recurring_owner_refusal`, unchanged); no worktree per
  sweep; a base ahead of its remote still refuses and `--all` falls through
  to the next checkout of the same repo; identity is the normalized remote
  URL, no committed repo UUID.
- The `coga/log.md` exemption matters: the log is routinely dirty in normal
  use and the owner called the resulting refusals "tons of micro issues".
- Code map: `recurring_checkout.sweep_preflight`,
  `recurring_checkout.require_base_branch`,
  `recurring_checkout.fetch_and_compare` (keep its explicit refspec and
  non-Git behavior); `recurring_runner._refuse_unpublishable_checkout`,
  `recurring_runner.run_recurring_all_repos` (loops every
  `discover_coga_repos` result with no dedupe; each runs
  `_run_repo_recurring`).
- Carry helpers live in `coga_edge.ticket_git` today; `simplify/2`
  (blocked) may move them, so import from wherever they are at
  implementation time.
- Cited, not attached (being edited): `coga/recurring` at
  `src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md`
  and `docs/contexts/coga-dev/internals/recurring-admission/SKILL.md`.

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
