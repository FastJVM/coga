---
title: Write a context on finding, changing and adding Coga behavior
status: done
owner: nicktoper
created: 2026-12-01 12:58
contexts:
- coga-dev/microkernel/objectives
- coga-dev/principles
- coga/extension-model
- coga/script-tickets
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

A user, or their agent, wants to change how Coga behaves, or add a command.
The objectives' first case is a contributor who wanted peer review done by
one agent and got lost. They need to know which files control a command,
where those files are in Coga's source, how to change them, and how to add a
new command. The expected route is a PR to Coga (owner, 2026-12-03).

**Deliverable (owner, 2026-12-03): one context block, nothing else.** No
command, no code, no injection into `coga chat`, no edits to other contexts.
Agents attach it when writing a ticket. The ticket-authoring skill lists
contexts by directory name (`ls <package-bootstrap>/contexts/*/`), so the
name itself must say what the context is for: `coga/changing-coga`.

### Acceptance criteria

- [x] New packaged context
      `src/coga/resources/templates/coga/bootstrap/contexts/coga/changing-coga/SKILL.md`,
      at most 120 lines, frontmatter like its siblings:
      `name: coga/changing-coga`; `description`: "Find the files behind a
      Coga command, workflow or skill, change them with a PR to Coga, and add
      a new command (alias + command ticket)."
- [x] Every existing file or context in the Coga repo that it cites is a
      Markdown link, so `test_context_navigation_has_no_broken_links` checks
      it: relative links for packaged files and contexts,
      `https://github.com/FastJVM/coga/blob/main/...` for `CONTRIBUTING.md`
      and anything under `src/coga_edge/` or `src/coga/` outside the package
      resources. Placeholders and user-repo paths (`coga/bootstrap/<name>/`,
      `coga/workflows/...`, `src/coga_edge/X.py`, `coga/coga.toml`) stay in
      code spans. No `coga-dev/` refs
      (`test_shipped_guidance_never_requires_local_development_refs`).
