---
title: 1 Make every ticket directory form
status: blocked
owner: nicktoper
contexts:
- coga-dev/principles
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
step: 4 (implement)
agent: claude
---

## Description

Every ticket becomes a directory holding `ticket.md`, so each ticket can own attachments such as its `events.log` (ticket 3). `coga create` always scaffolds `<slug>/ticket.md`, and every code path that exists only for a file-form `<slug>.md` is deleted. In the same PR, ship the first step of the general migration (ticket 5): a `coga_edge` module, reporting by default and writing with `--apply`, that converts file-form tickets to directory form. Run it on this repo's tickets and on the test fixtures, so no ticket is stranded between this ticket and ticket 5. A file-form ticket found later is refused with a message naming the migration. Done when a new ticket is always directory-form, the file-form branches are gone, this repo has no file-form ticket and validates, the migration is idempotent, and the suite passes.

Why it matters: two task shapes double every path computation that touches ticket state (carry, publish, delete, promote, last-updated folding), and file form has nowhere to put a per-ticket log. Removing the shape makes ticket 3 a plain sibling file.

### Acceptance criteria

- [ ] `create_task` (`src/coga/create.py`) always writes `<base>/<slug>/ticket.md` and returns the directory as `path`; the `force_directory` parameter is gone, along with its callers' arguments (`recurring.py` period creation, `recurring_autofix.py`).
- [ ] `TaskRef` (`src/coga/tasks.py`) has no `file_form` field. `ticket_path` is always `path / "ticket.md"`, and `task_dir` is always `path` (typed `Path`, never `None`).
- [ ] `list_tasks` raises a new `FileFormTaskError` when the live tasks tree holds any file-form ticket: a `.md` file outside a task directory and outside `_`-prefixed trees, other than `README.md` and `ticket.md`. The message lists every offending path and names the fix command, `python -m coga_edge.migrate --apply`.
- [ ] `FileFormTaskError` and `DuplicateTaskSlugError` share a base `TaskLayoutError`. Every current `except DuplicateTaskSlugError` site catches the base instead. `coga validate` renders a `FileFormTaskError` as one error issue (code `file-form-ticket`) rather than crashing, the way `_duplicate_slug_issue` renders duplicates.
- [ ] Each file-form-only branch listed under *Proposed shape → Code deletions* is removed. `grep -rnE "file_form|task_is_dir" src/` finds nothing, and the only "file form" wording left in `src/` and live docs is in the refusal message, the migration, and the Git-history recipe in `coga/tickets/discovery`.
- [ ] `python -m coga_edge.migrate` prints the planned conversions and changes nothing. `--apply` performs them. A second `--apply` reports nothing to do and exits 0, which shows it is idempotent.
- [ ] The migration refuses (exit 1, writes nothing) when any target collides: `<slug>/` already exists as a file or a directory.
- [ ] `git/ticket-enter` never leaves the checkout on a branch whose tree holds file-form tickets. See *Ticket branches* below for the behavior.
- [ ] This repo's `coga/tasks/` has no file-form ticket, live or parked (`_v2/`). The shipped onboarding ticket `templates/coga/tasks/coga-build.md` becomes `templates/coga/tasks/coga-build/ticket.md`. Fixtures under `tests/fixtures/seeded-repo/coga/tasks/` and `tests/fixtures/reminders/tasks/` are converted.
- [ ] `coga validate --json` passes on this repo, and `python -m pytest` passes.
- [ ] Recurring templates (`coga/recurring/<name>/ticket.md`) and materialized period tickets behave as before; `recurring.py` and `recurring_runner.py` tests pass unchanged except for removing `force_directory`.
- [ ] The docs listed under *Docs* describe directory form as the only shape, in this PR.

### Proposed shape

