---
title: 4 Publish session logs and ticket state at session end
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

After ticket 3, a ticket's events publish with the ticket at each step exit,
but four kinds of Coga state still have no publisher and stay dirty in the
checkout: events with no ticket (which still go to the shared `coga/log.md`),
ticket-log lines written after a ticket's last step exit (the launcher's usage
line and `script exited`, `coga owner`, `coga slack`, `bootstrap/unblock`, any
line on a `done`/`canceled` ticket), `coga create` drafts, and hand edits under
`coga/tasks/`. Dirty state causes branch-switch refusals, diverged bases and
hand commits.

This ticket gives every session its own log file and publishes everything a
session leaves at its end. Events with no ticket go to
`coga/log/<session-id>.log`, one tracked file per session; a later recurring
job analyzes them for bugs. When the outermost `coga` process for a repo
finishes, the kernel runs one packaged step script, `git/session-exit`. It
publishes every unpublished Coga state path as one commit on
`<remote>/<base>` without touching code, `HEAD` or the current branch, then
catches the local base up. The kernel stays Git-free: it runs a script, as it
does for a workflow's `exit:`. This absorbs the deleted `simplify/9`; its line
merge is gone because no shared log is written any more. Session log names are
unique, and ticket logs keep ticket 3's prefix backstop.

Done when, after a representative session (create a draft, `coga ticket`,
`coga chat`, a launch whose step exits, usage recording, and a run from a
feature branch), `<remote>/<base>` has all of it and nothing under `coga/` is
left unpublished. When the session ends on the base, `git status` also shows
nothing under `coga/`. Open Question 1 covers the feature-branch case. A
failed publish fails loud, keeps the state for the next session, and can be
retried with `coga sync` with no argument.

### Acceptance criteria

**Session log**

- [ ] `logfile.append_log` writes an event whose ref has no live ticket
      directory (`ticket_dir_for_ref` is None) to the session log
      `<coga root>/log/<session-id>.log` instead of `coga/log.md`.
      `append_shared_log` (recurring sweep outcomes) is renamed
      `append_session_log` and writes there too. After this ticket no Coga
      command appends to `coga/log.md`. Readers still read it as frozen legacy
      until tickets 5 and 6.
- [ ] Session id: `<UTC %Y%m%dT%H%M%SZ>-<12 lowercase hex>` (for example
      `20261207T153012Z-3f9a1c0b2d4e`), so names sort by start time and never
      collide across clones. The outermost process creates it and exports
      `COGA_SESSION_ID` and `COGA_SESSION_ROOT` before dispatch. A process
      that inherits the same `COGA_SESSION_ROOT` reuses the id, so nested
      `coga` calls, launched scripts, step scripts and agents' `coga bump`
      all write one file. A process that inherits a different root (a
      `coga recurring --all` child in another repo) creates its own. A
      process that never entered `cli.main`, such as
      `python -m coga_edge.migrate_in_progress`, creates an id lazily on its
      first session-log write and exports only `COGA_SESSION_ID`.
- [ ] Session logs are tracked. The scaffold does not ignore `coga/log/`, and
      publication adds them by blob (`update-index --cacheinfo`), so a user
      ignore rule matching `*.log` does not hide them. Ticket 3's carry
      (`pending_log_paths`) already moves them across branch switches.

**Hook**

- [ ] `coga.cli.main` runs the session exit once after dispatch (normal
      return, `SystemExit`, or any exception including `KeyboardInterrupt`)
      when all of these hold:
      - a config loaded (`cfg` is not None);
      - the command is not `init`, not help or version, not a read-only launch
        (`_read_only_launch_requested`: `status`, `show`, `usage`), not
        `recurring list` (it calls the read-only launch API in process), not
        `uninstall`, and not `sync` with no argument (which runs it itself);
      - the process is outermost for its repo: `COGA_SESSION_ROOT` is unset
        or names a different resolved Coga root.
      The predicate is one function, `_session_exit_wanted(argv, cfg)`, so
      the exclusions live in one place.
- [ ] Exit code: when the command succeeded, `main` exits with the script's
      code. When the command failed, it keeps the command's own code and the
      script's failure message still prints. The hook runs inside the
      `deferred_done_marker()` block, so a supervised parent never sees
      "done" before the publish finishes.
- [ ] Nested calls never publish. An agent's `coga bump` inside a launch
      writes its line and runs its `exit:` script but no session exit. The
      launching `coga launch` publishes after its usage line.
- [ ] Megalaunch publishes after each queue item.
      `coga_edge.megalaunch._launch_until_stop` calls
      `coga.session.run_session_exit(cfg)` after `return_to_start_branch`
      succeeds (not for a `stops_run` row, whose checkout is left for
      recovery). A non-zero code appends
      `; session publish failed (exit N), run \`coga sync\`` to the item's
      `detail` and does not stop the queue. This one call site covers the
      selection, sweep and dependency-drain paths. The outermost
      `coga megalaunch` process still runs the final hook.

**Script ref and runner**

- [ ] `[session] exit` in `coga.toml` (shared only) defaults to
      `"git/session-exit"`. `exit = ""` disables publication, for example in
      a repo not using Git. Unknown `[session]` keys fail like other tables.
      The ref resolves local-first like other step scripts and runs through
      a ticket-free runner factored out of `launch_script.run_launch_hook`.
      The runner copies the skill into a launch tmp scope with
      `prepare_launch_hook`. It runs it with `cwd=host_repo_root(cfg)` and
      an env that carries `COGA_COGA_OS_ROOT` and the tmp env and no ticket
      env. The script ships at
      `src/coga/resources/templates/coga/bootstrap/skills/git/session-exit/{SKILL.md,run.py}`
      and both files are listed in `tests/required_package_resources.txt`.

**What is published**

