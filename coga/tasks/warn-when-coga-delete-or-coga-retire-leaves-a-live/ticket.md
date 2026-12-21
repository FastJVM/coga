---
title: Warn when coga delete or coga retire leaves a live link to the deleted ticket
status: done
owner: nicktoper
created: 2026-11-12 02:27
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    contexts:
    - coga/steps/code/design
    assignee: agent
    checkout: control
  - name: evaluate-design
    contexts:
    - coga/steps/code/review-design
    assignee: other-agent
    checkout: control
  - name: review-design
    assignee: owner
    checkout: control
  - name: implement
    contexts:
    - coga/steps/code/implement
    assignee: agent
    requires: branch
    checkout: create-or-reuse
  - name: peer-review
    contexts:
    - coga/steps/code/peer-review
    assignee: other-agent
    checkout: reuse-required
  - name: open-pr
    assignee: agent
    requires: pr
    checkout: control
  - name: review
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
    checkout: reuse-required
agent: claude
---

## Description

Follow-up from `make-retro-check-inbound-doc-links-before-deleting`. That
ticket made Retro (`retro/done-ticket`) search tracked files for a source
task's path before deleting it, and repoint live-tree references
(`blob/<control-branch>/` URLs, relative Markdown links, bare paths) to a
commit permalink. Two delete paths still skip that check:

- **`coga retire` on a `done` ticket** deletes it deterministically, with no
  Retro run.
- **An ordinary human `coga delete <task>`** has the same gap.

Either one can break navigation on main. That already happened once: a README
link to the deleted `document-the-remedy-for-a-bloated-blackboard-sibli`
ticket broke and had to be fixed in PR #1214.

The design step must decide, with reasons:

1. **Where the check lives.** It can run inside the shared `run_delete_task`
   or only in the command-level callers (`commands/delete.delete` and the
   retire `ticket.py`'s `_delete_done_task`). Check the microkernel rule,
   because `run_delete_task` has more consumers than these two paths (see
   Context).
2. **Warn or refuse.** Choose between a warning or a refusal, and add an
   override flag if refusal is chosen.
3. **Whether `coga retire` repoints links itself.** It can rewrite the links
   to a permalink, or only warn and point the operator at the fix.

The design must also say how every other caller of `run_delete_task` is
treated: either unchanged or covered by the check (see the Code map in
Context). It must also say what the check does when Git is disabled or
unavailable.

Done means:

- `coga delete` and the done-ticket path of `coga retire` both detect tracked
  live-tree references to the task before deleting it, and warn or refuse as
  the approved design says.
- Tests cover a referenced and an unreferenced task on both paths. They also
  cover the false-positive cases the design decides on: an existing commit
  permalink, a longer slug that shares the prefix, a test-fixture path, and a
  short leaf collision.
- Unattended deletions do not become blocked. This covers recurring
  replacement, Dream/Retro deleting period tickets, and Retro's direct
  `coga delete`.
- The owning docs describe the new behavior in the same PR.

### Decisions (with reasons)

> Superseded in part at implement (2026-12-16): core runs no Git since #1279,
> so the owner chose a Git-free file walk. See the blackboard's
> "Implement-step revision".

1. **Where the check lives: a new shared core helper, called by the
   command-level callers. `run_delete_task` is unchanged.** The new module
   `src/coga/inbound_refs.py` has three real consumers: `commands/delete.delete`,
   the retire `ticket.py` `_delete_done_task`, and the `coga recurring promote`
   head. That passes the microkernel two-consumer bar. A retire `ticket.py`
   importing shared core infra is the sanctioned edge shape. Putting the scan
   inside `run_delete_task` would change recurring replacement, the
   `delete-task` recipe, and promote's library call all at once. Recurring
   replacement deletes and recreates the task at the same path, so the scan
   there would only produce noise.
2. **Warn, never refuse. No override flag.** A deterministic filter cannot
   reproduce Retro's per-hit judgment. Retro's direct `coga delete` and Dream's
   `coga delete recurring/<name>` both run unattended. A refusal would need an
   opt-out flag that every unattended caller passes, and the human path would
   be the only one left checked. Deletion is recoverable with `git restore`, and
   a broken link is cheap to fix once someone is told about it. The warning
   lists every live hit so the operator can repoint it.
3. **`coga retire` does not repoint links itself.** It warns and points to the
   fix, the same as `coga delete`. Repointing edits docs, and Retro sends that
   kind of edit through a reviewable PR. `coga retire` publishes only the task
   and the log (`git.publish` with `[ref.path, log_path(cfg)]`). Auto-repoint
   would need a new review path. It can be a follow-up ticket if the warning
   proves insufficient.
4. **Other callers of `run_delete_task`:**
   - Recurring replacement (`recurring.py`, the `replace_done` branch that
     calls `run_delete_task(cfg, existing)`) is **unchanged**. It recreates the
     task at the same path.
   - The `delete-task` recipe (`delete_task.run_delete_task_recipe`) is
     **unchanged**. It is a bare working-tree removal with a fixed
     argv/stdout/exit contract. Its one shipped automated user, Dream's
     cleanup-orphan-markers, works inside a reviewable PR.
   - `coga recurring promote` is **covered**. The task leaves its path
     permanently, so links to it break just as they do for a delete. The check
     runs in the command head (`commands/recurring.py` `promote`), not inside
     `recurring.promote_task`. The library call stays scan-free.
   - Period tasks (`ref.slug` starts with `recurring/`) are **skipped** by the
     helper itself. Every caller, including Dream's `coga delete
     recurring/<name>`, therefore gets no scan and no output for them. Their
     path is recreated every period, so a reference to it is not a broken
     link.
5. **When Git is disabled or unavailable, the check is skipped and the
   deletion proceeds.**
   - `cfg.git_enabled` false: skip silently. This is a deliberate opt-out, and
     it matches retire's `_cleanup_checkout`.
   - No work tree (`git.toplevel` returns `None`), `git` missing, or
     `git grep` fails (`GitError`): print one stderr line,
     `<prefix>: reference check skipped (<reason>)`, then continue. The check
     is advisory and must never stop a delete.

### Acceptance criteria

- [ ] `src/coga/inbound_refs.py` exports `find_live_references(cfg, ref)`. It
      returns a result holding either a list of hits (`path`, `line_no`,
      `line_text`) or a `skipped` reason. It never raises on Git failure, and
      it never mutates anything.
- [ ] `coga delete <task>` scans before calling `run_delete_task`. When there
      are live hits, it prints a yellow warning to stderr after the
      `deleted ...` line. The warning gives the hit count, one
      `  <path>:<line>: <trimmed line>` row per hit, and a one-line remedy.
      Exit code, deletion, and publication are unchanged (exit 0 when the
      delete succeeds). With no hits, output is byte-for-byte what it is today.
- [ ] `coga retire <done-task>` does the same in `_delete_done_task`, after
      the kept-checkout refusal check and before `run_delete_task`, with the
      prefix `Retire:`.
- [ ] `coga recurring promote <task>` does the same in its command head,
      scanning before `promote_task`.
- [ ] Classification rules. These are the false-positive policy, and each has
      a test:
  - The search set is tracked files, via `git grep -n -I -F -e <tasks-rel>/<slug>
    -e <leaf> -- . ':!<tasks-rel>' ':!<log-rel>'`. It runs from the Git root.
    `<tasks-rel>` is `paths.tasks_dir(cfg)` relative to the root, and
    `<log-rel>` is `paths.log_path(cfg)` relative to the root. Exit 1 (no
    match) means no hits and is not a failure.
  - Each hit line is tokenised into path-like runs. A token is **live** if
    either of these holds:
    - (a) after stripping any `#fragment`, it starts with `<tasks-rel>/<slug>`
      followed by a boundary (end, `/`, `.`, `#`, or any character outside
      `[A-Za-z0-9_-]`); or
    - (b) it contains `/`, and resolving it against the referring file's
      directory (`posixpath.normpath`) gives the task path (`<tasks-rel>/<slug>.md`
      for file form, `<tasks-rel>/<slug>` or anything under it for directory
      form).
  - A URL token is live only if its path segment after `/blob/<ref>/` or
    `/tree/<ref>/` meets (a) and `<ref>` is **not** a hex OID of 7 to 40
    characters. An OID ref is an existing commit permalink, which is safe.
    That applies to `blob/<control-branch>/` URLs and to any other branch
    name.
  - Not a reference:
    - a longer slug that shares the prefix (`<slug>-v2`), which fails the
      boundary check;
    - the same path inside another tree (`tests/fixtures/seeded-repo/coga/tasks/<slug>.md`
      does not start with `<tasks-rel>`, and resolving it relatively does not
      give the task path);
    - a bare leaf word, or a `/<leaf>` component of some other path (short leaf
      collision, for example a `recurring/<leaf>/ticket.md` hit when deleting a
      task whose leaf is `<leaf>`).
  - Excluded entirely: the tasks root (so links from other live tickets, and
    the task itself, are out of scope) and the log.
- [ ] Tests in `tests/test_commands.py` (delete) and `tests/test_retire.py`
      (done path):
  - Referenced, warning names the hit: the task is still deleted and the
    command exits 0.
  - Unreferenced, no warning: output is unchanged.
  - For delete, one test each for an OID permalink, a longer prefix slug, a
    fixture path, and a short leaf collision. Each produces no warning.
  - A `recurring/<name>` delete with a referencing doc produces no warning and
    no scan.
  - With Git disabled, the delete still succeeds and prints no warning.
  - Unit tests in a new `tests/test_inbound_refs.py` for the classifier.
    Prefer these for the matrix, and keep the CLI tests thin.
  - One promote test: referenced, with a warning.
  - Existing recurring-replacement and recipe tests pass unchanged.
- [ ] Docs updated in the same PR (see Proposed shape, step 5).
- [ ] `python -m pytest` and `coga validate --json` pass.

### Proposed shape

1. **`src/coga/inbound_refs.py`** (new, core).
   - `@dataclass(frozen=True) class InboundHit: path: str; line_no: int; text: str`
   - `@dataclass(frozen=True) class InboundScan: hits: tuple[InboundHit, ...]; skipped: str | None`
   - `find_live_references(cfg: Config, ref: TaskRef) -> InboundScan`:
     - Return an empty scan if `ref.slug.startswith("recurring/")` or
       `not cfg.git_enabled`.
     - Otherwise `git.toplevel(ref.ticket_path)` gives the root. If it is
       `None`, return `skipped="not a git work tree"`.
     - Compute the task's root-relative path (`ref.path` relative to the root,
       POSIX form).
     - Run `git.run_git(root, "grep", ...)`. Treat a `GitError` from exit 1 as
       no hits. `run_git` raises on any non-zero exit, so either inspect the
       exit through `git._run` or add a small `allow_exit` path. Choose the
       smaller change, and keep `git.py` edits minimal. Any other `GitError`
       becomes a `skipped` reason.
     - Classify each hit line with the rules above, using a pure function
       `classify_line(line, referrer, task_rel, tasks_rel, slug) -> bool` so
       the matrix is unit-testable without Git.
   - `format_warning(prefix: str, scan: InboundScan) -> str | None` renders
     the stderr text. All three heads share it.
     - Hits: the count line, the hit rows, then the remedy line: "Repoint each
       to a commit permalink of a commit that still contains the task; see
       coga/tickets/discovery to find it."
     - Skip: the single skip line.
