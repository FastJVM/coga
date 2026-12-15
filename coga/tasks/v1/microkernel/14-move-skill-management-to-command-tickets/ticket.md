---
title: Move skill management to command tickets
status: done
owner: nicktoper
created: 2026-11-30 21:59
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
contexts:
- coga-dev/microkernel
- coga-dev/packaging
- coga-dev/testing
- coga/script-tickets
---

## Description

Move the whole `coga skill` procedure out of core and out of `coga_edge` into
one editable stateless command ticket, `bootstrap/skill-manage/`, so a repo can
change how skills are installed, updated, reported and proposed as a PR by
copying that one directory. Core keeps only libraries that have a real second
consumer.

Owner direction (2026-12-02): "we want everything in a ticket (and libs in the
core)". At main `03305abf1` the procedure is split across three places:
`src/coga/commands/skill.py` (167 lines, six Typer subcommands),
`src/coga/skill_manager.py` (1,516) and `src/coga_edge/skill_update_pr.py`
(696, the `--pr` flow the weekly job runs). All three move into the ticket
directory.

Done means: `coga skill install|install-local|install-url|update|remove` and
`coga skill-status` run from `bootstrap/skill-manage/`. `coga skill update
--all --json --pr` replaces `python -m coga_edge.skill_update_pr`. The weekly
`skill-update` job reaches both modes only through the public CLI, so a local
fork of the directory governs what the job runs. Results are unchanged apart
from the deliberate differences below.

### Owner decisions

- 2026-11-17: the read spelling is `coga skill-status`, one bootstrap directory
  with two default aliases (the `usage`/`status`/`show` read-only alias
  pattern). `coga skill status` is retired, with no core adapter.
- 2026-11-17: the ref is `bootstrap/skill-manage`, distinct from the
  `bootstrap/skills/` library and from `coga/skills/`.
- 2026-12-02: everything skill-specific lives in the ticket, including the
  `--pr` flow. A local copy of the directory forks the writers, the reader and
  the PR flow together. Nothing in core or `coga_edge` imports the moved code.

### Proposed shape

Package paths are relative to `src/coga/resources/templates/coga/`.

1. **Core libraries (no behavior change).** Move
   `skill_manager.skills_root` and `bundled_skills_root` to `coga.paths`;
   `validate._check_shebang_executables` and the moved manager both import
   them from there. Keep the existing shared libraries the manager already
   uses (`coga.config`, `coga.github_source`, `coga.oscompat`,
   `coga.skill.Skill`, `coga.text`, `coga.paths`). Do not promote any other
   manager helper into core unless this change gives it a second real
   consumer (`coga-dev/microkernel` rule 1).
2. **Create `bootstrap/skill-manage/`:**
   - `skill_manager.py`: today's `coga/skill_manager.py`, minus the moved
     roots.
   - `skill_update_pr.py`: today's `coga_edge/skill_update_pr.py`, importing
     its sibling as `from skill_manager import ...`. Its `SKILL_UPDATE_BRANCH`,
     job commit subject and patch-ID helper move with it.
   - `ticket.py`: the entry point, with `main(argv)`, a `__main__` guard and a
     `COGA_SCRIPT_HELP` check, importing siblings by bare name (as
     `recurring-promote/ticket.py` imports `promotion`). Subcommands carry
     today's arguments, help and messages: `install`, `install-local`,
     `install-url`, `update` and `remove` (writers), and `status` (reader).
     `update` gains `--pr`, `--pr-title`, `--base` and `--remote`, with
     today's `skill_update_pr.main` semantics: `--pr` requires `--all`; it
     runs the local preflight, then the branch-claim check, then
     `update_skills`, then the PR flow with `coga validate --json`
     verification, and prints the summary JSON on success. Writers load
     config with `require_user=True`, the reader with `require_user=False`.
     `SkillManagerError` prints on stderr and exits 2.
   - Sibling modules import only stdlib, declared third-party dependencies
     and public `coga.*`; never `coga.commands.*`, `coga_edge.*`, relative
     imports or `_`-prefixed core symbols.
   - `ticket.md`: the command contract owner. It covers both aliases and why
     there are two, every subcommand with its exit codes, `--json`
     stdout-only output, the `--pr` flow and its guards (moved from
     `coga/skill-management`), and the deliberate differences. Customization:
     copy the whole directory to `coga/bootstrap/skill-manage/`; that fork
     governs both aliases and the weekly job, is not updated by wheel
     upgrades, and deleting it returns to stock.
