---
title: Add coga fork to find and copy packaged behavior
status: active
owner: nicktoper
contexts:
- coga-dev/microkernel/objectives
- coga-dev/principles
- coga/edge-code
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

A user, or their agent, should be able to go from a Coga command to the files
that define its behavior and change it, from a fresh installed repo, without
maintainer help. The expected route is an upstream PR to Coga; a local
override in the user's repo is the alternative when they need the change
before or instead of upstream (owner, 2026-12-03).

Today the knowledge is scattered: `coga/context-layout` explains
local-then-package resolution in general; `coga/edge-code` carries separate
manual copy snippets for megalaunch and slack and a placeholder saying a
discover/copy command "is being delivered separately"; nothing maps a command
to its source path in the Coga repository for a PR. The first acceptance case
in `coga-dev/microkernel/objectives` (a contributor got lost changing peer
review) is this gap.

**Decision (owner, 2026-12-03): doc only.** No `coga fork` / `coga fork-copy`
command, no new code. An agent can follow one written procedure; that keeps
the kernel small. This replaces the command shape carried over from the
canceled v1/microkernel/12 (PR #1239).

### Objectives advanced

Hackability: one page that takes a reader from a command to the effective
files, to the place to change them (upstream source or local override), and
back to stock. Simplification: per-capability copy snippets collapse into one
procedure; no code added.

### Acceptance criteria

- [ ] A new package-owned context `coga/customizing` (a context block that
      launch injects into the prompt of any ticket listing it)
      (`src/coga/resources/templates/coga/bootstrap/contexts/coga/customizing/SKILL.md`)
      covers, in this order:
  - [ ] **Trace a command.** `coga <name>` → alias expansion
        (`coga.aliases.DEFAULT_ALIASES` merged with repo `[aliases]`; launch
        prints the expansion on stderr) → the bootstrap ticket, recurring job
        or task it launches → that ticket's `workflow`, `skills`, `contexts`
        and sibling `ticket.py` → the workflow's step `skills`, `enter`,
        `exit` and step `run:` step-script skills (`run.py`). Built-in
        commands (`coga.aliases.BUILTIN_COMMANDS`) and `coga run <recipe>`
        are kernel code, changed only upstream.
  - [ ] **Find the files.** Which copy is in effect (a local file at the
        override path wins; otherwise the package). One-liners, run with the
        CLI's interpreter, that print the packaged location without running
        anything: `coga.paths.packaged_template_path(...)` for definitions and
        `coga_edge.<module>.__file__` for implementations. How to recognize
        an edge shim (`ticket.py` that only imports `main` from
        `coga_edge.<module>`): the behavior is in that module, not the shim.
  - [ ] **Route A — change Coga upstream (preferred).** Map from a shipped
        ref to its path in the Coga repository: definitions under
        `src/coga/resources/templates/coga/bootstrap/` (workflows, skills,
        contexts, command tickets) and `.../coga/recurring/`; implementations
        under `src/coga_edge/`; kernel under `src/coga/`. Link
        `CONTRIBUTING.md` for setup, tests and the PR process.
  - [ ] **Route B — local override.** Table of override paths per kind
        (workflow → `coga/workflows/<ref>.md`; skill →
        `coga/skills/<ref>/`; context → `<contexts root>/<ref>/`; command
        ticket → `coga/bootstrap/<name>/`; recurring job →
        `coga/recurring/<name>/`), copy the whole artifact, commit it. For an
        edge shim, copy the module source over `ticket.py`. For a step-script
        `run.py` that imports `coga_edge` helpers, copy each helper beside it
        and change the import to the sibling (`from coga_edge.ticket_git
        import …` → `from ticket_git import …`); this works because launch
        copies the whole skill directory before running `run.py`. Recurring
        jobs: link `coga/recurring/templates` for state carriers and selection
        (a local definition with no `jobs.toml` entry is enabled). A local
        copy stops receiving package updates; compatibility is not promised.
  - [ ] **Return to stock.** Delete the local file or directory; for a
        recurring job restore the state carrier per `coga/recurring/templates`.
        Live tickets keep their frozen workflow steps; a workflow edit applies
        to tickets activated afterwards.
  - [ ] **Worked example:** peer review with a single agent — trace
        `code/with-review`, copy the workflow and the `code/peer-review`
        skill, set the `peer-review` step `assignee: agent`, edit the skill;
        and the same change as an upstream PR.
- [ ] Injected where users start (owner, 2026-12-03): `bootstrap/orient`'s
      `contexts:` lists `coga/customizing`, so `coga chat` composes it as a
      `## Context — coga/customizing` block. A user's ticket for a
      customization attaches it the same way. Also linked from
      `coga/architecture`'s topic map, `coga/context-layout` "Local first,
      then bundled", and `CONTRIBUTING.md`. Keep it short: it is composed
      into every `coga chat` prompt.
- [ ] `coga/edge-code`: "Forking the megalaunch command" and "Forking the
      slack command" shrink to their command-specific constraints (slack's
      help-marker refusal and FYI completion rule) plus a link; the "being
      delivered separately" sentence and the manual Python copy snippet are
      removed. "Explicit local forks" links the new topic for the procedure
      and keeps its contract text. `edge-code-upgrades.md` keeps its tested
      `migration:*` passages unchanged.