2. **`src/coga/commands/delete.py`, `delete`**: call `find_live_references`
   after `resolve_task` and before `run_delete_task`. After echoing `output`,
   `typer.secho(..., fg=YELLOW, err=True)` the warning if there is one. Keep
   the head thin.
3. **Retire `ticket.py`, `_delete_done_task`**: the same, placed after the
   `refusal` bail and before `run_delete_task`, with the prefix `Retire:`.
   Update the `retire` docstring paragraph on done tickets.
4. **`src/coga/commands/recurring.py`, `promote`**: scan before calling
   `promote_task`, and print the warning after the success line.
5. **Docs** (one owner per fact, per `coga/knowledge`):
   - `coga/checkout-cleanup` "`coga delete <slug>`" section. This is the
     owner of delete's behaviour, which the `coga/cli` table routes there.
     State the advisory warning, its skip cases, and that the recipe does not
     scan.
   - `bootstrap/retire/ticket.md` step 5 ("Done: delete."). Add the same
     warning by reference to `coga/checkout-cleanup`, without restating the
     rules.
   - `coga/knowledge` "The same retirement breaks links" paragraph. It
     currently says `coga delete` removes a ticket without repairing inbound
     references. Correct it to "warns but does not repair".
   - `coga/tickets/discovery`, retired-task recovery. Make it the target the
     remedy line points to, and check that it already explains how to find a
     commit that still contains the task. If it does not, add one sentence.
   - The `retro/done-ticket` "Inbound references" section stays the owner of
     Retro's judgment rules. Add one sentence: `coga delete`'s deterministic
     warning may still list hits Retro judged to be non-references, and that
     is expected. Do not move Retro's rules into the helper's docs.
   - `bootstrap/delete-task` skill: no change, because the recipe behaviour is
     unchanged.
   - Update the `coga recurring promote` docs wherever its behaviour is owned
     (find the owner with `rg "recurring promote"`).