3. **Aliases in `src/coga/aliases.py`:**
   `"skill": "launch bootstrap/skill-manage --"` and
   `"skill-status": "launch --read-only bootstrap/skill-manage -- --read-status"`.
   Remove `skill` from `BUILTIN_COMMANDS` and document the pair in the alias
   comment. Retire `skill` the way `megalaunch`/`slack` were: a user alias
   whose target is `skill` gets a `ConfigError` naming
   `launch bootstrap/skill-manage --`, not "unknown command". The current
   `_RETIRED_BUILTINS` message assumes `bootstrap/<same name>`, so give it a
   name→ref mapping.
4. **Reader entry and guards (decided 2026-12-02).** The child cannot see
   its dispatch policy, so the read-only alias passes a hidden reader operand,
   `--read-status`, and `ticket.py` routes on it:
   - `--read-status [--check] [--json]` runs the reader. With
     `--read-status` first, any writer subcommand or other operand exits 2
     before the script loads config. That satisfies `coga/launch` "Read-only command
     dispatch": a read-only entry rejects write operands. (The alias appends
     user argv, so `coga skill-status update --all` arrives as
     `--read-status update --all` and must be refused.)
   - A literal `status` operand always exits 2 with
     `use \`coga skill-status\``, before loading config.
   - `coga skill --read-status` runs the reader under ordinary launch. That
     is harmless (stateless, no sweep, no audit) and accepted.
   - `coga skill` with no arguments prints help and exits 2. `--help`
     follows the `COGA_SCRIPT_HELP` contract in `coga/script-tickets`.
   Do not add a launch environment signal.
5. **Delete** `src/coga/commands/skill.py`, `src/coga/skill_manager.py`,
   `src/coga_edge/skill_update_pr.py`, and the `skill` entries in
   `cli._LAZY_COMMANDS` and `cli._GROUP_COMMANDS`. Leave no forwarding stub.
6. **Weekly job (`coga_edge.skill_update`) stays at the edge.**
   `build_update_command` becomes
   `[sys.executable, "-m", "coga.cli", "skill", "update", "--all", "--json"]`
   plus `["--pr", "--pr-title", title]` in PR mode. Keep its 0/1/2 contract,
   structured failures and non-zero-is-failure rule. It imports nothing from
   the ticket directory.
7. **Docs, same PR.** `coga/skill-management`: new spellings, link
   `bootstrap/skill-manage/ticket.md` as the command-contract owner, and
   summarize rather than restate the `--pr` guards. `coga/cli`: replace the
   `skill` row with the two aliases. Fix every live `coga skill status` and
   `python -m coga_edge.skill_update_pr` reference: bundled
   `bootstrap/skills/bootstrap/{skill-update,import,dream/scan/contract-audit,dream/scan/knowledge-scan}`,
   `bootstrap/workflows/skill-update/run.md`, `recurring/skill-update/ticket.md`,
   the comment in `coga.config` that names `skill status`, and local
   `docs/contexts/coga-dev/codebase/SKILL.md`. Task tickets such as
   `coga/tasks/recurring/dream/ticket.md` are retained history; leave them.
   The fork docs warn that an uncommitted local fork at a path tracked on
   the base branch trips the `--pr` dirty-tree preflight. In `coga-dev/microkernel`, close the `skill *` row of
   "Open command placements" with the receipt and update the edge packaging
   paragraph that says `skill_manager` stays in core. Do not edit
   `docs/archive/**`.
8. **Tests and packaging.**
   - Add the four resources to `tests/required_package_resources.txt`; add no
     live local copy to this repo.
   - Carry `tests/test_skill_manager.py` and the `skill_update_pr` tests
     forward under one module identity shared with the in-process `ticket.py`
     (register the sibling directory on `sys.path`, import `skill_manager`
     and `skill_update_pr`, load `ticket.py` via `spec_from_file_location`),
     so existing monkeypatches still apply. Isolate `sys.modules` between
     stock and fork loads as the recurring-promote tests do. Replace in-process
     `CliRunner(app, ["skill", ...])` calls with `main(argv)`, keeping a few
     real alias subprocess tests.
   - Update `tests/test_cli.py`, `tests/test_validate.py`,
     `tests/test_aliases.py`, `tests/test_skill_update.py` (new argv),
     `tests/test_init.py` (obsolete `coga.skill_manager.*` patches),
     `tests/test_run_state.py` (its per-file table names both moved modules)
     and `tests/test_packaging.py` (`_context_navigation_sources` imports
     `gh_skill_repo`; it must still work against the control tree).

