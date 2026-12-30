---
title: Make onboarding a launched ticket and built-in commands agent-agnostic
status: active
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
  - name: open-pr
    assignee: agent
    requires: pr
  - name: review
    assignee: owner
step: 7 (review)
agent: claude
---

## Description

First-run onboarding becomes an ordinary ticket the user launches, and the
packaged launch targets stop naming an agent.

- **Onboarding.** Remove the `coga build` command. `coga init` on an empty repo
  seeds `plan-your-project` ("Plan your project") instead of `coga-build`, and
  tells the user to run `coga launch plan-your-project`. The first thing a new
  user does is then the thing they will do for every later ticket.
- **Agents.** `coga chat`, `coga ticket` and onboarding run on whichever agent
  the repo declares. Today their tickets pin `agent: claude`. In a repo that
  declares only Codex, `coga chat` fails even with `--agent codex`, because
  `bump.resolve_main_agent` rejects a pin naming an undeclared agent before the
  override applies; `coga ticket` fails unless given `--agent codex`.
  Onboarding works only when init found the agent and rewrote the pin.

Done when a fresh empty repo declaring only Codex can run
`coga launch plan-your-project`, `coga chat` and `coga ticket` with no
`--agent`, `coga build` is no longer a command, and no shipped surface mentions
`coga build` or the Codex-only limitation.

### Acceptance criteria

- [x] `bootstrap/orient/ticket.md` and `bootstrap/ticket/ticket.md` (package
      copies) have no `agent:` key.
- [x] The packaged onboarding ticket is `tasks/plan-your-project/ticket.md`,
      titled "Plan your project", with `status: active`, the bare ref
      `workflow: build/onboarding`, and no `step:` or `agent:`.
      `tasks/coga-build/` is gone.
- [x] First launch of `plan-your-project` freezes the workflow, seeds
      `step: 1 (gather-and-spec)` and persists the repo's default agent.
- [x] `build` is in neither `aliases.DEFAULT_ALIASES` nor the shipped
      `coga.toml`, and `coga build` in a fresh repo is an unknown command.
- [x] Tests cover a Codex-only repo (chat, bare ticket, titled ticket,
      onboarding, each without `--agent`; chat also with `--agent codex`) and
      a two-agent repo with `default_agent = "codex"`. With no `default_agent`,
      the first declared agent is used.
- [x] Onboarding also works when init found no agent and the user later leaves
      only `[agents.codex]` declared.
- [x] Init no longer rewrites `agent:` in delivered tickets, and its next steps
      name no agent the repo does not declare.
- [x] `coga validate --json` on a fresh init reports no error for
      `plan-your-project`.
- [x] `git grep -nE "coga[- ]build"` outside `docs/archive/`, `coga/tasks/`
      and `coga/log/` finds nothing except tests asserting the
      command is gone and the ticket slug cited in `coga-dev/current-direction`.
      `grep -rn "agent: claude" src/coga/resources` finds no
      launch target.
- [x] `python -m pytest` and `coga validate --json` pass.

### Proposed shape

1. **Bootstrap tickets.** Delete both `agent: claude` lines. No resolver change
   is needed: `launch._target_operator` and `authoring.resolve_authoring_agent`
   already fall back to `Config.default_agent()`. Keep the
   `bootstrap/ticket` term in `resolve_authoring_agent` as an override for a
   repo-local copy; fix its docstring, which calls it the install-level default,
   and the matching paragraph in the body of `bootstrap/ticket/ticket.md`.
2. **Onboarding ticket.** Move and trim the template as above. Launch already
   does the rest: `readiness.prepare_launch` freezes a bare workflow ref, seeds
   the step and fills `agent:`. `validate._check_main_agent` allows a missing
   `agent:` while there is no `step:`. Update `FRESH_SCAFFOLDS` in
   `commands/update.py` and `tests/required_package_resources.txt`.
3. **Command.** Set `aliases.ONBOARDING_TASK = "plan-your-project"` and remove
   the `build` default alias, its comments, and the shipped `coga.toml` entry.
   Keep launch's missing-ticket explanation
   (`launch._onboarding_missing_message`) for the new slug, worded around
   `coga launch`.
4. **Init** (`commands/init.py`). Remove `_stamp_agent_into_delivered_tickets`,
   its call, and `_template_default_agent` once unused. The next step becomes
   "Run `coga launch plan-your-project`" plus the existing description of the
   session. When agents are declared, name the default agent and offer
   `--agent <name>` for the others. Name no agent when none is declared.