6. Order of work: write the helper and its unit tests first, then wire the
   three heads with their CLI tests, then the docs.

### Out of scope

- Refusing deletion, and any override flag.
- Automatic repointing by `coga retire` or `coga delete`. Leave it to a
  follow-up if warnings prove insufficient.
- Scanning inside `run_delete_task`, the `delete-task` recipe, or recurring
  replacement.
- Retro's own repoint flow and its judgment rules.
- Links from other live tickets (everything under the tasks root).
- The canceled-ticket path of `coga retire`.
- Computing and printing the exact permalink OID. The remedy points to the
  documented recovery recipe instead, because the right OID depends on
  publication, which happens after the scan.
- Repo-configurable search restrictions (see Open Questions).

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
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                    # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
There is no execution-mode field: a sibling ticket.py supplies a script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents activation while it is empty. Actual
values live below the extensions marker comment in the YAML header. Preserve
them; do not invent extension fields or change their definitions in config.

Machine-owned fields: delegate freezes a recurring parent's bootstrap/<name>
target; period_generation identifies its materialized run. Both belong only on
period tasks directly under tasks/recurring/. launch_generation is megalaunch's
session claim. Preserve these fields; do not add or clear them yourself.

BLACKBOARD (BELOW THE FENCE)
Keep current decisions and their reasons, verification, next actions, and
blockers here. Update current values in place instead of appending stale copies.

Optional ## Dev: branch: <name> when created; pr: <full /pull/ URL> when opened;
worktree: <path> only for a sandbox clone. One field per line, notes on separate
lines, omit unknown values. For multiple owned branches, the first branch is
the workflow branch.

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

### Code map (cite by symbol; verify against current tree)

- `delete_task.run_delete_task(cfg, ref)` is the single implementation of
  task removal. It takes `git.state_lock`, removes the directory form or the
  file form, and returns a report line. It raises only `DeleteTaskError`. It
  does no Git publication: callers own that.
- Its consumers, all of which must keep working:
  - `commands/delete.delete`, the Typer head. It calls `run_delete_task` and
    then `git.publish` with `"Ticket: <id-slug> — deleted"`. The
    `--keep-control-checkout` flag is Retro's isolated direct delete.
  - `delete_task.run_delete_task_recipe`, the `coga run delete-task`
    registered recipe. It does a bare working-tree removal with no publish.
  - `coga retire`, which is an edge `ticket.py`. The done path is
    `_delete_done_task` in
    `src/coga/resources/templates/coga/bootstrap/retire/ticket.py`. It calls
    `run_delete_task` and then publishes `"Ticket: <id-slug> — deleted
    (retire)"`. `src/coga/resources/retire.md` is only the body of the
    canceled-ticket Retro task. Canceled retire goes through Retro, which
    already handles inbound references, so it is out of scope.
  - Recurring replacement in `recurring.py`. It deletes and recreates a
    period task **at the same path** and runs unattended. A reference check
    inside `run_delete_task` would fire on every replacement, either as noise
    or as a blocked recurring job. That is the main argument against putting
    the check in the shared function without a caller opt-in.
  - `recurring.promote_task` (`coga recurring promote`). It copies a task into
    a recurring template and then removes it **permanently**, so it is a third
    path that can break links. The design must decide whether it gets the
    check.
  - Dream's Retro deletes recurring period tickets with
    `coga delete recurring/<name>`, unattended. See
    `src/coga/resources/templates/coga/recurring/dream/ticket.md`, which
    describes the period-ticket deletion. `tasks/recurring/` paths already get
    many tracked hits, but those paths are recreated every period, so they are
    not broken links. A naive check in `coga delete` would fire on nearly every
    period delete, and a refusal there would block Dream.
  - `coga run delete-task` is also used by Dream's cleanup-orphan-markers
    task.
  - Retro calls `coga delete` for a no-durable-knowledge source only after
    its agent has judged that no inbound references exist. Otherwise it routes
    the source through a reference-pin PR. That judgment drops cases that a
    plain `git grep` will still match:
    - longer slugs that share the prefix
    - fixture paths
    - existing commit permalinks, which contain the path
    - excluded trees
    - links from other live tickets

    So a deterministic refusal **would** block Retro's direct delete. The
    design must pick one of:
    - apply the same filters Retro applies
    - add a caller opt-out flag that Retro's documented `coga delete` calls
      pass
    - warn only