### Deliberate user-visible differences

1. `coga skill status [--check] [--json]` becomes `coga skill-status
   [--check] [--json]`; `coga skill status` exits 2 naming the new spelling.
   Output, JSON fields and exit codes are otherwise unchanged.
2. `python -m coga_edge.skill_update_pr [...]` becomes `coga skill update
   --all --json --pr [...]`, with the same guards, output and exit codes.
3. Writers are stateless bootstrap-script launches: stderr carries the
   `→ coga launch bootstrap/skill-manage -- ...` alias framing. Stateless
   script launches write no audit lines (`launch_script.run_script_phase`
   guards both with `not stateless`), so `coga/log.md` is unchanged.
4. An explicit `coga launch --agent <agent> bootstrap/skill-manage -- ...`
   uses the standard launch handling for script targets.
5. The script child runs from the host repo root, so a relative
   `install-local <path>` now resolves against the repo root rather than the
   caller's cwd. `ticket.md` says so; a test pins it.
6. A user alias that targets `skill` now fails config validation with a
   pointer to `launch bootstrap/skill-manage --`.

### Acceptance criteria

- [ ] `src/coga/commands/skill.py`, `src/coga/skill_manager.py` and
      `src/coga_edge/skill_update_pr.py` are gone. No `coga` or `coga_edge`
      module imports, path-loads or forwards to `bootstrap/skill-manage`.
      `cli.py` has no `skill` head or group entry; `BUILTIN_COMMANDS` has no
      `skill`.
- [ ] `paths.skills_root`/`bundled_skills_root` are called by both
      `validate` and the ticket's manager. The ticket's Python imports no
      `_`-prefixed `coga` symbol and nothing from `coga_edge`.
- [ ] Default aliases `skill` and `skill-status` exist as in shape step 3,
      and `coga --help` lists both. A user alias targeting `skill` fails
      with the retired-builtin pointer (`tests/test_aliases.py`).
- [ ] Every existing `test_skill_manager` behavior passes against the moved
      code (GitHub, URL, local and bundled outcomes; include/pruning;
      digests and legacy repair; adaptation and conflict; `--force`; notes;
      metadata-only changes; exact refs and namespace collisions; gh
      preflight before writes; nested GitHub refs; every update and status
      JSON field).
- [ ] Every existing `--pr` guard test passes against
      `coga skill update --all --json --pr`: staged/unstaged/untracked
      preflight, clean skills baseline, hand-pushed open-PR commit protection
      (ancestry and patch checks against the real push destination), the
      observed remote head in the push lease, skills-only commit, original
      branch restored, verification capture, draft PR create/update.
- [ ] Through the real alias subprocess path: (a) `coga skill-status --json`
      with no configured user, agent or TTY, on a dirty tree, prints only
      JSON on stdout and leaves `git status`, `coga/log.md` and HEAD
      unchanged; (b) `coga skill status` exits 2 with the pointer and writes
      nothing; (b2) `coga skill-status update --all` exits 2 and writes
      nothing; (c) `coga skill remove` or `install-local` changes the skills
      tree.
- [ ] `coga_edge.skill_update.run_update_json`, run against the real alias
      path in a temp repo in both plain and PR modes (PR mode with faked
      `gh`), gets stdout JSON its parser accepts; an inner refusal maps to
      the job's existing failure result. Do not mask the known stateful-job
      dirty-log preflight issue (`_v2/skill-update-aborts-on-uncommitted-log-file`);
      it is out of scope here.
- [ ] Local fork: an edited complete copy at `coga/bootstrap/skill-manage/`
      governs `coga skill`, `coga skill-status` and the weekly job's call
      from an installed wheel with read-only package resources; removing it
      returns to stock. Extend `tests/test_packaging.py` as the promotion
      and report tickets did.
- [ ] Docs updated per shape step 7. No live `coga skill status` or
      `coga_edge.skill_update_pr` reference remains outside
      `docs/archive/**`, retained history and the refusal test.
      `coga validate --json` is clean.
- [ ] Verification follows `coga-dev/testing`: affected tests, full Linux
      suite, CLI smoke and task validation, with full receipts; Windows and
      macOS deferred to release.