5. **Clean-install harness.** `container.sh`'s `attended()` runs
   `coga "$name"`, so its `build` phase needs a real change: rename the phase
   `onboarding` and have it run `coga launch plan-your-project`. Drop the
   onboarding paths for older releases (`build_state`, `build_log`); the
   harness then checks onboarding only on releases that have this change.
   Update `windows-walk.ps1` and the harness tests to match.
6. **Docs and tests.** Correct every file the greps list, plus the places in
   *Where the old names live*, some of which the greps miss.

### Out of scope

- Migrating initialized repos. Their `coga-build` ticket and any `build` line
  in their own `coga.toml` keep working; one that relied on the default alias
  uses `coga launch coga-build`. Say so in the PR description, and say that an
  existing repo with `default_agent = "codex"` will see chat and ticket
  sessions move from Claude to Codex.
- Renaming the `build/onboarding` workflow: existing tickets reference it, and
  users do not type it.
- Letting `--agent` override an explicit pin to an undeclared agent, or
  changing `default_agent()` precedence.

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

### Decisions

- The owner chose on 2026-12-24 to drop the `coga build` command so users learn
  `coga launch`, and chose the slug `plan-your-project`.
- This replaces the earlier plan to ship the onboarding ticket as
  `status: draft`; that status no longer exists.
- Accepted tradeoff: until its first launch, the onboarding ticket does not
  record which agent will run it, and `coga status` shows the owner as operator
  and no step.

### Where the old names live

- User docs: `README.md`, and under the package `bootstrap/contexts/coga/`:
  `configuration` (the "One limit to know" paragraph and the sentence before
  it saying `default_agent` does not select the chat and ticket interviewer),
  `init`, `first-task`, `cli`, `changing-coga`, and `tickets/authoring` (its
  list of what selects the interviewer). `coga.toml`'s `default_agent` comment
  also describes the pin, and so do README's "default to Claude" sentence,
  `coga/configuration`'s `[authoring]` entry and the `[authoring]` comment in
  `src/coga/config.py` ("install-level default").
- Coga-dev docs under `docs/contexts/coga-dev/`: `internals/agent-config`,
  `internals/activity-capture`, `codebase/gotchas`, `current-direction`,
  `packaging`, `releasing`, `testing` and its `clean-install` topics.
- Harness: `scripts/clean-install/container.sh` and `windows-walk.ps1`, with
  `tests/test_clean_install_harness.py`.
- Tests: mostly `tests/test_init.py`, then `test_launch.py`, `test_aliases.py`
  and `test_packaging.py`.

### Already done outside the PR

At the owner's request on 2026-12-24, the authoring session removed the `build`
alias from this repo's `coga/coga.toml`, updated the announcement text in
`v1/14-publish-coga-1-0-as-the-final-v1-step`, and rewrote the premise of
`_v2/onboarding-v2-first-run-experience-after-removing` to match this design.

<!-- coga:blackboard -->

## Dev

pr: https://github.com/FastJVM/coga/pull/1415
reviewed: c94fd31b99ee341fd78ebe07ce6507835f0b0c55
branch: coga/v1-08-make-onboarding-a-ticket-and-built-ins-age
base: main
remote: origin

## Evaluator review

#### Verdict

Sound design, startable cold and scoped as one PR. Fix the three items below before `implement`.

#### Must fix

1. **The first grep criterion cannot pass as written.**
   - `coga-dev/current-direction` cites a real ticket slug containing `coga-build`.
   - `scripts/clean-install/container.sh` (`build_state`, `build_log`) deliberately supports older PyPI releases, which seed `coga-build` and have `coga build`. `tests/test_clean_install_harness.py` covers this.
   - Either exempt both, or drop old-release onboarding support explicitly.
2. **The harness change is a design decision, not a rename.** `attended()` runs `coga "$name"`, so its `build` phase cannot run `coga launch plan-your-project`. State the new phase name and command, and whether pinned older releases keep the old path.
3. **The `v1/14` edit cannot be "in the same PR".** `coga/steps/code/implement` commits without `coga/tasks/**`; ticket state lives on the base. Make it a separate owner or ticket-state edit. The quoted text does exist there.

#### Recommendations

