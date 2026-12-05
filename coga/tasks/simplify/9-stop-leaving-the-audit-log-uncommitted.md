---
title: 9 Publish all coga state to main at session end
status: active
owner: nicktoper
contexts:
- coga-dev/principles
- coga/git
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
step: 3 (review-design)
agent: claude
---

## Description

Ordinary Coga use leaves `coga/` state uncommitted: `coga/log.md` lines with nothing that ever publishes them, and new draft tickets from `coga create` that nothing commits. It causes a steady stream of small problems (dirty-tree refusals, diverged bases, hand commits). Owner decision (2026-12-04): "push to main in general — each time at end of session we want to push all `coga/*` to main." Design and implement that rule: at the end of every Coga session (each launch, including bootstrap launches, script tickets and recurring runs, and each state-writing command), every change under `coga/` is committed and pushed to the base, without touching code or the current branch. Recurring jobs that file tickets (autofix, upstream-coga) rely on it to publish their drafts. Done when, after a representative session (create a draft, `coga ticket`, a bootstrap launch such as `coga chat` or `bootstrap/unblock`, a launch whose step exits, and usage recording), `git status` shows nothing under `coga/` modified or untracked once the session's last command has finished, and `<remote>/<base>` has those changes, with tests covering each source listed under Diagnosis and a session run from a feature branch. Lines written after a ticket's last exit (the final `script exited` and usage lines, and anything on a `done`/`canceled` ticket) must have a named publisher too; "they wait" is not an acceptable end state.

The design: a **session exit** step script. When the outermost `coga` process for a repo finishes, the kernel runs one packaged script, `git/session-exit`, the way it runs a workflow's `exit:`. That script publishes every unpublished Coga **state** path as one commit on `<remote>/<base>`, built in a temporary index the way `publish_ticket` builds one, and then catches the local base up. Every log writer is covered without naming it, because every writer runs inside some outermost `coga` process. Lines written after a ticket's last exit included: the `script exited` and usage lines are written by the launching process before it exits, so that same process's session exit is their named publisher. The kernel stays Git-free: it only runs a script.

### Acceptance criteria

- [ ] **Hook.** `coga.cli.main` runs the session exit once, after the dispatched command has finished (normal return, `SystemExit`, or exception, including `KeyboardInterrupt`), when all of these hold: a config loaded; the command is not help/version, not a read-only launch (`_read_only_launch_requested`), not `uninstall`, and not `coga sync` (which runs it itself); and the process is the **outermost** for its repo. The outermost process sets `COGA_SESSION_ROOT=<resolved cfg.repo_root>` in `os.environ` before dispatch, and a process that inherits the same value skips the hook. A different value (`coga recurring --all` children in other repos) does not skip. So an agent's `coga bump` inside a launch does not publish; the launching `coga launch` does, after its usage line.
- [ ] **Megalaunch** publishes after every queue item. It runs launches in-process, so without this a long queue publishes only at the end. The call goes after `_launch_until_stop` returns for an item and before the next item is selected. A failure there is reported in the run summary and the item's result line, and does not stop the queue.
- [ ] **Configurable, local-first.** The script ref is `[session] exit` in `coga.toml`, default `"git/session-exit"`. `exit = ""` disables it (a repo not using Git). The ref resolves local-first like other step scripts. The packaged skill ships at `src/coga/resources/templates/coga/bootstrap/skills/git/session-exit/{SKILL.md,run.py}` and is listed in `tests/required_package_resources.txt`.
- [ ] **Scope: CLI-owned state only.** Published:
  - every path under `<coga root>/tasks/` that is modified, added, untracked (non-ignored) or deleted relative to `HEAD`, as whole files (tickets and attachments);
  - `<coga root>/log.md`, merged by lines (below);
  - for each `<coga root>/recurring/<name>/ticket.md`, the **blackboard region only**: the remote's text above the fence plus the local text from the fence on. This matches simplify/1's template rule.

  Never published: code, `coga.toml`, `coga.local.toml`, `<coga root>/context.md`, `contexts/`, `skills/`, `workflows/`, recurring definitions (template text above the fence, `ticket.py`, `jobs.toml`, other template files), and anything outside the Coga root. Definitions change behavior for everyone and go through ordinary commits or PRs. A hand edit to a ticket body under `tasks/` is ticket state and is published.