### Search rule to reuse (copied from `retro/done-ticket`, section "Inbound references")

Package skill:
`src/coga/resources/templates/coga/bootstrap/skills/retro/done-ticket/SKILL.md`.
Search tracked files for both the task path relative to the Git root and its
final slug component. The leaf search catches relative links such as
`../tasks/<leaf>.md`. Exclude the task root and the log:

```bash
git grep -n -F -e '<tasks-root>/<slug>' -e '<task-leaf>' -- . ':!<tasks-root>' ':!<coga-os>/log.md'
```

When reading the hits:

- Honor search restrictions (for example `':!docs/archive'`).
- A longer slug that shares the prefix is not a reference, and neither is the
  same relative path inside a test fixture.
- Existing commit permalinks are already safe.
- Links from other live tickets are out of scope.

A deterministic check cannot "inspect each hit" the way Retro's agent does.
The design has to choose the false-positive policy. One option is to report
the hits and leave the judgment to the operator.

If links are repointed, the target is a commit permalink of the control-branch
tip that still contains the task (full OID). Retro sends repoints through a
reviewable PR, because `coga delete` publishes only the task and the log. If
`coga retire` repoints, the design must say how those doc edits get reviewed or
published.

### Microkernel rule (cited, not attached: `coga-dev/microkernel`, `docs/contexts/coga-dev/microkernel/SKILL.md`)

Read "The kernel tier and its edges" and "Open command placements".

- Core code needs at least 2 real consumers, or a reviewed co-versioned
  contract.
- `delete` is a kernel head because it is a thin head over the fixed
  `delete-task` recipe.
- Logic with one consumer belongs at the edge, for example in the retire
  `ticket.py`.
- A shared helper (such as a "find live references to a path" function called
  by both `coga delete` and retire) passes the two-consumer bar. Placing that
  logic inside `run_delete_task` changes every consumer listed above.

### Git disabled or unavailable

`git grep` needs Git. The design must say what happens when Git is disabled in
config, when there is no repo root, or when `git` is missing. Retire's
`_cleanup_checkout` already soft-skips in these cases. For publication and
soft-skip semantics, see `coga/state-publication` (cited, not attached).

### Docs to update in the same PR

- `coga/cli`, for `delete` and `retire` behavior.
- `bootstrap/delete-task` skill contract, if recipe behavior changes.
- `coga/tickets/discovery`, which covers retired-task recovery.
- The `retro/done-ticket` "Inbound references" section, if the shared helper
  becomes the canonical search.

Follow `coga/knowledge`: one owner per fact.

### Out of scope

- Changing Retro's own repoint flow.
- Links from other live tickets.
- The canceled-ticket path of `coga retire`, which Retro already covers.
- If the design picks warn-only, `coga retire` repointing links itself can go
  to a follow-up ticket instead of this one.