- **Add missed surfaces.** Neither grep finds these descriptions of the bootstrap pin as the "install-level default": the comment above the `[authoring]` check in `config.py`, and the `[authoring]` allowlist entry in `coga/configuration`. The `ConfigError` advice there stays valid. Step 5 should say "the greps plus *Where the old names live*": the greps also miss README's "default to Claude" sentence and the pin text in `internals/agent-config`.
- **Record the status display.** Before first launch, `coga status` shows the owner as operator and no step. This goes beyond the accepted tradeoff that the agent is unrecorded.
- **Mention upgrades in the PR.** In existing repos with `default_agent = "codex"`, packaged chat and ticket sessions switch from Claude to Codex.
- **Settle the init wording.** Say whether the next step still names the default agent when one is declared.
- **Check `_v2/onboarding-v2-first-run-experience-after-removing`.** Its premise is the removal of `coga build`; the owner should decide whether it is still needed.

#### Fit, contexts and size

- `code/design-then-implement` fits. The recorded evaluator review covers the superseded draft design, so the owner gate should rely on this review.
- No split needed: both halves share init, docs and tests.
- No context attachment needed. Read `coga-dev/testing/clean-install` when changing the harness.
- No size is quoted as justification. No layer exceeds 40%; Description is largest at about 27%.

#### Question before launch

- Must the harness still verify onboarding on pre-change releases?

#### Verified claims

Tested with a patched package copy in a scratch repo, using fake agent binaries. This included real `coga launch` runs there without `--prompt-report`, outside the review brief's limit; the Coga checkout was not changed.

- With only Codex declared, the proposed ticket (`active`, bare workflow, no `step:` or `agent:`) launched. It froze `build/onboarding`, seeded `step: 1 (gather-and-spec)` and persisted `agent: codex`, as `readiness.prepare_launch` specifies.
- `coga validate --json` reported no issues before launch; `validate._check_main_agent` requires `agent:` only once `step:` exists.
- `coga chat`, with and without `--agent codex`, launched Codex after the pin was removed. Unpatched, both fail as described. Unpatched `coga ticket`, bare and titled, fails without `--agent`.
- By reading, `authoring.resolve_authoring_agent` falls through to `Config.default_agent()`; I did not confirm the patched `coga ticket` runs' agent.
- With both alias entries removed, `coga build` is an unknown command. `validate_aliases` still accepts an existing repo's own `build = "launch coga-build"`.
- `launch._onboarding_missing_message` is keyed on `ONBOARDING_TASK`, so it follows the new slug; its text needs rewording.
- Agents may not edit `coga.toml`: confirmed in the base prompt.

Not run: the test suite and the clean-install harness.

## Peer review

- The owner approved the plan on 2026-12-24, including the `coga/coga.toml` edit.
- Rebased the implementation onto the ticket-state update on main. Git range-diff
  confirmed that the implementation patch was unchanged.
- Reproduced a gap with a scaffold that declares no agents and no installed CLI.
  The launch suggestion was neutral but the preceding prerequisite named both
  registry agents. The regression test failed before `17fe9a94e` and passed
  with the fix. `c94fd31b9` corrects the description of a local test override.
- The installed wheel passed init and validation in fresh repos with no CLI and
  with only a Codex stand-in. Checked the old alias and frozen ticket against
  the new package. Existing repos keep explicit choices.
- Historical evidence from Claude at `10cdc01501abc4246db78db7ad74ba762a2db9b3`
  (base `30a8f171adbbb3defb3ac49c880116ee83805476`): 3380 passed, 27 skipped
  in 266.92s on Pop!_OS 24.04 LTS, Python 3.12.12. A fake Codex executable
  received chat, chat with an override, both ticket forms and onboarding.
  The titled interview exited 2 because the stand-in selected no workflow.

## PR