- [ ] **Commit construction.** `git fetch <remote> <base>`, then build in a temporary `GIT_INDEX_FILE` read from `<remote>/<base>`. Make one commit with message `coga: session state` (plus a `Refs:` line listing the touched task refs) and parent `<remote>/<base>`. Push it as `<oid>:refs/heads/<base>`. The checkout's `HEAD`, current branch and real index are never touched. When the tree equals the parent's, nothing is committed.
- [ ] **Base and remote.** Remote: the current branch's upstream remote, else `origin`, else none. Base: the remote's default branch, using the same rule as `recurring_checkout._expected_base` (local `<remote>/HEAD`, then `ls-remote --symref`). With no remote, or outside a Git work tree, the script prints that nothing was published and exits 0. If the base can't be determined, it fails loud with the `git remote set-head` hint.
- [ ] **Log merge.**
  - Inputs: `R`, the reference log the working log grew from; `W`, the working log; `T`, the remote tip's log. `R` is `refs/heads/<base>:log.md` if `W` starts with it (base checkout, or a ticket branch that carries the log), else `HEAD:log.md` if `W` starts with that (a plain feature branch), else `HEAD:log.md` (a local rewrite such as trim).
  - `added` is the lines of `W` not accounted for by `R`, counted as a multiset and kept in `W` order. `removed` is the lines of `R` missing from `W`, also counted as a multiset.
  - Result: `T` with `removed` copies dropped, then each `added` line appended `max(0, w(L) − max(t(L), r(L)))` times, where `w`, `t` and `r` count line `L` in `W`, `T` and `R`.
  - So no line already on the remote is duplicated, including lines `git/ticket-exit`'s `merged_log` or simplify/1's runner already published. Two identical same-minute lines both survive. A local trim's removals publish. A remote trim is never undone by an old local copy.
  - Order guarantee: the remote's existing order, then this checkout's new lines in local append order. Order is **append order, not timestamp order**.
- [ ] **Whole-file conflicts.** For each candidate task path, compare against `B`, the blob at `refs/heads/<base>` (fall back to `merge-base(HEAD, <remote>/<base>)` when there is no local base branch). If the remote blob differs from both `B` and the working blob, the publish refuses. It names every conflicting path, pushes nothing, and leaves local state intact. Otherwise the working content wins. A carried ticket on a ticket branch therefore does not false-conflict: local base holds its last published version.
- [ ] **Local catch-up.** After a successful push:
  - On `<base>`, fast-forward the way `fast_forward_base` does, carrying **all** published state paths rather than one ticket's `carried` set. The pre-fast-forward check becomes "every working log line is present in the published log", which holds by construction; it replaces the prefix-extension refusal for this caller.
  - When writing the log back, re-read the file and keep any bytes appended after the snapshot read, so a concurrent `append_log` is never lost (the same rule as `replace_log`).
  - On another branch, move `refs/heads/<base>` with `update-ref` when it is an ancestor and not checked out elsewhere. Otherwise warn as today; a warning does not fail the publish.
- [ ] **Concurrency.**
  - Publishers in one repository are serialized by an exclusive lock file in `git rev-parse --git-common-dir` (`coga-session-publish.lock`, an OS file lock via `coga.oscompat.lock_fd`; wait up to 60 s, then fail loud).
  - A push rejected as non-fast-forward is rebuilt from a fresh fetch and pushed again, at most 3 attempts in all. The commit is a pure function of the remote tip and local state, so a rebuild is safe.
  - Any other Git failure stops at once with Git's message, as today.
  - Two megalaunch processes ending items at the same time both land, with no duplicated or lost line (tested).
- [ ] **Cheap no-op.** Before fetching, the script compares candidate paths and log lines against the local `refs/remotes/<remote>/<base>`. When nothing is unpublished it exits 0 with no network call. A plain `coga validate` on a clean checkout spawns the script but never fetches.
- [ ] **Fail loud, named retry.**
  - On failure the script exits non-zero after printing `session-exit: <cause>; state left unpublished — run \`coga sync\` to retry`.
  - `cli.main` then exits with the script's code when the command itself succeeded, and keeps the command's own non-zero code otherwise. The unpublished working state is the record. Nothing is dropped.
  - The next session end, or `coga sync` with **no argument** (new: runs the session exit now and exits with its code), retries. `coga sync <ticket>` is unchanged.