**1. Discovery (`src/coga/tasks.py`).**
- Drop `TaskRef.file_form` and simplify `ticket_path` and `task_dir`. Rewrite the `TaskRef` and `list_tasks` docstrings, and the `_NON_TASK_FILES` comment, for a single shape.
- In `list_tasks.walk`, collect every loose `.md` that used to become a file-form task into a `stray` list instead of calling `add`. After the walk, if `stray` is non-empty, raise `FileFormTaskError(stray)`. Duplicate detection stays for directory tasks.
- Add `class TaskLayoutError(Exception)` and make `DuplicateTaskSlugError` and `FileFormTaskError` subclass it. `FileFormTaskError.__str__` lists the paths relative to the tasks root, then gives the migration command.

**2. Create (`src/coga/create.py`).**
- `create_task`: delete the file branch and `force_directory`, and always create `task_dir = base_dir / slug`. The existence check covers both `base_dir / slug` and a stray `base_dir / f"{slug}.md"`; the second refuses with the migration hint.
- The parked-directory slug scan (`p.stem if p.is_file() else p.name`) uses only directories.
- `_task_ref_for_created` loses its `file_form` argument.
- Remove `force_directory=True` from `recurring.py` (the period-ticket create) and `recurring_autofix.py`.

**3. Code deletions (each was file-form-only).**
- `src/coga/views.py`, `_git_updated_by_slug`: the owners map becomes `{ref.id_slug: ref.id_slug}`. Rewrite its docstring.
- `src/coga/validate.py`, `_check_script_entry_point`: drop the `task_dir is None` guard.
- `src/coga/launch_script.py`, the default-script resolver (`task_dir = ref.task_dir; if task_dir is None`): drop the guard.
- `src/coga/task_env.py`, the env builder: `COGA_TASK_DIR` becomes `ref.task_dir`, dropping `or ref.path.parent`. `BootstrapRef.task_dir` is already a `Path`.
- `src/coga/recurring.py`, after the period create: drop the `out_ref.task_dir is None` raise.
- `src/coga/logfile.py`, `ref_tag_for_path`: delete the file-form `.md` suffix strip. Its caller, `coga.notification.slack` (post-failure log), passes a task path. If that path can be `<slug>/ticket.md`, map it to `<slug>`; verify which it passes before changing.
- `src/coga/delete_task.py`, `run_delete_task`: always `rmtree(ticket.parent)`, and refuse if `ticket.name != "ticket.md"`.
- `src/coga/commands/init.py`: in `_prune_onboarding_tickets`, drop the file branch. In `_stamp_user_into_delivered_tickets`, glob `**/ticket.md`, and the stamped slug is always `ticket.parent.name`.
- `src/coga/commands/update.py`, the managed-path list: change `"tasks/coga-build.md"` to `"tasks/coga-build/ticket.md"`, or the directory, matching how sibling entries are expressed.
- `src/coga_edge/ticket_git.py`:
  - drop `TicketPaths.task_is_dir`;
  - `task_rel` is always the ticket's directory;
  - `carried` always includes `_task_files(..., with_head=True)`;
  - `_task_files` loses the early return for a non-directory task;
  - `ticket_paths()` refuses (`TicketGitError`) when `COGA_TASK_TICKET` is not `<COGA_TASK_DIR>/ticket.md`.
- `git/ticket-enter/run.py`, `_restore_rebase_snapshot`: the path filter drops `paths.task_is_dir and`.
- `bootstrap/recurring-promote/promotion.py`: drop both `ref.file_form` branches, so attachments always travel.
- `src/coga_edge/authoring.py`, after `create_draft`: delete the comment about file form. The `resolve_task` re-resolve can stay or be replaced by the returned path.
- `src/coga_edge/validate_drift.py`, the `large-blackboard` remediation: drop "promote a file-form task to directory form (…)", since every task already has a directory.
- `src/coga_edge/megalaunch.py`, `return_to_start_branch` and `_restore_live_state`: no file-form-specific code. They are safe because enter guarantees no stale-tree branch is ever checked out (below). Add nothing here beyond what the tests need.