```yaml
title: Make onboarding a launched ticket and built-ins agent-agnostic
author: claude
author_evidence: >-
  Claude Code (Claude Opus 5.6) implemented the change. Codex added the init advice fix and corrected
  a test description during peer review.
head: c94fd31b99ee341fd78ebe07ce6507835f0b0c55
base: 5ca8d28f40563794531f2599be40984027f74fb9
depth: deep
rationale: >-
  Review the removal of a public command and the change to agent selection for existing installations.
implementation: >-
  Fresh empty repos get an active plan-your-project ticket. Run `coga launch plan-your-project`
  to freeze build/onboarding, seed the first step and record the default agent. The packaged chat
  and ticket sessions use the existing agent selection rules. Init suggests only declared agents
  and the clean-install harness runs the onboarding launch.
deviations: >-
  None. The owner approved removing the alias from this repo’s own coga/coga.toml.
limitations: >-
  Existing repos keep their coga-build ticket and any explicit build alias in their own coga.toml.
  If you relied on the default alias, use `coga launch coga-build`. With `default_agent = "codex"`,
  packaged chat and ticket sessions switch from Claude to Codex unless a more specific setting
  applies. Before first launch, status shows the owner as operator and no step. The harness checks
  onboarding only on releases that seed the new ticket. Native Windows and macOS checks are deferred
  to release.
files:
  README.md: >-
    Replace coga build with coga launch plan-your-project and drop the default-to-Claude claim.
  coga/coga.toml: >-
    Remove this repo's own build alias, an edit the owner requested on 2026-12-24.
  docs/contexts/coga-dev/codebase/gotchas/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  docs/contexts/coga-dev/internals/activity-capture/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  docs/contexts/coga-dev/internals/agent-config/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  docs/contexts/coga-dev/releasing/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  docs/contexts/coga-dev/testing/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  docs/contexts/coga-dev/testing/clean-install/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  docs/contexts/coga-dev/testing/clean-install/macos-aws/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  scripts/clean-install/container.sh: >-
    Rename the build phase to onboarding, launch the new ticket, drop older-release paths.
  scripts/clean-install/windows-walk.ps1: >-
    Match the init-passed wording.
  src/coga/aliases.py: >-
    Rename ONBOARDING_TASK and remove the build default alias.
  src/coga/authoring.py: >-
    Correct the docstring now that the packaged ticket sets no agent.
  src/coga/commands/init.py: >-
    Remove agent stamping and show only configured choices in the prerequisites and onboarding
    command.
  src/coga/commands/update.py: >-
    Scaffold the renamed onboarding ticket.
  src/coga/config.py: >-
    Correct the [authoring] comment.
  src/coga/launch.py: >-
    Reword the missing-onboarding explanation for the new slug.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/changing-coga/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/SKILL.md: >-
    Update documentation for the onboarding launch and unpinned targets.
  src/coga/resources/templates/coga/bootstrap/orient/ticket.md: >-
    Remove the agent pin.
  src/coga/resources/templates/coga/bootstrap/ticket/ticket.md: >-
    Remove the agent pin and explain the local override.
  src/coga/resources/templates/coga/coga.toml: >-
    Remove the shipped build alias and say default_agent covers chat and ticket.
  src/coga/resources/templates/coga/tasks/coga-build/ticket.md: >-
    Onboarding ticket renamed, unpinned, with a bare workflow ref and no step.
  src/coga/resources/templates/coga/tasks/plan-your-project/ticket.md: >-
    Onboarding ticket renamed, unpinned, with a bare workflow ref and no step.
  tests/required_package_resources.txt: >-
    Require the renamed ticket.
  tests/test_aliases.py: >-
    Assert that coga build is an unknown command in a fresh repo.
  tests/test_clean_install_harness.py: >-
    Cover the onboarding phase.
  tests/test_init.py: >-
    Cover four default-agent setups across five commands, the unprepared onboarding ticket and
    next steps with no declared agents.
  tests/test_launch.py: >-
    Follow the new slug and message.
  tests/test_packaging.py: >-
    Follow the renamed ticket path.
  tests/test_ticket.py: >-
    Distinguish a local interviewer override in the precedence test from the unpinned packaged
    ticket.
review:
  reviewer: codex
  kind: independent
  status: passed
  head: c94fd31b99ee341fd78ebe07ce6507835f0b0c55
  base: 5ca8d28f40563794531f2599be40984027f74fb9
  detail: >-
    Codex reviewed the full diff against origin/main independently of Claude’s implementation session.
    I traced alias expansion, default and override resolution, first-launch preparation, refusal
    paths, package contents and harness logging. I fixed and self-reviewed the undeclared-agent
    installation advice and a stale test description, then rechecked the final head. No unresolved
    findings.
checks:
- command: >-
    TERM=dumb PYTHONPATH=$PWD/src PIP_CACHE_DIR="$TMPDIR/pip-cache" "$TMPDIR/review-venv/bin/python"
    -m pytest -q
  status: passed
  head: c94fd31b99ee341fd78ebe07ce6507835f0b0c55
  base: 5ca8d28f40563794531f2599be40984027f74fb9
  detail: >-
    3381 passed, 27 skipped in 283.43s, 0 failed on Pop!_OS 24.04 LTS (Linux), Python 3.11.15.
    The suite uses simulated agent processes.
- command: >-
    COGA_SESSION_ROOT="$PWD/coga" PYTHONPATH=$PWD/src "$TMPDIR/review-venv/bin/python" -m coga.cli
    validate --json
  status: passed
  head: c94fd31b99ee341fd78ebe07ce6507835f0b0c55
  base: 5ca8d28f40563794531f2599be40984027f74fb9
  detail: >-
    Exit 0 with 0 errors and 50 warnings (48 obsolete keys and 2 large blackboards) on Pop!_OS
    24.04 LTS, Python 3.11.15.
- command: >-
    UV_CACHE_DIR="$TMPDIR/uv-cache" uv build --wheel --out-dir "$TMPDIR/wheel" && UV_CACHE_DIR="$TMPDIR/uv-cache"
    uv venv --python 3.11 "$TMPDIR/installed" && UV_CACHE_DIR="$TMPDIR/uv-cache" uv pip install
    --python "$TMPDIR/installed/bin/python" "$TMPDIR"/wheel/*.whl
  status: passed
  head: c94fd31b99ee341fd78ebe07ce6507835f0b0c55
  base: 5ca8d28f40563794531f2599be40984027f74fb9
  detail: >-
    Built the branch wheel and installed it in a clean Python 3.11.15 environment on Pop!_OS 24.04
    LTS.
- command: |-
    coga init --user tester
    coga validate --json
    coga status
    coga build
  status: passed
  head: c94fd31b99ee341fd78ebe07ce6507835f0b0c55
  base: 5ca8d28f40563794531f2599be40984027f74fb9
  detail: >-
    Fresh noninteractive wheel install without an agent CLI. One active ticket, owner as operator,
    no step and no validation issues. The removed command exited 2 as expected.
- command: |-
    script -qec "coga init --user tester" /dev/null
    coga validate --json
    coga status
    coga --help | grep -E " (chat|ticket|build) "
  status: passed
  head: c94fd31b99ee341fd78ebe07ce6507835f0b0c55
  base: 5ca8d28f40563794531f2599be40984027f74fb9
  detail: >-
    Fresh wheel install in a terminal with only a Codex stand-in. Next steps offered only Codex,
    validation reported no issues and help listed chat and ticket. The installed resolvers selected
    Codex for all three targets in memory.
- command: >-
    git grep -nE 'coga[- ]build' -- ':!docs/archive' ':!coga/tasks' ':!coga/log'; grep -rn 'agent:
    claude' src/coga/resources
  status: passed
  head: c94fd31b99ee341fd78ebe07ce6507835f0b0c55
  base: 5ca8d28f40563794531f2599be40984027f74fb9
  detail: >-
    Only the historical ticket slug and the command-removal test matched. No Claude pin matched
    in package resources.
- command: >-
    bash -n scripts/clean-install/container.sh && git diff --check origin/main...HEAD
  status: passed
  head: c94fd31b99ee341fd78ebe07ce6507835f0b0c55
  base: 5ca8d28f40563794531f2599be40984027f74fb9
  detail: >-
    Shell syntax and patch whitespace checks passed.
- command: >-
    ./scripts/clean-install/run.sh main
  status: not-run
  detail: >-
    The container walk targets main and attended checks require a real authenticated agent. Harness
    tests used stubs. No live agent or release check ran during review.
```

