---
title: 1 Make every ticket directory form
status: done
owner: nicktoper
created: 2026-12-04 22:45
contexts:
- coga-dev/principles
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
agent: claude
---

## Description

Every ticket becomes a directory holding `ticket.md`, so each ticket can own attachments such as its `events.log` (ticket 3). `coga create` always scaffolds `<slug>/ticket.md`, and every code path that exists only for a file-form `<slug>.md` is deleted. This repo's own tickets are converted first, by a rename-only commit pushed straight to `main` before the code PR (§0). In the PR, ship the first step of the general migration (ticket 5): a packaged `bootstrap/migrate` command ticket, reporting by default and writing with `--apply`, that converts file-form tickets to directory form for adopting repos. A file-form ticket found later is refused with a message naming the migration. Done when a new ticket is always directory-form, the file-form branches are gone, this repo has no file-form ticket and validates, the migration is idempotent, and the suite passes.

Why it matters: two task shapes double every path computation that touches ticket state (carry, publish, delete, promote, last-updated folding), and file form has nowhere to put a per-ticket log. Removing the shape makes ticket 3 a plain sibling file.

### Acceptance criteria

- [ ] `create_task` (`src/coga/create.py`) always writes `<base>/<slug>/ticket.md` and returns the directory as `path`; the `force_directory` parameter is gone, along with its callers' arguments (`recurring.py` period creation, `recurring_autofix.py`).
- [ ] `TaskRef` (`src/coga/tasks.py`) has no `file_form` field. `ticket_path` is always `path / "ticket.md"`, and `task_dir` is always `path` (typed `Path`, never `None`).
- [ ] `list_tasks` raises a new `FileFormTaskError` when the live tasks tree holds any file-form ticket: a `.md` file outside a task directory and outside `_`-prefixed trees, other than `README.md` and `ticket.md`. The message lists every offending path and names the fix command, `coga launch bootstrap/migrate -- --apply`.
- [ ] `FileFormTaskError` and `DuplicateTaskSlugError` share a base `TaskLayoutError`. Every current `except DuplicateTaskSlugError` site catches the base instead. `coga validate` renders a `FileFormTaskError` as one error issue (code `file-form-ticket`) rather than crashing, the way `_duplicate_slug_issue` renders duplicates.
- [ ] Each file-form-only branch listed under *Proposed shape → Code deletions* is removed. `grep -rnE "file_form|task_is_dir" src/` finds nothing (the shared classifier is named `loose_ticket_paths` so it does not match), and the only "file form" wording left in `src/` and live docs is in the refusal message, the classifier `tasks.loose_ticket_paths`, the migration, and the Git-history recipe in `coga/tickets/discovery`.
- [ ] `coga launch bootstrap/migrate` prints the planned conversions and changes nothing, and it works on a tree that `list_tasks` refuses. `--apply` performs them. A second `--apply` reports nothing to do and exits 0, which shows it is idempotent.
- [ ] The migration refuses (exit 1, writes nothing) when any target collides: `<slug>/` already exists as a file or a directory.
- [ ] `git/ticket-enter` never switches onto a branch whose tree holds file-form tickets. See *Ticket branches* below for the behavior.
- [ ] Before the PR, `main` carries one rename-only commit that converts every `coga/tasks/` file-form ticket, live and parked (`_v2/`); see §0. The shipped onboarding ticket `templates/coga/tasks/coga-build.md` becomes `templates/coga/tasks/coga-build/ticket.md`. Fixtures under `tests/fixtures/seeded-repo/coga/tasks/` and `tests/fixtures/reminders/tasks/` are converted.
- [ ] `coga validate --json` passes on this repo, and `python -m pytest` passes.
- [ ] Recurring templates (`coga/recurring/<name>/ticket.md`) and materialized period tickets behave as before; `recurring.py` and `recurring_runner.py` tests pass unchanged except for removing `force_directory`.
- [ ] No live doc, context or packaged resource links to a ticket by its old `<slug>.md` path (known: `coga-dev/current-direction`, `coga-dev/internals/compose`, `coga-dev/testing/agent-trials`, packaged `coga/calendar-reminder`; also ticket-to-ticket relative links). The Git-history recipe in `coga/tickets/discovery` is the exception.
- [ ] From a fresh clone of the converted `main`, discovery and `coga validate` pass, and this ticket hands off from implement to peer-review on the reset branch.
- [ ] Every operator-facing command (`create`, `bump`, `status`, `launch`, `validate`) on an old tree exits nonzero with the paths and the migration command on stderr, without a traceback.
- [ ] `scripts/clean-install/container.sh` finds the onboarding ticket at `coga/tasks/coga-build/ticket.md`, and still works against an older PyPI release that writes `coga-build.md`.
- [ ] The docs listed under *Docs* describe directory form as the only shape, in this PR.

### Proposed shape

