---
title: Move launch temporaries out of hidden .coga into a configurable work dir
status: active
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
step: 8 (review)
agent: claude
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
`cleanup-backup-*` tarball, invisible to the owner. The investigation
below identifies the shipped users of that retired path.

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

### What the investigation changed

The ticket assumed nothing reads the data area. Two shipped consumers do:

1. **Step `exit` failure record.** `src/coga/step_scripts.py`,
   `run_exit_after_transition()` writes `step-exit-failed` into
   `run_state.task_data_dir(cfg, ref)`. `exit_failure()` reads it back.
   Launch (`src/coga/launch.py`, before the first step and between chained
   steps), `src/coga/launch_script.py`, `src/coga_edge/megalaunch.py`,
   `src/coga/recurring.py` and `src/coga/recurring_runner.py` all refuse to
   continue while it exists. The packaged `recurring/dream` ticket checks
   `$COGA_DATA_DIR/tasks/recurring/<name>/step-exit-failed` before it cleans
   up a period ticket. This is real durable state, and it is hidden. It has to
   move into the ticket. It cannot simply be deleted.
2. **Rebase backup.** The packaged `git/ticket-enter/run.py`, `rebase()`,
   saves the live ticket files and log under
   `$COGA_TASK_DATA_DIR/rebase-saved/` (falling back to `$TMPDIR`). After a
   failed rebase, the error message points the user at that copy for recovery.
   If the copy moves into the purged `$TMPDIR`, a failed rebase loses the live
   ticket when the launch ends. Git has to hold the backup instead.

`COGA_SYSTEM_TMPDIR` cannot be dropped. Inside a launch, `TMPDIR` always
points at the per-launch token directory. A nested Coga process would then
put per-user locks (`oscompat.lock_dir()`), prompt files and `coga-done-*`
sentinels into a directory that only lives as long as that launch, and locks
would stop excluding each other. The variable stays and its meaning does not
change. Only its comments and docs lose the "repo-local" rationale.

The existing read-only purge already works: `run_state._remove_tree()` and
`_make_owner_writable()` shipped in `sweep-orphan-tmp-trees-that-contain-read-only-dire`
(done; commits `c771516f2`, `d5e09df4c`, `8c0c94dad`, `3d3f7a581`). This
ticket keeps those helpers unchanged and only re-roots them.

### Implementation decisions (2026-12-01)

- The owner approved an exact Git snapshot with a unique
  `refs/coga/rebase/<id>` recovery ref. It contains carried file bytes and
  Git file modes, including untracked attachments and absences. A recovery
  command restores it on the recorded branch after a failed rebase. The
  ref is removed after restoration.
- A retry clears the blackboard failure section before the exit hook
  publishes. A repeated failure records a fresh section in the checkout
  left by the hook. Legacy markers remain effective in linked checkouts
  until the operator resolves and removes them by hand.
- Local `[launch].work_dir` overrides shared configuration. Launch and
  exit-hook preflight check scratch before ticket and audit changes.
  Sweep and validation verify the private area's checkout record before
  examining tokens. Compatibility code only reads legacy markers and
  strips the two retired variables from child environments.
- The owner approved including the historical supersession note in the
  implementation commit. This ticket and its audit log remain live.

### Acceptance criteria

- [ ] With no `work_dir` configured, every tmp scope (attended launch, script
      phase, read-only dispatch, step scripts, megalaunch child chain,
      recurring clone, guided `coga ticket`) creates
      `<system_tmpdir()>/coga-<repo-name>-<hash8>/<token>/` and points
      `TMPDIR`/`TMP`/`TEMP` there. `<hash8>` is the first 8 hex digits of
      SHA-256 over `str(cfg.repo_root.resolve())`. `<repo-name>` is
      `host_repo_root(cfg).name` with characters outside `[A-Za-z0-9._-]`
      replaced by `_`, truncated to 32 characters.
- [ ] The per-checkout area holds a plain-text file `checkout` containing
      the absolute resolved Coga root. No name under the area or the work dir
      starts with `.`. Tokens and `<token>.lock` files keep their current
      format.
- [ ] Two checkouts of the same repository, including a linked worktree, get
      different areas. A sweep from one never inspects or removes the other's
      tokens.
- [ ] `[launch] work_dir = "<abs path>"` moves the root. `~` is expanded.
      A relative path or a non-string fails config load with `ConfigError`.
      A path that does not exist, or one that resolves inside
      `host_repo_root(cfg)`, makes the launch refuse with exit 2 before any
      state change. Config load does not check either, so one moved
      directory never breaks every command.
