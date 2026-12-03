---
title: Move ticket authoring to a command ticket
status: active
owner: nicktoper
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    skills:
    - code/design
    assignee: agent
    checkout: control
  - name: evaluate-design
    skills:
    - code/review-design
    assignee: other-agent
    checkout: control
  - name: review-design
    skills: []
    assignee: owner
    checkout: control
  - name: implement
    skills:
    - code/implement
    assignee: agent
    requires: branch
    checkout: create-or-reuse
  - name: peer-review
    skills:
    - code/peer-review
    assignee: other-agent
    checkout: reuse-required
  - name: open-pr
    skills:
    - code/open-pr
    assignee: agent
    requires: pr
    checkout: control
  - name: review
    skills:
    - code/address-pr-comments
    assignee: owner
    checkout: reuse-required
step: 4 (implement)
agent: claude
---

## Description

Move the guided `coga ticket` command to the editable stateless
`bootstrap/ticket` script so repositories can fork the authoring procedure.
Keep the current plain-Git behavior. The command writes drafts and the
interview audit locally, then validates the affected local tickets after a
successful interview. Users share changes through their normal Git workflow.

### Proposed shape

- Add `ticket = "launch bootstrap/ticket --"` under `[aliases]` in the
  committed `coga/coga.toml` and give the package default alias the same
  expansion so existing repositories can upgrade without editing their
  config. Launch resolves the `bootstrap/ticket` directory local-first and
  runs its sibling `ticket.py`. The trailing `--` forwards authoring arguments
  to the script. Ship the package `bootstrap/ticket/ticket.py` shim calling
  `coga_edge.authoring.main`.
- Remove the old built-in command and the `bootstrap/ticket` special case in
  core launch so both spellings use the same interview and validation path.
  Move the current command and validation helpers into that self-contained
  module. A repository can copy the module over its local `ticket.py` to
  fork it. Keep `coga.authoring.resolve_authoring_agent` shared with
  megalaunch. Move draft creation and title splitting into `coga.create`,
  with CLI presentation in each caller. Remove the old authoring adapter and
  ContextVars. If a configured alias still targets the retired built-in,
  reject it with the existing migration diagnostic and tell the operator to
  use `launch bootstrap/ticket --` followed by their arguments.
- Keep the current operands, picker, agent precedence and kickoff tokens.
  Bare `coga launch bootstrap/ticket` now runs the same empty interview and
  validation as bare `coga ticket`. To select the interviewer on a direct
  launch, pass `-- --agent X`. The outer launch option retains its current
  behavior for stateless scripts. The script and interviewer start from the
  host repository root, the standard working directory for command tickets.
- Megalaunch invokes `launch bootstrap/ticket -- <qualified slug> --agent X`
  in a child with inherited streams, cleared outer session identity and
  `COGA_AUTHORING_EXISTING_TARGET=1`. The stock implementation consumes
  that marker before spawning the interviewer and requires an exact slug.
  A vanished pick cannot become a title, an unavailable interviewer is
  reported, and a failed interview leaves the draft for the check phase.
- Retain the local-first bootstrap directory contract. At resolution, refuse
  an override when the package ships `ticket.py` and the local directory
  lacks a usable `ticket.py`. Tell the operator to restore the packaged
  script entry or remove the override.
  Preserve that error on ordinary launch and help when the workspace
  resolves. The help path handles `BootstrapOverrideError` before the
  ordinary `TaskNotFoundError` fallback, so it can show the remedy without
  requiring a configured user. Report the error in megalaunch's authoring
  pass. The legacy default-agent override gains the stock shim beside its
  local `ticket.md`;
  it keeps using the installed implementation. Diagnose on use through the
  resolver. A repository-wide override inventory is outside this migration.
- Make the stock script honor `COGA_SCRIPT_HELP` and refuse execution under
  `--read-only` before opening an interview or writing a draft or audit
  line. Give read-only script dispatch a `COGA_SCRIPT_READ_ONLY=1` marker
  scoped like the help marker and cleared by task-environment rederivation.
  Custom scripts own their own writes under read-only dispatch.

### Acceptance criteria

- The committed alias, the package default in a repository without an
  explicit alias, and direct launch all route to the same command ticket.
  Verify the diagnostic for a configured alias that targets the old built-in.
  A grouped new title creates a draft, a qualified ref or unique bare leaf
  edits the existing ticket, and ambiguous refs and parked targets still refuse.
  Keep the current readiness order, including Windows command
  representability and the picker's TTY check before new draft creation.
- Exactly one shared agent session runs against the authoring projection,
  with the bootstrap usage identity and current kickoff token. The session
  keeps the resolved target ref for its local audit and done sentinel, so
  canceling a named ticket still ends its interview.
  The coordinator makes no automatic lifecycle or `agent:` edits. The
  interview skill keeps its existing authoring and repair rules. Keep
  task-execution skills, the blocker preamble, outer session identity and
  Coga-injected credentials out of the interview. The stock bootstrap
  declares no secrets. Use `config.step_script_env(None)` to scrub 1Password
  authentication and inherited scoped aliases without resolving target-ticket
  `secrets:`. Test both kinds of credential isolation.