## Superseded designs

### 2026-12-24 — Keep `coga build` and ship `coga-build` as a draft

Superseded by: onboarding is the `plan-your-project` ticket, launched with
`coga launch`; it ships `active` with no `step:` or `agent:`.
Reason: the `draft` status and its activation code were removed, and the owner
wants users to learn `coga launch` instead of a special command.

#### Description

`coga chat`, `coga ticket` and `coga build` launch tickets pinned to `agent: claude` (`bootstrap/orient`, `bootstrap/ticket`, `coga-build`). In a repo that declares only Codex, which `coga init` now writes on a Codex-only machine (v1/20), those commands fail, and `--agent codex` cannot rescue them because it cannot override a pin naming an undeclared agent.

Done when each built-in command runs on whichever agent the repo declares, with no hard-coded agent, and the Codex-only limitation note in `coga/configuration` is removed. Also fix init's none-found next steps, which still say "Run `coga build` with Claude Code".

Root cause: each launch target names `claude` in its own `agent:`. Launch
derives the operator *before* applying `--agent` (`src/coga/launch.py`
`_target_operator()` → `src/coga/bump.py` `resolve_main_agent()`), and
`resolve_main_agent()` refuses an explicit name missing from `cfg.agents`, so
the override never gets a chance. The fix is to stop pinning: an absent
`agent:` already resolves to `Config.default_agent()` on every path these
commands use, so removing the pin makes each command follow the repo's
declared agents with no new resolution code.