**0. Cutover (owner decision 2026-12-05): rename on `main` first, no PR. Done 2026-12-05 in `36ec5dd81`; see the blackboard.** Today's code already reads directory form, so the renames can land before the code that refuses file form, and no window exists where `main` holds file-form tickets under refusing code.
- The owner (or an attended session at the owner's request) does §0 before this ticket is unblocked and launched, never the implementing agent: by then enter has already switched to the stale branch. First commit any pending ticket-state edits as their own commit, so the rename commit stays pure. On a clean `main` checkout, outside any ticket launch, `git mv` every loose `coga/tasks/**/<slug>.md` (rule in §4, parked `_v2/` included, `README.md` excluded) to `<slug>/ticket.md`. Commit only the renames, with no content edits so `--follow` history survives, and push straight to `origin/main`. Leave the untracked draft `coga/tasks/megalaunch-strands-the-checkout-on-a-ticket-branch.md` untracked, but move it too. Do not touch an unrelated local `coga/log.md` edit.
- Before committing, run `coga validate --json` and `coga status` with the old code to confirm they still pass on the converted tree.
- This is a one-off `git mv` loop, not the `bootstrap/migrate` ticket, which does not exist yet. On this repo the migration later reports nothing to do.
- Only `coga/tasks/**` moves here. Fixtures and the packaged `coga-build` ticket move in the PR, because code and tests reference them.
- Ticket refs do not change, so this ticket keeps its ref and resolves at `simplify/log/1-make-every-ticket-directory-form/ticket.md`.
- This ticket's branch `coga/simplify-log-1-make-every-ticket-directory-form` has no commits of its own, but its tree is file-form. Before implement starts, reset it to the converted `main` (local and `origin`), or delete it so enter recreates it. Otherwise enter carries the directory-form ticket onto a file-form tree and discovery reports a duplicate slug.
- Other ticket branches (owner decision 2026-12-05, option a): in the same pass, rebase every live ticket's branch that has commits of its own (`simplify/1`, `simplify/3`, `simplify/6`, `simplify/7`) onto the converted `main` and force-push it with lease. Reset live tickets' branches that have no commits of their own to `main`, local and `origin`. Ticket state is never committed on ticket branches, so the rebases bring in the renames without ticket conflicts.
- Link repairs go in a separate commit (on `main` with §0, or in the PR), never in the rename commit. They are part of done (acceptance criteria).

**1. Discovery (`src/coga/tasks.py`).**
- Drop `TaskRef.file_form` and simplify `ticket_path` and `task_dir`. Rewrite the `TaskRef` and `list_tasks` docstrings, and the `_NON_TASK_FILES` comment, for a single shape.
- In `list_tasks.walk`, collect every loose `.md` that used to become a file-form task into a `stray` list instead of calling `add`. After the walk, if `stray` is non-empty, raise `FileFormTaskError(stray)`. Duplicate detection stays for directory tasks.
- Add `class TaskLayoutError(Exception)` and make `DuplicateTaskSlugError` and `FileFormTaskError` subclass it. `FileFormTaskError.__str__` lists the paths relative to the tasks root, then gives the migration command.
- Add the pure classifier `loose_ticket_paths(rel_paths, *, include_parked) -> list[str]` here. It has three consumers (`list_tasks`, the migration, `ticket-enter`), so it is core infra under the microkernel rule. `list_tasks` and enter use `include_parked=False`; the migration uses `True`.
- CLI front door: `commands/create.py`, `commands/bump.py`, `launch`, and the packaged `bootstrap/status/ticket.py` catch `TaskLayoutError` and exit through their normal error path, not a traceback. `validate.run` and `validate.validate_task` both return a structured issue.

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

**4. Migration (`bootstrap/migrate`, new packaged command ticket).** Owner decision 2026-12-05: not a `coga_edge` module. `simplify/2-dissolve-coga-edge-into-ticket-and-skill-code` removes `coga_edge` and turns the existing migrations into `bootstrap/migrate-*/{ticket.md,ticket.py}` command tickets. This one follows that shape now so ticket 2 does not have to move it.
- Files: `src/coga/resources/templates/coga/bootstrap/migrate/{ticket.md,ticket.py}`. `ticket.py` is the headless phase that `coga launch` runs, with no agent phase. Model it on `bootstrap/retire/ticket.py` or `bootstrap/recurring-list/ticket.py` (packaged `ticket.py` with its own logic); `coga/script-tickets` owns the invocation, streams and help contract (cited, not attached). Add it to `tests/required_package_resources.txt`.
- Invocation: `coga launch bootstrap/migrate -- [--apply]`, run from the checkout holding ticket state, after upgrading. `ticket.md` documents it.
- It must run on a tree `list_tasks` refuses. `tasks.resolve_target` resolves `bootstrap/<name>` through `resolve_bootstrap` without discovery, but check every other `list_tasks` call on the launch path (the onboarding fallback in `launch`, composition, logging) and keep them off the bootstrap path. Test it on a file-form tree.
- Structure: an ordered list of steps, each with `plan(cfg) -> list[Change]` and `apply(changes)`. This ticket ships one step, `tickets-to-directories`; ticket 5 adds the log steps.
- Plan: walk `tasks_dir(cfg)` and classify with `tasks.loose_ticket_paths(..., include_parked=True)`. It descends into `_`-prefixed directories (parked trees such as `_v2/`) and skips `_`-prefixed files. Every loose `.md` other than `README.md` or `ticket.md`, outside a directory that holds `ticket.md`, plans a move `X/<slug>.md → X/<slug>/ticket.md`. It must not call `list_tasks`. It does not follow directory symlinks, and it reports a symlinked ticket as a conflict instead of moving it.
- Conflict: `X/<slug>` already exists, as a file or a directory. A plain group directory of the same name would swallow its children into a task. Report every conflict. With any conflict, `--apply` writes nothing and exits 1.
- Apply: `mkdir X/<slug>` and `os.replace` the file into it. It does not use Git, which keeps the Coga-works-without-Git principle; Git sees the renames when the user stages them. It writes no log line, since the ref is unchanged, and makes no commit.
- Output: one line per planned or applied move, a conflict section, a final count, and "nothing to do" when the plan is empty. Report mode exits 0, or 1 when there are conflicts.
- Tests (`tests/test_migrate.py`): report-only, apply, idempotent second run, parked tree, conflict refusal, `README.md` left alone, an already-converted task with a Markdown attachment left untouched, and running through `coga launch` on a refused tree.

**5. Ticket branches (`git/ticket-enter/run.py`, `enter()`).** A ticket branch cut before this PR still tracks every ticket as `<slug>.md`. Checking it out puts ~240 file-form tickets in the work tree, and every `coga` command then refuses.
- Recommended behavior: after `enter()` ends on the recorded branch (both the early "already on the branch" return and the `switch_carrying` path), check `git ls-tree -r --name-only HEAD -- <tasks_rel>` with `tasks.loose_ticket_paths(..., include_parked=False)`.
- Owner decision 2026-12-05: refuse, do not rebase or merge automatically.
- Preflight the target before switching. When the recorded branch exists (local, or remote-tracking), run the `ls-tree` check on it before `switch_carrying`, so a refusal leaves the checkout on the starting branch with the live ticket, attachments, log and unrelated changes intact. Keep the post-switch check for the "already on the branch" case.
- If any path is file-form, raise `TicketGitError` naming the branch and the recovery. From the starting branch: `git switch <branch> && git rebase <base>` (or `git merge <remote>/<base>` for a branch with a pushed PR), then switch back and launch again. Ticket state is not committed on the branch, so this needs no Coga command and works while discovery refuses. Specify and test this recovery, not only the refusal exit code.
- The refusal fails the step before an agent starts.
- When the checkout is already on a stale branch, `tasks.resolve_task` raises `FileFormTaskError` before enter runs. `FileFormTaskError` must then detect a `coga/*` HEAD and give the switch-back-or-rebase recovery instead of the migration command, because running the migration on a ticket branch converts its tree as uncommitted renames or hits a conflict with the carried `<slug>/`.
- Ticket state is never committed on the ticket branch (`ticket-exit`'s `commit_code` excludes `tasks/**`), so rebasing or merging the converted base brings in the renames without ticket conflicts.
- The migration does not rewrite branches.

**6. Fixtures and the packaged ticket, in the PR.**
- Move the fixtures under `tests/fixtures/seeded-repo/coga/tasks/` and `tests/fixtures/reminders/tasks/`, and `templates/coga/tasks/coga-build.md`, with `git mv` in a rename-only commit, separate from code changes.
- `coga/tasks/**` itself was already converted on `main` by §0; the PR touches no live ticket paths.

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
- `coga/cli` or wherever bootstrap command tickets are listed (the new `bootstrap/migrate`).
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
- Ticket branches may still hold file-form copies of a ticket. §5 settles it: enter refuses, and the migration does not rewrite branches.
- The migration is named for its general purpose (`bootstrap/migrate`); ticket 5 extends it with the log steps.
- `simplify/2-dissolve-coga-edge-into-ticket-and-skill-code` (blocked at implement) removes `src/coga_edge/`. Until it lands, edit the `coga_edge` modules listed in §3 in place. Whichever ticket merges second rebases onto the other.

### Codebase facts (verified 2026-12-05 at e055ac667)

- Counts. `coga/tasks/` holds 121 live file-form tickets, 119 in the parked `_v2/` tree, and 8 directory-form tickets. None has a `<slug>.md` + `<slug>/` collision. Every loose `.md` has YAML frontmatter. The frontmatter-less `.md` files (`run-log.md`, `design.md`, `icp-draft.md`) are attachments inside task directories, so the structural rule never touches them.
- Fixtures. File-form fixtures: `tests/fixtures/seeded-repo/coga/tasks/{declined-dream-finding,blackboard-state-cleanup}.md`, `…/tasks/auto/triage-inbound-email.md`, and 11 under `tests/fixtures/reminders/tasks/{candidate,maintenance}/`.
- Branches. 58 local and 56 remote `coga/*` branches exist. Most predate this PR, so their trees are file-form.
- The current create branch. `create_task` takes the file branch unless `force_directory`. Only `recurring.py` (period tickets need `.state-snapshot.json`) and `recurring_autofix.py` pass it.
- Discovery errors. `validate.run` (around its `list_tasks` call) catches `DuplicateTaskSlugError` and reports it through `_duplicate_slug_issue`. `runner.py`, `coga_edge.phone_home` and `coga_edge.trim_log` also catch it. Those are the sites that switch to `TaskLayoutError`.
- Carry. `ticket_git.TicketPaths.carried` is the set of paths `switch_carrying`, `ticket-exit`'s publish and `ticket-enter`'s rebase snapshot all move. With `task_is_dir` gone it is always the ticket, the log, and `_task_files(with_head=True)`.
- Prior migrations. `coga_edge.migrate_in_progress` (work-tree rewrite, `--apply`) is the closest precedent for the report/apply shape; ticket 2 moves it to `bootstrap/migrate-in-progress`. `coga_edge.migrate_step_scripts` rewrites branch copies and publishes. Its `--path coga/tasks/<slug>.md` examples become stale wording; update the docstring examples to `<slug>/ticket.md`.
- Onboarding. `aliases.ONBOARDING_TASK = "coga-build"`. The packaged source is `src/coga/resources/templates/coga/tasks/coga-build.md`. `commands/update.py` lists it as a mutable managed path.
- Clean-install harness. `scripts/clean-install/container.sh` (`build_state`) reads only `coga/tasks/coga-build.md`; its harness tests use the old path too.
- Edge cases to cover. `coga_edge.validate_drift.infer_task_slug_from_blackboard` has a loose-file branch; drop it. Historical readers `coga_edge.migrate_step_scripts.ticket_slug` and `git/open-branch/run.py::task_unit` (out of scope) keep their file-form handling.
- Megalaunch. `coga_edge.megalaunch.return_to_start_branch` carries every `tasks/**` path that differs from the start branch. On a stale-tree ticket branch, that would copy ~240 `<slug>.md` files back onto a converted base. The enter refusal (spec §5) prevents megalaunch from ever being on such a branch.

<!-- coga:blackboard -->
## Dev

pr: https://github.com/FastJVM/coga/pull/1335
reviewed: 21ad301ae5d9c44bceabe70ab8548439f1dbbeb9
branch: coga/simplify-log-1-make-every-ticket-directory-form
base: main
remote: origin


## Owner decisions (2026-12-05)

All earlier Open Questions and evaluator must-fix #1 are answered, and the spec under `## Description` now reflects them:
- Cutover: rename-only commit straight to `main` before the code PR (§0). The current code already reads directory form.
- Stale ticket branches: `ticket-enter` refuses, with a preflight before switching (§5).
- Parked `_v2/`: convert it.
- `list_tasks`: hard refusal.
- Migration: packaged `bootstrap/migrate` command ticket, not `coga_edge.migrate`, matching ticket `simplify/2` (§4).

Both evaluator reviews are folded into §0, §1, §4, §5, the acceptance criteria and Context. Second-review must-fix #1 (other ticket branches) is settled as option (a) in §0.

## §0 cutover done (2026-12-05)

Done in the owner's attended authoring session, before implement was relaunched:
- Ticket-state commit `679fa9e13`, then the rename-only commit `36ec5dd81` (239 tracked `git mv`, 0 insertions/deletions; 120 live + 119 `_v2/`), pushed to `origin/main`. The untracked draft `megalaunch-strands-the-checkout-on-a-ticket-branch` was moved to `<slug>/ticket.md` and left untracked. Before the commit, the old code's `coga validate --json` reported no errors, and `coga status` showed the same 51 tasks.
- In-flight branches: a rebase failed on `simplify/1` and `simplify/7`, whose histories contain merge commits that reconcile earlier PR rebases. All four (`simplify/1`, `simplify/3`, `simplify/6`, `simplify/7`) were therefore **merged with `main`** instead (clean merges) and pushed as fast-forwards. That deviates from option (a)'s "rebase and force-push", but it rewrites no history and has the same effect. Each merged tree has no loose ticket outside `_` trees.
- 11 live tickets' branches with no commits of their own, this ticket's branch included, were fast-forwarded to `main`, local and `origin`.
- Branches of done or canceled tickets were left alone. The implementation handoff records link repairs.

## Evaluator review

Second cold review (2026-12-05), after the owner decisions. The first review's must-fix items are folded into the body.

**Verdict:** Not ready to launch yet. The code-level spec is sound and covers the old must-fix items 3 and 5 fully, and 1, 2 and 4 in part. Two problems block a launch: the §0 cutover strands every other in-flight ticket branch, and the §0 steps can't be done from inside a launch.

### Must fix before implementation
1. **The cutover breaks other ticket branches.** 15 live tickets record a `## Dev` branch. Four have unmerged commits: simplify/1, 3, 6 and 7. The others are 0 commits ahead of `main` but still hold the old tree. Between §0 and the PR merge, today's `ticket-enter/run.py::enter` switches to the recorded branch without rebasing. `switch_carrying` then puts back `<slug>/ticket.md` on a tree that still holds `<slug>.md`. The result is `DuplicateTaskSlugError`, and `megalaunch.return_to_start_branch` can carry the old files back onto `main`. §0 should reset or delete the 0-ahead branches, local and on `origin`, and rebase the four in-flight ones or explicitly accept the refusal. It should also freeze launches of other tickets, including megalaunch, until the PR merges.
2. **§0 has to be done before launch, not by the implementing agent.** Once implement launches, enter has already switched to the stale branch. The checkout isn't clean today: this ticket file and `coga/log.md` have uncommitted edits.
3. **The blocker is stale.** Open blocker `20261205T091359` proposes `coga_edge.migrate`. Resolve it with `coga unblock`.
4. **The refusal sends people on a stale branch to the wrong fix.** On a checkout already on an old ticket branch, `tasks.resolve_task` raises `FileFormTaskError` before enter runs. The refusal should detect a `coga/*` HEAD and give the switch-back-or-rebase recovery instead.
5. **Make the link repairs part of done.** Old links remain in `coga-dev/current-direction`, `coga-dev/internals/compose`, `coga-dev/testing/agent-trials` and the packaged `coga/calendar-reminder` SKILL.

### Optional recommendations
- Naming: ticket simplify/2 settles on a `bootstrap/migrate-*` family. Confirm ticket 2's wording covers a bare `bootstrap/migrate`, or pick a name inside the family.
- Model `ticket.py` on `bootstrap/retire` or `bootstrap/recurring-list`, not the `bootstrap/slack` forwarder.
- Reword the enter criterion to "never switches onto".
- Cite `coga/script-tickets`, `coga-dev/microkernel`, `coga-dev/testing`, `coga/git`; keep only principles attached.
- Scope is large but coherent; §5 is the natural split if peer review struggles, and it must merge no later than the refusal.
- Prompt size: Description 38%. Trim the blackboard once the blocker is resolved.
- Add a fresh-clone discovery check and an implement-to-peer-review handoff on the reset branch.

## Implement handoff (2026-12-05)

Commits on the branch, rebased onto `origin/main` (`a6c70b2ff`):
- `5b7bad3fd`: rename-only commit for the fixtures and the packaged `coga-build` ticket (§6).
- `cc8b18a22`: implementation, tests and docs (§1–§5, §7, §8).
- `2972532cd`: link-only repairs. That is 69 links: `<slug>.md` → `<slug>/ticket.md`, and the extra `../` that renamed tickets now need. The commit covers `coga-dev/current-direction` plus 8 files under `coga/tasks/`. Nine relative links in `_v2/` and `v1/` tickets were already broken before the rename, because their targets never existed. They are left as they were.

Notes for review:
- `cli._run_app` is the single CLI catch for `TaskLayoutError`, which exits 2. These packaged command scripts also catch it: status, show, unblock, retire, recurring-promote and recurring-list. Megalaunch's `main` catches it too.
- `FileFormTaskError` checks the current branch (`git symbolic-ref`) only on the error path. On a `coga/*` branch it gives the rebase recovery instead of the migration command.
- `ticket-enter` checks the recorded branch's tip (local, else remote-tracking) with `git ls-tree --full-tree` before `switch_carrying`, and checks `HEAD` when already on the branch. The recovery is tested end to end in `tests/test_ticket_enter_exit.py`.
- In `bootstrap/migrate`, every step is planned before any step is applied. Ticket 5's log steps may need sequential plan/apply if they depend on this step's moves.
- `validate_drift` classifies `file-form-ticket` as human-needed.
- With the owner's OK, I deleted the stale local ref `refs/worktree/coga/published`. It pointed at a missing object and was breaking every fetch.

## Peer-review corrections

Codex independently reviewed the original Claude implementation and wrote the owner-approved corrections. The initial review at `fafa355b3` reproduced unintended writes in a second workspace, under read-only launch and through a linked tasks root. First entry could create a branch whose committed tree still contained loose tickets. Parked create bypassed refusal, guided authoring emitted a traceback, validate used the wrong stream and packaged instructions still described two shapes.

The corrected migration reads the launch-selected workspace, refuses read-only apply and linked roots, and names skipped linked groups so their owning workspace can be migrated. Tests exercise those cases and the base-conversion commit required before starting a branch. CLI coverage also distinguishes a Markdown-suffixed directory from a loose ticket and a dangling ticket link. The focused CLI, Git and instruction checks passed on `21ad301ae` (70 tests). The cutover and fixture commits contain 239 and 15 exact renames respectively.

## PR

```yaml
title: Make every ticket a directory and refuse file-form tickets
author: claude
author_evidence: >-
  Claude implemented the change in an attended session with four Claude
  subagents assisting with fixture and test conversions. Codex authored
  the peer-review corrections.
head: 21ad301ae5d9c44bceabe70ab8548439f1dbbeb9
base: ad9f65f2bdfe4fdbbd214598ff7faa892c67998c
depth: deep
rationale: >-
  Directory-only discovery affects every operator command that resolves a
  ticket. Review the migration's write boundaries and the committed-tree
  checks that precede a Git branch switch.
implementation: >-
  Create, discover, carry, publish and delete tickets as directories.
  Discovery, migration and branch entry share the loose-ticket classifier.
  The migration plans all moves before writing, uses the workspace selected
  at launch and reports skipped linked groups. Branch entry checks both
  recorded branches and the starting commit for a new branch.
deviations: >-
  The base cutover merged converted main into four existing feature branches
  to preserve their history. Link repairs have a separate commit. The
  implementation session removed a broken local Git ref with owner approval.
  Peer review published the rebased ticket branch with an exact lease after
  verifying patch equivalence for all three previously published commits.
limitations: >-
  Nine pre-existing broken links in parked and v1 tickets are documented in
  the implementation handoff. The interactive megalaunch picker was reviewed
  in code. Native Windows and macOS verification is deferred to release.
files:
  coga/tasks/_v2/README.md: "Link repair after the directory-form rename (link-only commit)."
  coga/tasks/_v2/marketing/demo-hackability-ask-claude-to-add-a-command-live/ticket.md: "Link repair after the directory-form rename (link-only commit)."
  coga/tasks/run-a-workflow-step-script-that-publishes-only-the/ticket.md: "Link repair after the directory-form rename (link-only commit)."
  coga/tasks/v1/10-test-install-on-windows/ticket.md: "Link repair after the directory-form rename (link-only commit)."
  coga/tasks/v1/14-publish-coga-1-0-as-the-final-v1-step/ticket.md: "Link repair after the directory-form rename (link-only commit)."
  coga/tasks/v1/README.md: "Link repair after the directory-form rename (link-only commit)."
  coga/tasks/v1/microkernel/15-lifecycle-verbs-to-ticket-operations/ticket.md: "Link repair after the directory-form rename (link-only commit)."
  coga/tasks/v1/microkernel/README.md: "Link repair after the directory-form rename (link-only commit)."
  docs/contexts/coga-dev/codebase/SKILL.md: "Source map: one ticket shape, the shared classifier and bootstrap/migrate."
  docs/contexts/coga-dev/current-direction/SKILL.md: "Link repair after the directory-form rename (link-only commit)."
  scripts/clean-install/container.sh: "Read coga-build/ticket.md, falling back to an older release's coga-build.md."
  src/coga/blackboard.py: "Docstring for the single ticket shape."
  src/coga/cli.py: "Report TaskLayoutError from any command on stderr with exit 2, no traceback."
  src/coga/commands/init.py: "Onboarding prune and owner/agent stamping use <slug>/ticket.md only."
  src/coga/commands/update.py: "Managed onboarding scaffold is the tasks/coga-build directory."
  src/coga/create.py: "create_task always writes <slug>/ticket.md; drops force_directory; refuses beside a stray <slug>.md."
  src/coga/delete_task.py: "Always remove the task directory; refuse a non-ticket.md path."
  src/coga/launch_script.py: "Drop the file-form guard in default-script resolution."
  src/coga/logfile.py: "ref_tag_for_path no longer strips a file-form .md suffix (callers pass task directories)."
  src/coga/recurring.py: "Drop force_directory and the task_dir None raise for period tickets."
  src/coga/recurring_autofix.py: "Drop force_directory."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/blackboard/SKILL.md: "Docs: directory form is the only ticket shape."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: "Docs: directory form is the only ticket shape."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md: "Docs: directory form is the only ticket shape."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Docs: directory form is the only ticket shape."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md: "Docs: directory form is the only ticket shape."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/discovery/SKILL.md: "Docs: directory form is the only ticket shape."
  src/coga/resources/templates/coga/bootstrap/migrate/ticket.md: "New bootstrap/migrate command ticket: invocation, modes, steps."
  src/coga/resources/templates/coga/bootstrap/migrate/ticket.py: "New migration: tickets-to-directories step, report/--apply, conflicts refuse."
  src/coga/resources/templates/coga/bootstrap/recurring-list/ticket.py: "Report TaskLayoutError cleanly (exit 2, no traceback)."
  src/coga/resources/templates/coga/bootstrap/recurring-promote/promotion.py: "Attachments always travel with the promoted ticket."
  src/coga/resources/templates/coga/bootstrap/recurring-promote/ticket.py: "Report TaskLayoutError cleanly (exit 2, no traceback)."
  src/coga/resources/templates/coga/bootstrap/retire/ticket.py: "Report TaskLayoutError cleanly (exit 2, no traceback)."
  src/coga/resources/templates/coga/bootstrap/show/ticket.py: "Report TaskLayoutError cleanly (exit 2, no traceback)."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/ticket/SKILL.md: "Docs: directory form is the only ticket shape."
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-enter/run.py: "Refuse a stale-tree branch before switching (and when already on it); rebase snapshot filter drops task_is_dir."
  src/coga/resources/templates/coga/bootstrap/skills/retro/done-ticket/SKILL.md: "Docs: directory form is the only ticket shape."
  src/coga/resources/templates/coga/bootstrap/status/ticket.py: "Report TaskLayoutError cleanly (exit 2, no traceback)."
  src/coga/resources/templates/coga/bootstrap/unblock/ticket.py: "Report TaskLayoutError cleanly (exit 2, no traceback)."
  src/coga/resources/templates/coga/tasks/coga-build.md: "Rename-only move of the packaged onboarding ticket to directory form."
  src/coga/resources/templates/coga/tasks/coga-build/ticket.md: "Rename-only move of the packaged onboarding ticket to directory form."
  src/coga/runner.py: "Catch TaskLayoutError instead of DuplicateTaskSlugError."
  src/coga/task_env.py: "COGA_TASK_DIR is always the task directory."
  src/coga/tasks.py: "TaskLayoutError, FileFormTaskError, loose_ticket_paths; TaskRef loses file_form; list_tasks refuses loose tickets."
  src/coga/validate.py: "Report a file-form tree as one file-form-ticket error; drop the task_dir None guard."
  src/coga/views.py: "Fold commit times onto task directories only."
  src/coga_edge/authoring.py: "Catch TaskLayoutError; drop file-form re-resolve comments."
  src/coga_edge/megalaunch.py: "Report TaskLayoutError instead of a traceback."
  src/coga_edge/migrate_in_progress.py: "Docstring example uses <slug>/ticket.md."
  src/coga_edge/migrate_step_scripts.py: "Docstring example uses <slug>/ticket.md."
  src/coga_edge/phone_home.py: "Catch TaskLayoutError."
  src/coga_edge/ticket_git.py: "Drop task_is_dir; carried always includes attachments; refuse a ticket that is not <dir>/ticket.md."
  src/coga_edge/trim_log.py: "Catch TaskLayoutError."
  src/coga_edge/validate_drift.py: "Classify file-form-ticket; drop file-form remediation text and slug inference."
  tests/fixtures/authoring_cancellation.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/fixtures/reminders/tasks/candidate/patent-cand-granted.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/candidate/patent-cand-granted/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/candidate/patent-cand-inwindow.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/candidate/patent-cand-inwindow/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/candidate/patent-cand-needsfiling.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/candidate/patent-cand-needsfiling/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/candidate/patent-cand-unreadable.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/candidate/patent-cand-unreadable/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/candidate/patent-idea-lookalike.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/candidate/patent-idea-lookalike/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/maintenance/not-a-patent.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/maintenance/not-a-patent/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/maintenance/patent-between.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/maintenance/patent-between/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/maintenance/patent-nograntdate.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/maintenance/patent-nograntdate/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/maintenance/patent-w1-paid.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/maintenance/patent-w1-paid/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/maintenance/patent-w1-unpaid.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/maintenance/patent-w1-unpaid/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/maintenance/patent-w2-flag.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/reminders/tasks/maintenance/patent-w2-flag/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/seeded-repo/coga/tasks/auto/triage-inbound-email.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/seeded-repo/coga/tasks/auto/triage-inbound-email/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/seeded-repo/coga/tasks/blackboard-state-cleanup.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/seeded-repo/coga/tasks/blackboard-state-cleanup/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/seeded-repo/coga/tasks/declined-dream-finding.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/fixtures/seeded-repo/coga/tasks/declined-dream-finding/ticket.md: "Rename-only fixture/packaged ticket conversion to <slug>/ticket.md."
  tests/required_package_resources.txt: "Require bootstrap/migrate and the moved coga-build ticket."
  tests/test_authoring.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_blocker_reminders.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_bootstrap_ticket_skill_template.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_clean_install_harness.py: "Stub seeds coga-build/ticket.md; cover the older file-form release path."
  tests/test_commands.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_compose.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_create.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_done_marker_emission.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_dream_validate_drift.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_init.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_launch.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_launch_restart.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_launch_script.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_log_retention.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_logfile.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_mark.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_megalaunch.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_migrate.py: "Migration report/apply/idempotency/conflicts/symlink and front-door refusals on a file-form tree."
  tests/test_migrate_in_progress.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_migrate_step_scripts.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_notification_messages.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_open_pr.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_owner.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_packaging.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_recurring.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_retire.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_run_state.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_runner.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_smoke.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_status.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_tasks.py: "Refusal, classifier and single-shape TaskRef tests replace file-form discovery."
  tests/test_telemetry.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_ticket.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_ticket_enter_exit.py: "Stale-tree branch refusal, recovery and converted-branch tests."
  tests/test_trim_log.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  tests/test_validate.py: "Tests write and read <slug>/ticket.md; file-form assertions converted or removed."
  docs/contexts/coga-dev/project-stage/SKILL.md: "Identify the packaged ticket migration as a bounded compatibility change."
  src/coga/resources/prompt.md: "Tell every launched agent where to find the ticket and its attachments."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/SKILL.md: "Describe final validation of the directory ticket."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/knowledge-scan/SKILL.md: "Search ticket.md files across the live tree when checking for an open owner."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/tasks/validate-drift/SKILL.md: "Identify the files that receive blackboard fence repairs."
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-enter/SKILL.md: "Describe the layout check on a resumed branch."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Search current ticket paths during reconciliation."
  tests/test_dream_worker_templates.py: "Verify the whole-tree ticket search in the shipped scan instructions."
  tests/test_retro_skill_template.py: "Verify the directory-ticket example in the inbound reference check."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 21ad301ae5d9c44bceabe70ab8548439f1dbbeb9
  base: ad9f65f2bdfe4fdbbd214598ff7faa892c67998c
  detail: >-
    Codex reviewed the complete branch diff, independently of the original
    Claude session, and reproduced the migration and branch-entry failures
    in disposable workspaces. Codex authored and reviewed the corrections
    and verified the resulting head. No outstanding review findings.
checks:
  - command: "TERM=dumb PYTHONPATH=\"$PWD/src\" TMPDIR=\"$TMPDIR/verified-suite\" .venv/bin/python -m pytest -q -p no:cacheprovider"
    status: passed
    head: 21ad301ae5d9c44bceabe70ab8548439f1dbbeb9
    base: ad9f65f2bdfe4fdbbd214598ff7faa892c67998c
    detail: "Pop!_OS 24.04 LTS on Linux, Python 3.12.12. 3230 passed, 29 skipped in 201.78s (0:03:21)."
  - command: "TERM=dumb PYTHONPATH=\"$PWD/src\" .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_migrate.py tests/test_ticket_enter_exit.py tests/test_dream_worker_templates.py tests/test_retro_skill_template.py"
    status: passed
    head: 21ad301ae5d9c44bceabe70ab8548439f1dbbeb9
    base: ad9f65f2bdfe4fdbbd214598ff7faa892c67998c
    detail: "Pop!_OS 24.04 LTS on Linux, Python 3.12.12. 70 passed in 22.30s."
  - command: "PYTHONPATH=\"$PWD/src\" .venv/bin/python -m coga.cli validate --json"
    status: passed
    head: 21ad301ae5d9c44bceabe70ab8548439f1dbbeb9
    base: ad9f65f2bdfe4fdbbd214598ff7faa892c67998c
    detail: "Validated 124 tasks with zero errors and 77 warnings. A fresh clone of converted main at the recorded base discovered 123 tasks and passed validation with the reviewed package."
  - command: "PYTHONPATH=\"$PWD/src\" .venv/bin/python -m coga.cli launch bootstrap/migrate"
    status: passed
    head: 21ad301ae5d9c44bceabe70ab8548439f1dbbeb9
    base: ad9f65f2bdfe4fdbbd214598ff7faa892c67998c
    detail: "Exit 0. Nothing to do in this checkout."
  - command: "git diff --check origin/main...HEAD"
    status: passed
    head: 21ad301ae5d9c44bceabe70ab8548439f1dbbeb9
    base: ad9f65f2bdfe4fdbbd214598ff7faa892c67998c
    detail: "Clean."
  - command: "rg -n \"file_form|task_is_dir|force_directory\" src"
    status: passed
    head: 21ad301ae5d9c44bceabe70ab8548439f1dbbeb9
    base: ad9f65f2bdfe4fdbbd214598ff7faa892c67998c
    detail: "No matches."
```

## Blockers

- [x] [2026-12-05 09:13] [agent:claude] id=20261205T091359 The gate advanced to implement without answers to the evaluator's must-fix #1 or Open Questions 1-4, and the spec is unchanged. Please decide how this PR's ~240 coga/tasks renames reach main. My proposal (see the blackboard section 'Implement step: blocked'): the branch carries code, fixtures and docs only, and you run 'python -m coga_edge.migrate --apply' on a clean main after merge. Also confirm or override the defaults: refuse stale branches, convert _v2/, hard refusal in list_tasks, module name coga_edge.migrate.
  resolved: [2026-12-05 11:23] [human:nicktoper] Owner decisions recorded in the spec and blackboard (2026-12-05): renames go straight to main before the PR (§0, done by the owner session, with in-flight branches rebased); refuse stale branches; convert _v2/; hard refusal in list_tasks; migration is the packaged bootstrap/migrate command ticket.