- On exit 0 from the interviewer, keep current local validation of changed
  and new tickets. Resolve the named target again after the interview, so
  validation covers it even when unchanged or promoted to directory form.
  Validation failure exits 2 and leaves edits on disk. Cover the unchanged
  named draft with no workflow. A failed interviewer skips validation and
  returns its normalized process status, including 75. Authoring leaves
  changes in the working tree for the operator's Git workflow.
- Carry forward authoring, cancellation and megalaunch coverage. Move the
  cancellation fixture's observer into the process that runs the interview,
  and derive fixture file paths from task metadata or absolute paths.
  Use real alias/launch subprocess coverage for help, successful dispatch
  from a nested directory, and exit propagation. Assert the read-only
  diagnostic for bare and new-title invocations. Verify exact-pick
  refusal, legacy override failure with its remedy, local default-agent
  override with the shim, and a full fork against the installed wheel. Pin the
  new shim in `tests/required_package_resources.txt`.
- Update the package command ticket and linked user docs for dispatch,
  default-agent overrides and forks. Close the `ticket` placement row in
  `coga-dev/microkernel` and update live source-map references. Record the
  affected checks, full Linux suite, CLI help and `coga validate --json`
  using the testing receipt format.

### Out of scope

Changes to the interview questions, precedence, readiness policy, local
validation rules, or queue policy. Keep `coga create` as a built-in. The
migration uses existing script dispatch and plain Git.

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

### Source map

At `40e0f78463905f00db03ea23a714ccbae3ff894e`, the live paths are
`commands.ticket._run_authoring_session`, `authoring.finalize_authored`,
`commands.create.create_draft`, and `coga_edge.megalaunch._author_draft`.
Plain Git already removed the publication sweep and retained-state exit
handling. The surviving adapter is `cli.main(existing_target_only=...)`.
`launch_script.run_script_phase` runs a stateless command with inherited
streams, suppresses stateless script audit lines and refuses a classified
stateless entry that disappears before spawn. `launch.spawn_agent_session`
rebuilds task metadata and writes the interview's own audit. See the
`bootstrap/slack` and `bootstrap/megalaunch` shims for packaging examples.

### Required reads

The topics below are cited in place of attaching their full text.

- Read `coga-dev/microkernel` at
  `docs/contexts/coga-dev/microkernel/SKILL.md`, especially “Open command
  placements” and “Migrating a built-in to the edge.” Core keeps shared
  infrastructure and never imports the edge coordinator.
- Under `src/coga/resources/templates/coga/bootstrap/contexts/coga/`, read
  `tickets/authoring/SKILL.md` for the existing authoring contract and agent
  precedence, `script-tickets/SKILL.md` for stateless help, interrupts and
  environment, `launch/SKILL.md` for read-only dispatch, and
  `edge-code/SKILL.md` for wheel-owned shims and full local forks. Update the
  affected sections and the alias index in `cli/SKILL.md`. Align the
  `[authoring]` config diagnostic and help with the local shim requirement.
- Read `docs/contexts/coga-dev/packaging/SKILL.md` (“Wheel packaging”) and
  `docs/contexts/coga-dev/testing/SKILL.md` (“Verification tiers and receipts”).
  Ship the package copy only. Native Windows and macOS verification occurs
  at release.

<!-- coga:blackboard -->

## Evaluator review

**Verdict — ready after clarifying the interview’s working directory and attribution.** The migration fits one PR and preserves the current plain-Git boundary. The shim makes the coordinator forkable, interviewer selection remains shared with megalaunch, and local validation needs no publication machinery.

1. **State where the interview runs.** `commands.ticket._run_authoring_session` inherits the caller’s working directory. `launch_script.run_script_phase` runs the new command from `task_env.host_repo_root(cfg)`. Document the host-root behavior for direct invocations and check it from a nested directory. The cancellation fixture currently opens `tasks/sibling.md` relative to the Coga root, so it must derive paths from the task environment or use explicit paths.
2. **Specify the identities the cancellation test protects.** `launch.spawn_agent_session` uses `stateless_identity` for usage capture. The local launch audit and done sentinel still use the selected `ref.id_slug`. Preserve those roles so canceling the named ticket still ends its interview.

The revised criteria cover the legacy override and its help diagnostic without a configured user, read-only refusal, inherited credential scrubbing, and unchanged-target validation. Assert the read-only diagnostic in both refusal tests so an unrelated TTY failure cannot pass. Exit 75 can pass through direct authoring as an ordinary interviewer status, and megalaunch can continue to its check phase as it does today.

The frozen workflow fits the change and retains both owner gates. Requirements are in composed sections. The cited contexts are sufficient on demand. Across the five remaining steps, the largest individual layer was the Description at 29.8% of the open-PR prompt. No layer reached 40%, and none of the cited contexts needs attachment.

## Superseded designs

### 2026-11-19 — Authoring migration with guarded Git publication