- [ ] Candidates are the paths, relative to the Coga root, that differ from
      `HEAD` in content, mode or type (symlink), and nothing else:
      - every file under `tasks/` that is modified, added, deleted or
        untracked relative to `HEAD`, honouring ignore rules (so
        `_template` stays out). Each ticket's `events.log` is included even
        when ignored. Parked (`_`-prefixed) directories and group
        `README.md` files are included;
      - every pending file under `log/` (session and retired logs), as
        listed by `ticket_git.pending_log_paths`.
      A path equal to `HEAD` is never a candidate, so an untouched stale
      copy of a ticket (a feature branch cut before a newer version) and a
      ticket missing because the branch predates it are never published.
      Whole ticket directories are not staged: only candidate entries are
      written into the tip's tree, so tip-only files survive.
      Never published: code, `coga.toml`, `coga.local.toml`, `context.md`,
      `contexts/`, `skills/`, `workflows/`, `recurring/`, `coga/log.md`, and
      anything outside the Coga root.
- [ ] A candidate whose working entry (blob and mode, or absence) equals its
      entry at `refs/remotes/<remote>/<base>` is already published and is
      dropped.

**Conflict rule: the remote is the truth (all checked before anything is
pushed; any refusal pushes nothing and changes no local file)**

- [ ] Owner decision (2026-12-08): ticket state is pushed to the base as
      soon as possible, so the remote is authoritative. With `H` the entry
      at `HEAD`, `T` the entry at the fetched tip and `W` the snapshot
      entry (absent counts as an entry):
      - a log file (`events.log` anywhere under `tasks/`, or any file
        under `log/`) publishes when `T` is absent or its bytes are a
        prefix of `W`'s;
      - every other candidate, including a deletion, publishes only when
        `T == H`: the remote still has the version this checkout started
        from.
      Otherwise the publish refuses, naming every conflicting path and
      saying what to do (bring the remote version in and reapply the
      change on the base). The agent or human who made the change still
      has the context to resolve it; Coga does not merge.
- [ ] Consequences, documented in `coga/git`: an edit to a stale ticket
      copy refuses; a `coga delete` publishes the removal (`H == T`) and
      its retired log; a delete of a ticket the branch never had is not a
      change and is not published (run it on the base); a hand edit to
      `ticket.md` on a `coga/` ticket branch after the final step exit
      refuses, because `HEAD`'s copy is stale there by design.
- [ ] Snapshot: every candidate's bytes and mode are read once
      (`git hash-object -w`, `readlink` for links) before any check. All
      checks, staging and every push retry use those blobs. A write after
      the snapshot stays a local change for the next session.

**Commit, push, concurrency**

- [ ] Fetch with `+refs/heads/<base>:refs/remotes/<remote>/<base>` (the
      refspec of `recurring_checkout.fetch_and_compare`, factored into a
      reusable `fetch_base`), so a narrow fetch refspec still updates the
      tracking ref. Build the tree in a temporary `GIT_INDEX_FILE` read from
      the tip. Commit `coga: session state` with the tip as its only
      parent. Push `<oid>:refs/heads/<base>`, then `update-ref` the tracking
      ref. When the tree equals the tip's, commit nothing.
- [ ] Remote: the current branch's upstream remote, else `origin`, else
      none (`recurring_checkout.base_remote`; a detached `HEAD` uses the
      `origin` rule). Base: `recurring_checkout._expected_base`. With no
      remote, or outside a Git work tree, the script prints one stderr line
      saying that the state is unpublished when candidates exist, prints
      nothing otherwise, and exits 0. An undeterminable base fails loud with
      the existing `git remote set-head` hint.
- [ ] Publishers in one repository are serialized by
      `<git rev-parse --git-common-dir>/coga-session-publish.lock`, held with
      `coga.oscompat.lock_fd` (non-blocking attempts for at most 60 s, then
      fail loud). A dead holder's lock is released by the OS.
- [ ] A push rejected as non-fast-forward is rebuilt from a fresh fetch and
      the same snapshot, re-checked and pushed again, at most 3 attempts in
      all. The commit is a pure function of the tip and the snapshot, so a
      rebuild is safe. Any other rejection (a server hook) or Git failure
      stops at once with Git's message.

**Cheap no-op**

- [ ] The script lists candidates locally first. With none, it exits 0 with
      no further Git call beyond the listing: no base discovery, no fetch,
      no lock. With candidates, it resolves the base (which calls
      `ls-remote` only when the local `<remote>/HEAD` symref is missing),
      drops those equal to the tracking ref, and fetches only if any remain.
      A read-only command, or one that wrote nothing, in a checkout with
      nothing unpublished makes no network call. A checkout that still holds
      unpublished state from an earlier failed session is published by
      whichever eligible command ends next.

**Local catch-up (after a push, or when a dropped candidate shows the local
base is behind)**

- [ ] On `<base>`, when `refs/heads/<base>` is an ancestor of the published
      commit `C` and no published path has a staged change relative to
      `HEAD`: write each published path's entry from `C` into the real index
      (`update-index --index-info`, or a removal for deletions), then run
      `git merge --ff-only C`. Working files at published paths are never
      rewritten, so an event appended after the snapshot survives as a new
      modification for the next session. Verified in a scratch repository
      at design time: a dirty tracked file and an untracked file block a
      plain fast-forward; after their target entries are staged, it
      succeeds, keeps a later append and updates other paths. The merge
      runs with `--no-overwrite-ignore --no-autostash`, as
      `recurring_checkout._fast_forward` does, so an ignored file the tip
      starts tracking is never overwritten. A successful fast-forward can
      bring down intervening upstream code; the docs say so. If the merge
      fails, run `git reset -q -- <published paths>`, which by the
      precondition restores the index exactly, and warn.
- [ ] On another branch, `update-ref refs/heads/<base> C <old>` when the
      local base is an ancestor of `C` and not checked out in another
      worktree. Otherwise warn. A missing local base is left missing.
- [ ] A catch-up failure after a landed push is a warning, not a failure.
      The next session end retries it with no new commit: candidates equal
      to the tracking ref, on base while the local base is behind, trigger
      catch-up only.

**Fail loud and retry**

- [ ] On failure the script exits non-zero after printing
      `session-exit: <cause>; state left unpublished — run \`coga sync\` to retry`
      on stderr. Every script message goes to stderr, so
      `coga validate --json` stays parseable. Nothing is dropped: the
      working state is the record.