- [ ] **End state.**
  - When the session ends on `<base>` (always true after a step change in the branch workflows, since `git/ticket-exit` returns to base) and the publish succeeds, `git status --porcelain -- <coga root>/tasks <coga root>/log.md` is empty, recurring template blackboard regions match the remote, and `<remote>/<base>` has every change.
  - On any other branch, every state path differs from `<remote>/<base>` by nothing. A helper `unpublished_state()` returns empty, but Git still lists those paths as modified there, by design (see Open Questions).
- [ ] **Tests** (new `tests/test_session_exit.py`, bare-remote clones as in `tests/test_ticket_enter_exit.py` / `tests/test_recurring_enter_exit.py`; real `coga` subprocesses for hook behavior; tests clear `COGA_SESSION_ROOT`). Each Diagnosis source and case:
  1. `coga create` draft published (untracked file now on remote, tree clean).
  2. `coga ticket` (`bootstrap/ticket` launch with a fake agent) and a bootstrap launch (`coga chat` / `bootstrap/orient`) plus `bootstrap/unblock` lines published.
  3. A launch whose agent runs `coga bump` on a `git/ticket-exit` workflow. The nested bump does not run the session exit (assert one session commit). The usage line written afterwards is published, and the tree is clean on base.
  4. A script ticket whose `script exited with code N` line lands after its exit script is published, including when the script marked the ticket `done`.
  5. A `direct/body` ticket (no `exit:`) through `coga mark done`.
  6. `coga owner`, `coga mark canceled`, and a Slack/notification line (stub webhook).
  7. A recurring sweep whose job files a draft ticket (the autofix/upstream-coga shape) and writes outcome lines.
  8. `migrate_in_progress`/`phone_home`-style writers run inside a `coga` process (one representative test via the recurring sweep is enough).
  9. **Feature-branch session:** on a non-`coga/` branch, `coga create` publishes to `<remote>/main` without switching branch or moving `HEAD`, and the feature branch gains no commit.
  10. No duplicate lines after `git/ticket-exit` published some of the same lines, and two identical same-minute lines both survive.
  11. Trim: a local `replace_log` removal publishes, and a remote trim is not undone by a stale local copy.
  12. The fast-forward carries pending appends, and a concurrent append during catch-up survives.
  13. Two concurrent publishers (threads or processes) against one bare remote.
  14. Rejected push, then `coga sync` with no argument recovers, and the CLI exit code was non-zero.
  15. Whole-file conflict refusal.
  16. Nested `coga` skips while a different repo root does not.
  17. Read-only launch and `--help` never run the script.
  18. No-remote and non-Git checkouts succeed quietly.
- [ ] **Docs, same PR.**
  - `coga/git`: new "Session publish" section; "Shared audit log" rewritten for the merge rule and order guarantee; the "nothing retries" exception for non-fast-forward rebuilds; `coga sync` without an argument.
  - `coga/configuration`: `[session] exit`.
  - `coga/cli`: `sync` usage.
  - `coga/megalaunch`: per-item publish.
  - `coga/usage`: usage lines stay in the log and publish at session end.
  - `coga/recurring`: the session exit publishes template state and outcome lines.
  - `templates/coga/recurring/trim-log/ticket.md` and its `operations.md`: replace "There is no publication… commit the result with ordinary Git" with the session exit.
  - `coga-dev/codebase`: the new module.

### Proposed shape

1. **Kernel, `src/coga/session_exit.py` (new, small).**
   - `SESSION_ROOT_ENV = "COGA_SESSION_ROOT"`.
   - `session_exit_ref(cfg) -> str | None` reads `cfg` `[session] exit`.
   - `run_session_exit(cfg) -> int`: open `run_state.launch_tmp_scope(cfg, sweep=False)` and copy the skill with `launch_script.prepare_launch_hook` (already ref-generic). Run `python run.py` with `cwd=host_repo_root(cfg)` and an env carrying `COGA_COGA_OS_ROOT` (the env `ticket_git.ticket_paths()` already reads) plus the tmp env from `apply_tmp_env`, and no ticket env. Return the code.
   - This is the ticket-free sibling of `launch_script.run_launch_hook`, which requires a `TaskRef` (it calls `read_ticket`/`apply_task_env`), so it cannot be reused as is. Factor the shared subprocess call out of it rather than duplicating it.
   - Add the config key in `coga/config.py` (`Config.session_exit`, default `"git/session-exit"`).