- [ ] The blackboard records before/after physical line counts (core, edge,
      ticket Python, tests, docs) at named revisions. Baseline: main
      `03305abf1`, core `commands/skill.py` 167 + `skill_manager.py` 1,516 =
      1,683; edge `skill_update_pr.py` 696.

### Out of scope

- Moving the weekly reporting job `coga_edge.skill_update` (it stays at the
  edge and only changes its argv).
- New skill sources, `gh skill` overwrite policy, plugin systems, nested
  alias machinery, a launch environment signal for read-only dispatch.
- A core `skill` adapter or compatibility head for `skill status`.
- `coga fork`/`fork-copy` and ticket authoring (tickets 12 and 13).

## Context

### Current code relationships (main `03305abf1`)

- `branchsweep.py` no longer exists (plain-Git migration). The `--pr` flow,
  `SKILL_UPDATE_BRANCH` and its patch-ID helper already live in
  `coga_edge.skill_update_pr`, which imports `Runner`, `SkillManagerError`,
  `SkillUpdateSummary`, `VerificationResult`, `render_update_pr_body`,
  `run_subprocess`, `skills_root` and `update_skills` from
  `coga.skill_manager`.
- `skill_manager` no longer imports `git._git_env`.
- Outside `commands/skill.py` and `coga_edge.skill_update_pr`, the only core
  consumer of `skill_manager` is `validate.py` (`skills_root`,
  `bundled_skills_root`).
- `coga_edge.skill_update.build_update_command` runs
  `coga_edge.skill_update_pr --pr-title T` in PR mode and
  `coga.cli skill update --all --json` otherwise; `run_update_json` treats
  any non-zero exit as failure.
- Read-only launch exists (`coga launch --read-only`; aliases `usage`,
  `status`, `show`). Stateless script launches write no audit lines and
  nothing sweeps state; read-only dispatch skips teardown entirely.
- Precedents: `bootstrap/recurring-promote/{ticket.py,promotion.py}`
  (sibling import, alias with trailing `--`); the `show`/`status`/`usage`
  report tickets and their test helpers.

### Required reads

Package user topics under `src/coga/resources/templates/coga/bootstrap/contexts/`:
`coga/launch` ("Read-only command dispatch"), `coga/edge-code`, `coga/cli`.
Attached: `coga/skill-management`, `coga/script-tickets` and the local
`coga-dev/{microkernel,packaging,testing}` topics.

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
          checkout: create-or-reuse        # Entry checkout: control, create-or-reuse, reuse-required, manual.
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

<!-- coga:blackboard -->
## Dev

pr: https://github.com/FastJVM/coga/pull/1318
branch: coga/v1-microkernel-14-move-skill-management-to-comma
base: main
remote: origin
reviewed: 72ee1d453753759ecb22892e506af5aca12a55c3


## Re-scope — 2026-12-02

Owner, attended: Q1/Q2 answered "yes", both moot now (no exit 75 from
`coga skill update`; 04b already moved the job to `coga_edge`). Direction:
"everything in a ticket (and libs in the core)" — the `--pr` flow joins the
ticket directory; the weekly job calls the public CLI. Body rewritten against
main `03305abf1`. Cold evaluator run the same day;
its must-fix items (reader operand, relative paths, retired `skill` alias)
are folded into shape steps 3–4 and differences 5–6.

## Implement — 2026-12-02 (claude, attended)

Plan confirmed by the owner ("ok"). Implemented per shape steps 1–8.
Decisions made while implementing:

- `ticket.main(argv)` routes before Typer: `--read-status` anywhere → reader
  (only `--check`/`--json`/`--help` allowed, else exit 2 pre-config); first
  positional `status` → exit 2 with the pointer; no args → writer help, exit 2.
  A skill literally named `status` stays removable (`remove status` has
  `remove` as first positional).
- `--pr` flow entry is `skill_update_pr.run_pr_update(cfg, title, base,
  remote)` (preflight → claim → update → flow); the old argparse `main` is
  gone. `--pr-title/--base/--remote` without `--pr` and `--pr` with a skill
  argument exit 2 (new refusals; previously those flags did not exist on
  `coga skill update`). PR-mode JSON is now indented like plain `--json`
  (was one line); the job's `json.loads` accepts both.