- [ ] `coga sync` with no argument runs the session exit now and exits with
      its code, nested or not: it is an explicit request, and the lock
      serializes it. `coga sync <ticket>` is unchanged, and its outermost
      process also runs the hook afterwards (publishing a recorded
      `## Step exit failure`).
- [ ] Hook failures never hide the command's result: a failure before the
      script starts (`launch_tmp_scope`, `prepare_launch_hook`) prints
      `session-exit: <cause>; …` and counts as a non-zero hook code. The
      hook env drops `task_env.TASK_ENV_KEYS` and the step-script secrets
      (`config.step_script_env`). Outermost status is computed before
      `COGA_SESSION_ROOT` is exported.
- [ ] Non-Git and local-only repos: outside a Git work tree the script
      prints nothing and exits 0. On an unborn branch, or with no remote,
      it prints one stderr line saying the state is unpublished when
      candidates exist, and exits 0.
- [ ] Session id: an inherited `COGA_SESSION_ID` that is missing or does not
      match the id format is replaced by a fresh one. Lazy creation happens
      once per process.

**Named exceptions**

- [ ] These write state but do not publish it. The next eligible session
      end publishes it, and the docs name each one: `coga init` (excluded
      from the hook whether or not a config loaded; its seeded ticket's
      creation event stays in that ticket's `events.log`, as
      `tests/test_init.py::test_init_relocates_contexts_before_empty_repo_onboarding_log`
      asserts), direct `python -m coga_edge.*` invocations outside
      `cli.main`, and `exit = ""`.
- [ ] `ls-remote` exception to the no-network path: base discovery calls it
      when the local `<remote>/HEAD` symref is missing, before candidates
      can be compared with the tracking ref.
- [ ] Legacy `coga/log.md`: no new writer. `publish_ticket` and
      `_commit_on_base` are left unchanged (ticket 6 removes their line
      merge); the migration in ticket 5 handles leftovers, so no transition
      behavior is specified or tested here.
- [ ] `coga show recurring/<name>` stops listing new sweep outcomes (they go
      to session logs). Accepted by the owner; documented.

**Tests** (new `tests/test_session_exit.py` with bare-remote clones as in
`tests/test_ticket_enter_exit.py`; real `coga` subprocesses for the hook;
clear `COGA_SESSION_ROOT`/`COGA_SESSION_ID` in a fixture)

- [ ] 1. A `coga create` draft is on the remote and the tree is clean on base.
- [ ] 2. `coga ticket` and `coga chat` (fake agent) write a session log that
      is published. Usage lines land in the ticket's `events.log` or the
      session log.
- [ ] 3. A launch whose fake agent runs `coga bump` on a `git/ticket-exit`
      workflow: exactly one session commit (a recording hook counts
      invocations), the usage line written after the exit is published, and
      the tree is clean on base.
- [ ] 4. Late lines on a `done` ticket (`script exited` after a script
      ticket marks itself done; `coga owner`; a Slack line with a stub
      webhook) are published.
- [ ] 5. Feature branch: `coga create` from a non-`coga/` branch publishes
      to `<remote>/main` without moving `HEAD` or adding a commit to the
      branch, and the local `main` is advanced with `update-ref`.
- [ ] 6. Feature branch with a stale ticket copy: a late `events.log` append
      when the tip log is longer refuses by name and pushes nothing; with
      equal logs but a newer owner body on the tip, the append publishes
      and the owner's body and a tip-only attachment survive.
- [ ] 7. An edit to a group `README.md` or ticket body whose tip entry
      differs from `HEAD`'s refuses by name. A chmod-only attachment change
      and a symlink publish with their mode and type.
- [ ] 8. `coga delete` of a published ticket publishes the removal and
      its retired log, including a logless ticket. A ticket absent from an
      old feature branch is not deleted on the remote.
- [ ] 9. Two concurrent publishers (processes) against one bare remote both
      land. A competing push between fetch and push is rebuilt. A
      persistently rejecting remote fails after 3 attempts.
- [ ] 10. A rejected push makes the CLI exit non-zero with the hint, and
      `coga sync` with no argument then publishes.
- [ ] 11. Catch-up keeps an append made after the snapshot (inject it
      between staging and merge), and a staged published path makes
      catch-up warn and leaves the base and index untouched.
- [ ] 12. A landed push with failed catch-up (including an ignored file the
      tip tracks) is caught up by the next session with no new commit; the
      ignored file's bytes survive.
- [ ] 13. A nested `coga` with the same root skips, a different root runs,
      and a nested `coga sync` with no argument publishes. The recording
      hook sees no task env.
- [ ] 14. Read-only launches, `recurring list`, `--help`, and a clean
      checkout run no fetch (assert on a fetch-counting remote or `GIT_TRACE`).
- [ ] 15. Non-Git checkouts succeed silently; no-remote and unborn-branch
      checkouts with candidates print one warning and exit 0.
- [ ] 16. A two-item megalaunch with an injected publish failure reports it
      on the first item's row and still runs the second.
- [ ] 17. A fetch refspec narrowed to another branch still publishes (fixture
      from `tests/test_recurring_enter_exit.py::test_sweep_fetches_the_base_outside_the_default_refspec`).
- [ ] 18. `logfile`: refless events and `append_session_log` go to one
      session log per session id. Nested processes share it. A lazy id is
      used outside `cli.main`.

**Docs in the same PR**