2. **`src/coga/cli.py` `main()`.**
   - Wrap both `app()` dispatch sites after config load (the `deferred_done_marker()` block and the non-read-only path) in a `try/finally` that captures the `SystemExit` code.
   - Decide eligibility (criteria above), set `COGA_SESSION_ROOT` before dispatch when outermost, call `run_session_exit(cfg)` after, and combine exit codes.
   - Keep it inside the `deferred_done_marker()` block so a supervised parent never sees "done" before the publish finishes.
3. **`coga sync`, `src/coga/commands/sync.py`.** Make the `task` argument optional. With none, call `run_session_exit` and exit with its code. Typer's `Optional[str] = typer.Argument(None)`.
4. **Edge, `src/coga_edge/ticket_git.py`.** Add, next to `publish_ticket` and `fast_forward_base` and sharing their helpers (`out`, `git`, `run_op`, `ref_tip`, `is_ancestor`, `save_carried_files` / `clear_carried_changes` / `restore_carried_files`):
   - `StatePaths` (top, coga-root-relative `tasks_rel`, `log_rel`, `recurring_rel`) and `state_paths()` built from `COGA_COGA_OS_ROOT`.
   - `candidate_state_paths()`: `git status --porcelain=v1 -z --untracked-files=all` over the scope pathspecs, plus recurring `*/ticket.md`.
   - `merged_state_log(reference, working, remote) -> str`: the multiset rule. Keep `merged_log` for `git/ticket-exit`; both must agree on dedupe (tested together).
   - `publish_state(paths, *, remote, base) -> str | None`: fetch, temp index, conflict check, recurring region splice, log blob, commit-tree, push with the 3-attempt non-fast-forward rebuild.
   - `catch_up_base(paths, base, commit)`: a generalization of `fast_forward_base` over all published paths, with the re-read-and-keep-suffix log write.
   - `unpublished_state(paths, remote, base) -> list[str]`: local-only check for the cheap no-op and the end-state test.
   - A small `publish_lock()` context manager built on `coga.oscompat.lock_fd` / `unlock_fd` (already cross-platform: `fcntl.flock` / `msvcrt.locking`), so a lock held by a dead process is released by the OS. Wait with bounded non-blocking retries.
   - If simplify/1 has landed, reuse its template-region publish helper instead of writing a second one.
5. **Packaged skill `git/session-exit`.** `run.py` mirrors `git/recurring-exit/run.py`: not a work tree or no remote means report and exit 0; otherwise `with publish_lock(): publish_state(...)`, then `catch_up_base`. `TicketGitError` exits 1 and other errors exit 2, each with the `coga sync` hint. `SKILL.md` states the contract and links `coga/git`.
6. **Megalaunch, `src/coga_edge/megalaunch.py`.** After `_launch_until_stop(...)` returns in the per-item path, call `coga.session_exit.run_session_exit(cfg)`. Record a failure on the item's `MegalaunchResult` detail and continue.
7. **Docs and the trim-log template text** as listed in the acceptance criteria.
8. **Order of work:** edge publisher and its unit tests (log merge, conflict, concurrency) → skill → kernel hook and `coga sync` → megalaunch → end-to-end CLI tests → docs.

### Out of scope