- `ticket.py` must not import `click` directly: the launched interpreter's
  env had typer but not a top-level `click` (smoke failure); help for the
  no-arg case runs the Typer app with `--help`.
- Tests share one module identity via `tests/skill_manage_helpers.py`
  (`STOCK`, `fork_modules`).

Line counts (physical, `wc -l`):

| Area | main `03305abf1` | `a5762a5c7` |
| --- | --- | --- |
| core skill code | `commands/skill.py` 167 + `skill_manager.py` 1,516 = 1,683 | 0 (+10 lines of roots in `paths.py`) |
| edge | `coga_edge/skill_update_pr.py` 696 | 0 |
| ticket Python | — | `skill_manager.py` 1,508 + `skill_update_pr.py` 696 + `ticket.py` 275 = 2,479 |
| ticket contract | — | `ticket.md` 88 |
| tests | `test_skill_manager.py` 3,067 | 3,058 + `test_skill_manage.py` 378 + helper 73 |
| docs | `coga/skill-management` 169 | 162 |

Handoff for review:

- Reconcile: `ticket-enter/run.py rebase` refused on an unrelated pre-existing
  dirty `coga/tasks/recurring/blocker-reminders/ticket.md` (not this task's);
  live files were restored from its saved ref. `origin/main` (`f537040e0`)
  is the merge base and has no newer commits, so no rebase was needed. The
  blocker-reminders edit was left untouched for its owner.
- Not done here: native Windows/macOS (release-only); no independent review
  yet (the review step owns it).
- Review focus: `ticket.main` routing/refusals, `run_pr_update` ordering,
  the `_RETIRED_BUILTINS` name→ref map, and `tests/skill_manage_helpers.py`
  module identity (bare `skill_manager`/`skill_update_pr` in `sys.modules`).

## Peer review — Codex

Independent review of Claude's implementation at
`a5762a5c72e3eba65564dd49798b659e06a971ab` against merge base
`f537040e0010bcb4433511fb65e2a2b36ccc3b64`. Launch
`3f0ae130-d7a5-4727-a0cb-b0d66e989d93`, with no implementation-session overlap.

- `coga skill update --all --json --pr --pr-title --read-status` returned
  the reader-only diagnostic because routing matched the token inside an
  option value. The published alias always prefixes the marker.
- `--remote ''` silently falls back to `origin` before the PR guard. The
  former entry passed the explicit value to Git. `--pr-title ''` similarly
  falls back to the default title.
- `coga --agent codex skill --help` exits 2 with `No such option: --agent`.
  The option belongs to explicit `coga launch`, so the command contract
  needs a correction.
- Affected tests under Python 3.12.12 on Pop!_OS 24.04 LTS (Linux
  7.2.15-76070215-generic) passed at the implementation head. Command
  `PYTHONPATH=$PWD/src TERM=dumb .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_skill_manage.py tests/test_skill_manager.py tests/test_skill_update.py tests/test_aliases.py tests/test_cli.py tests/test_init.py tests/test_validate.py tests/test_run_state.py tests/test_packaging.py`
  returned 594 passed in 42.97s.
- Fresh fetch confirmed `origin/main` advanced to
  `4b21160b65ecbb5a36820c1946510ac2abfb11fb` by a ticket-state-only commit.
  The owner confirmed the fixes and lease-protected branch update.
- Codex restricted reader selection to the leading marker and preserved
  explicitly supplied PR titles and remotes. Added regression cases and
  exercised the fork's PR entry point from the installed wheel. Corrected
  the documented `--agent` invocation.
- `git/ticket-enter/run.py rebase` reconciled the two commits onto `origin/main`.
  Git's temporary autostash preserved the unrelated blocker-reminders edit,
  whose working file had the same hash before and after. `git range-diff`
  matched the implementation patch and showed one added review correction.
- At `72ee1d453`, the implementation and contract still total 2,479 ticket
  Python lines and 88 contract lines. `test_skill_manage.py` grew from 378
  to 385 lines and `test_packaging.py` grew by 10 lines from `a5762a5c7`.
  Core, edge and the other docs have the same counts recorded above.
- The initial full Linux run at `a5762a5c7` on Python 3.11.15 returned
  3,371 passed and 29 skipped in 470.38s. The final-head receipts below
  cover the review corrections.

## PR

```yaml
title: Move coga skill into the bootstrap/skill-manage command ticket
author: claude
author_evidence: >-
  Attended implement session run by Claude Code (claude-opus-5-5), launch
  5f08da4c-e972-434e-a4d1-0ae1cc6c5721. Codex authored the follow-up
  review corrections in a separate launch. The owner approved both plans.
head: 72ee1d453753759ecb22892e506af5aca12a55c3
base: 4b21160b65ecbb5a36820c1946510ac2abfb11fb
depth: deep
rationale: >-
  Moves 2,379 lines of command code out of core and the edge into a stateless
  command ticket, changes two user-visible spellings, the weekly job's argv
  and alias validation. Review corrected how the parser recognizes the
  reader marker and preserves explicit PR option values.
implementation: >-
  skill_manager.py and skill_update_pr.py move (git mv) into
  bootstrap/skill-manage beside a new ticket.py (Typer, main(argv), reader
  routing on the leading --read-status operand, retired status refusal,
  update --pr/--pr-title/--base/--remote via skill_update_pr.run_pr_update)
  and ticket.md (command contract). Default aliases skill and skill-status;
  skill leaves BUILTIN_COMMANDS and the lazy CLI table; retired-builtin
  aliases now map name to ref. paths.skills_root/bundled_skills_root serve
  validate and the ticket. coga_edge.skill_update calls coga skill update
  --all --json [--pr --pr-title T].
deviations: >-
  New exit-2 refusals for --pr-title/--base/--remote without --pr and for --pr
  with a skill argument (these flags are new on coga skill update). PR-mode
  JSON is indented like plain --json instead of one line; the job's parser
  accepts both. Otherwise the deliberate differences listed in the ticket.
limitations: >-
  Native Windows and macOS verification deferred to release. The known
  stateful-job dirty-log preflight issue
  (_v2/skill-update-aborts-on-uncommitted-log-file) remains out of scope.
files:
  docs/contexts/coga-dev/codebase/SKILL.md: Describe the command ticket and drop the core skill_manager entry.
  docs/contexts/coga-dev/microkernel/SKILL.md: Close the skill open placement with the settled boundary.
  docs/contexts/coga-dev/packaging/SKILL.md: Note the shipped skill-manage implementation and its wheel fork test.
  src/coga/aliases.py: Add skill and skill-status aliases, drop the built-in, map retired built-ins to refs.
  src/coga/cli.py: Remove the skill head and group entries.
  src/coga/commands/skill.py: Deleted; replaced by bootstrap/skill-manage/ticket.py.
  src/coga/config.py: Name skill-status among the user-optional read surfaces.
  src/coga/paths.py: Host skills_root and bundled_skills_root for validate and the ticket.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: Replace the skill row with the two aliases.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md: Name skill-status as the mixed-procedure read-only case.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/skill-management/SKILL.md: New spellings, link the command contract, summarize the --pr guards.
  src/coga/skill_manager.py: Moved to the command ticket (old path).
  src/coga/resources/templates/coga/bootstrap/skill-manage/skill_manager.py: Moved manager, roots imported from coga.paths.
  src/coga_edge/skill_update_pr.py: Moved to the command ticket (old path).
  src/coga/resources/templates/coga/bootstrap/skill-manage/skill_update_pr.py: Moved --pr flow with sibling import and run_pr_update entry.
  src/coga/resources/templates/coga/bootstrap/skill-manage/ticket.md: Command contract for both aliases, subcommands, --pr flow and forking.
  src/coga/resources/templates/coga/bootstrap/skill-manage/ticket.py: Entry point routing reader, writers and --pr.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/contract-audit/SKILL.md: Point gh_skill_repo at its new home.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/knowledge-scan/SKILL.md: Point gh_skill_repo at its new home.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/import/SKILL.md: Use coga skill-status.
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/skill-update/SKILL.md: Use coga skill update --all --json --pr.
  src/coga/resources/templates/coga/bootstrap/workflows/skill-update/run.md: Use coga skill update --all --json --pr.
  src/coga/resources/templates/coga/recurring/skill-update/ticket.md: New command spelling and fork note.
  src/coga/validate.py: Import the skill roots from coga.paths.
  src/coga_edge/skill_update.py: Build the public CLI argv for plain and PR modes.
  tests/required_package_resources.txt: Pin the four skill-manage resources.
  tests/skill_manage_helpers.py: Shared module identity and fork loader for the ticket modules.
  tests/test_aliases.py: Cover the new aliases, retired skill target and help listing.
  tests/test_cli.py: Run skill-status without a user through the real alias.
  tests/test_init.py: Patch the moved manager instead of coga.skill_manager.
  tests/test_packaging.py: Wheel resources, navigation import, installed-wheel fork of skill-manage.
  tests/test_run_state.py: Point the temp-dir audit at the moved modules.
  tests/test_skill_manage.py: Routing, alias subprocess guards, weekly job plain/PR/refusal, fork isolation.
  tests/test_skill_manager.py: Run existing manager and --pr tests against the moved code via ticket.main.
  tests/test_skill_update.py: New argv and doc wording assertions.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 72ee1d453753759ecb22892e506af5aca12a55c3
  base: 4b21160b65ecbb5a36820c1946510ac2abfb11fb
  detail: >-
    Codex manually reviewed the full committed diff and exercised the public
    alias paths in launch 3f0ae130-d7a5-4727-a0cb-b0d66e989d93, separate from
    Claude's implementation session. Codex authored and verified the
    follow-up operand corrections. The rebased implementation patch matched
    the original in git range-diff. The final review covered the reader
    refusal, help path, provenance compatibility, PR guard order, lease,
    skills-only publication and local forks. No open findings.
checks:
  - command: PYTHONPATH=$PWD/src TERM=dumb .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 72ee1d453753759ecb22892e506af5aca12a55c3
    base: 4b21160b65ecbb5a36820c1946510ac2abfb11fb
    detail: >-
      Pop!_OS 24.04 LTS (Linux 7.2.15-76070215-generic), Python 3.12.12.
      3374 passed, 29 skipped in 396.91s. Live changes were confined to
      coga/tasks and coga/log.md.
  - command: PYTHONPATH=$PWD/src TERM=dumb "$TMPDIR/skill-review-python311/bin/python" -m pytest -q -p no:cacheprovider tests/test_skill_manage.py tests/test_skill_manager.py tests/test_skill_update.py tests/test_aliases.py tests/test_cli.py tests/test_init.py tests/test_validate.py tests/test_run_state.py tests/test_packaging.py
    status: passed
    head: 72ee1d453753759ecb22892e506af5aca12a55c3
    base: 4b21160b65ecbb5a36820c1946510ac2abfb11fb
    detail: >-
      Pop!_OS 24.04 LTS (Linux 7.2.15-76070215-generic), Python 3.11.15.
      597 passed in 55.95s, including the wheel fork in both job modes.
  - command: PYTHONPATH=$PWD/src .venv/bin/python -m coga.validate --json
    status: passed
    head: 72ee1d453753759ecb22892e506af5aca12a55c3
    base: 4b21160b65ecbb5a36820c1946510ac2abfb11fb
    detail: "Repository validation under Python 3.12.12. 0 errors, 80 warnings."
  - command: PYTHONPATH=$PWD/src TERM=dumb .venv/bin/python -m coga.cli validate --task v1/microkernel/14-move-skill-management-to-command-tickets --json
    status: passed
    head: 72ee1d453753759ecb22892e506af5aca12a55c3
    base: 4b21160b65ecbb5a36820c1946510ac2abfb11fb
    detail: "Task validation under Python 3.12.12. 0 errors, 7 warnings."
  - command: PYTHONPATH=$PWD/src TERM=dumb .venv/bin/python -
    status: passed
    head: 72ee1d453753759ecb22892e506af5aca12a55c3
    base: 4b21160b65ecbb5a36820c1946510ac2abfb11fb
    detail: >-
      Subprocess smoke using python -m coga.cli. skill-status --json
      emitted JSON-only stdout, the retired reader and reader-with-writer
      operands returned 2, update --pr without --all returned 2 through
      both the alias and explicit launch --agent, top-level help listed
      skill-status, and writer help worked outside the repository. A help
      token consumed by --pr-title refused before ordinary launch.
  - command: Windows and macOS full suite
    status: not-run
    detail: "Native checks are release-only (coga-dev/testing)."
```

## Superseded designs

### 2026-11-17 design (superseded 2026-12-02)

Extracted `SKILL_UPDATE_BRANCH`/`verbatim_patch_ids` into `branchsweep` and a
public `git.git_env`; exit 75 for the `--pr` branch-claim refusal; reporting
job in core. Superseded because the plain-Git migration deleted `branchsweep`,
moved the `--pr` flow and the job to `coga_edge`, and removed the sweep.
