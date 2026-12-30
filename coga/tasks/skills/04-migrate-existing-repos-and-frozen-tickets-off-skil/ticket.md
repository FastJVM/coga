---
title: Migrate existing repos and frozen tickets off skills
status: canceled
owner: nicktoper
contexts:
- coga-dev/principles
- coga/workflows
- coga/edge-code
- coga/context-layout
- coga/tickets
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
    assignee: owner
agent: claude
---

## Description

**Canceled 2026-12-11 (owner decision).** The hand migration on 2026-12-11
covered every known repo, and no further migration is planned. The design
below and the evaluator review on the blackboard are kept for reference only.

Ship a packaged, repeatable migration so any Coga repo can move from the
skills kernel to the contexts-only kernel (skills/03) with one command,
without an attended session.

### Why the scope changed (owner decision, 2026-12-11)

skills/03 merged (#1352) before this migration existed, so it broke every
repo still on `skills:`. On 2026-12-11 an attended session migrated all
local repos and checkouts by hand (admin, case-report, demo-hackathon,
fastCI, magicator, multiply, patents, solarmonero, tablet, thinkpick, and
the claude/ and codex/ checkouts). What remains is the reusable tool, for
repos outside that set and for anyone upgrading later.

### What the job must do

The hand migration did these steps; the job must reproduce them:

- **Ticket frontmatter and frozen workflows** (live and recurring tickets):
  `skills:` becomes `contexts:` with the mapping
  `code/{implement,peer-review,design,review-design,self-qa,address-pr-comments}`
  → `coga/steps/code/*`, `direct/body` → `coga/steps/direct/body`,
  `bootstrap/ticket` → `coga/tickets/authoring/interview`. Drop
  `code/open-pr`, `coga/blockers/remind`, `coga/skill-management`. Drop empty
  `skills: []`.
- **Repo-authored skills** under `coga/skills/<ref>/` move to the contexts
  root at the same ref. Third-party and Google bundles, `_template` (including
  ignored starters, which still trip "Unsupported directory"), and stale copies
  of packaged skills are removed. A customized copy of a packaged skill becomes
  a local override under the new ref and is reported.
- **Skill-backed step scripts** move to `coga/workflows/_scripts/<ref>/`
  (`SKILL.md` → `README.md`; `script_skill_library` → `script_library`).
- **Local workflows** that name step skills are rewritten; when a frozen
  ticket still names a retired step section (for example `## open-pr`), keep it
  in the local workflow.
- **Agent links**: `.claude/skills/coga`, `.codex/skills/coga` and
  `coga/.agent-skills/` are removed.
- **AGENTS.md** prose that points at `coga/skills/` is reported for a human
  edit, not rewritten.

### Design decisions (design step, 2026-12-11)

These answer the seed's design questions. Ones the owner must confirm are
on the blackboard under `## Open Questions`.

- **Home: a new step in the existing `bootstrap/migrate` command**, not a
  new `bootstrap/migrate-*` ticket. `bootstrap/migrate` is already the
  durable ordered-steps runner (`STEPS` in its `ticket.py`) with report mode,
  `--apply`, conflict refusal, idempotence and no Git or task discovery.
  `tasks.MIGRATE_COMMAND` (`coga launch bootstrap/migrate -- --apply`) is the
  command core errors already name. The four separate `migrate-*` tickets
  are the one-shots simplify/9 deletes; this migration is not tied to that
  bridge, and simplify/12's future mechanism can take its home from here.
- **Launch must reach the script while `coga/skills/` exists.** Today
  `config.load_config()` raises `Unsupported directory …/skills` and every
  launch path loads config first (`cli.py` eager load, `launch.launch()`,
  `Launch` setup), as does `bootstrap/migrate`'s own `migrate()`. So the
  migration is unreachable on exactly the repos that need it. Add one named
  exemption: `load_config(..., allow_legacy_skills=False)`; the launch path
  passes `True` only when the resolved target is `bootstrap/migrate`, and the
  migrate script passes `True`. Every other caller keeps refusing. No
  composition runs for `bootstrap/migrate` (no agent phase), so the
  exemption cannot leak skills into a prompt.
- **Every refusal names the job.** The `coga/skills/` config error, the
  ticket `skills:` errors (compose, `validate` `removed-ticket-field`,
  recurring template load) and the step `skill:`/`skills:` error append
  "Convert with: `coga launch bootstrap/migrate -- --apply`" (reuse
  `tasks.MIGRATE_COMMAND`). `coga validate` gets no new issue kind: it
  already reports these, and the config error stops it before any check.
- **Mechanical, deterministic, no agent.** Report mode lists every planned
  change (move, rewrite, delete) and every `notes` item; `--apply` performs
  them; a second `--apply` prints `Nothing to do.` Conflicts refuse the whole
  run before any write, as today. No commit, no log line, matching the
  existing step (skills/03 also landed its 165 ticket rewrites as schema-only
  changes without events).
- **Collisions are conflicts.** A repo skill whose ref already exists under
  the contexts root is removed if the `SKILL.md` bytes are equal, else
  reported as a conflict. The same rule applies to a script directory whose
  `workflows/_scripts/<ref>/` target exists.
- **Overlap with `migrate-in-flight-branch-tickets-after-step-script`:
  none.** That ticket is a stale manual run of the step-script migration
  through the removed `coga_edge` module; it touches no skills. Leave it
  alone (owner may cancel it separately).

### Acceptance criteria

- [ ] `coga launch bootstrap/migrate` (report) and `-- --apply` run in a repo
  that has `coga/skills/`, ticket `skills:` keys and frozen step `skills:`;
  every other command in that repo still fails with the existing errors.
- [ ] **Tickets** — every `ticket.md` under `tasks/` (parked trees and
  recurring run tickets included, task attachments named `ticket.md`
  excluded) and every `recurring/<name>/ticket.md` template:
  - top-level `skills:` is removed; its refs, mapped (table below), are
    appended to `contexts:` after existing entries, de-duplicated, order
    kept; an empty or all-dropped `skills:` just disappears and no empty
    `contexts:` is written;
  - each frozen `workflow.steps[*]` `skills:` or `skill:` becomes the step's
    `contexts:` with the same mapping; a step whose refs are all dropped gets
    no `contexts:` key (composition then uses the workflow body's inline
    `## <step>` section).
- [ ] **Ref mapping**: `code/{implement,peer-review,design,review-design,self-qa,address-pr-comments}`
  → `coga/steps/code/<name>`; `direct/body` → `coga/steps/direct/body`;
  `bootstrap/ticket` → `coga/tickets/authoring/interview`. Dropped:
  `code/open-pr`, `coga/blockers/remind`, `coga/skill-management`. Any other
  ref keeps its spelling (it must resolve after the repo-skill move below,
  else it is a conflict naming the ticket and ref).
- [ ] **Local workflows** `coga/workflows/**/*.md` (not `_scripts/`): step
  `skills:`/`skill:` rewritten with the same mapping. For each step name
  that some frozen ticket using that workflow still carries but the local
  definition no longer lists, the job checks the body has a `## <step>`
  section; if missing, it is a conflict (the job does not invent prose).
  Existing inline sections are never removed.
- [ ] **Repo skills** under `coga/skills/<ref>/` (a `SKILL.md` marks a ref;
  nested refs allowed):
  - `_template/` — removed, including an ignored or untracked copy;
  - a ref with `run.py`, or `git/_lib` — moved whole to
    `coga/workflows/_scripts/<ref>/`, `SKILL.md` renamed `README.md`, and
    the literal `script_skill_library` replaced by `script_library` in its
    `.py` files;
  - an old packaged ref (the mapping keys, the dropped refs, and
    `bootstrap/dream/**`, `retro/done-ticket`) whose `SKILL.md` matches a
    known released package version — removed (stale copy);
  - an old packaged ref that does not match — moved to the contexts root at
    the **new** ref as a local override and listed in the report as
    "customized packaged procedure kept as override; diff it against the
    package and delete it to resume upstream". `bootstrap/dream/**` forks
    and `retro/done-ticket` have no context target and are conflicts that
    point at coga/edge-code;
  - any other ref — moved whole to `<contexts root>/<ref>/`.
  - `coga/skills/` itself is removed once empty. Anything left that is not
    covered above (stray files, symlinks) is a conflict.
- [ ] **Agent links**: `.claude/skills/coga`, `.codex/skills/coga` (checkout
  root) and `coga/.agent-skills/` are removed when present; a regular,
  non-link `.claude/skills/coga` directory is a conflict.
- [ ] **AGENTS.md/CLAUDE.md** at the checkout root: each line mentioning
  `coga/skills/` or `.agent-skills` is printed as a note
  (`AGENTS.md:<line>: edit by hand`); the file is never changed.
- [ ] Fixture test: a repo with ticket skills, frozen step skills (including
  `code/open-pr` on a local workflow), a repo-authored skill, a customized
  and a stale packaged skill, a skill-backed script, an ignored `_template`,
  agent links, and a recurring template with `skills:`. After `--apply`,
  `coga validate --json` is clean and `coga launch --prompt-report` (or the
  readiness check it uses) succeeds for each active ticket. A second
  `--apply` prints `Nothing to do.` and changes no bytes.
- [ ] Tests for: report mode writes nothing; a context-ref collision with
  different bytes refuses the whole run; the four refusal messages name
  `bootstrap/migrate`; the config exemption is limited to `bootstrap/migrate`.
- [ ] `bootstrap/migrate/ticket.md` documents the new step; the
  coga/context-layout or coga/edge-code topic that describes the upgrade
  path names the command; a new `docs/release-notes/skills-to-contexts.md`
  (skills/03 shipped none) tells adopters to upgrade, then run it.

### Proposed shape

1. **Generalize the change model** in
   `bootstrap/migrate/ticket.py`. `Change(source, target)` is a move only, and
   the printer hard-codes "would move". Add a `kind` (`move`, `write`,
   `delete`) plus `content: bytes | None` for writes, and one `describe()`
   used by both modes. Keep `tickets-to-directories` behavior and output
   unchanged (`tests/test_migrate.py` must still pass).
2. **Add steps after `tickets-to-directories`**, each `plan(cfg) -> Plan`:
   `skills-repo-tree` (moves/deletes under `coga/skills/` and agent links),
   `skills-ticket-refs` (tickets and recurring templates),
   `skills-workflows` (local workflow files and retired-section check),
   `skills-agents-notes` (notes only). Order matters: the ticket step's
   "unknown ref must resolve" check reads the post-move tree, so plan it
   against the set of refs the tree step will create plus existing contexts.
   All plans complete before any apply, as today.
3. **Ticket rewriting** uses `coga.ticket.Ticket.parse` / `render` like
   `bootstrap/migrate-removed-statuses` (`migrate_ticket()`), which tolerates
   rejected keys at parse time; rendering normalization is accepted. Recurring
   templates are parsed the same way (they are ticket-shaped files).
   Workflow files: the loader in `src/coga/workflow.py` splits frontmatter
   inline and its `_parse_step()` raises on `skills:`, so the step splits the
   `---` block itself, edits the parsed mapping, re-dumps it with
   `yaml.safe_dump(..., sort_keys=False)` and keeps the body bytes unchanged.
   Frontmatter comments in a rewritten workflow are lost; note that in the
   report line for that file.
4. **Stale-copy detection**: a frozen `KNOWN_PACKAGED_DIGESTS` mapping in
   the script, old ref → set of sha256 of every `SKILL.md` content the
   package shipped at `bootstrap/skills/<ref>/SKILL.md` (and the older
   materialized `skills/<ref>` templates), generated once by the implementer
   from `git log` of those paths and committed with a comment naming the
   command used. Line endings normalized to `\n` before hashing.
5. **Config exemption**: `load_config(..., allow_legacy_skills: bool = False)`
   in `src/coga/config.py`; thread it through the launch path for a resolved
   `BootstrapRef` named `bootstrap/migrate` (constant beside
   `tasks.MIGRATE_COMMAND`). `paths.resolve_script_library()` also calls
   `load_config` when `coga/skills` exists; it is not on the migrate path and
   keeps refusing.
6. **Messages**: append `MIGRATE_COMMAND` to the errors in
   `config.load_config()`, `compose._layer_selection()`,
   `workflow.step_attachment_error()`, `validate` `removed-ticket-field`
   (only when `skills` is among the rejected keys), and the recurring
   template rejection in `recurring.py` (same condition).
7. Docs and release note last.

### Out of scope

- Auto-running this migration (simplify/13 bridge or simplify/12 mechanism).
- Rewriting AGENTS.md/CLAUDE.md prose or `.gitignore` managed-block leftovers
  (reported or harmless).
- Ticket branches: a `coga/*` branch cut before migration keeps its old
  ticket copy; the base copy is migrated, as `tickets-to-directories` does.
- Reconciling Dream period bodies or Dream worker forks (conflict, manual per
  coga/edge-code).
- Migrating any specific repo; the hand migration already did the known set.
- Cancelling `migrate-in-flight-branch-tickets-after-step-script`.

### Series (owner decisions, 2026-12-03)

Coga stops managing skills. A composed skill is already identical to a
composed context (`compose.py` `_skill_layers` vs the context loop: whole
`SKILL.md` inline, only the layer title differs), and linked files are read
on demand because links never load content: that is the progressive
disclosure we want. Nothing in Coga needs a native agent skill. No installed
third-party skill in this repo (`google-agents-cli-*` x7, `clarity`,
`anthropic/skill-creator`, `competition-testing/hands-on-trial`) is attached
by any ticket or workflow. No recurring skill-update job replaces the
current one.

1. `skills/01-remove-the-skill-manager-and-the-skill-update-job`
2. `skills/02-delete-dead-and-google-bundled-skills-and-move-cog`
3. `skills/03-fold-skills-into-contexts-so-coga-composes-only-do`
4. `skills/04-migrate-existing-repos-and-frozen-tickets-off-skil`
   (03 merged first; repos were migrated by hand on 2026-12-11, and 04
   now ships the repeatable job).

## Context

### Codebase facts (verified 2026-12-11 on `main` after #1352)

- `src/coga/resources/templates/coga/bootstrap/migrate/ticket.py`: `STEPS`
  holds `Step(name, plan, apply)`; `migrate()` loads config with
  `load_config(Path(os.environ["COGA_COGA_OS_ROOT"]), require_user=False)`,
  plans every step, refuses on any conflict, then applies. `Change` is a
  move (`source`, `target`). Tests: `tests/test_migrate.py`. Package
  resources are listed in `tests/required_package_resources.txt`.
- Refusal sites that must name the job: `config.load_config()` (the
  `skills_dir` check: "Unsupported directory …"), `compose._layer_selection()`
  (ticket `skills:`), `workflow.step_attachment_error()` (step
  `skill:`/`skills:`, used by both `_parse_step()` and composition),
  `validate` `removed-ticket-field` (driven by `ticket.REJECTED_TICKET_KEYS`,
  which includes `skills`), and the recurring template check in
  `recurring.py` that intersects frontmatter with `REJECTED_TICKET_KEYS`.
- `paths.resolve_script_library()` calls `load_config()` when
  `coga/skills` exists, so standalone step scripts also refuse.
- Launch loads config before dispatching a bootstrap script: the eager
  `load_config(require_user=False)` in `cli.py` (main entry), the
  `--read-only` branch of `launch.launch()`, and the `Launch` object's setup.
  The exemption must cover each path the migrate target passes through.
- `tasks.MIGRATE_COMMAND` = `coga launch bootstrap/migrate -- --apply`,
  already used by `tasks.py` and `create.py` messages.
- `Ticket.parse()` does no key validation; `Ticket.render()` sends
  non-canonical keys to the extensions block, so `skills` must be deleted
  from the mapping, not left empty. `bootstrap/migrate-removed-statuses`
  `migrate_ticket()` is the parse/edit/render/`atomic_write_bytes` precedent.
- Packaged workflows still carry inline `## open-pr` (code workflows) and
  `## remind` (`blocker-reminders/run.md`) sections, so dropped step refs on
  tickets frozen from packaged workflows already compose. Only local
  workflows need the retired-section check.
- Old packaged procedure locations, for the digest table: before #1352,
  `src/coga/resources/templates/coga/bootstrap/skills/<ref>/SKILL.md`; #1352's
  diff (`git diff 337fd3b72^1 337fd3b72 --name-status`) maps each to its new
  home. Script skills (`code/merge-pr`, `git/*`, `git/_lib`) moved to
  `bootstrap/workflows/_scripts/<ref>/`; Dream ones to `recurring/dream/`.
- The removed agent-link code was `src/coga/agent_skills.py`
  (`refresh_agent_skill_view()`, view dir `coga/.agent-skills`, links under
  `.claude/skills/coga` and `.codex/skills/coga`); read it at `337fd3b72^1`.
- Seeded example of a stale packaged copy: #1352 deleted
  `tests/fixtures/seeded-repo/coga/skills/direct/body/SKILL.md` and moved
  `skills/infra/testing-conventions` to `contexts/` at the same ref.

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

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dev

branch: coga/skills-04-migrate-existing-repos-and-frozen-tick
base: main
remote: origin

## Open Questions

For the owner in `review-design`. Each has a recommendation in the spec.

1. **Home.** Spec adds steps to `bootstrap/migrate` (durable runner, already
   named by core errors). Alternative: a separate `bootstrap/migrate-skills`
   ticket that simplify/9-style cleanup can delete later. Tradeoff: the
   separate ticket is easier to delete; the step is one command for adopters
   and no new ticket.
2. **Config exemption.** Spec adds `load_config(allow_legacy_skills=True)`
   only for the `bootstrap/migrate` target. Alternative: move the
   `coga/skills/` refusal out of `load_config` into composition, validate,
   create and script resolution. Tradeoff: the exemption is a named special
   case in core; moving the check touches more call sites and risks a path
   that forgets to refuse.
3. **Stale vs customized packaged copies.** Spec uses a committed table of
   sha256 digests of every released packaged `SKILL.md`. Alternative: treat
   every copy at an old packaged ref as customized (kept as override,
   reported) and let the human delete. Tradeoff: digests are exact but need a
   one-time history scan; the simple rule may leave silent stale overrides.
4. **Third-party bundles.** Spec moves every non-packaged repo skill to the
   contexts root (nothing deleted except `_template` and verified stale
   copies), reporting moved refs no ticket or workflow attaches. The seed
   says third-party and Google bundles are removed, but no manifest
   identifies them in an arbitrary repo. Alternative: delete a fixed name
   list (`google-agents-cli-*`, `anthropic/skill-creator`, `clarity`,
   `competition-testing/hands-on-trial`). Confirm which.

## Evaluator review

The packaged migration runner and the owner gate fit this change. The design needs revisions before implementation.

### Must resolve before implementation

1. **Protect complete directories and valid context layouts.** Equal `SKILL.md` bytes do not establish that a directory can be deleted. Two copies can have different attachments, and two scripts can have the same README and different `run.py`. At `337fd3b72^1`, the shipped Dream `tasks/validate-drift/` contains both files. Require whole-tree equality against a known stock tree or the converted destination before discarding a copy. Preserve or conflict on extra files and on symlinked ancestors. Also exempt the live contexts tree from cleanup when `cfg.contexts_root == cfg.repo_root / "skills"`. This layout is explicitly supported by `config.load_config` and `tests/test_config.py::test_explicit_contexts_root_can_be_named_skills`. Test that its existing context survives apply.
2. **Specify what the outer launch can publish.** I ran the existing ordinary `launch bootstrap/migrate -- --apply` in a disposable clone with a bare remote. It exited 0 and pushed a second commit, `coga: session state`, containing the ticket move. `cli._run_with_session` runs the default exit hook, which publishes tasks and logs while omitting contexts, workflows and recurring definitions. The proposed migration could therefore publish tickets pointing to contexts that exist only locally. Choose a publication contract and test the remote tip and working tree on apply, report and conflict with a pending unrelated ticket. For the promised manual commit, all migration paths must remain available to stage together. The existing footer recommends staging only `tasks/`.
3. **Make ordinary report succeed through teardown.** `launch_script.run_script_phase` reloads config after a successful ordinary child. Report leaves the legacy tree present, so this reload would reject a successful plan. The session-exit hook also reaches `paths.resolve_script_library` via `prepare_launch_hook`. At entry, both `cli.main` and `Launch._prepare_target` load config before a resolved `BootstrapRef` exists. Specify how the exact target is recognized at entry and checked through exit. Exercise ordinary report separately from `--read-only`, and preserve existing help/init recovery behavior and refusal on unrelated launches.
4. **Define classification precedence and ownership.** Historical `bootstrap/dream/tasks/{cleanup-orphan-markers,validate-drift}` each have a `run.py`, yet #1352 moved them beside the Dream job. The generic script rule would install forks where Dream never runs them. Conversely, historical `git/_lib/` contains only Python helpers and has no marker. The dropped refs also lack a mapped destination for a customized copy. Give each case one disposition and test it, including a Dream worker whose only customization is Python. Resolve Open Question 4 in the body so the same third-party directory cannot qualify for both removal and retention. Apply the old init helper's protection for existing non-link entries to both agent paths (`commands/init.py::_link_skills_for_agents` at `337fd3b72^1`).
5. **Plan the first ticket move and its rewrite together.** In `bootstrap/migrate/ticket.py::migrate`, every planner reads the original tree. A legacy `tasks/x.md` with `skills:` is invisible to a scan for `ticket.md`, even though `tickets-to-directories` moves it during the same apply. Carry those planned paths and original bytes into ref and workflow checks. Include a mixed-format fixture where the first apply completes both changes and an unresolved ref prevents even the move.
6. **Cover the old fields where they actually occurred.** #1352 removed `coga/skill-management` from existing **contexts** lists, including `coga/tasks/_v2/add-relay-skill-search-with-candidate-eval/ticket.md`. Its old packaged file was under `bootstrap/contexts/`. Mapping only incoming skills leaves a broken context. Also decide how to handle local `bootstrap/<name>/ticket.md` files. The documented default-interviewer fork copied `bootstrap/ticket/ticket.md` with `skills:` and a `ticket.py` whose `_authoring_ticket` actively recreates that field. Include a repair or an actionable manual conflict for that fork, and document how an existing local `bootstrap/migrate` override receives the new job (`tasks.resolve_bootstrap` selects the whole local directory).
7. **Check the instructions the converted step will use.** `validate._check_workflow_shape` requires nonempty `Workflow.instructions_for(name)` on a live frozen step with neither contexts nor a script. A still-listed local `open-pr` step losing its only skill can have no body; the proposed retired-name check misses it. A retired step retaining a valid context or `run` needs no inline heading. Use the effective post-conversion inputs, preserve pre-existing step contexts, and test both cases plus a bare workflow ref that will freeze on launch. A heading with an empty body cannot satisfy the check.

### Optional recommendation

Enumerate the refusal sites in the test table. The proposal names five sites while acceptance asks for four messages. Use a fixture without a legacy directory for ticket, recurring and step diagnostics so the earlier config refusal cannot satisfy their assertions.

## Retro

status: processed
skill: retro/done-ticket
result: knowledge-pr
title: New release note: convert a repo from skills to contexts