- Rewriting history: existing broken links are already fixed (PR #1214).

<!-- coga:blackboard -->
## Dev

pr: https://github.com/FastJVM/coga/pull/1367
reviewed: f4f48b7f556a597ae1e95065b1de8ae4f4847894
branch: coga/warn-when-coga-delete-or-coga-retire-leaves-a-li
base: main
remote: origin

## Implement-step revision (2026-12-16, owner-approved)

The Nov design predates "Plain Git, orthogonal to the kernel" (#1279,
`coga-dev/current-direction`): `git.py`, `cfg.git_enabled` and publication are
gone; core runs no Git. `coga recurring promote` is now the edge ticket
`bootstrap/recurring-promote`. Every task is a `<slug>/` directory. The owner
chose **option C** in the attended session (over A: Git helper in `git/_lib`,
`coga delete` unchecked; B: Git exception in core):

- `src/coga/inbound_refs.py` stays core but runs **no Git**: it walks files
  under the checkout root (`config.find_checkout_root`, else `cfg.repo_root`),
  pruning dot-prefixed directories, the tasks root and the logs dir, skipping
  `log.md`, symlinks and files with a NUL byte (binary). Untracked or ignored
  files outside dot-dirs are scanned too: accepted noise, documented.
- Consumers: `commands/delete.delete`, retire `ticket.py` done path,
  recurring-promote `ticket.py`. Warn after the success line, never refuse.
- Match on `ref.id_slug`; exempt `id_slug` starting `recurring/` (no walk).
- Live token: root-relative `<tasks-rel>/<id_slug>` at a path boundary
  (end or `/`), relative link resolving into the task dir, or a URL whose
  `/blob|tree/<ref>/` is followed by that path with `<ref>` not 7-40 hex.
  Fixture copies, longer prefix slugs, bare leaves and other-tree leaves are
  not live.
- Any `OSError` during the walk: one `<prefix>: reference check skipped
  (<reason>)` line; the delete proceeds. Evaluator points 4 (control tree)
  and the Git half of 5 no longer apply. Archive hits are not excluded.

## Implement handoff (2026-12-16)

Open questions settled: archive hits not excluded (documented in the
live-link warning; the operator judges rows); promote covered (it is now
`coga promote-recurring`); warn-only, no TTY prompt. Evaluator points:
1 done (`id_slug` match, `recurring/` exemption, nested-task tests);
2 moot (directory form only; component boundary, fragments and siblings
tested); 3 done (slash refs, hex refs taken as permalinks unverified, any
host); 4 moot (no control tree; scan reads the invoking checkout); 5 done
(no Git; `OSError` → one skip line; clean scan silent).

Docs: owner is `coga/tickets/discovery` `### Live-link warning` (the
`coga/cli` table routes `delete` there; `coga/checkout-cleanup` no longer
exists). Retire and promote `ticket.md`, `coga/knowledge`, Retro's
`retro-done-ticket.md` link to it; `coga-dev/codebase` lists the module.

Real-repo smoke: scanning `run-a-workflow-step-script-that-publishes-only-the`
took 0.09s and found the `current-direction` link.

## Peer review (2026-12-16)

Codex reproduced a blocked FIFO read and exceptions on a looping `log.md`
and an external `tasks/` symlink at `e60680c69`. All three deletes succeeded
on the base. With owner approval, `f4f48b7f5` limits the scan to regular
files, streams lines, excludes paths without following symlinks and covers
setup errors. All nine CLI checks passed across delete, retire and promotion.

The three unrelated serviced periods in the handoff were reverted in
`3a8e8b13e`. The original dates remain on local branch
`backup/recurring-dates-20261216` at `e60680c69`. The required rebase
flattened the merge of origin/main and diverged from the published feature
branch. Kept its result on `backup/live-link-rebase-20261216` and used the
identical tree at `f4f48b7f5`, which descends from both published tips.

## Evaluator review

Resolve the following before implementation.

1. **Use the qualified task identity.** In `src/coga/tasks.py`,
   `discover_tasks` constructs `TaskRef.slug` from the leaf and stores the
   parent separately. For `recurring/dream`, `slug` is `dream`, so the
   proposed early return never fires. A nested ordinary task would also get
   the wrong root-relative prefix if the matcher uses `ref.slug`. Specify
   `ref.id_slug` for the qualified path, `ref.slug` for the leaf query, and
   the exact recurring namespace exemption. Test a tracked link to a nested
   ordinary task and assert that a real `recurring/<name>` ref never invokes
   Git discovery or grep.
2. **Match the path actually removed.** Rule (a) accepts any dot or slash
   after the slug. When deleting file-form `foo.md`, this warns for
   `coga/tasks/foo.md.bak`, `coga/tasks/foo.bar.md` and
   `coga/tasks/foo/other.md`. The same dot rule accepts a sibling of a
   directory-form ticket. `delete_task.run_delete_task` removes exactly the
   file or the directory subtree. Define the supported token delimiters and
   suffixes, then use the exact file target or a directory component boundary
   for root-relative, relative and URL targets. Explicitly decide whether a
   bare extensionless path for file form counts. Include positive relative
   links with fragments, a directory attachment, and dot-sibling negatives as
   classifier cases.
3. **Define URL ref parsing and scope.** The promise to recognize any branch
   includes slash-containing refs, such as
   `/blob/release/next/coga/tasks/foo.md`. A single-component ref parser
   misses those. A hex-shaped branch can also satisfy the OID heuristic, and
   the rule as written matches a URL into another repository with the same
   path. Specify how to find the path boundary, whether external repository
   URLs are in scope, and whether hex-shaped refs are deliberately treated as
   permalinks without verification. Add a slash-ref positive and an OID
   negative for the chosen policy.
4. **State which tree the warning covers.** The prescribed `git grep`
   inspects tracked working-tree contents in the invoking checkout.
   `commands/delete.delete` can land a removal from a linked worktree, and
   `coga/state-publication` (“Control versus feature checkouts”) also allows
   routine state publication from feature and detached checkouts. A link
   added only on control can therefore go unwarned. Choose whether to check
   the control tree too or document the advisory as limited to the invoking
   checkout. Align the acceptance criteria and docs with that choice.
5. **Complete the advisory failure contract.** In `src/coga/git.py`,
   `toplevel` calls `_run`, which raises `GitError` when Git is missing.
   The guard must cover discovery as well as grep. Specify that a scan
   failure emits one skip line, a successful empty scan emits nothing, and
   existing deletion or publication failures retain their current behavior.
   Add coverage for discovery failure, grep exit 1, and grep failure. Give
   the grep output a reliable path/line delimiter, since a tracked POSIX
   filename can contain a colon, and pin normal output so Git formatting
   settings cannot silently change what the parser reads.

### Optional recommendations

- Use Git-enabled tracked-file fixtures for the positive CLI cases. The
  autouse `_stub_git` in `tests/conftest.py` stubs publication by default.
  Exercise retire through its alias subprocess using the pattern in
  `tests/test_retire.py::test_retire_alias_deletes_a_done_ticket` to check
  stderr survives script dispatch. Put the promotion case beside the
  existing promotion cases in `tests/test_recurring.py`.
- The promotion documentation owner is `coga/recurring/templates`
  (“Promotion”). `coga/tickets/discovery` already explains how to recover
  a deleted ticket from the deleting commit's parent. The same section can
  name that parent as the permalink target.
- Record the archive decision in the composed body. The repository's
  archive-access rule governs agent searches, and Retro explicitly honors
  repository search exclusions. If the runtime diagnostic includes archive
  paths and line excerpts, distinguish that decision from agent search
  permissions in the docs.

The warning-only approach and three call sites fit one PR. The shared helper
meets the microkernel consumer rule, and the frozen workflow gives the next
decision to the owner on control. The required sections are correctly nested
under Description and Context. PR #1214 is present in main's Git history.

## PR

```yaml
title: Warn about live links when delete, retire or promote removes a task
author: claude
author_evidence: >-
  Claude Opus 5.5 implemented the feature in launch 65739cf8. Codex authored the peer-review
  corrections in f4f48b7f5.
head: f4f48b7f556a597ae1e95065b1de8ae4f4847894
base: 5ead4ec688ef85c2acb1404c8b5c5b1bf09ba831
depth: deep
rationale: >-
  The change adds a checkout scan to three commands. Review the Git-free search scope
  and the validation failures shared with the base.
implementation: >-
  The commands scan before removal and warn on stderr after success. The shared scanner
  streams regular files, skips period tasks and reports filesystem errors without
  stopping deletion. The recipe and recurring replacement remain unchanged.
deviations: >-
  The owner chose a Git-free walk after #1279 removed Git from core. Promotion now
  runs through the coga promote-recurring ticket.
limitations: >-
  Untracked and ignored files can add rows. Hex-shaped refs count as permalinks. URL
  matching accepts any host and slash-containing branches, so a nested fixture path
  in a URL can be mistaken for part of a branch. Very long lines can still use substantial
  memory.
files:
  src/coga/inbound_refs.py: >-
    New Git-free live-link scanner, classifier and warning formatter.
  src/coga/commands/delete.py: >-
    Scan before deletion and warn after the report line.
  src/coga/resources/templates/coga/bootstrap/retire/ticket.py: >-
    Same warning on the done-ticket path with the Retire prefix.
  src/coga/resources/templates/coga/bootstrap/recurring-promote/ticket.py: >-
    Same warning after a successful promotion.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/discovery/SKILL.md: >-
    Owner section for the live-link warning rules and remedy.
  src/coga/resources/templates/coga/bootstrap/retire/ticket.md: >-
    Point to the warning.
  src/coga/resources/templates/coga/bootstrap/recurring-promote/ticket.md: >-
    Point to the warning.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/knowledge/SKILL.md: >-
    Direct deletion now warns but still does not repair.
  src/coga/resources/templates/coga/recurring/dream/retro-done-ticket.md: >-
    Note that the deterministic warning may list hits Retro judged non-references.
  docs/contexts/coga-dev/codebase/SKILL.md: >-
    List the new core module.
  tests/test_inbound_refs.py: >-
    Classifier and warning cases, pipe and binary exclusions, nested tasks and read
    errors.
  tests/test_commands.py: >-
    Delete output, period exemption, excluded symlinks and checkout discovery failure.
  tests/test_retire.py: >-
    Retire done path with and without links, and stderr through the alias.
  tests/test_recurring.py: >-
    Promote warns about a live link to the source.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: f4f48b7f556a597ae1e95065b1de8ae4f4847894
  base: 5ead4ec688ef85c2acb1404c8b5c5b1bf09ba831
  detail: >-
    Codex independently reviewed the full diff against main, traced all removal paths
    and reproduced three regressions in disposable roots. No overlap with the Claude
    implementation session. Codex made and re-reviewed the corrections here. All nine
    command checks passed across named pipes, looping log links and external task
    roots. Unrelated carrier dates were separated. No outstanding blockers.
checks:
- command: TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q -p no:cacheprovider
  status: passed
  head: f4f48b7f556a597ae1e95065b1de8ae4f4847894
  base: 5ead4ec688ef85c2acb1404c8b5c5b1bf09ba831
  detail: >-
    Pop!_OS 24.04 LTS, Python 3.12.12. 3124 passed, 27 skipped, 0 failed in 389.63
    s on Linux. Native Windows and macOS deferred to release. The named pipe regression
    uses POSIX mkfifo and skips on Windows.
- command: PYTHONPATH=$PWD/src .venv/bin/coga validate --task "$COGA_TASK_SLUG" --json
  status: passed
  head: f4f48b7f556a597ae1e95065b1de8ae4f4847894
  base: 5ead4ec688ef85c2acb1404c8b5c5b1bf09ba831
  detail: >-
    Pop!_OS 24.04 LTS, Python 3.12.12. 1 OK, 7 legacy checkout warnings, 0 errors
    in 0.20 s.
- command: PYTHONPATH=$PWD/src .venv/bin/coga validate --json
  status: failed
  head: f4f48b7f556a597ae1e95065b1de8ae4f4847894
  base: 5ead4ec688ef85c2acb1404c8b5c5b1bf09ba831
  detail: >-
    Pop!_OS 24.04 LTS, Python 3.12.12. Exit 1 in 0.80 s. 145 OK, 60 warnings and 5
    errors. Identical issue list on an export of the base (1.04 s). All errors concern
    the legacy idle-repo-issue workflow.
```

## Retro

status: processed
skill: retro/done-ticket
result: knowledge-pr
title: New context: limits when tracing a retired ticket