- Simplifying `git/ticket-exit` or `git/recurring-exit`. Both keep their per-ticket publish unchanged. After this lands, `git/ticket-exit` steps 2–3 (`publish_ticket` + `fast_forward_base`) become redundant with the session exit and can shrink to "commit code, push branch, switch back". That removal, and making branch switches carry already-published state, belong to `simplify/4-design-git-handling-of-ticket-state`.
- Removing simplify/1's runner commit (`_publish_recurring_state`) or simplify/7's `coga/log.md` exemption. The session exit subsumes the runner commit's effect, and both stay correct because log reconciliation is by content. A follow-up may delete the runner commit.
- Moving usage or system JSON out of `coga/log.md`. Usage readers (`usage.load_records`) and trim retention stay as they are; the lines just get published.
- Publishing definitions (contexts, skills, workflows, `coga.toml`, recurring definitions) or anything a promote/retire flow writes outside `tasks/` and recurring blackboards.
- Making `git status` clean on a non-base branch (see Open Questions).
- Changing trim-log's compaction race (`replace_log` still refuses a changed prefix).

## Context

### Diagnosis (2026-12-04, verified at design)

- `logfile.append_log` writers: `create.create_task`, `mark` (5 sites), `bump`, `commands.mark` (stateless done), `launch.spawn_agent_session` (launch line), `launch_script` (`launched as a script`, then `script exited with code N` after the child returns), `usage.append_record` (called from `usage.capture_session` in `spawn_agent_session`'s `finally`, after the agent exits), `notification.slack`, `coga_edge.slack`, `recurring`, `recurring_runner`, `coga_edge.megalaunch`, `coga_edge.phone_home`, `coga_edge.migrate_in_progress`, `commands.owner`, `commands.init`, `bootstrap/unblock/ticket.py`, `bootstrap/recurring-promote/promotion.py`. Every one runs inside a `coga` process started through `coga.cli:main` (the console script in `pyproject.toml`), either directly or as a launched script or step script. That is why one hook at the outermost process covers all of them.
- The only publisher today is a workflow `exit:` script. `coga_edge.ticket_git.publish_ticket` commits `merged_log(base, local, slug)`: the base log plus **this slug's** local lines only. `fast_forward_base` carries other pending appends forward in the working tree, and refuses when the working log is not a prefix extension of the old local base's log. Lines from refs that never run an exit, lines written after the last exit, and lines on `done`/`canceled` tickets stay dirty. This was confirmed on this checkout: `git diff coga/log.md` shows 4 `script exited with code 0` lines plus a megalaunch line.
- `coga sync <ticket>` (`commands/sync.py`) only runs a ticket workflow's `exit` script; with none it exits 2.
- Git refuses `git checkout <base>` from a branch whose working copy of a path differs from `HEAD`, **even when the bytes already equal the target's** (verified in a scratch repo, for both a modified tracked file and an untracked file). Publishing alone therefore cannot make a non-base branch clean.

### Code map

- `src/coga/cli.py` `main()`: alias expansion, `_read_only_launch_requested`, and the `deferred_done_marker()` block around `app()`. Every command ends here.
- `src/coga/repl_supervisor.py` `deferred_done_marker()`: holds the session-done sentinel until the command block exits.
- `src/coga/step_scripts.py`: `run_step_script` → `_run` → `launch_script.prepare_launch_hook` / `run_launch_hook`; `run_exit_script` keeps the `## Step exit failure` record. This is the model for running a skill's `run.py` without Git in the kernel.
- `src/coga_edge/ticket_git.py`: `ticket_paths()` reads `COGA_COGA_OS_ROOT`, `COGA_TASK_TICKET` and `COGA_TASK_DIR`. Also `_task_files`, `publish_ticket` (temp index from `<remote>/<base>`, `commit-tree`, push `<oid>:refs/heads/<base>`, `update-ref` of the tracking ref), `fast_forward_base`, `merged_log`, and the carry helpers.
- `src/coga/resources/templates/coga/bootstrap/skills/git/{ticket-exit,recurring-exit}/run.py`: the existing exit scripts that the new `git/session-exit/run.py` should mirror.
- `src/coga/recurring_checkout.py` `_expected_base` and `base_remote`: base and remote discovery (simplify/7's PR #1334 touches this module; rebase onto it).
- `src/coga/logfile.py` `append_log` (O_APPEND single write) and `replace_log` (trim compaction; keeps bytes appended since planning).
- `src/coga_edge/megalaunch.py`: in-process queue. `_launch_until_stop` wraps `_launch_chain` per item.
- `src/coga/launch.py` `spawn_agent_session`: launch log line before spawn, usage capture in `finally`.
- `src/coga/launch_script.py`: script phase, the `script exited` line after the child.
- `.gitattributes` in `coga/` sets `/log.md merge=union`.

### Related

- `simplify/1-simplify-recurring-around-copied-run-tickets` (PR #1332, open) adds a runner commit for template blackboard regions and outcome lines. The session exit publishes the same state by the same rules. Whichever lands second reconciles: reuse its template-region helper here, and content dedupe keeps lines single.
- `simplify/7-prepare-recurring-checkout-and-dedupe-all-by-rep` (PR #1334, open) exempts `coga/log.md` from the recurring dirty-checkout refusal. It stays valid.
- `simplify/4-design-git-handling-of-ticket-state` owns branch-switch frictions and any simplification of `git/ticket-exit`; it must not redesign the publication defined here.
- `simplify/6-remove-recurring-clone-scope` and `simplify/8-turn-recurring-autofix-into-an-ordinary-job` file drafts from recurring runs. The sweep process's session exit publishes them.
- `coga/git` ("Shared audit log", "Branch step scripts", "Manual publish: coga sync") is the topic this ticket changes.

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
## Dev

branch: coga/simplify-9-stop-leaving-the-audit-log-uncommitte
base: main
remote: origin

## Open Questions

1. **Non-base branch cleanliness.** The acceptance sentence asks `git status` to show nothing under `coga/` after a session "run from a feature branch". Git cannot do that without committing ticket state to the branch, which `coga/git` forbids, or deleting the local copy the user is working with. Git also refuses `git checkout main` while those already-published paths differ from the branch, even byte-identical ones (verified). Proposed: on a non-base branch, "done" means `<remote>/<base>` has every change (`unpublished_state()` is empty), not a clean `git status`. Making branch switches carry already-published state belongs to simplify/4. Owner: accept, or require something stronger here?
2. **"All `coga/*`" vs definitions.** The owner said "push all `coga/*`". The spec publishes only CLI-owned state: `tasks/**`, `log.md`, and recurring template blackboard regions. Definitions (`coga.toml`, `context.md`, contexts, skills, workflows, recurring definitions and `ticket.py`) still go through ordinary commits or PRs, because auto-pushing a half-edited workflow to main changes behavior for everyone. Owner: confirm the exclusion, or include definitions too?
3. **Other tickets' files in one commit.** The ticket's constraint says a publication carries no other ticket's files. The owner's rule ("every change under `coga/`") requires the session commit to carry every ticket's pending state. The spec keeps the per-ticket contract for `git/ticket-exit` and `git/recurring-exit`, and gives the session exit a separate, explicitly all-state contract. A half-saved hand edit to another ticket in the same checkout is published at session end, unless it conflicts with a newer remote version (then the publish refuses). Owner: acceptable?
4. **Exit code.** A failed publish makes an otherwise successful command exit non-zero ("fail loud"). The alternative is warn-only, with exit 0. Owner: keep non-zero?
5. **Config key.** The spec adds `[session] exit = "git/session-exit"` so a non-Git repo can disable it and a repo can swap it. The alternative is no key, with only a local-first skill override. Owner: OK to add the key?


## Evaluator review

**Owner decision requested before implementation.** One session hook is a coherent change. The frozen workflow puts approval with the owner, the required sections compose, and keeping Git operations in the packaged script fits the attached principles and Git context. The current acceptance rules can lose an audit event or overwrite a newer ticket.

### Must fix, in priority order

1. **Decide how to identify a log occurrence across publishes.** For a line absent from the common reference, two independent clones can each append it once. The second publisher sees counts `R=0, W=1, T=1`. The formula leaves one copy. A retry of the first publication has exactly those inputs and *should* leave one copy. No function of those three texts can satisfy both results. Removals have a retry problem too. With two identical lines in the reference, trimming one locally and retrying against a tip that already contains the trim drops the last copy. The existing per-ticket path can discard evidence before session exit runs. In a direct call, `coga_edge.ticket_git.merged_log(L, L+L, slug)` returned one occurrence, and `fast_forward_base` also filters pending lines by set membership. Choose occurrence/provenance tracking or narrow the guarantees and state the loss explicitly. Test independent clones, a retry with the same inputs, and an identical append across a real ticket exit.

2. **Close the catch-up race and specify which writers participate.** `logfile.append_log` uses an unlocked append. `replace_log` reads and then replaces the file. The shared audit log section of `coga/git` already documents the gap between those operations. A publisher-only lock and a final reread still allow an append to the old file immediately before replacement. `ticket_git.clear_carried_changes` and `restore_carried_files` also replace working files, so an edit to a ticket after its backup can be lost. Define the critical section through local catch-up, its interaction with existing publishers/writers, and how post-snapshot edits survive or cause a safe refusal. Test an append specifically after the final read and a task edit during catch-up. Correct the precondition about every working line being present on the remote. A legitimate remote trim already violates it.

3. **Use the version actually edited for whole-file and recurring conflicts.** A scratch Git checkout reproduced a feature branch at ticket v1 while local and remote main both held v2. Editing v1 there passes the proposed conflict check because `T == B`. Publishing the whole file would erase v2. A second feature-branch case is a newly created draft published to main, then deleted while still on the feature branch. The path is now absent from both feature HEAD and the working tree, so status reports no candidate for its deletion. Define how the publisher distinguishes a carried/published path from an untouched stale path across sessions. Test both cases. Apply a conflict rule to recurring blackboards too. A definition-only edit must preserve a newer remote cursor, and concurrent edits to the same cursor need a disposition. Cover a first-use carrier with no remote prefix (`recurring_state.ensure_parent_state` and simplify/1's `ticket_git.state_publication`).

4. **Separate remote publication from local recovery.** On checked-out main, a clean status after publishing a modified tracked ticket requires moving HEAD and updating its real index entry. A partially staged ticket can have a third version that must survive. `ticket_git.fast_forward_base` refuses staged carried paths and can leave an ahead/diverged base in place. See `tests/test_ticket_enter_exit.py::test_exit_preserves_another_tickets_staged_and_unstaged_changes`. Define pre-push refusals versus post-push outcomes, what may move on base, and how to protect staged state and local commits. If the push lands and catch-up fails, `coga sync` must be able to retry catch-up when there is nothing left to push. Test that case without creating another commit. Scope the clean-tree assertion to the successful local outcome.

5. **Identify the actual invocation and checkout that own each write.** Fresh `cli.main` can dispatch init with `cfg=None`. `commands.init._do_init` then writes the onboarding event using the newly scaffolded target, which can differ from the caller's checkout. The documented `python -m coga_edge.migrate_in_progress --apply` writes directly without entering `cli.main`. Conversely, `commands.recurring.list_recurring` calls the read-only launch API in process and bypasses the proposed argv predicate. Its documented contract excludes publication. Also distinguish argumentless sync from `sync <ticket>`, whose `step_scripts.run_exit_script` can write a failure record after its script returns. Name the publisher or explicit exception in each case. Test fresh targeted init and the read-only adapter with pending local state. A recording hook can verify the number of invocations even when a redundant hook would make no commit.

6. **Make retry fetch the actual base.** `git fetch <remote> <base>` can update only `FETCH_HEAD` under a narrow fetch refspec. Rebuilding from the unchanged tracking ref can repeat the same rejected push three times. `recurring_checkout.fetch_and_compare` already fetches the explicit source and destination. Use its rule and the fixture in `tests/test_recurring_enter_exit.py::test_sweep_fetches_the_base_outside_the_default_refspec`. Distinguish a transient competing push from a persistent rejection in the retry tests. Define the no-network fast path when the local remote HEAD is absent and `_expected_base` would otherwise call `ls-remote`.

### Owner choices and optional verification

Record the answers to Open Questions 1–5 in Description before implementation, particularly the treatment of other tickets' drafts and the feature-branch end state. Specify whether clean, unchanged feature-branch paths may legitimately differ from main. This matters independently of whether Git reports local changes.

Use an injected session-publish failure in a two-item megalaunch and check the first result, second launch and summary. `coga_edge.megalaunch` calls `_launch_until_stop` from the explicit selection, sweep and dependency drain paths. Preserve an existing `stops_run` result if checkout recovery also failed. Keep publisher diagnostics on stderr so `coga validate --json` stays parseable.