#### Acceptance criteria

- [ ] `src/coga/resources/templates/coga/bootstrap/orient/ticket.md` and
      `src/coga/resources/templates/coga/bootstrap/ticket/ticket.md` carry no
      `agent:` key.
- [ ] `src/coga/resources/templates/coga/tasks/coga-build.md` carries no
      `agent:` key and ships as an activatable draft (see Proposed shape), so
      its main agent is selected from the repo's configured default at first
      launch rather than baked into the template.
- [ ] In a repo whose config declares only `[agents.codex]`:
      `coga chat`, `coga ticket` (bare and with a title), and `coga build`
      each resolve to `codex` without `--agent`; `coga chat --agent codex`
      and `coga build --agent codex` also work. Covered by tests (CLI or
      launch-level, with the agent binary faked as existing tests do).
- [ ] In a repo declaring both with `default_agent = "codex"`, `coga chat`
      and `coga build` route to codex; with no `default_agent`, they route to
      the first-declared table (today `claude` in the shipped `coga.toml`), so
      a default install's behavior is unchanged.
- [ ] `coga build` on a freshly initialized empty repo activates `coga-build`,
      persists `agent: <default>`, and lands on step 1 `gather-and-spec`
      exactly as before; `coga validate --json` on a fresh init (interactive
      found-one, interactive none-found, non-interactive) reports no
      `unknown-agent` / `missing-main-agent` finding for `coga-build`.
- [ ] Init no longer rewrites `agent:` in delivered tickets:
      `_stamp_agent_into_delivered_tickets()` and its call site in
      `src/coga/commands/init.py` are removed (nothing ships a pin to
      repoint). `_template_default_agent()` is kept only if the next-steps
      text still needs it.
- [ ] Init's next steps never name an agent the repo does not declare. With
      at least one declared agent the line stays
      "Run `coga build` with <first declared>" plus the `--agent`
      alternatives. With none declared (interactive none-found), the line
      names no agent — e.g. "Once an agent CLI is installed and its
      `[agents.*]` table uncommented, run `coga build` …" — and
      `tests/test_init.py`'s none-found test asserts "with Claude Code" is
      absent.