- [x] The body answers, in order:
  - [x] **Which files control this command?** `coga --help` lists every
        effective alias with its expansion; `coga/coga.toml` `[aliases]` holds
        the repo's own aliases, which silently replace a default of the same
        name; `coga/recurring/jobs.toml` `[jobs]` says which recurring jobs
        are on. Follow the expansion:
        `launch bootstrap/<name>` → that command ticket;
        `recurring launch <name>` → the recurring job (and its `delegate:`
        target, if any); `launch <slug>` → a task (e.g. `build` →
        `coga-build`); another built-in → core code in `src/coga/`, except
        that some built-ins run packaged tickets (`coga ticket` runs
        `bootstrap/ticket`, `coga recurring list` runs
        `bootstrap/recurring-list`). From a ticket: its `workflow`, `skills`,
        `contexts`, sibling `ticket.py`; from a workflow: step `skills` and
        `enter`/`exit`/`run:` step scripts (skills with a `run.py`). Any
        `from coga_edge.X import` in a `ticket.py` or `run.py` means the code
        is in `src/coga_edge/X.py`; `from coga.X import` points to core code
        in `src/coga/X.py`.
  - [x] **Where are they in Coga's source?** Definitions under
        `src/coga/resources/templates/coga/bootstrap/` (`workflows/`,
        `skills/`, `contexts/`, command tickets) and `.../coga/recurring/`;
        scripts under `src/coga_edge/`; core under `src/coga/`.
  - [x] **How do I change it?** Check whether something already ships
        first. Edit in Coga's source and send a PR (link `CONTRIBUTING.md`).
        One sentence: a file at the same path in your own repo overrides the
        package (link `coga/context-layout`).
  - [x] **Example: peer review with one agent.** `code/with-self-review`
        already does this (step `self-qa`, `assignee: agent`): select it
        instead of `code/with-review`. To change it only in your repo, copy
        `code/with-review` to `coga/workflows/code/with-review.md` and set
        the `peer-review` step's `assignee: agent`; this applies to newly
        frozen tickets (fix its relative links, which break after the move).
        Changing the shipped `code/with-review` changes
        everyone's default and must satisfy
        `tests/test_bootstrap_workflow_review_sections.py`.
  - [x] **How do I add a command?** An alias plus a command ticket:
        1. Write `coga/bootstrap/<name>/ticket.md` (no `status:` or
           `workflow:`): an agent prompt like `bootstrap/orient`, or, with a
           sibling `ticket.py`, a script like `bootstrap/retire`. A script
           gets the arguments after `--`; in its command body, after
           argument parsing has handled `--help`, it exits 2 before any
           effect when `COGA_SCRIPT_HELP=1` is set (as `bootstrap/retire`
           does; `coga/script-tickets` "Stateless command help and
           interrupts"); a `--read-only` alias passes `--help` straight to
           the script without the marker. It never imports another command
           ticket's script. An agent prompt command run unattended ends with
           `coga mark done bootstrap/<name>` (`coga/cli`, "Stateless command
           completion").
        2. Add under `[aliases]` in `coga/coga.toml`:
           `<name> = "launch bootstrap/<name> --"`, or
           `"launch --read-only bootstrap/<name> --"` for a script that
           writes nothing (read-only needs a `ticket.py`). The name must not
           be a built-in and the expansion must start with one; a bad alias
           stops the CLI at startup (`coga validate` does not check aliases).
        3. Check: `coga --help` lists the alias; for a script,
           `coga <name> --help`; for an agent prompt, `coga show
           bootstrap/<name>` (`coga <name> --help` would start a session).
        Shipping it to everyone: ticket under
        `src/coga/resources/templates/coga/bootstrap/<name>/`, alias in
        `coga.aliases.DEFAULT_ALIASES`, both files in
        `tests/required_package_resources.txt`, a row in the `coga/cli`
        alias list, a case in `tests/test_aliases.py`. A scheduled job is a
        recurring job instead (link `coga/recurring/templates`). Link
        `coga/extension-model` ("Aliases", "Choosing a home") and
        `coga/script-tickets` for the full rules.
- [x] Packaging: the file in `tests/required_package_resources.txt`;
      `coga/changing-coga` in `REQUIRED_BOOTSTRAP_CONTEXT_REFS`
      (`tests/test_packaging.py`, checked by
      `test_context_distribution_is_complete`).
- [x] Walk-through recorded on the blackboard, following only the context
      on this branch: (a) trace `coga show` to
      `bootstrap/show/ticket.md` and `ticket.py`; (b) trace peer review to
      `code/with-review`, `code/peer-review`, and find
      `code/with-self-review`; (c) add a throwaway local script command and
      a throwaway prompt command in a scratch repo and run the check step
      for each.
- [x] `pytest tests/test_packaging.py` and the context link tests green;
      `coga validate` clean.

### Out of scope

- Any `coga fork` / copy command or script; local-override procedures
  beyond the one sentence and the peer-review example (owner, 2026-12-03).
- Adding the context to `bootstrap/orient` or editing other contexts,
  including pointers from `coga/extension-model` or `coga/cli` (owner
  accepts the discoverability risk; the directory name carries it).
- Prompt layers/templates (`paths.RESOURCE_NAMES`): see draft
  `v1/microkernel/remove-the-repo-resource-override-path`.

## Context

- Sibling contexts for format: `coga/edge-code`, `coga/context-layout`
  under `src/coga/resources/templates/coga/bootstrap/contexts/coga/`.
- Aliases: `coga.aliases.DEFAULT_ALIASES` merged with repo `[aliases]`;
  `cli._register_alias_placeholder()` lists them in `coga --help`;
  `aliases.validate_aliases()` enforces the name/head rules and `cli.main`
  exits 2 on a bad alias.
- Command tickets: `tasks.resolve_bootstrap()` picks a local
  `coga/bootstrap/<name>/` first. `launch.launch` requires a `ticket.py` for
  `--read-only`. `launch_script.run_bootstrap_script_help()` handles
  `--help` only for scripts (returns `None` without one, and launch then
  starts an agent session). `bootstrap/retire/ticket.py` and
  `coga_edge.slack` check `COGA_SCRIPT_HELP`; `bootstrap/show/ticket.py`
  does not.
- Built-ins that run packaged tickets: `coga ticket`
  (`launch.DISCUSSION_BOOTSTRAP_TICKETS`, `authoring.py`); `coga recurring
  list` (`commands/recurring.py` launches `bootstrap/recurring-list`
  read-only).
- Job selection lives in `coga/recurring/jobs.toml` (`recurring.JOBS_FILE`,
  `read_job_selection()`), not `coga.toml`.
- Link checking: `_context_link_problems` maps `REPO_BLOB_URL` links onto
  the repo root, resolves relative links from the file, skips `context:`
  links; any other path written as a link must exist.
- Edge wrappers: `recurring/{trim-log,phone-home,blackboard-size,
  blocker-reminders,skill-update}/ticket.py`, `bootstrap/{megalaunch,slack}/ticket.py`;
  `git/*` step-script `run.py` files import `coga_edge.ticket_git` /
  `coga_edge.git_workflow`.
- Peer review: `bootstrap/workflows/code/with-review.md` (`peer-review`,
  `other-agent`, `code/peer-review`); `code/with-self-review.md` (`self-qa`,
  `agent`). `[agents.<type>].peer` cannot name itself (`config.py`).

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

pr: https://github.com/FastJVM/coga/pull/1319
branch: coga/v1-microkernel-add-coga-fork-to-find-and-copy-pa
base: main
remote: origin
reviewed: e6bb4fafac4a722eec59ef403e581a5fbe10c865

## Design notes (2026-12-03, attended, owner present)

Owner decisions:
- Deliverable is one context block, `coga/changing-coga`; agents attach it
  when authoring a ticket, so its name must say what it is for. No
  command, no orient injection, no other doc edits.
- The goal is a PR to Coga; local overrides get one sentence.
- The context also explains how to add a command (alias + command ticket).
- Prompt layers are kernel source: draft
  `v1/microkernel/remove-the-repo-resource-override-path`.
- Title renamed at owner's request (2026-12-03); the slug keeps the old
  wording.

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

## Evaluator follow-up (2026-12-03, review-design, owner present)

The review targeted the earlier guide-plus-local-copy spec. After the owner
narrowed scope to one context block for upstream PRs, items 1-2 (recurring
carriers, module copies) and 4 (orient) no longer apply; 3 is reduced to
`coga --help` + `coga.toml`; 5 (packaging) is kept.

## Second evaluation (2026-12-03, in-session Claude reviewer)

Verdict revise; all applied to the spec: agent-prompt commands are checked
with `coga show`, not `--help`; peer-review example leads with
`code/with-self-review`; trace covers built-ins that run packaged tickets and
task aliases; paths as checked links, 120-line cap, named walk-through;
wrapper rule generalized; `bootstrap/retire` as the script model; upstream
checklist adds `coga/cli` and `tests/test_aliases.py`; context renamed to
`coga/changing-coga` because authoring lists contexts by directory name.

## Third evaluation (2026-12-03, fresh in-session Claude reviewer)

Verdict revise, all three must-fixes applied: `[jobs]` is in
`coga/recurring/jobs.toml`, not `coga.toml`; the `COGA_SCRIPT_HELP` check
goes in the command body after parsing (and read-only aliases skip the
marker); only existing repo files are links, placeholders stay in code
spans. Optional items applied: `coga mark done bootstrap/<name>` for
unattended prompt commands, `from coga.X` → `src/coga/X.py`, repo alias
overriding a default, `coga recurring list` example, "on this branch",
copied workflow's relative links. Skipped: "move large script logic to
`coga_edge`" (outside the narrow scope). Reviewer verified the other claims
and judged the 120-line cap feasible.

## Implement handoff (2026-12-03, attended)

Implemented as specified: 117-line context, manifest and
`REQUIRED_BOOTSTRAP_CONTEXT_REFS` updated. No deviations.

Walk-through, following only the new context on this branch:
- (a) `coga --help` shows `show → launch --read-only bootstrap/show --` →
  `bootstrap/show/ticket.md` + `ticket.py`; its `from coga.config`,
  `coga.tasks`, ... imports point to `src/coga/*.py`.
- (b) `code/with-review` → `peer-review` step (`other-agent`) →
  `code/peer-review` skill; `code/with-self-review` found under
  `workflows/code/` (`self-qa`, `agent`).
- (c) Scratch repo (`coga init` in `$TMPDIR`): script `hello`
  (`ticket.md` + typer `ticket.py` with the `COGA_SCRIPT_HELP` check) and
  prompt `greet`. `coga --help` listed both aliases; `coga hello --help`
  printed usage, exit 0, under both the read-only and writer alias;
  `coga hello Nick` printed `hello Nick`; `coga show bootstrap/greet`
  showed the prompt; scratch `coga validate` exit 0.
- Env note: the operator's shell exports a bare `SLACK_WEBHOOK_URL`, which
  makes every `coga` command in a fresh repo exit 2; walk ran with it unset.

Rebase: `ticket-enter rebase` first refused because another ticket's live
file (`coga/tasks/recurring/blocker-reminders/ticket.md`) was dirty; live
ticket restored from its ref, that one file stashed, rebase succeeded, stash
popped. Base moved only in ticket files; src/tests identical to the
suite-tested commit bf91a763611501ffdfa533c78e2b3ea48b2140c7.

## Peer-review handoff (2026-12-03, attended)

Codex reviewed the full diff from Claude's implementation session. The guide
now includes the `launch --read-only bootstrap/<name>` form exposed by
`coga show`, scopes changes to the shipped workflow to users who select it,
and lists the manifest entries for both prompt and script command tickets.

The scratch walkthrough verified both script aliases and `coga show` for
a prompt-only command. A writer whose option consumed `--help` exited 2
before effects. The local `code/with-review` override routed newly frozen
tickets to `agent`. The previously frozen ticket kept `other-agent`, and
the shipped `code/with-self-review` routed `self-qa` to `agent`.

Rebased with `git/ticket-enter` onto `09f9e0b5691addaff21803765e8a12c462789cf6`.
The base advance carried only this ticket's state and audit log. Git replayed
both commits unchanged and restored the unrelated blocker-reminders edit
byte for byte.

The owner approved publishing the rebased branch. The exact-lease push
replaced `26593797e81f41c9bc3a8af45e832bc9b9b90a3a` with the reviewed head.

## PR

```yaml
title: Add coga/changing-coga context for finding, changing and adding Coga behavior
author: claude
author_evidence: >-
  Claude Code (claude-opus-5-5) implemented the context in attended launch
  5302da32. Codex made three wording corrections during peer review.
head: e6bb4fafac4a722eec59ef403e581a5fbe10c865
base: 09f9e0b5691addaff21803765e8a12c462789cf6
depth: skim
rationale: >-
  The packaged guide and its two inventory entries passed review, the Linux
  suite and a walkthrough of the documented command and workflow paths.
implementation: >-
  Adds a 118-line packaged context that follows commands to their tickets,
  workflows, skills and code. It describes the upstream PR path, shows how to
  use one-agent review, and explains how to add a command ticket and alias.
deviations: "None."
limitations: >-
  The owner chose to rely on the context directory name for discovery.
  Native Windows and macOS verification is deferred to release.
files:
  src/coga/resources/templates/coga/bootstrap/contexts/coga/changing-coga/SKILL.md: "The new context."
  tests/required_package_resources.txt: "Require the context in the packaged resource manifest."
  tests/test_packaging.py: "Require the coga/changing-coga ref in context distribution checks."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: e6bb4fafac4a722eec59ef403e581a5fbe10c865
  base: 09f9e0b5691addaff21803765e8a12c462789cf6
  detail: >-
    Codex independently reviewed Claude's diff in attended launch f4bad74b,
    checked the documented paths against the source, and repeated the
    walkthrough. There was no overlap with the implementation session.
    Codex authored and verified the three review corrections. All findings
    are resolved on the reviewed head.
checks:
  - command: 'PYTHONPATH="$PWD/src" .venv/bin/python -m pytest'
    status: passed
    head: e6bb4fafac4a722eec59ef403e581a5fbe10c865
    base: 09f9e0b5691addaff21803765e8a12c462789cf6
    detail: >-
      Pop!_OS 24.04 LTS (Linux), Python 3.12.12. 3344 passed, 29 skipped,
      0 failed in 426.03 seconds. Includes the package manifest, context
      distribution, context links and shipped guidance checks.
  - command: 'PYTHONPATH="$PWD/src" .venv/bin/python -m coga.cli validate'
    status: passed
    head: e6bb4fafac4a722eec59ef403e581a5fbe10c865
    base: 09f9e0b5691addaff21803765e8a12c462789cf6
    detail: "Exit 0 with unrelated legacy state and ticket warnings. Ticket-scoped validation was clean."
  - command: 'PYTHONPATH="$PWD/src" .venv/bin/python -'
    status: passed
    head: e6bb4fafac4a722eec59ef403e581a5fbe10c865
    base: 09f9e0b5691addaff21803765e8a12c462789cf6
    detail: >-
      Scratch walkthrough verified the show trace, both peer-review workflow
      routes, writer and read-only script help, a prompt-only ticket viewed
      with coga show, and refusal of an invalid alias.
```

## Superseded designs

- 2026-12-03: guide with a full local-override route (recurring carriers,
  module copies, vendored helpers) injected into `coga chat`. Narrowed to one
  context block for upstream PRs.

- 2026-12-03: `bootstrap/fork` script command with `fork` / `fork-copy`
  aliases (#1239 shape, re-checked against main `bbade323d`). Dropped for
  doc only (above). Original spec: canceled
  `v1/microkernel/12-make-packaged-behavior-discoverable-and-editable`;
  code on `origin/coga/v1-microkernel-05-make-packaged-behavior-discove-156f8c`.