**4. Migration (`src/coga_edge/migrate.py`, new).** A general, idempotent repo migration that ticket 5 extends with log steps. It is structured as an ordered list of steps, each with `plan(cfg) -> list[Change]` and `apply(changes)`. This ticket ships one step, `tickets-to-directories`.
- Invocation is `python -m coga_edge.migrate [--apply]`, run from the checkout holding ticket state, after upgrading. The module docstring follows the shape of `coga_edge.migrate_in_progress`.
- Plan: walk `tasks_dir(cfg)` with discovery's rules, but descend into `_`-prefixed directories (parked trees such as `_v2/`) and skip `_`-prefixed files. Every loose `.md` other than `README.md` or `ticket.md`, outside a directory that holds `ticket.md`, plans a move `X/<slug>.md → X/<slug>/ticket.md`. It must not call `list_tasks`, which now refuses.
- Conflict: `X/<slug>` already exists, as a file or a directory. A plain group directory of the same name would swallow its children into a task. Report every conflict. With any conflict, `--apply` writes nothing and exits 1.
- Apply: `mkdir X/<slug>` and `os.replace` the file into it. It does not use Git, which keeps the Coga-works-without-Git principle; Git sees the renames when the user stages them. It writes no log line, since the ref is unchanged, and makes no commit.
- Output: one line per planned or applied move, a conflict section, a final count, and "nothing to do" when the plan is empty. Report mode exits 0, or 1 when there are conflicts.
- Tests go in `tests/test_migrate.py`: report-only, apply, idempotent second run, parked tree, conflict refusal, and `README.md` left alone.
- Edge-code placement: a single-consumer job lives in `coga_edge`, not `runner.RECIPES`, following `coga-dev/microkernel`. Mention it in `coga/edge-code` next to the other `coga_edge` workers.