- [ ] `coga/git`: new "Session publish" section (scope, conflict rules,
      catch-up, retry); "Logs" rewritten (session logs replace the shared
      fallback; `coga/log.md` is frozen legacy; the "until session-end
      publication exists" sentence removed); "Manual publish: coga sync"
      covers the no-argument form; the "nothing retries" exception for
      non-fast-forward rebuilds.
- [ ] `coga/cli`: `sync` usage; which commands publish at session end.
- [ ] `coga/megalaunch`: per-item publish and its result detail.
- [ ] `coga/configuration`: `[session] exit` row in the table, shared only.
- [ ] `coga/usage`: usage lines publish at session end.
- [ ] `coga-dev/codebase`: `coga/session.py` and the skill.
- [ ] `coga/tasks/simplify/log/README.md`: reader table and writer sentence
      (writers now go to `events.log` or the session log).
- [ ] `python -m pytest` and `coga validate --json` pass.

### Proposed shape

Rebase onto `main` once ticket 3 (PR #1342) has merged: every helper below is
ticket 3's code.

1. **`src/coga/session.py` (new kernel module, Git-free).**
   - `SESSION_ROOT_ENV = "COGA_SESSION_ROOT"`,
     `SESSION_ID_ENV = "COGA_SESSION_ID"`, `new_session_id()`.
   - `begin_session(cfg) -> bool`: returns True and exports both variables
     when outermost. Otherwise it returns False and leaves the environment
     unchanged.
   - `session_id(cfg) -> str`: inherited id when the root matches, else a
     lazily created process id (exported as `COGA_SESSION_ID` only).
   - `run_session_exit(cfg) -> int`: 0 when `cfg.session_exit` is empty;
     otherwise `run_state.launch_tmp_scope`, `prepare_launch_hook`, then the
     shared runner.
   - Factor the subprocess call of `launch_script.run_launch_hook` into
     `run_hook_script(cfg, script, env, tmp_scope) -> int` and use it from
     both.
2. **`src/coga/config.py`**: `_parse_session(shared)` →
   `Config.session_exit: str = "git/session-exit"`; add `"session"` to the
   known shared tables and reject it in `coga.local.toml` like `[log]`.
3. **`src/coga/paths.py` / `src/coga/logfile.py`**:
   `session_log_path(cfg)` = `logs_dir(cfg) / f"{session_id(cfg)}.log"`.
   `_log_target` falls back to it. `append_shared_log` becomes
   `append_session_log` (update `recurring`, `recurring_runner`). Update
   module docstrings.
4. **`src/coga/cli.py` `main()`**: `_session_exit_wanted(argv, cfg)`. In
   the `deferred_done_marker()` block call `begin_session`, then run
   `_run_app()` in a `try` that catches `SystemExit` to capture its code. A
   `finally:` calls `run_session_exit` when wanted. Exit with the combined
   code (above) for a `SystemExit` or normal return. Re-raise any other
   exception after the hook has run.
5. **`src/coga/commands/sync.py`**: `task: Optional[str] = typer.Argument(None)`.
   With none, `raise typer.Exit(run_session_exit(cfg))`.
6. **`src/coga_edge/ticket_git.py`**, next to `publish_ticket` and sharing
   its helpers:
   - `state_candidates(top, coga_rel) -> list[str]`: local listing only.
   - `unpublished(candidates, tracking_ref) -> list[str]`.
   - `publish_session_state(top, coga_rel, *, remote, base) -> str | None`:
     snapshot, fetch, temp index read from the tip, the `T == H` / log-prefix
     checks per candidate, candidate entries only, `commit-tree`, push with
     the 3-attempt rebuild. It
     generalizes `_commit_on_base`'s fetch/commit/push core; factor that core
     out rather than copying it, and drop its log-merge arguments for this
     caller.
   - `catch_up_base(top, base, commit, published_paths) -> bool` (index
     staging plus `merge --ff-only`). `fast_forward_base` is left as is for
     its current callers.
   - `publish_lock(top)`: a context manager over `lock_fd`/`unlock_fd`.
7. **`src/coga/recurring_checkout.py`**: factor `fetch_base(base, remote,
   cwd)` out of `fetch_and_compare`.
8. **Skill `git/session-exit`**: `run.py` mirrors `git/recurring-exit/run.py`
   (`TicketGitError` exits 1, other errors exit 2, each with the `coga sync`
   hint). `SKILL.md` states the contract and links `coga/git`.
9. **Megalaunch**: the call in `_launch_until_stop`.
10. **Order of work**: logfile and session id → edge publisher with unit
    tests → skill → kernel hook and `coga sync` → megalaunch → end-to-end
    tests → docs.

### Out of scope

- Simplifying `git/ticket-exit`, `git/recurring-exit` or the recurring
  runner's commit. They keep publishing per ticket. Their `coga/log.md` line
  merges become dead and are removed in ticket 6.
- Migrating or publishing existing `coga/log.md` lines. The file is frozen
  here, and ticket 5 folds leftover lines into per-file logs. A checkout that
  already holds unpublished `coga/log.md` lines keeps showing it as modified
  until then.
- Publishing recurring template state (`coga/recurring/**`). The recurring
  runner keeps owning it.
- Making `git status` clean on a non-base branch (Open Question 1).
- Retention of session logs: the recurring bug-analysis job will own it
  (README "Known follow-ups").
- Detecting a raw `rm -r` of an already-published ticket made on a branch
  whose `HEAD` never had it. Use `coga delete`, whose retired log is
  detected.
- Locking `git/ticket-exit`'s fast-forward against a concurrent session
  catch-up in the same checkout. Remote races are handled by the rebuild.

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

### Dependency on ticket 3

This spec was written against ticket 3's branch
(`origin/coga/simplify-log-3-write-ticket-events-to-the-ticket`, PR #1342,
at review on 2026-12-07). This ticket's branch was cut from `main` before
that merge. Implement after #1342 merges, on a branch rebased onto it. Every
`ticket_git`/`logfile` symbol below is ticket 3's version.

### Code map (verified 2026-12-07 on ticket 3's branch)

- `src/coga/cli.py` `main()`: config load (with `cfg = None` for fresh
  `init`, `recurring --all` and help without a repo), the early returns for
  `_needs_no_config`, `uninstall` and `_read_only_launch_requested`, alias
  expansion, then `with deferred_done_marker(): _run_app()`. Every command
  ends there. The `coga` console script enters it.
- `src/coga/aliases.py` `DEFAULT_ALIASES`: `status`, `show` and `usage` are
  `launch --read-only` aliases. `chat`, `ticket` and `unblock` are ordinary
  launches.
- `src/coga/commands/recurring.py` `list_recurring`: calls
  `coga.launch.launch(..., read_only=True)` in process, so the argv
  predicate alone does not see it as read-only.
- `src/coga/launch_script.py`: `prepare_launch_hook(cfg, hook_ref,
  tmp_scope)` is ref-generic (resolves local-first, copies the skill).
  `run_launch_hook(cfg, ref, script, tmp_scope)` needs a `TaskRef` because
  it calls `read_ticket` and `apply_task_env`. The subprocess call
  (`sys.executable run.py`, `cwd=host_repo_root(cfg)`, env minus the
  supervisor variables, plus `apply_tmp_env`) is what to factor out.
  `run_script_phase` writes `launched as a script` and
  `script exited with code N` with `append_log` (late lines).
- `src/coga/launch.py` `spawn_agent_session`: writes the launch line, and
  usage capture runs after the agent exits (late line).
- `src/coga/logfile.py`: `append_log` → `_log_target` (ticket `events.log`
  via `ticket_dir_for_ref`, else `paths.log_path` = `coga/log.md`).
  `append_shared_log` is used by `recurring` and `recurring_runner`.
  `session_log_files` already reads `coga/log/*.log`, and `log_files`
  collates it, so no reader changes are needed.
- `src/coga/paths.py`: `logs_dir(cfg)` = `cfg.repo_root / "log"` (the
  Coga root), `retired_log_path`, `ticket_log_path`.
- `src/coga_edge/ticket_git.py`:
  - `publish_ticket` and `_commit_on_base` provide the temp-index / `commit-tree` /
    push `<oid>:refs/heads/<base>` / `update-ref` pattern. They fetch with a
    bare `git fetch <remote> <base>`, which a narrow refspec can leave
    without a tracking-ref update; the new publisher must not copy that.
  - `_stage_ticket_tree` and `_ticket_log_plan`: ticket 3's log accounting
    (prefix rule, `replace_tree`, projected retired logs). They raise
    `TicketGitError` before anything is pushed.
  - `pending_log_paths(top, logs_rel)` lists changed, untracked and ignored
    files under `coga/log/`.
  - `fast_forward_base` uses the save, clear and restore carry, which
    rewrites working files. The new catch-up deliberately does not reuse it.
- `src/coga/recurring_checkout.py`: `base_remote`, `_expected_base`
  (symref, then `ls-remote`), and `fetch_and_compare` (explicit
  `+refs/heads/<base>:refs/remotes/<remote>/<base>` refspec).
- `src/coga/oscompat.py` `lock_fd(fd, blocking=...)` / `unlock_fd`.
- `src/coga/commands/sync.py` `sync`: a required `task` argument; it runs
  `step_scripts.run_exit_script`.
- `src/coga_edge/megalaunch.py` `_launch_until_stop`: per-item tmp scope,
  `_launch_chain`, then `return_to_start_branch`. Called from `_run_sweep`,
  `_drain_satisfied_blockers` and `_run_selection`. `MegalaunchResult` has
  `detail` and `stops_run`.
- `src/coga/config.py` `_parse_log` / `_parse_recurring`: the model for a
  shared-only table with unknown-key rejection.
- `src/coga/resources/templates/coga/bootstrap/skills/git/recurring-exit/run.py`:
  the exit-code and error-message pattern for the new `run.py`.
- `coga/.gitignore` (scaffold) ignores `_template` and `.coga/`, not
  `coga/log/`. `coga/.gitattributes` sets `/log.md merge=union`.

### Carried from simplify/9

The deleted ticket's body is recoverable with
`git show e055ac667^:coga/tasks/simplify/9-stop-leaving-the-audit-log-uncommitted.md`.
Its evaluator raised six must-fix findings. This spec resolves them as
follows:

1. Log occurrence identity: no shared log is merged any more.
2. Catch-up race: catch-up stages the published blobs into the index and
   never rewrites working files.
3. A stale copy overwriting a newer version: the ticket-log prefix check
   catches tickets. A deletion on a branch is detected through its retired
   log.
4. Publication versus local recovery: pushing comes first. Catch-up failure
   is a warning and is retried without a commit.
5. Invocations: the named exceptions and the `recurring list` exclusion.
6. Fetch: an explicit refspec, plus the no-network fast path.

<!-- coga:blackboard -->

## Dev

pr: https://github.com/FastJVM/coga/pull/1343
branch: coga/simplify-log-4-publish-session-logs-at-session-e
base: main
remote: origin
reviewed: 85a9e9e845fa784ef2115027b602c70a09b7d81a

## Design notes

- Catch-up mechanism checked in a scratch repo (2026-12-07). Staging the
  target blobs into the real index lets `git merge --ff-only` proceed past
  dirty and untracked state paths without rewriting them. A late append
  survives as ` M`.
- 2026-12-08, with the owner (attended implement session): the open
  questions and the evaluator's must-resolve items are settled in the
  acceptance criteria. Summary:
  - OQ1 accepted: on a non-base branch, done = nothing unpublished; clean
    `git status` only on base.
  - OQ2 accepted: any unpublished `tasks/` change publishes, refusing on
    conflict.
  - OQ3/E5: `coga/log.md` frozen, no legacy transition support (ticket 5
    migrates everything).
  - OQ4 accepted. OQ5: keep the non-zero exit.
  - OQ6/E1/E2/E4: replaced the three-way `B`/`T`/`W` rule and
    `_stage_ticket_tree` staging with "the remote is the truth": candidates
    are only paths that differ from `HEAD`; a non-log candidate publishes
    only when tip == `HEAD`; logs need a tip prefix. On conflict, refuse and
    let the agent or human with context fix it. One snapshot for checks and
    retries.
  - E3: catch-up uses `--no-overwrite-ignore --no-autostash`.
  - E6: an explicit nested `coga sync` publishes; implicit hooks are
    outermost only; hook prep failures keep the command's code.
  - E7: `init` excluded from the hook; non-Git silent; unborn/no remote
    warn once and exit 0.

## PR

```yaml
title: Publish session logs and Coga state at session end
author: claude
author_evidence: "Claude implemented the feature with the owner present. Codex authored and reviewed the subsequent publisher corrections and regression tests."
head: 85a9e9e845fa784ef2115027b602c70a09b7d81a
base: f9f4fb06f4a7c73c8035cfede2bb2e7cedfce4bd
depth: deep
rationale: >-
  Changes where every no-ticket event is written and adds an automatic push
  to the base at the end of most commands. Behavior-wide and Git-facing; read
  the diff, especially session_publish.py and the cli hook.
implementation: >-
  Session logs under coga/log/<session-id>.log replace the coga/log.md
  fallback. The outermost coga process runs the [session] exit script
  (git/session-exit), which publishes Coga state paths that differ from HEAD
  as one commit on the base. The remote is the truth (owner decision
  2026-12-08). Logs need a remote prefix; other paths need the remote to
  still hold HEAD's version, else refuse. coga sync with no argument
  retries; megalaunch publishes per item.
deviations: >-
  The publisher lives in its own coga_edge/session_publish.py and does not
  factor _commit_on_base. A ref-lock race rejection retries like a
  non-fast-forward. The acceptance criteria were rewritten with the owner
  before coding (see Design notes).
limitations: >-
  The comparison uses the local tracking ref at the start of each publish.
  If that ref already reflects an upstream log deletion, a leftover
  feature-branch copy qualifies under the missing-tip rule. Git may refuse
  local catch-up after a successful push, including when replacing a
  directory with a file. Promotion still leaves its recurring template
  local, tracked by the owner-approved follow-up draft. The owner retained
  the accidental implementation-session publish at 16ae744e0.
files:
  docs/contexts/coga-dev/codebase/SKILL.md: "Source map entries for coga/session.py and the session publisher."
  src/coga/cli.py: "_session_exit_wanted and _run_with_session run the session exit after dispatch."
  src/coga/commands/sync.py: "coga sync with no argument runs the session exit now."
  src/coga/config.py: "Shared-only [session] exit key, default git/session-exit."
  src/coga/launch_script.py: "run_hook_script factored out of run_launch_hook for the ticket-free runner."
  src/coga/logfile.py: "Refless events and append_session_log write the session log; coga/log.md is frozen."
  src/coga/paths.py: "session_log_path; log_path docstring marks coga/log.md frozen."
  src/coga/recurring.py: "append_shared_log renamed append_session_log."
  src/coga/recurring_checkout.py: "fetch_base factored out of fetch_and_compare (explicit refspec)."
  src/coga/recurring_runner.py: "Sweep outcome lines go to the session log."
  src/coga/resources/prompt.md: "Base prompt names session logs instead of coga/log.md."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: "sync usage and which commands publish at session end."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: "[session] exit row, shared only."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "New Session publish section (including the promotion caveat); Logs and coga sync rewritten."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md: "Per-item session publish and its result detail."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md: "Publication section: outcome lines go to the session log."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md: "Usage lines go to events.log or the session log and publish at session end."
  src/coga/resources/templates/coga/bootstrap/skills/coga/recurring/verify/SKILL.md: "Outcome line is read from the session log."
  src/coga/resources/templates/coga/bootstrap/skills/git/session-exit/SKILL.md: "New session-exit skill contract."
  src/coga/resources/templates/coga/bootstrap/skills/git/session-exit/run.py: "New session-exit script entry point."
  src/coga/session.py: "New Git-free kernel module: session ids and run_session_exit."
  src/coga_edge/megalaunch.py: "Publish after each queue item; failures noted on the row."
  src/coga_edge/session_publish.py: "New edge publisher: candidates, snapshot, remote-is-truth checks, commit, push retries, catch-up."
  tests/conftest.py: "Clear session env per test; session-log helpers; shared_log_text includes session logs."
  tests/required_package_resources.txt: "Require the session-exit skill files."
  tests/test_cli.py: "Isolate the Windows refusal test from the session hook."
  tests/test_commands.py: "Bootstrap-ref log reads include the session log."
  tests/test_done_marker_emission.py: "Bootstrap-ref log reads include the session log."
  tests/test_launch.py: "Isolate an argv-recording test from the session hook."
  tests/test_logfile.py: "Session-log routing replaces coga/log.md expectations."
  tests/test_notification.py: "Failure lines are read from the session log."
  tests/test_packaging.py: "Canonical path list includes session-exit/run.py."
  tests/test_primitives.py: "append_log without a ticket writes the session log."
  tests/test_recurring.py: "Sweep lines read from session logs; promotion now publishes the source removal."
  tests/test_recurring_enter_exit.py: "Outcome lines read from the session log; one test publishes via publish_session."
  tests/test_session_exit.py: "New end-to-end and unit tests for session logs and session publish."
  tests/test_ticket.py: "Authoring cancellation runs inside the outer session, as in a real launch."
  tests/test_ticket_enter_exit.py: "delete/retire now publish the retired log at session end."
  tests/test_usage.py: "Usage records without a ticket land in the session log."
  tests/test_usage_report.py: "Report fixture reads the session log."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 85a9e9e845fa784ef2115027b602c70a09b7d81a
  base: f9f4fb06f4a7c73c8035cfede2bb2e7cedfce4bd
  detail: >-
    Codex independently reviewed Claude's implementation against the
    recorded base and tested failures in disposable bare repositories.
    Codex wrote and reviewed the corrections, verified that the full diff
    contains only the expected code, tests and documentation, and approved
    the reconciled head after the full Linux suite passed.
checks:
  - command: "TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest"
    status: passed
    head: 85a9e9e845fa784ef2115027b602c70a09b7d81a
    base: f9f4fb06f4a7c73c8035cfede2bb2e7cedfce4bd
    detail: "Pop!_OS 24.04 LTS, Python 3.12.12. 3276 passed, 27 skipped in 306.98s. Native Windows and macOS verification is deferred to release."
  - command: "TERM=dumb PYTHONPATH=$PWD/src .venv/bin/python -m pytest -q tests/test_session_exit.py"
    status: passed
    head: 85a9e9e845fa784ef2115027b602c70a09b7d81a
    base: f9f4fb06f4a7c73c8035cfede2bb2e7cedfce4bd
    detail: "Pop!_OS 24.04 LTS, Python 3.12.12. 39 passed in 15.54s."
  - command: "COGA_SESSION_ROOT=$PWD/coga PYTHONPATH=$PWD/src .venv/bin/python -m coga.cli validate --json"
    status: passed
    head: 85a9e9e845fa784ef2115027b602c70a09b7d81a
    base: f9f4fb06f4a7c73c8035cfede2bb2e7cedfce4bd
    detail: "Pop!_OS 24.04 LTS, Python 3.12.12. Exit 0 with valid JSON, 123 OK, 67 warnings, zero errors."
```

## Implementation (2026-12-08, claude, attended)

Done, on top of `main` with ticket 3 merged:

- Kernel: `coga/session.py` (ids, `begin_session`, `run_session_exit`),
  `cli._session_exit_wanted` / `cli._run_with_session`, `[session] exit` in
  `config.py`, `launch_script.run_hook_script`, `coga sync` with no
  argument, `paths.session_log_path`, `logfile.append_session_log`.
- Edge: `coga_edge/session_publish.py` (its own module, beside
  `recurring_publication.py`, not in `ticket_git.py`); skill
  `git/session-exit`; megalaunch `_publish_session` after each item.
- `recurring_checkout.fetch_base` factored out of `fetch_and_compare`.
- Docs: `coga/git` (new "Session publish", "Logs", sync), `coga/cli`,
  `coga/configuration`, `coga/usage`, `coga/megalaunch`, `coga/recurring`
  ("Publication"), `coga/recurring/verify`, `prompt.md`,
  `coga-dev/codebase`, group README.
- Tests: `tests/test_session_exit.py` (32), plus ~60 existing tests updated
  from "refless events land in `coga/log.md`" to session logs. The conftest
  `shared_log_text` helper now reads `log.md` plus the session logs.

Deviations from the proposed shape:

- No `_commit_on_base` factoring: with the remote-is-truth rule the publisher
  shares only read-tree/commit-tree with it, and it needs push-rejection
  classification that `run_op` hides.
- A `[remote rejected] (failed to update ref)` push (a lost ref-lock race,
  seen in the two-publisher test) retries like a non-fast-forward.
- `begin_session` also repairs a malformed inherited id in nested
  processes.

Incident: while implementing, running `python -m coga.cli validate` in
this checkout went through the new hook and pushed `16ae744e0 coga:
session state` to `origin/main`. It carried this checkout's pending
ticket state: the `simplify/8` edit, the `simplify/9` draft, this ticket's
`events.log` and body, and the group README. Reported to the owner, not
reverted. The installed `coga` is an editable install of this checkout.

Owner decisions (2026-12-08): keep the accidental `16ae744e0` push.
`promote-recurring` leaving its template unpublished is accepted and
documented in `coga/git`. The fix is the follow-up draft
`simplify/log/publish-the-recurring-template-when-promoting-a-ta`, created
locally; it publishes at the next session end or `coga sync`.


Resolved 2026-12-08 in the acceptance criteria (see Design notes).

Revise before implementation. I checked the ticket against dependency head
`513c6ee3a` and exercised the staging helper and the proposed catch-up in
disposable Git repositories. The body sections compose correctly. The frozen
workflow gives the owner the next decision, and keeping Git publication in
the edge script fits the attached principles.

### Must resolve before implementation

1. **Limit a session commit to changes the checkout actually made.** In the
   scratch test, a feature branch had the original ticket body, local and
   remote main had the owner's newer body, and both had the same event
   history. I appended only a usage line. `git diff --name-only HEAD`
   listed only `events.log`. Ticket 3's `src/coga_edge/ticket_git.py`
   `_stage_ticket_tree(keep_local=True)` staged both the log and the
   original body. The proposed check allows that overwrite because
   `T == B`. Open Question 6 therefore affects a user who never edited the
   body at all. Specify which paths may change in the tip tree, use the log
   plan for accounting, and test that the owner's body and tip-only
   attachments survive a late append. For intentional edits on a stale
   branch, record the owner's conflict policy separately. Compare Git modes
   and link targets as well as content when filtering candidates, so a
   chmod-only attachment edit survives and a symlink stays a link.
2. **Define how deletion is identified on a feature branch.** When a
   published draft is absent from branch HEAD, deleting its carried copy
   leaves no task-path diff. An archive under `log/retired/` is outside
   the proposed nearest-ticket search. `src/coga/delete_task.py`
   `run_delete_task` records no deletion marker, and
   `logfile.retire_ticket_logs` produces no changed archive for a logless
   ticket or when those bytes are already archived. Archive presence also
   survives reuse of the same slug. Specify unambiguous evidence of which
   ticket instance to remove, or narrow the guarantee for these cases.
   Exercise test 8 on that branch, including a logless ticket and a reused
   slug. `_ticket_log_plan` explicitly supports replacement when the old
   log was archived, so also say when its replacement exception applies
   to the spec's unconditional live-log prefix rule.
3. **Protect unrelated files during catch-up.** I reproduced plain
   `git merge --ff-only C` silently overwriting an unrelated, ignored
   working file that the incoming tip had begun tracking. Staging all the
   published entries first did not protect it. Use the protections already
   in `src/coga/recurring_checkout.py` `_fast_forward`
   (`--no-overwrite-ignore`, `--no-autostash`). Specify that a successful
   fast-forward can bring down intervening upstream code. In test 12,
   include an ignored-file collision and verify that the landed commit,
   local bytes and unrelated index entries survive the warning.
4. **Define the snapshot for conflict checks and retry.** A publisher lock
   does not exclude a hand edit or log append. `_stage_ticket_tree` reads
   attachment files with `git add`, and a new invocation of
   `_ticket_log_plan` reads the logs again. Require checks against the
   exact entries proposed for the commit, and specify whether a push retry
   reuses those entries or takes and validates a fresh snapshot. Test a
   write between checking and staging. Also distinguish independent clones
   racing on the remote from processes sharing the common-dir lock. Only
   non-fast-forward rejection gets three attempts. A rejecting server hook
   should take one.
5. **Make old and new publishers agree on legacy lines.** The claim that
   pre-upgrade unpublished lines stay local until ticket 5 conflicts with
   leaving `ticket_git.publish_ticket` and `_commit_on_base` unchanged.
   Both still select matching local `log.md` lines and stage them on the
   base. Decide whether that existing behavior continues during the
   transition and test a late legacy line at step exit. Update the shipped
   `coga/recurring` topic's “Publication” section, the
   `coga/recurring/verify` skill and `src/coga/resources/prompt.md` in the
   same PR. They currently direct readers to the shared log or promise
   the outcome lands with template state. Record the owner decision about
   `show recurring/<name>` in the body.
6. **Specify the hook boundary on failure and explicit retry.** “Nested
   calls never publish” and the unconditional no-argument `sync` handler
   give opposite answers for `coga sync` inside a launch. Decide which
   wins and cover it, including a local exit hook invoking Coga. Capture
   outermost status before exporting the root. Cover preparation failures
   as well as a child returning nonzero. `launch_script.prepare_launch_hook`
   and `run_state.launch_tmp_scope` can raise before a script starts.
   Require the command's original failure to survive, a useful stderr
   diagnostic, and the specified megalaunch continuation on hook failure.
   Include a recording override that sees no inherited task context or
   launch credentials (`task_env.TASK_ENV_KEYS`, `config.step_script_env`).
7. **Correct the init and local-only criteria.** `commands/init.py`
   `_do_init` records the seeded live ticket's creation. The existing
   `tests/test_init.py::test_init_relocates_contexts_before_empty_repo_onboarding_log`
   asserts it lands in `coga-build/events.log`. Preserve that routing in
   the named exception. An explicit init target can also differ from the
   invoking checkout where `cli.main` loaded config. Define which root
   is eligible there. Test 15 says “quietly” but the behavior requires a
   warning with candidates. Outside Git there is no HEAD/index to detect
   a change, and `pending_log_paths` calls `git diff HEAD`, which also
   fails on an unborn branch. Specify observable output and status for
   non-Git, unborn and committed local-only repos.

### Additional verification

- Exercise the no-network path with a persisted feature-branch change that
  equals the tracking ref and a missing remote HEAD symref. The proposed
  order calls `recurring_checkout._expected_base`, which may run
  `ls-remote` before discovering the equality. State that exception or
  provide local evidence of the base. A fetch counter alone misses it.
- Test an absent or malformed inherited session ID and two lazy log writes
  in one process. Require a valid single filename under `log/` for both.
- Carry the owner decisions on automatic publication of other tickets'
  hand edits and on command exit status into the acceptance criteria at
  the owner gate.

## Peer review (2026-12-08, Codex)

Codex reproduced both directions of a file/directory collision, a stale
feature-branch log republished alongside unrelated work, and a landed push
reported as unpublished after a local ref lock. The corrections check the
entire proposed tree before pushing, drop each tracking-ref match before
fetch, and report local Git failures after publication as warnings. The
same-common-dir lock covers the snapshot and catch-up-only path.
Broken checkout pointers fail visibly. Staged state on an unborn branch
produces the unpublished-state note.

The regression suite drives the ticket/chat aliases with a fake agent, a
real nested bump, owner reassignment, script completion and a stubbed Slack
transport. A two-item Megalaunch records a first-item failure and runs the
second. Native Windows and macOS checks are deferred to release.

## Review findings (2026-12-08, Claude `/code-review medium` on PR #1343)

Not verified against the code or by tests; leads for the human review.

**Important**
1. A refusal makes every command fail (`src/coga_edge/session_publish.py:255`,
   `conflicts()`). Case: the developer is on `coga/T`, and T's `ticket.md` v1 is
   already published (HEAD has v0). A reviewer marks T done on main (v2), and the
   developer runs `git fetch`. Every later publish sees `theirs != head` and refuses.
   `_run_with_session` then turns each command's success into exit 1.
2. `coga show` loses new events for refs without a ticket directory
   (`src/coga/logfile.py:148`). Bootstrap, `system` and recurring
   `run <period> ok|failed` lines now go to `coga/log/<session-id>.log`, but
   `task_log_lines` reads only `log.md` and the ticket's `events.log`. Tests work
   around it (`shared_log_text` in test_commands and test_done_marker_emission).
3. A ticket `events.log` written by two clones never publishes again
   (`session_publish.py:253`). The rule requires the remote copy to be a
   byte-for-byte prefix of the local one, and nothing merges. `events.log` has no
   union merge driver, so `git pull` conflicts too. Case: A publishes a usage line,
   and B runs `coga owner T` in another clone. After that, every command B runs
   exits 1.

**Minor**
4. `src/coga_edge/megalaunch.py:1438`: `_publish_session` calls
   `run_session_exit` without checking `is_outermost`. A nested megalaunch
   publishes after each item, against the "nested processes never publish" rule.
5. `src/coga/session.py:101`: a lazily created id overwrites `COGA_SESSION_ID`
   while `COGA_SESSION_ROOT` still names the outer root (for example, `recurring --all`
   writing through another repo's config). Later children split the session
   across two log files.

**Direction under the fail-loud principle (PR #1344).** Avoid the reviewer's
suggested handling for 1 and 3 (tracking which versions were already published,
or merging logs union-style). Simpler: a refused session publish prints its
message but keeps the command's own exit code, and `coga sync` is the deliberate
retry. 2 is a plain bug. 4 and 5 are small fixes.

Separately observed: `ticket-exit` switched an editable install from this branch to
`main` before `git/session-exit` ran. The hook then failed with "Cannot read workflow
script .../session-exit/run.py" and suggested a `coga sync` that `main` lacks.
That is loud and correct; after merge it can only recur in Coga's own repo.
No fix, by decision.