The plain-Git change replaced the earlier publication contract. The old
design moved the authoring coordinator to a wheel module and proposed a
guarded publish of all authored files, a retained-state exit 75, and a queue
stop on that exit. It also coupled the migration to stronger pre-draft
readiness and broader launch and validator policy changes. The prior design
is preserved in this ticket's Git history at
`40e0f78463905f00db03ea23a714ccbae3ff894e`.

#### Evaluator review of the earlier design

**Verdict: revise before implementation.** The edge module and stock shim
fit the microkernel boundary and preserve a lightweight default-agent
override. The refusal, exit-code and dispatch contracts need decisions in
the ticket body. Reviewed on control at
`1ec3f098dd10ea9839490c6f98c73eb082eb56b6`. Production and test sources
match the stated baseline. The frozen workflow routes this review to the
owner and all implementation requirements are under composed sections.

#### Must resolve before implementation

1. **Define the publication guarantee for refusal.** The new-title
   acceptance criterion promises “no publication” on exit 2, while
   Deliberate Difference 3 explicitly allows the ordinary sweep.
   `cli._should_sweep_coga_state` and the nonzero-exit handling in
   `cli.main` allow publication of eligible entry dirt on a failed ordinary
   launch. The proposed outer `--agent` refusal has the same distinction.
   Specify whether refusal means no draft or interview audit from this
   attempt, with incidental settlement and sweep still allowed, or no
   publication even with dirty entry state. Test the chosen policy against
   a Git-enabled control checkout with unrelated eligible dirt.
2. **Resolve agent exit 75 versus retained finalization.**
   `commands.ticket._run_authoring_session` currently forwards the
   interviewer process status and `cli.main` uses a separate retained-state
   marker for the queue adapter. After the move, `launch_script.run_script_chain`
   and `megalaunch._author_draft` treat any 75 as retained state. An agent
   that returns 75 would stop the queue and suppress settlement and sweep
   despite finalization never running. Decide whether to reserve 75 and
   translate that agent status, or accept the queue stop as a deliberate
   difference. Test agent exit 75 separately from a real finalizer refusal.
3. **Settle explicit read-only launch.** Once the shim ships,
   `coga launch --read-only bootstrap/ticket` becomes executable.
   `launch.launch` checks only bootstrap identity and a script entry, and
   `launch_script.run_script_phase` passes the same task environment to
   both forms. `COGA_SCRIPT_HELP` identifies help only. The proposed child
   can create and publish despite the read-only invocation. This conflicts
   with the “Read-only command dispatch” contract in `coga/launch`.
   Specify how authoring refuses that route before effects and test empty
   and new-title invocations. If a generic discriminator is needed, account
   for it explicitly in the scope.
4. **Complete the incomplete-override policy at every boundary.** A
   resolver check alone does not provide all the promised outcomes.
   `validate.py` resolves bootstrap targets referenced by delegates but
   does not enumerate unreferenced bootstrap overrides. Help catches
   `TaskNotFoundError` and falls through to ordinary launch, where user
   config can fail before the override remedy appears. More importantly,
   `run_script_phase` catches that base exception during re-resolution
   and returns `ran=False`, which `_classify_script_handoff` can turn into
   an agent handoff. Specify the validation entry point and require help
   and script re-resolution to preserve the actionable override refusal.
   Test an unreferenced legacy override and an override becoming invalid
   after initial classification. The remedy should say “restore the
   packaged script entry” for commands that ship a full implementation or
   resource siblings. “Copy the stock shim” fits authoring specifically.

#### Confirmed and follow-up

- I confirmed the premise of Open Question 3 in the ordinary launch
  path. A successful stateless script returns in
  `_run_initial_script` before `_prepare_agent` consumes the override.
  Decide whether a generic refusal also applies when trailing script help
  runs first, since `launch.launch` handles that before classification.
- `launch_script.run_script_phase` omits startup and exit audit lines for
  stateless targets. Deliberate Difference 1 can state that directly.
  The interview's own audit still goes through
  `spawn_agent_session` with `commit_log=True`.
- Make the pre-create prompt check concrete. In the fallback listed in
  Proposed Shape 2, TTY, agent lookup, CLI lookup and command planning
  alone cannot detect missing prompt layers. Use an explicit secret-free
  projected prompt check, define which layers a prospective draft can
  check, and exercise an unresolved prompt layer before create. Verify
  that the real-ref check and spawn use the projected authoring prompt
  without consulting the target's secret declarations.
- The cancellation fixture installs its observer patches in the same
  interpreter as the current head. Retargeting imports alone leaves the
  new shim subprocess uninstrumented. Keep the subprocess-local
  cancellation and publication observations, plus a parent-independent
  bare-remote check through the real alias. Existing launch-script tests
  already isolate the generic retained-state teardown behavior.
- The exact picked-slug check, shared interviewer resolver, draft creation
  extraction and full-copy fork are coherent. Define the stage boundaries
  so the old head keeps its finalizer and adapter imports until their
  callers move, consistent with the requirement that every stage stays
  green.