- [ ] Every command in the topic is correct on current main: the locate
      one-liners print existing paths in an installed-wheel repo, and the
      override paths match `coga.paths` (`workflow_path`, `skill_dir`,
      `context_path`, `local_bootstrap_path`) and
      `coga.recurring_state.active_parent_dir`. A test in
      `tests/test_edge_distribution.py` (or a new focused test) runs the
      topic's locate one-liners against the installed wheel.
- [ ] `tests/required_package_resources.txt` lists the new `SKILL.md`;
      `tests/test_packaging.py` stays green; `coga validate` clean.
- [ ] Manual acceptance receipt on the blackboard: in a fresh `coga init`
      repo using an installed wheel, `coga chat` shows the
      `coga/customizing` block in its prompt, and an agent given only that and the
      goal "make peer review use a single agent" reaches the right files via
      the topic and produces a working local override (a ticket created with
      the edited workflow freezes `peer-review` as `assignee: agent`).
- [ ] Evidence per `coga-dev/microkernel/objectives`: lines added and removed
      in docs, no production code changed.

### Proposed shape

1. Write `coga/customizing/SKILL.md` (frontmatter like sibling topics:
   `name`, `description`). Aim for a page an agent reads in one pass; link
   rather than restate `coga/context-layout`, `coga/recurring/templates`,
   `coga/edge-code`, `coga/script-tickets`.
2. Add `coga/customizing` to
   `src/coga/resources/templates/coga/bootstrap/orient/ticket.md`
   `contexts:`. Add links: `coga/architecture` ("Extend and ship code" bullet),
   `coga/context-layout` ("Local first, then bundled"), `CONTRIBUTING.md`.
3. Trim `coga/edge-code` megalaunch/slack/explicit-fork sections to link it.
4. Add the resource to `tests/required_package_resources.txt`; add the
   locate-snippet test.
5. Run the manual acceptance case and record it on the blackboard.

### Out of scope

- Any `coga fork` / `fork-copy` command or helper script (owner,
  2026-12-03).
- Prompt layers and templates (`paths.RESOURCE_NAMES`): kernel source,
  edited upstream; removing their override path is
  `v1/microkernel/remove-the-repo-resource-override-path`.
- Automating vendoring of `coga_edge` helpers, rewriting `python -m
  coga_edge.<m>` subprocess calls, or keeping forks compatible with updates.
- Changing resolution rules, the legacy migration procedure in
  `edge-code-upgrades.md`, or frozen/period tasks.

## Context

User topics live under
`src/coga/resources/templates/coga/bootstrap/contexts/coga/`; relevant
owners: `context-layout`, `edge-code` (+ `edge-code-upgrades.md`),
`recurring/templates`, `script-tickets`, `workflows`, `architecture`.
Read `coga-dev/packaging` and `coga-dev/testing` for the packaging list and
installed-wheel tests.

### Code facts the doc relies on

- Override paths: `src/coga/paths.py` `workflow_path()`
  (`<coga root>/workflows/<ref>.md`), `skill_dir()`, `context_path()` (at
  `cfg.contexts_root`, honours `[layout] contexts`), `local_bootstrap_path()`;
  `src/coga/recurring_state.py` `active_parent_dir()`. Packaged root:
  `paths.packaged_template_path()`. A partial local override (siblings
  without the definition file) is rejected by `paths.local_definition_entry()`
  rather than falling back.
- Step scripts: `src/coga/launch_script.py` `resolve_step_script()` picks the
  local `skill_dir` when it exists, else the packaged one, and requires
  `run.py`; `prepare_launch_hook()` copies the whole skill directory into the
  launch tmp scope before running it, so sibling helper modules import.
- Packaged step-script skills importing `coga_edge.ticket_git` and/or
  `coga_edge.git_workflow`: `git/ticket-enter`, `git/ticket-exit`,
  `git/recurring-enter`, `git/recurring-exit`, `git/open-branch`,
  `git/push-and-open-pr`, `code/merge-pr`. Both helpers import no other
  `coga_edge` module.
- Edge shims: recurring `trim-log`, `phone-home`, `blackboard-size`,
  `blocker-reminders`, `skill-update`; bootstrap `megalaunch`, `slack`.
  `coga_edge.skill_update` still runs `python -m coga_edge.skill_update_pr`.
- Recurring: `recurring._source_for()` enables a local definition with no
  `jobs.toml` entry; period creation copies only `ticket.py`.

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

branch: coga/v1-microkernel-add-coga-fork-to-find-and-copy-pa
base: main
remote: origin

## Design notes (2026-12-03, attended, owner present)

Owner decisions this session:
- The guide is a context block (`coga/customizing`) injected into
  `coga chat` via `bootstrap/orient` `contexts:`.
- Doc only, no `coga fork` command: an agent can follow one written
  procedure; most users will ship an upstream PR, which is the goal.