**5. Ticket branches (`git/ticket-enter/run.py`, `enter()`).** A ticket branch cut before this PR still tracks every ticket as `<slug>.md`. Checking it out puts ~240 file-form tickets in the work tree, and every `coga` command then refuses.
- Recommended behavior: after `enter()` ends on the recorded branch (both the early "already on the branch" return and the `switch_carrying` path), check `git ls-tree -r --name-only HEAD -- <tasks_rel>` with the migration's pure classifier (shared function `file_form_paths(rel_paths) -> list[str]` in `coga_edge.migrate`, imported by the step script the way it imports `coga_edge.ticket_git`).
- If any path is file-form, raise `TicketGitError`: "branch `<branch>` predates directory-form tickets; run `git/ticket-enter/run.py rebase` with the ticket environment, or `git merge <remote>/<base>` for a branch with a pushed PR, then launch again."
- The refusal fails the step before an agent starts. The rebase helper then works because HEAD is on the recorded branch.
- Ticket state is never committed on the ticket branch (`ticket-exit`'s `commit_code` excludes `tasks/**`), so rebasing or merging the converted base brings in the renames without ticket conflicts.
- Alternative: rebase automatically. See Open Questions.
- The migration does not rewrite branches.

**6. Run it.**
- Run `python -m coga_edge.migrate --apply` on this repo: 121 live and 119 parked tickets, plus any untracked draft such as `coga/tasks/megalaunch-strands-the-checkout-on-a-ticket-branch.md`, which is converted and left untracked.
- Then move the fixtures and the packaged `coga-build` ticket by the same rule, using the module pointed at the fixture roots or a manual `git mv`.
- Commit the renames in a commit of their own (`git mv`-equivalent, so `--follow` history survives), separate from code changes, to keep the PR reviewable.

**7. Tests.**
- About 33 test files write or assert `tasks/<slug>.md` paths or `file_form`. Convert their inline ticket writes to `<slug>/ticket.md` (a shared helper in `tests/conftest.py` or an existing helper module, if one already writes tickets).
- Delete tests that assert file-form behavior, such as file-form discovery, file-form delete and `<slug>.md` + `<slug>/` duplicate detection. Replace them with `FileFormTaskError` tests: discovery refusal, the validate issue, and `create_task` refusing next to a stray `<slug>.md`.
- Add ticket-enter tests: a stale-tree branch is refused, and a converted branch passes.
- `tests/test_packaging.py` and `tests/required_package_resources.txt` move to `tasks/coga-build/ticket.md`.

**8. Docs, in the same PR.**
- `coga/tickets/discovery`: one shape. The Git-history recipe keeps its `<slug>.md` pathspec, since history has both shapes, and it says why.
- `coga/tickets`, if it mentions shapes.
- The ticket template guide comment in the packaged `ticket.md` resource, if it mentions shapes.
- `bootstrap/ticket` SKILL: new drafts land at `coga/tasks/<slug>/ticket.md`.
- `coga/blackboard`, `coga/context-layout`, `retro/done-ticket`.
- `coga/git` ("Branch step scripts": the stale-branch refusal; publish always includes attachments).
- `coga/edge-code` (the new worker).
- Local `coga-dev/codebase/gotchas` and `coga-dev/project-stage`.
- Find the rest with `grep -rniE "file[- ]form|<slug>\.md"` over `src/coga/resources`, `docs/contexts` and `README.md`.

### Out of scope

- The log steps of the migration, adopter notice, and any rewrite of ticket copies on branches (ticket 5).
- `events.log` and publishing attachments from `merge-pr` / `push-and-open-pr`. Those scripts publish only `ticket.md` and `log.md` today; ticket 3 revisits them.
- Recurring single-file *template* detection (`recurring._legacy_single_file_templates`), which concerns `coga/recurring/`, not tickets.
- The older `git/open-branch` workflow step.
- Moving or renaming tickets, and log-ref continuity.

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

### Group

Read `coga/tasks/simplify/log/README.md` first. It records the owner's decisions, the reader inventory and the ticket order. Cite code by module and symbol, not line numbers.

### Pointers

- `coga/tickets/discovery` (cited, not attached: `src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/discovery/SKILL.md`) defines file and directory form. Update it in the same PR, along with `coga/tickets`, the ticket template guide, and `bootstrap/ticket`, which assumes `<slug>.md` for a new draft.
- Recurring period tickets and templates (`coga/recurring/<name>/ticket.md`) are already directory-form. Check that nothing changes for them.
- Ticket branches may still hold file-form copies of a ticket. Decide at design time how `git/ticket-enter` and the migration reconcile them.
- Name the migration module for its general purpose; ticket 5 extends it with the log steps.

### Codebase facts (verified 2026-12-05 at e055ac667)

- Counts. `coga/tasks/` holds 121 live file-form tickets, 119 in the parked `_v2/` tree, and 8 directory-form tickets. None has a `<slug>.md` + `<slug>/` collision. Every loose `.md` has YAML frontmatter. The frontmatter-less `.md` files (`run-log.md`, `design.md`, `icp-draft.md`) are attachments inside task directories, so the structural rule never touches them.
- Fixtures. File-form fixtures: `tests/fixtures/seeded-repo/coga/tasks/{declined-dream-finding,blackboard-state-cleanup}.md`, `…/tasks/auto/triage-inbound-email.md`, and 11 under `tests/fixtures/reminders/tasks/{candidate,maintenance}/`.
- Branches. 58 local and 56 remote `coga/*` branches exist. Most predate this PR, so their trees are file-form.
- The current create branch. `create_task` takes the file branch unless `force_directory`. Only `recurring.py` (period tickets need `.state-snapshot.json`) and `recurring_autofix.py` pass it.
- Discovery errors. `validate.run` (around its `list_tasks` call) catches `DuplicateTaskSlugError` and reports it through `_duplicate_slug_issue`. `runner.py`, `coga_edge.phone_home` and `coga_edge.trim_log` also catch it. Those are the sites that switch to `TaskLayoutError`.
- Carry. `ticket_git.TicketPaths.carried` is the set of paths `switch_carrying`, `ticket-exit`'s publish and `ticket-enter`'s rebase snapshot all move. With `task_is_dir` gone it is always the ticket, the log, and `_task_files(with_head=True)`.
- Prior migrations. `coga_edge.migrate_in_progress` (work-tree rewrite, `--apply`) is the closest precedent for CLI shape. `coga_edge.migrate_step_scripts` rewrites branch copies and publishes. Its `--path coga/tasks/<slug>.md` examples become stale wording; update the docstring examples to `<slug>/ticket.md`.
- Onboarding. `aliases.ONBOARDING_TASK = "coga-build"`. The packaged source is `src/coga/resources/templates/coga/tasks/coga-build.md`. `commands/update.py` lists it as a mutable managed path.
- Megalaunch. `coga_edge.megalaunch.return_to_start_branch` carries every `tasks/**` path that differs from the start branch. On a stale-tree ticket branch, that would copy ~240 `<slug>.md` files back onto a converted base. The enter refusal (spec §5) prevents megalaunch from ever being on such a branch.

<!-- coga:blackboard -->
## Dev

branch: coga/simplify-log-1-make-every-ticket-directory-form
base: main
remote: origin


The blackboard is a notepad to be written to often as the human and agent works through a task.

## Design status

The spec is written under `## Description` (acceptance criteria, proposed shape, out of scope) and `## Context` (codebase facts). Facts were verified against `e055ac667`.

## Open Questions

1. **Stale ticket branches: refuse or reconcile automatically?** The spec (§5) has `git/ticket-enter` refuse when the recorded branch's tree still holds file-form tickets, and names `run.py rebase` (or `git merge <remote>/<base>` for a pushed PR branch) as the fix.
   - Alternative: enter runs the rebase helper itself. That is smoother for the ~58 existing branches, but it rewrites pushed history, and `push-and-open-pr` does not force-push, so the next push would be rejected.
   - Alternative: auto-merge the base into the branch. That avoids the history rewrite, but it creates a merge commit without being asked.
   - Recommendation: refuse. It fails loud, the fix is a deliberate act, and the population of stale branches is one-time.
2. **Convert parked trees (`_v2/`, 119 tickets)?** Discovery ignores them, so they would not trip the refusal. Converting them lets them be unparked later without a second migration, and gives "this repo has no file-form ticket" its literal meaning. The spec converts them; the owner may prefer to leave parked material untouched.
3. **Refusal scope.** The spec makes `list_tasks` raise, so every `coga` command fails until the migration runs: an adopter upgrading past this PR sees the error on first use. The softer option is to skip file-form tickets in discovery and report them only from `coga validate`, but that hides the tickets from `status` and `launch`. The spec prefers the hard refusal (fail loud).
4. **Module name.** The spec uses `coga_edge.migrate`, since ticket 5 extends it. Confirm, or pick another name (for example `coga_edge.migrate_repo`).

## Implement step: blocked on owner decisions (2026-12-05)

The gate was advanced without answers to the Open Questions or the evaluator's must-fix items, and the spec is unchanged. No code was written. Must-fix #2–#5 are implementation detail the implementer can settle: preflight the target tree before `switch_carrying`, add CLI-level `TaskLayoutError` handling in `create`, `bump` and `status`, fix `scripts/clean-install/container.sh`, and rename the classifier so it doesn't match the grep. Must-fix #1 and the open questions need the owner.

Proposed cutover for #1, for the owner to accept or replace:
- (a) The ticket branch carries code, tests, fixtures, the packaged `coga-build/ticket.md` and docs. It does not carry any `coga/tasks/**` rename.
- (b) Once the PR merges, the owner runs `python -m coga_edge.migrate --apply` on a clean `main` checkout with no ticket in flight, then commits the renames as a single commit. A follow-up ticket fixes links. This ticket's own ref resolves either way, because the ref doesn't change.
- (c) Until (b) runs, `main`'s tickets are file-form, and the new code (once installed) refuses them. That window lasts from the upgrade to the migration commit.
- Alternative: commit the renames on the branch and have exit skip publishing this ticket's old path. That is riskier, because `main` moves under the PR.

Defaults I would take on the open questions: Q1 refuse, Q2 convert `_v2/`, Q3 hard refusal, Q4 `coga_edge.migrate`.

## Evaluator review

Owner decision needed before implementation. The body sections compose correctly, the frozen workflow includes independent review, and a wheel-owned migration fits `coga-dev/microkernel`. I counted 121 live and 119 parked loose tickets in this checkout, three in the seeded fixture and eleven in the reminder fixture. None of those destinations currently collides.

### Must fix before implementation

1. **Define how this ticket gets through its own migration.** Section 6 requires committing all tracked ticket renames in the PR. The frozen workflow's `git/ticket-exit/run.py::commit_code` excludes the tasks tree, and `coga_edge/ticket_git.py::publish_ticket` publishes only the current task to the base. Even a manual rename commit leaves the base with the old path when exit carries the new one back. Both paths can then coexist and the next launch cannot resolve the ticket. The inventories already differ here. The recorded `origin/main` tree contains only ticket 1 under `simplify/log/`, while the local group includes tickets 2–6 and its README. Specify the source of truth, how to publish the tracked moves and preserve newer ticket edits and the untracked draft, and when the converted code takes effect. Verify a full implement-to-peer-review handoff across the cutover and discovery from a fresh base checkout.
2. **Make stale-branch refusal safe before switching and recovery usable from the resulting checkout.** Section 5 checks HEAD after `ticket_git.switch_carrying` has switched and restored live files, contradicting the acceptance criterion. `megalaunch.return_to_start_branch` can then carry stale files back to the base. Preflight the actual local or remote-tracking target before switching. Specify recovery for both starting positions. The packaged `git/ticket-enter/run.py::rebase` requires the recorded branch to be checked out, and `tasks.resolve_task` calls discovery before a normal launch can run enter on an already-stale checkout. Test the diagnostic and recovery route as well as the refusal exit code. From a converted base, assert the starting branch, live ticket, attachments, log and unrelated changes survive refusal.
3. **Deliver the migration hint through the front door.** Changing existing duplicate-error handlers misses `commands/create.py::create`, the packaged `bootstrap/status/ticket.py::status`, and `commands/bump.py::bump`. Their current handlers do not catch the proposed `TaskLayoutError(Exception)`. Specify an operator-facing refusal and exercise actual CLI commands on an old tree. Check stderr for the paths and migration command, a nonzero exit without a traceback, and structured issues from both `validate.run` and `validate.validate_task`.
4. **Cover consumers that verification can otherwise miss.** `scripts/clean-install/container.sh::build_state` reads only `coga/tasks/coga-build.md` and would report a freshly created onboarding ticket as absent. Its harness tests also use the old path. Require evidence for the converted wheel and keep the harness usable against an older PyPI release. The moves also break existing links in both directions. For example, the relative `README.md` link in `coga/tasks/v1/10-test-install-on-windows.md` points one level too deep after the move, and the live developer topic `coga-dev/current-direction` links to old ticket filenames. Include link repairs for this repo, which can follow the rename-only commit.
5. **Make the deletion criterion satisfiable.** The prescribed helper name `file_form_paths` fails the required zero-match grep by construction. Scope the check to the removed fields or pick a different helper name. The inventory also misses `coga_edge.validate_drift.infer_task_slug_from_blackboard`'s loose-file branch. Explicitly scope exceptions for historical readers such as `coga_edge.migrate_step_scripts.ticket_slug` and the excluded `git/open-branch/run.py::task_unit` so implementers can tell which behavior to preserve.

### Optional recommendations

- Add a filesystem boundary case to the migration tests. `tasks.list_tasks.walk` uses `Path.is_dir()`, which follows directory symlinks. A write-mode walk that copies it could rename files outside the checkout. Define how linked groups, relative symlink tickets and dangling destinations are reported before applying any moves.
- Check the migration with a nested, already-converted task containing a Markdown attachment. After apply, compare qualified refs and ticket bytes, and verify that a second run leaves the attachment untouched.

---

## Blockers

- [ ] [2026-12-05 09:13] [agent:claude] id=20261205T091359 The gate advanced to implement without answers to the evaluator's must-fix #1 or Open Questions 1-4, and the spec is unchanged. Please decide how this PR's ~240 coga/tasks renames reach main. My proposal (see the blackboard section 'Implement step: blocked'): the branch carries code, fixtures and docs only, and you run 'python -m coga_edge.migrate --apply' on a clean main after merge. Also confirm or override the defaults: refuse stale branches, convert _v2/, hard refusal in list_tasks, module name coga_edge.migrate.