- [ ] The token directory is fully removed when the scope ends: normal
      exit, failure, interrupt, and read-only files or directories inside it
      (the existing `_remove_tree` tests still pass when re-rooted).
- [ ] `COGA_DATA_DIR`, `COGA_TASK_DATA_DIR`, `DATA_DIR_ENV`,
      `TASK_DATA_DIR_ENV`, `data_root`, `task_data_dir`,
      `ensure_task_data_dir`, `data_env`, `ensure_layout`,
      `_primary_coga_root`, `OWNER_FILE`/`read_owner`, `StateReport`/
      `StateEntry`/`usage`/`owned_entries`/`human_size` (if unused
      afterwards), the `stale-state` issue, and the `State:` text and
      `state` JSON object in `coga validate` are gone. After the change,
      `grep -rn "COGA_DATA_DIR\|COGA_TASK_DATA_DIR" src tests docs AGENTS.md`
      finds only the two names used to strip legacy variables from child
      environments.
- [ ] `coga init` and every launch path create nothing under
      `<coga root>/.coga/`. A test asserts that a fresh init followed by a
      script launch leaves no `.coga/data` and no `.coga/tmp`.
- [ ] A failed workflow `exit` script records the failure in the ticket as a
      CLI-owned blackboard section `## Step exit failure` (see Open
      Questions Q1), and every current `exit_failure()` caller still refuses
      while it is present. A successful `exit` run removes the section.
      Recovery means deleting the section by hand, and the hint text says so.
- [ ] `git/ticket-enter/run.py rebase` keeps its backup in Git, not on disk
      (see Q2). On failure, the error names the Git ref to restore from. No
      `rebase-saved/` directory is created anywhere.
- [ ] `coga validate` emits one `legacy-state` warning for each existing
      `<coga root>/.coga/data` and `<coga root>/.coga/tmp`. Each warning gives
      the path and size and lists any `step-exit-failed` files found, so a
      pending handoff is not silently forgotten. Neither `--fix` nor any
      launch removes these directories. `coga_edge/validate_drift.py`
      classifies `legacy-state` as human-needed, replacing the `stale-state`
      branch, and its `orphan-tmp` remediation text stops naming `.coga/tmp/`.
- [ ] `orphan-tmp` detection and `validate --fix` work against the new area.
- [ ] The base prompt, `coga-dev/principles` and the listed contexts state
      the rule (see Proposed shape, step 7). The base prompt no longer mentions
      `COGA_TASK_DATA_DIR` or `COGA_DATA_DIR`.
- [ ] `pytest` passes, including the new tests listed under Proposed shape.

### Proposed shape

Order of work, one PR:

1. **Config: `src/coga/config.py`.** Add `launch_work_dir: Path | None` to
   `Config`. Extend `_parse_launch()` to accept `work_dir` (string, `~`
   expanded, must be absolute; shape-checked only, like `_parse_upstream()`).
   Allow a `[launch]` table in `coga.local.toml` that may hold only
   `work_dir`. `idle_timeout`/`max_session` there get a tailored error ("team
   policy; set it in coga.toml"). The local value wins (Q3). Update the
   allowlist comments and the shipped `src/coga/resources/templates/coga/coga.toml`
   with a commented `# work_dir = "/path"` and one line explaining it.
2. **`src/coga/run_state.py`: re-root and shrink.**
   - Delete the whole data half (functions and constants listed above) and
     the usage report. Rewrite the module docstring for the new layout.
   - `work_root(cfg) -> Path`: `cfg.launch_work_dir or Path(system_tmpdir())`.
     Use `system_tmpdir()`, not `tempfile.gettempdir()`, so a nested launch
     inside an outer launch lands beside it and not inside the parent token.
   - `tmp_root(cfg) -> Path`: `work_root(cfg) / f"coga-{name}-{hash8}"`.
   - `_ensure_area(cfg)`: check that `work_root` exists and is not inside
     `host_repo_root(cfg)` (raise a `RunStateError`; callers map it to
     exit 2). Then `mkdir(exist_ok=True)` the area and write `checkout` if it
     is absent or different.
   - `launch_tmp_scope()`, `sweep_orphans()`, `find_orphans()`, the lock
     protocol, `_remove_tree()`, the socket-length warning: unchanged apart
     from the root. `find_orphans()` must stay read-only: if the area does
     not exist, it returns `[]` and creates nothing.
   - `legacy_state(cfg) -> list[LegacyArea]`, read-only: existing
     `<coga root>/.coga/data` and `.coga/tmp`, with byte size and any
     `step-exit-failed` paths found.
3. **Callers.** Remove data-dir calls and imports from:
   - `src/coga/launch.py` (`ensure_task_data_dir` before the agent spawn)
   - `src/coga/launch_script.py` (the `read_only` pop and the
     `ensure_task_data_dir` branch in the script-env builder)
   - `src/coga/task_env.py` (`TASK_ENV_KEYS`, `build_task_env()` docstring
     and `**data_env(...)`)
   - `src/coga/commands/ticket.py` (guided interview)
   - `src/coga/recurring_clone.py` (`data_env(cfg, None)` and its comment)
   - `src/coga_edge/megalaunch.py` (`ensure_task_data_dir` in the child chain)
   - `src/coga/commands/init.py` (`ensure_layout` call)

   Map `RunStateError` to the existing exit-2 refusal path wherever
   `launch_tmp_scope` is opened.
4. **Step exit failure into the ticket: `src/coga/step_scripts.py`.**
   `run_exit_after_transition()` writes the `## Step exit failure` section
   through the same blackboard helpers the CLI already uses for
   `## Blockers` (find them next to the `## Blockers` writer in the lifecycle
   code). The section holds the message, a timestamp and the recovery hint.
   `exit_failure()` reads the section from `ref`'s ticket. Remove
   `EXIT_FAILED_FILE`. Add the section name to the base prompt's and
   `coga/blackboard`'s list of command-written sections that cleanup must
   not delete. Update the dream ticket's check
   (`src/coga/resources/templates/coga/recurring/dream/ticket.md`) to look
   for that section.
5. **Rebase backup in Git:
   `src/coga/resources/templates/coga/bootstrap/skills/git/ticket-enter/run.py`
   `rebase()`.** Before clearing carried changes, build an exact Git tree
   of the live ticket, attachments, and log under a unique recovery ref.
   Restore the files with `restore_carried_files()` and remove the ref
   after success. On failure, print the ref and the command to recover it
   after finishing or aborting the rebase. Document it in
   `git/ticket-enter/SKILL.md`.
6. **Validate: `src/coga/validate.py`.** Drop `_check_run_state`'s
   stale-state branch, `_stale_owner_reason`, `_state_payload` and the
   `State:` printing. Keep orphan reporting and `--fix` sweeping. Add
   `legacy-state`. Mirror the change in `src/coga_edge/validate_drift.py`.
   Nothing in `src/` reads the JSON `state` key (checked 2026-12-01).
7. **Text: same PR.**
   - `src/coga/resources/prompt.md` "Unversioned state" becomes "State and
     scratch". Durable state goes in the ticket (body, blackboard,
     directory-form attachments) and Git. `$TMPDIR` is disposable,
     per-launch, outside the checkout, removed at exit, and fit for test
     suites and tools that walk up to a repository. There are no hidden or
     untracked durable stores. Git (branches, stash, reflog) is the backup
     before a rebase or cleanup. Keep the owner-grant rule for other writes
     outside the repo, the "reading is fine" line and the agent-CLI
     exception. Drop the separate "create a directory under
     `$COGA_SYSTEM_TMPDIR`" instruction: `$TMPDIR` now covers it.
   - `docs/contexts/coga-dev/principles/SKILL.md`: add a principle,
     **"Stateless; state lives in Git, surfaced."** Coga keeps nothing
     durable outside tracked, human-readable files under the Coga root, and
     launches hold only disposable scratch. Link it from the existing "No
     hidden state" entry in `coga-dev/patterns`.
   - Bundled contexts under
     `src/coga/resources/templates/coga/bootstrap/contexts/coga/`:
     `launch` ("Run state" rewritten: layout, `work_dir`, sweep confined to
     the checkout's area, `legacy-state`, no data vars), `script-tickets`,
     `init`, `prompt-composition`, `sandboxes`, `configuration` (`[launch]
     work_dir` row, local allowance), `architecture` and `blackboard` (new
     CLI section) where they mention any of this. Grep each file; don't
     assume.
   - `docs/contexts/coga-dev/codebase`, `coga-dev/packaging`,
     `coga-dev/testing` (the conftest rationale: the redirect is now a guard
     for a `work_dir` or a `TMPDIR` set inside a checkout), `AGENTS.md`.
   - Managed `.gitignore` comment in
     `src/coga/resources/templates/coga/.gitignore`, the root `.gitignore`
     and the block text in `src/coga/commands/update.py`. Keep the `.coga/`
     ignore line, because other machine-local stores still use it (see Out
     of scope). Reword the comment so it no longer names `data/` or `tmp/`.
   - Comments in `src/coga/oscompat.py` (`SYSTEM_TMPDIR_ENV`,
     `system_tmpdir()`) and the docstring of `tests/conftest.py`
     `pytest_configure()`.
   - `coga/tasks/v1/no-weird-state-in-personal-dir.md`: under its
     "Location: inside the existing `.coga/`" design decision and the
     data-area acceptance items, add a dated
     "Superseded 2026-12-01 by `move-launch-temporaries-out-of-hidden-coga-into-a`"
     note with the one-line reason. Don't rewrite the history.
8. **Tests.**
   - `tests/test_run_state.py`: rewrite the data tests into: default root
     under the system temp; `work_dir` moves it; the `checkout` record; area
     name format and sanitization; two Coga roots get distinct areas and
     sweeps don't cross; nested scope lands beside its parent, not inside it;
     `work_dir` missing or inside the checkout refuses; `find_orphans` on a
     missing area creates nothing; the existing read-only purge and sweep
     tests re-rooted; `legacy_state` reporting.
   - `tests/test_init.py`: init creates no `.coga/data` or `.coga/tmp`.
   - `tests/test_launch_script.py`, `tests/test_megalaunch.py`,
     `tests/test_recurring_clone.py`, `tests/test_ticket.py`: the child env
     has no `COGA_*DATA_DIR` and `TMPDIR` sits under the area.
   - `tests/test_step_scripts.py`, `tests/test_recurring_enter_exit.py`,
     `tests/test_migrate_step_scripts.py`: the exit-failure record is the
     blackboard section, written, detected and cleared.
   - `tests/test_ticket_enter_exit.py`: a successful rebase drops its
     recovery ref and preserves existing stashes. A conflicting rebase
     leaves the printed ref, which restores the live files.
   - Config tests: `work_dir` shape errors, local-only key rules, `~`
     expansion.
   - Tests must point `work_dir` (or `COGA_SYSTEM_TMPDIR`) at `tmp_path` so
     they never write to the real `/tmp/coga-*` areas.

### Out of scope

- Other hidden machine-local stores under `<coga root>/.coga/`: the
  recurring ledger and transcripts (`.coga/recurring-runs/`, read by
  `src/coga/recurring_autofix.py`), the recurring clone ledger
  (`src/coga/recurring_clone.py`, `_STATE_DIR`) and dream's
  `.coga/dream-scans/`. They break the same principle, but each has its own
  consumers and semantics. Follow-up tickets (Q5).
- Cleaning other checkouts' areas, or areas whose `checkout` path no longer
  exists. The OS temp cleaner owns those. `coga validate` reports only this
  checkout's area.
- Deleting existing `.coga/data` or `.coga/tmp`, or migrating their
  contents.
- Any change to the lock protocol, the token format, `_remove_tree`
  semantics, or the 64-byte socket warning.
- Removing or renaming `COGA_SYSTEM_TMPDIR`.

## Context

### Codebase facts (verified 2026-12-01)

- `src/coga/run_state.py` owns both areas today. `state_root()` is
  `cfg.repo_root / ".coga"`. `data_root()` maps a linked worktree to the
  primary checkout through `_primary_coga_root()`, which only exists for
  data. `launch_tmp_scope()` captures `system_tmpdir()` before redirecting and
  exports it as `COGA_SYSTEM_TMPDIR` in `env_overrides`. That export is what
  keeps nested Coga processes' locks in the shared system temp.
- `src/coga/oscompat.py`: `system_tmpdir()` returns `COGA_SYSTEM_TMPDIR` or
  `tempfile.gettempdir()`. Users of it include `lock_dir()`,
  `src/coga/compose.py` (prompt files), `src/coga/repl_supervisor.py` and
  `repl_supervisor_nt.py` (`coga-done-*` sentinels),
  `src/coga/skill_manager.py`, `src/coga_edge/skill_update_pr.py` and
  `src/coga/launch.py` (a placeholder path).
- `src/coga/task_env.py`: `host_repo_root(cfg)` is `cfg.repo_root.parent`
  when the Coga root is named `coga`, otherwise `cfg.repo_root`.
  `TASK_ENV_KEYS` carries the two data vars, and `build_task_env()` merges
  `data_env()`. `src/coga/authoring.py`, `recurring_clone.py` and
  `launch_script.py` iterate `TASK_ENV_KEYS` to scrub inherited env, so
  removing the keys from the tuple removes them everywhere.
- `src/coga/config.py`: `[launch]` is shared-only today
  (`_ALLOWED_SHARED_SECTIONS` includes `launch`, and the local allowlist
  does not). `_parse_launch()` returns the idle/max tuple and rejects
  unknown nested keys. `_parse_upstream()` is the precedent for a `~`-expanded,
  shape-only absolute path.
- `exit_failure()` callers: `src/coga/launch.py` (before the first step, and
  in the chain before each next step), `src/coga/launch_script.py`,
  `src/coga_edge/megalaunch.py` (two sites), `src/coga/recurring.py`,
  `src/coga/recurring_runner.py`.
- `tests/conftest.py` `pytest_configure()` moves pytest's temp root out of
  the checkout because launch `TMPDIR` used to sit inside it (incident on
  2026-11-23). Keep it as a guard.
- The live `.coga/data/` contains only agent-invented `rebase-saved/` copies
  and an orient `cleanup-backup-*` tarball (per the ticket). These are
  examples of what the new prompt rule forbids.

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
## Dev

pr: https://github.com/FastJVM/coga/pull/1309
branch: coga/move-launch-temporaries-out-of-hidden-coga-into--df31c8
base: main
remote: origin
reviewed: d0bf943daf3bbbcf88610a7bf384ef56c3de2fd0


## Design notes (design step, 2026-12-01)

- The spec is under `## Description` (sections from "What the investigation
  changed" through "Out of scope") and `## Context`.
- It departs from the seed in two places, both forced by the code:
  (a) `COGA_SYSTEM_TMPDIR` stays, because nested Coga locks need it;
  (b) two real data-dir consumers (the step-exit failure record and the
  rebase backup) move into the ticket and Git rather than just being
  deleted.

## Implementation handoff

- Scratch preflight runs before attended, guided, queued, and recurring
  execution can write ticket or audit state. Scope admission and validator
  repair verify the checkout record before operating on tokens.
- Exit-hook failures are visible in the ticket. Retry publication receives
  the cleared ticket, and the local gate is restored on another failure.
  The legacy compatibility guard remains read-only, including in linked
  worktrees. Default work directory selection preserves the system temp
  override for nested Coga processes.
- Git recovery and the historical supersession note follow the owner's
  two approvals. The packaged rebase helper reconciled the implementation
  commit with origin/main and preserved the live ticket and log byte-for-byte.
- Repository validation exited 0, with 80 warnings, including both legacy
  paths. The seeded fixture validated with no issues.
- Full Linux suite after reconciliation: 3330 passed, 29 skipped.

## Evaluator review

**Resolve before implementation.** The spec sections are in the composed
body, and the frozen workflow routes this evaluation to owner review before
branch work. Moving launch scratch and retiring the data area fit one PR
once the handoff and recovery behavior is specified.

### Must fix

1. **Define when the exit failure is cleared relative to publication.**
   `src/coga/step_scripts.py::run_exit_after_transition` currently clears
   its marker after the hook succeeds. Both packaged Git exit hooks call
   `src/coga_edge/ticket_git.py::publish_ticket`, which stages the current
   ticket before returning. Clearing a blackboard section after that call
   leaves it on the remote base even when the local retry succeeds. A fresh
   checkout can then refuse the already published handoff. Specify which
   ticket version is published on a retry and how a second failure or a
   partial publish leaves the gate intact. Cover both the local ticket and
   the remote base in the rejected-push/retry test
   (`tests/test_ticket_enter_exit.py::test_rejected_publish_fails_loudly_without_retry`)
   and cover the recurring publisher as well. Include the current manual
   recovery route in the contract.
2. **Preserve active legacy exit gates on upgrade.** In
   `src/coga/recurring.py`, the `exit_failure()` check precedes deleting and
   replacing a completed period ticket. A validator warning alone allows an
   unattended sweep to bypass a pending legacy handoff before the owner runs
   `validate`. The old `run_state.data_root()` also puts those records in
   the primary checkout for linked worktrees. Specify a read-only
   compatibility guard or an upgrade prerequisite that enforces equivalent
   protection before launch and cleanup. Test an existing legacy marker
   against a recurring rerun and a linked checkout, and state how operators
   recover without automatic deletion or migration.
3. **Require an exact, recoverable Git snapshot for rebase.**
   `src/coga_edge/ticket_git.py::save_carried_files` and
   `restore_carried_files` preserve the live ticket, log and attachments,
   including deletion of destination-only files. In a disposable Git repo,
   I confirmed that the proposed stash stores untracked files in its third
   parent, that applying it onto a changed ticket can conflict, and that a
   no-op stash leaves any prior top entry in place. A stash checkout from
   only the main tree misses the untracked files, and applying a patch also
   misses unchanged carried files whose upstream versions changed. Pick a
   concrete snapshot and restore contract, identify the exact backup across
   linked worktrees, and make cleanup remove only that backup. Add cases
   for a clean carried set with a prior stash, untracked and deleted
   attachments, and upstream edits to carried files. The conflict case
   should verify restoration from the identifier printed in the error.
4. **Check the work directory before durable effects.**
   `src/coga/commands/ticket.py::_resolve_or_create_target` can create a
   draft before `_run_authoring_session` opens a scope.
   `src/coga/recurring_runner.py::run_recurring_scan` can materialize or
   replace a period before `_launch_created`, and
   `src/coga/step_scripts.py::run_exit_after_transition` opens its scope
   after the lifecycle write. Catching an error where the scope opens is
   too late for the no-state-change criterion. Name the preflight
   boundaries and the behavior for an exit hook whose work root becomes
   unavailable after a transition. Include a file or unwritable path in
   the refusal cases. Test the public commands and confirm their ticket and
   audit state on refusal.
5. **Use the checkout record to protect the external area.**
   Proposed step 2 overwrites a differing `checkout` record, while
   `run_state.find_orphans` and `sweep_orphans` run independently of scope
   creation in `src/coga/validate.py::run`. An eight-digit hash can
   collide, and a pre-existing directory or symlink under a shared temp
   root can point at another checkout's files. Define how creation,
   inspection and repair verify the same area and fail safely on a
   mismatch or symlink. Specify permissions that keep the default area
   private on a shared host. Add mismatch and symlink tests for
   `validate --fix`. The Codex scratch contract in
   `coga/sandboxes` currently relies on workspace write access, so also
   state the write grant needed for a custom root outside that sandbox.
6. **Decide whether inherited data variables must be stripped.**
   Deleting their names from `task_env.TASK_ENV_KEYS` stops scrubbing
   them. `config.build_launch_env` starts from the inherited environment,
   and `apply_task_env`, read-only dispatch and recurring clone rely on
   their scrub lists. A new child under an older launch can still see the
   old paths. Require a seeded-inheritance test and allow a narrow scrub
   exception to the grep criterion, or limit the promise to variables
   exported by the new version.

### Optional refinements

- Use `system_tmpdir()` in the default acceptance criterion, including its
  inherited override. Limit the visible-name requirement to paths Coga
  creates for the layout. Clarify that the no-new-hidden-state test covers
  the two retired areas, since recurring ledgers and megalaunch's saved
  selection are out of scope. Say whether `legacy-state` is one warning
  per area per repo-wide validation run.
- Reconcile the seed's obsolete findings about data consumers and
  read-only purge with the investigation. Update the recovery and rebase
  passages in the owning `coga/workflows` and `coga/git` topics, and
  explicitly permit launch scratch in `coga/architecture` under
  **Keep work visible**. Carry the owner's decisions from Q1–Q4 into the
  acceptance criteria before implementation.

## Peer review findings

- Reproduced a file-to-directory change at the same attachment path on the
  base. Rebase returned success, moved the saved file from `notes` to
  `notes/notes`, and deleted the recovery ref. Exact restoration must keep
  the original path or stop with the recovery ref intact.
- Reproduced a private checkout scratch area with owner write and search
  access but no read access. Launch preflight admitted it, then orphan
  inspection and repair raised a raw permission error. Admission and
  validation need the work-directory error path.
- The owner approved both fixes. Exact restoration checks the whole
  replacement before removing entries and keeps the Git ref on refusal.
  The shared helper uses that mode where the recovery ref can retain the
  original files. Scratch admission now opens the area for listing, and
  validation translates a listing failure to its work-directory issue.
- Verified both corrections on the reviewed commit. Full Linux suite:
  3332 passed, 29 skipped.

## PR

```yaml
title: "Move launch scratch outside the checkout"
author: codex
author_evidence: "Codex implemented the original change and applied the corrections in a separate review session. The launch audit identifies both sessions."
head: d0bf943daf3bbbcf88610a7bf384ef56c3de2fd0
base: 7ab13eaf7afd7c669faf7add3a493433dd83fda0
depth: deep
rationale: "Review checkout area ownership, refusal before state writes, publication retries, and exact Git recovery. These changes affect launch and recurring workflow admission."
implementation: "Moves launch scratch to a configurable per-checkout area. Retires durable launch data, records exit failures in tickets, and saves rebase recovery snapshots in Git."
deviations: "The owner approved a unique Git recovery ref and inclusion of the prior design ticket's supersession note. The upgrade guard reads prior exit markers and clears the retired variables from child environments."
limitations: "Native Windows and macOS verification is deferred to release. The Linux checks used Python 3.12.12. The Python 3.11 interpreter has no pytest installation."
files:
  .gitignore: "Update the managed host ignore comment for machine-local runtime artifacts."
  AGENTS.md: "Update the repository instructions after retiring in-checkout launch state."
  coga/tasks/v1/no-weird-state-in-personal-dir.md: "Record the owner-approved supersession note in the prior design."
  docs/contexts/coga-dev/codebase/SKILL.md: "Update the source map for run-state ownership."
  docs/contexts/coga-dev/packaging/SKILL.md: "Update the machine-local artifacts description."
  docs/contexts/coga-dev/patterns/SKILL.md: "Link visible durable state to the stateless design principle."
  docs/contexts/coga-dev/principles/SKILL.md: "Make the stateless design rule explicit."
  docs/contexts/coga-dev/testing/SKILL.md: "Retain the guard against in-checkout temp roots."
  src/coga/commands/block.py: "Check exit-hook scratch before blocking a ticket."
  src/coga/commands/bump.py: "Check exit-hook scratch before advancing a ticket."
  src/coga/commands/init.py: "Stop scaffolding launch state directories."
  src/coga/commands/mark.py: "Check exit-hook scratch before completing or canceling a ticket."
  src/coga/commands/ticket.py: "Check scratch before creating a draft and scope the authoring child."
  src/coga/commands/update.py: "Update the managed host ignore block."
  src/coga/config.py: "Validate shared and local launch settings and resolve the work directory override."
  src/coga/launch.py: "Remove durable launch allocation and translate work directory refusals to exit 2."
  src/coga/launch_script.py: "Remove durable data environment setup from deterministic dispatch."
  src/coga/oscompat.py: "Explain how nested Coga processes preserve the system temp directory."
  src/coga/recurring_clone.py: "Give clone scripts disposable scratch and preserve their existing task isolation."
  src/coga/recurring_runner.py: "Preflight recurring runs before creating or replacing periods."
  src/coga/resources/prompt-ticket.md: "Protect the CLI-owned exit failure section during blackboard cleanup."
  src/coga/resources/prompt.md: "Direct agents to tracked files for durable state and scratch for disposable work."
  src/coga/resources/templates/coga/.gitignore: "Update the scaffold comment for the machine-local runtime ignore."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md: "State the tracked-state policy and where disposable launch scratch belongs."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/blackboard/SKILL.md: "Add the CLI-owned exit failure section to the cleanup protections."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: "Document configuration shape and precedence for the work directory."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md: "Describe Git-backed rebase recovery."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md: "Describe scaffold ownership after retiring in-checkout launch state creation."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: "Specify scratch layout, ownership, sweeping, cleanup, and retired-state warnings."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/prompt-composition/SKILL.md: "Describe the durable-state and scratch instructions in the base prompt."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/sandboxes/SKILL.md: "Document sandbox write access for custom work directories."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md: "Update the script environment contract for disposable scratch."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md: "Explain ticket-visible exit failures, retry publication, and legacy recovery."
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-enter/SKILL.md: "Document recovery-ref inspection, exact restoration, and refusal when unrelated files would be displaced."
  src/coga/resources/templates/coga/bootstrap/skills/git/ticket-enter/run.py: "Save and restore exact carried state via a unique Git recovery ref."
  src/coga/resources/templates/coga/coga.toml: "Show the optional work directory setting with its default."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Use the common pending-handoff check before cleaning up period tickets."
  src/coga/run_state.py: "Own private checkout-specific scratch, refuse unreadable areas, translate listing errors, and report retired state."
  src/coga/step_scripts.py: "Record failed exits in the blackboard and clear the section around retry publication."
  src/coga/task_env.py: "Remove the retired durable paths from task metadata."
  src/coga/validate.py: "Report legacy areas and repair verified orphan scratch without the old state payload."
  src/coga_edge/megalaunch.py: "Preflight scratch before queue changes and isolate each child chain."
  src/coga_edge/ticket_git.py: "Restore the exact carried paths over file and directory changes when the backup survives a refusal."
  src/coga_edge/validate_drift.py: "Classify legacy state and invalid scratch ownership as operator decisions."
  tests/conftest.py: "Describe the test temp isolation guard after the launch layout change."
  tests/test_config.py: "Test work directory shape, expansion, and local precedence."
  tests/test_dream_validate_drift.py: "Check the revised validator payload and scratch fix classification."
  tests/test_init.py: "Exercise clean init and script launch through the public commands."
  tests/test_launch_script.py: "Verify agent and script scratch, custom roots, cleanup, and refusal before audit."
  tests/test_megalaunch.py: "Assert child scratch placement and retired-variable removal."
  tests/test_migrate_step_scripts.py: "Check that workflow migration preserves the failed-handoff section."
  tests/test_recurring.py: "Seed a blackboard failure record to verify delegated admission."
  tests/test_recurring_clone.py: "Check clone child scratch and task environment isolation."
  tests/test_recurring_enter_exit.py: "Test recurring publication retries, linked-worktree legacy guards, and preflight refusal."
  tests/test_run_state.py: "Cover area identity, unreadable-area refusal, locks, cleanup, and read-only legacy warnings."
  tests/test_step_scripts.py: "Cover exit-record transitions and invalid scratch before and after the lifecycle write."
  tests/test_suite_temproot.py: "Exercise the pytest guard with an explicitly in-checkout temp directory."
  tests/test_ticket.py: "Cover guided authoring scratch and refusal before draft creation."
  tests/test_ticket_enter_exit.py: "Verify exact recovery across path type changes, protect nested tickets, preserve prior stashes, and publish cleared tickets."
review:
  reviewer: codex
  kind: self
  status: passed
  head: d0bf943daf3bbbcf88610a7bf384ef56c3de2fd0
  base: 7ab13eaf7afd7c669faf7add3a493433dd83fda0
  detail: "Codex reviewed the full committed diff and reproduced two failures in a fresh session. Codex also implemented the original change and wrote the corrections, so this is self-review. Regression checks verified exact attachment paths, protection of nested tickets and recovery refs, and diagnostics for unreadable scratch. The corrected head passed with no open review findings."
checks:
  - command: "TERM=dumb .venv/bin/python -m pytest -q"
    status: passed
    head: d0bf943daf3bbbcf88610a7bf384ef56c3de2fd0
    base: 7ab13eaf7afd7c669faf7add3a493433dd83fda0
    detail: "Pop!_OS 24.04 LTS and Python 3.12.12. 3332 passed and 29 skipped in 246.80 seconds."
  - command: "TERM=dumb .venv/bin/python -m pytest -q tests/test_ticket_enter_exit.py::test_rebase_git_snapshot_recovers_exact_ticket_state tests/test_run_state.py::test_unreadable_area_refuses_launch_and_is_reported_by_validation"
    status: passed
    head: d0bf943daf3bbbcf88610a7bf384ef56c3de2fd0
    base: 7ab13eaf7afd7c669faf7add3a493433dd83fda0
    detail: "Four focused regression cases passed in 1.61 seconds."
  - command: "git fetch origin && git rev-parse HEAD origin/main && git merge-base HEAD origin/main && git diff --check origin/main...HEAD"
    status: passed
    head: d0bf943daf3bbbcf88610a7bf384ef56c3de2fd0
    base: 7ab13eaf7afd7c669faf7add3a493433dd83fda0
    detail: "Peer review confirmed the base and reviewed head still match the tested diff."
  - command: "TERM=dumb .venv/bin/python -m coga.cli validate --json"
    status: passed
    head: d0bf943daf3bbbcf88610a7bf384ef56c3de2fd0
    base: 7ab13eaf7afd7c669faf7add3a493433dd83fda0
    detail: "Source checkout exited 0 with 104 tickets checked and 80 warnings, including one warning per retired area."
  - command: "env -u SLACK_WEBHOOK_URL /home/n/Code/coga/.venv/bin/python -m coga.cli validate --json"
    status: passed
    head: d0bf943daf3bbbcf88610a7bf384ef56c3de2fd0
    base: 7ab13eaf7afd7c669faf7add3a493433dd83fda0
    detail: "Ran from tests/fixtures/seeded-repo/coga. Exited 0, covering five tickets with no issues."
  - command: ".venv/bin/python src/coga/resources/templates/coga/bootstrap/skills/git/ticket-enter/run.py rebase"
    status: passed
    head: d0bf943daf3bbbcf88610a7bf384ef56c3de2fd0
    base: 7ab13eaf7afd7c669faf7add3a493433dd83fda0
    detail: "Ran with the ticket environment. The branch was up to date, and the live ticket and audit log were preserved byte-for-byte."
```