- Self-contained local copies (vendor `coga_edge` helpers next to step
  scripts); forks need not stay compatible with package updates.
- Prompt layers/templates are kernel source, not user-forkable; removal of
  the resource override path is draft
  `v1/microkernel/remove-the-repo-resource-override-path`.
- Ticket title ("Add coga fork …") is stale; frontmatter is owner-edited.

## Evaluator review

Revise before implementation. A single packaged guide fits the doc-only scope,
and the requirements sit in the ticket sections that reach the implementer.

### Must fix before implementation

1. **Preserve recurring state in both directions.** Route B says to copy the
   whole artifact over a directory that may already contain a live carrier.
   `recurring_state.ensure_parent_state()` creates that carrier at the same
   `ticket.md` path and retains its blackboard even when empty. The templates
   topic's “Selection and state” also identifies `retires.md` as runtime state.
   Require preserving the current below-fence bytes and `retires.md` when
   converting a carrier to a definition and when converting back. Explain that
   removing an override can also change selection (`recurring._source_for()`
   enables a local definition with no entry but leaves the package unselected).

2. **Qualify the module-copy recipe.** The bundled
   `recurring/blackboard-size/ticket.py` calls `main()`, while
   `src/coga_edge/blackboard_size.py` defines `main()` without a script entry
   point. A byte-for-byte copy over `ticket.py` exits successfully without
   reporting or completing the step. The guide should have readers preserve
   the shim's call and arguments where the module lacks an equivalent entry
   point. It should also say to trace any remaining worker call to its own
   source. `coga_edge.skill_update.build_update_command()` still dispatches
   `coga_edge.skill_update_pr` after its wrapper has been copied. That gives
   readers the upstream path to change the worker within the stated scope.

3. **Give the reader a trace that starts without launching the behavior.**
   `coga --help` already shows effective aliases, including repo overrides,
   through `cli._register_alias_placeholder()`. `cli.main()` prints the stderr
   expansion before dispatch. `aliases.validate_aliases()` also permits aliases
   to other built-ins, so the trace cannot assume every alias leads to a ticket.
   A recurring definition can hand off via `delegate:` to a bootstrap target,
   as `recurring/address-pr-comments/ticket.md` does. Include that branch, and
   give a concrete way to find the CLI's Python in the README's `uv tool`
   install. `edge-code-upgrades.md` already has a tested POSIX interpreter
   lookup. For a path-only Python example, `importlib.util.find_spec(...).origin`
   avoids importing the target module to obtain its `__file__`.

4. **Define where the `coga chat` acceptance applies.** The bundled
   `bootstrap/orient/ticket.md` pins `agent: claude`. A Codex-only fresh init can
   configure only Codex (`test_init_declares_the_agents_the_scan_found`,
   `only-codex`), and `launch._target_operator()` resolves the pinned agent
   before applying an override. Scope the plain `coga chat` receipt to a
   configured Claude install and ensure the guide is findable outside chat.
   If plain `coga chat` must expose the guide on Codex-only repos too, specify
   whether this ticket may change orient's agent selection.

5. **Name both required packaging updates.** The file manifest is necessary.
   `tests/test_packaging.py::test_context_distribution_is_complete` also
   rejects a new bundled topic absent from `REQUIRED_BOOTSTRAP_CONTEXT_REFS`.
   Add `coga/customizing` to both in the proposed shape.

### Optional improvements

- Have the peer-review receipt check a recognizable local skill edit in the
  composed review prompt and inspect the frozen `enter` and `exit` refs. The
  role in the snapshot proves the routing change, while `coga/workflows`'s
  “Frozen snapshot, live content” explains why the shared skill edit also
  reaches older tickets and other workflows that reference that skill. Use
  “newly frozen tickets” in the guide because creation with `--workflow` can
  freeze steps before a ticket is active.
- Clarify whether the upstream example explains how to propose a variant or
  actually changes the shipped default. For an upstream change to
  `code/with-review`, `test_bootstrap_workflow_review_sections.py` requires a
  rationale for a workflow without an `other-agent` code review and keeps
  `code/agent-merge` aligned with `code/with-review` before the final step.

### Verification

Reviewed source at `bbade323d`. The relevant production, test, and docs trees
matched `origin/main` at `7fba77ce6`. Existing alias and context-distribution
checks passed (38), installed-wheel interpreter and recurring fork checks
passed (4), and shipped workflow review checks passed (28). Running an exact
copy of `coga_edge.blackboard_size` as `ticket.py` in scratch exited 0 with
empty stdout and stderr. The guide and its acceptance walk are implementation
deliverables.

## Superseded designs

- 2026-12-03: `bootstrap/fork` script command with `fork` / `fork-copy`
  aliases (#1239 shape, re-checked against main `bbade323d`). Dropped for
  doc only (above). Original spec: canceled
  `v1/microkernel/12-make-packaged-behavior-discoverable-and-editable`;
  code on `origin/coga/v1-microkernel-05-make-packaged-behavior-discove-156f8c`.