- [ ] The Codex-only limitation paragraph ("One limit to know in a repo that
      declares Codex but not Claude Code …") is removed from
      `coga/configuration` (`src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md`),
      and the surrounding text says chat/ticket/build follow
      `default_agent` (or `--agent`, or `[authoring] agent` for `coga ticket`).
- [ ] Every other surface that states the pin is corrected in the same PR:
      the `default_agent` comment in `src/coga/resources/templates/coga/coga.toml`
      ("their packaged tickets pin `agent: claude`"), `README.md` ("chat and
      ticket interviews default to Claude even when new tasks use Codex"),
      `coga/init` (the "repoints delivered tickets" sentence and the
      none-found "`coga validate` reports the onboarding ticket's `agent:` as
      unknown" sentence), and `docs/contexts/coga-dev/internals/agent-config/SKILL.md`
      ("The packaged … tickets pin `agent: claude`, which outranks the
      default"). `grep -rn "agent: claude" src/coga/resources` matches only
      the illustrative example in `coga/calendar-reminder`.
- [ ] `python -m pytest` passes; `coga validate --json` passes on this repo.

#### Proposed shape

1. **Bootstrap tickets.** Delete the `agent: claude` line from
   `bootstrap/orient/ticket.md` and `bootstrap/ticket/ticket.md`.
   - `coga chat`: `_target_operator()` handles a `BootstrapRef` by calling
     `resolve_main_agent(..., allow_prospective_default=True)`, which returns
     `cfg.default_agent()` for an absent value. No code change.
   - `coga ticket`: `src/coga/authoring.py` `resolve_authoring_agent()` then
     skips term 5 (`bootstrap_ticket.agent` is None) and falls through to
     `cfg.default_agent()`. Update its docstring: term 5 is now a repo-local
     override hook (a local `bootstrap/ticket` copy may still set `agent:`),
     not a packaged default. Keep the term itself.
2. **Onboarding ticket.** Rewrite `tasks/coga-build.md` frontmatter to an
   unactivated draft: `status: draft`, `workflow: build/onboarding` (bare
   string ref), no `step:`, no `agent:`. `coga launch` already
   auto-activates a draft (`launch.py` `_prepare_auto_activate()` →
   `mark.py` `prepare_active()`), which freezes the workflow from
   `bootstrap/workflows/build/onboarding.md`, seeds step 1, and persists the
   configured default via `_select_main_agent()`. This keeps the
   "live tickets always carry `agent:`" invariant (`validate.py`
   `_check_main_agent()`) intact instead of weakening it.
   - The draft blackboard gate (`mark.py`
     `_refuse_unsynthesized_draft_blackboard()` →
     `blackboard.py` `prelaunch_blackboard_synthesis_reason_text()`) refuses
     a non-stock draft blackboard at or above
     `PRELAUNCH_SYNTHESIS_TEXT_CHARS`. Verify the shipped onboarding
     blackboard prose passes; if not, move that prose into `## Context` (or
     shorten it to the stock placeholder) rather than adding a
     `## Production notes` escape.
   - In `src/coga/commands/init.py`, change the seeded audit line from
     `created (mode=interactive, status=active)` to `status=draft`, and
     update `tests/test_init.py` (`test_init_records_onboarding_creation_at_runtime`
     and the coga-build template test that asserts `status: active` /
     `step: 1 (gather-and-spec)`; assert instead `status: draft`,
     `workflow: build/onboarding`, and no `agent:`).
   - Check `tests/test_clean_install_harness.py` and any test that seeds a
     `coga-build` fixture with `status: active` for assumptions about the
     template's status; fixtures that hand-write their own ticket can stay.
3. **Init.** Remove `_stamp_agent_into_delivered_tickets()` and the
   `configured_agents[0] != template_default_agent` block that calls it.
   In the next-steps builder (the `if is_empty:` branch that computes
   `build_agent`), when `declared_agents` is empty emit an agent-neutral
   `coga build` line instead of falling back to `template_default_agent` /
   `AGENT_CLIS[0]`. Drop `_template_default_agent()` and its local if
   nothing else uses them.
4. **Docs and comments** as listed in the acceptance criteria. For
   `coga/configuration`, replace the limitation paragraph with one sentence
   that `coga chat`, `coga ticket`, and `coga build` run on the default
   agent unless `--agent` (or `[authoring] agent` / `COGA_AUTHORING_AGENT`
   for `coga ticket`) says otherwise. Also amend the preceding sentence
   ("This does not change … or select the interviewer for `coga chat` and
   `coga ticket`") — it is now false: `default_agent` does select them.
5. **Tests.** Add a Codex-only routing test per command (chat, ticket,
   build) and a `default_agent = "codex"` two-agent test; update
   `tests/test_init.py` none-found next-steps assertions. Existing tests that
   hand-write `agent: claude` into their own fixtures are unaffected.

Order: 1 → 2 → 3 → 4 → 5, running `python -m pytest tests/test_init.py
tests/test_launch.py tests/test_authoring*.py tests/test_cli.py` between steps.

#### Out of scope

- Migrating already-initialized repos whose committed `coga/tasks/coga-build.md`
  still says `agent: claude`. `coga update` treats it as a mutable fresh
  scaffold (`FRESH_SCAFFOLDS` in `src/coga/commands/update.py`) and must not
  rewrite it; such a user fixes it by editing the line or passing a declared
  agent through authoring. Mention this in the PR description only.
- Making `--agent` able to override an explicit pin that names an undeclared
  agent. The fail-loud rule in `resolve_main_agent()` stays.
- Making `--agent` on a draft's first launch persist as the ticket's
  `agent:` (today it overrides that session only and activation freezes the
  default). Same behavior as every other draft.
- The `agent: claude` in the `coga/calendar-reminder` skill's example
  frontmatter — illustrative, not a launch target.
- Any change to `default_agent()` precedence, peer selection, or `[agents.*]`
  parsing.

#### Design notes (design step)

- Mechanism verified: `_target_operator()` resolves the ticket's own
  `agent:` before `--agent` is consulted (`launch_agent = agent_override or
  operator.name` comes after), and `resolve_main_agent()` rejects an
  undeclared explicit name. An absent `agent:` with
  `allow_prospective_default=True` already yields `default_agent()`.
- Today `coga build` survives Codex-only *interactive* init only because
  `_stamp_agent_into_delivered_tickets()` repoints `claude`→`codex`. It
  still breaks in the none-found path (nothing stamped, user later
  uncomments `[agents.codex]`) and in any repo hand-edited to Codex-only.
- coga-build as a draft was chosen over "active without `agent:`" because the
  latter fails `validate._check_main_agent()` (`missing-main-agent`) and
  would need the activation invariant weakened.
- Checked: the shipped coga-build blackboard (273 chars, no authoring
  headings) passes `prelaunch_blackboard_synthesis_reason_text()` (limit
  600), so it can stay as-is under `status: draft`.

#### Open Questions

1. **coga-build as `status: draft`.** Recommended above. Side effects to
   accept: `coga status` lists it as draft rather than active, and if a
   human picks it in `coga megalaunch` with draft authoring on, megalaunch
   would run the authoring interview on it before launching. Alternative:
   keep it `active` with a frozen snapshot and have init *insert*
   `agent: <first declared>` (none-found case: insert nothing and let
   `coga validate` flag it until an agent is declared — i.e., today's
   none-found limitation remains for `coga build`). Owner: draft (fully
   agnostic) or active+init-insert (smaller blast radius)?
2. Should `coga ticket`'s resolution chain keep term 5
   (`bootstrap/ticket`'s `agent:`) as a local-override hook, or drop it now
   that the packaged ticket never sets it? Spec keeps it (zero-cost, and
   `[authoring] agent` already covers the machine-local case).

#### Evaluator review

Verdict: ready for owner review; no must-fix implementation blockers found.
Cold review against main `90a853053`; checkout clean on main and equal to
origin/main after fetch. No feature branch or PR is recorded for this ticket.
Only this blackboard is changed by the evaluation; no implementation tests
were run because this step changes no behavior.

#### Must resolve before implementation

None. The Description contains the acceptance criteria, proposed shape and
out-of-scope subsections at the correct heading depth. The proposed changes
form one coherent PR and retain existing routing and activation invariants.

#### Owner decision

Confirm the explicitly proposed draft onboarding lifecycle, including the
status-list and megalaunch draft-authoring consequences recorded in Open
Questions. This is a product tradeoff, not a missing implementation mechanism.
Keeping the local bootstrap agent override is compatible with the proposal.

#### Recommendations

1. Correct the opening diagnosis for `coga ticket`: unlike ordinary launch,
   authoring already accepts `--agent codex` ahead of an undeclared packaged
   pin. Evidence: `src/coga/authoring.py::resolve_authoring_agent` checks
   `agent_override` first and returns the first valid candidate; the existing
   `coga/configuration` limitation paragraph explicitly distinguishes it from
   chat. Removing the pin still fixes the no-override default path. Avoid
   claiming in the PR that ticket's override was broken.
2. Qualify the replacement documentation as packaged defaults: build freezes
   its agent at first activation, and repo-local bootstrap pins and an existing
   target ticket's agent still outrank the default. Evidence:
   `mark.py::_select_main_agent` and
   `authoring.py::resolve_authoring_agent` terms 4–6. Also update
   `coga/tickets/authoring` (package context, Authoring agent bullet), whose
   term 5 still calls the bootstrap pin the "install-level default", together
   with the docstring already named in the proposal.

#### Verified implementation claims

- `launch.py::_target_operator` uses prospective default resolution for
  bootstrap targets; `bump.py::resolve_main_agent` rejects explicit unknown
  names. Removing packaged pins needs no new resolver.
- `launch.py::_prepare_auto_activate` delegates to `mark.py::prepare_active`,
  which freezes a workflow ref, selects the main agent and seeds activation.
  The packaged `build/onboarding` workflow starts with agent-held
  `gather-and-spec`, matching the requested first-launch outcome.
- `validate.py::_check_main_agent` permits an absent agent on a draft and
  requires one on live tickets. None-found init may still report
  `unresolvable-operator` through `_check_operator`; the acceptance criterion
  correctly excludes only unknown-agent/missing-main-agent, not all findings.
- The shipped onboarding blackboard has no authoring headings and is below
  the 600-character gate in
  `blackboard.py::prelaunch_blackboard_synthesis_reason_text`.
- Init's stamping helper, active creation audit, build-agent fallback and
  tests asserting the active template and stamped agent all exist at the
  named paths. The clean-install harness hand-writes its active fixture,
  consistent with the proposed exception.
