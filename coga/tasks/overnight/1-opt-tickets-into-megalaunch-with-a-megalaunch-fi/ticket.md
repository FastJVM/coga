---
title: Opt tickets into megalaunch with a megalaunch field
status: canceled
owner: nicktoper
created: 2026-12-10 15:42
contexts:
- coga-dev/principles
- coga/megalaunch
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

Since simplify/5 folded `draft` into `active`, a bare `coga megalaunch` sweep runs every active ticket that has a workflow and a description, so the owner has no way to say "this one is approved to run unattended". The owner wants to prepare tickets during the day and let megalaunch execute only the approved ones overnight.

Add a boolean `megalaunch:` frontmatter field. A bare sweep (and `coga megalaunch <dir>`) only takes tickets with `megalaunch: true`; every other active ticket is ignored silently, like a stub today. Explicit selection (`--pick`) and `coga launch <ref>` ignore the field: the human chose. The field is the owner's verdict, so agents never write it; add a CLI writer (e.g. `coga mark megalaunch <ref>` and a way to turn it off) rather than hand-editing YAML. It persists across steps: once the owner passes an owner gate (review-design), the ticket resumes on the next night without re-approval.

Decisions recorded with the owner (2026-12-10): a field, not a status, because only megalaunch reads it; do not reintroduce `draft`. Open for design: whether the field is a core ticket field known to `coga validate` and the frontmatter writer, or a declared extension, given that megalaunch policy lives in its edge `ticket.py` (see coga-dev/microkernel). Update coga/megalaunch, coga/tickets and coga/lifecycle in the same PR.

### Design decision: core canonical key, edge policy

`megalaunch` becomes a **canonical optional ticket key** (core ticket IO), not a `[ticket.fields]` extension. Its *meaning* stays entirely at the edge: the only reader is `bootstrap/megalaunch/ticket.py`. Core only validates its shape, renders it, and writes it through one CLI head. Reasons:

- Extensions cannot carry it. `config._parse_ticket_fields` / `TicketField` admit strings only, are declared per repo in `coga.toml`, and `validate._check_frontmatter_schema` errors `missing-extension` on every ticket lacking a declared field. A packaged edge policy cannot rely on each adopting repo declaring a field, and this ticket wants a boolean whose absence means "not approved".
- The writer must refuse agent sessions ("agents never write it"). That needs the caller's supervised identity (`COGA_SUPERVISED`), which a command-ticket child loses at launch (`launch_script` pops it). This is the same reason `coga owner` stays a direct head (coga-dev/microkernel, "Lifecycle command placements"). So the writer is a core head, and it joins the existing core `mark` group.
- Being canonical, `megalaunch` is automatically reserved against `[ticket.fields.megalaunch]`, because `config._RESERVED_TICKET_FIELD_NAMES` is `CANONICAL_TICKET_KEYS | REJECTED_TICKET_KEYS`. Without this, a repo extension could shadow it.

### Acceptance criteria

- [ ] `megalaunch` is in `ticket.CANONICAL_TICKET_KEYS` and `validate.OPTIONAL_TASK_KEYS`. `Ticket.render()` writes it above `# --- extensions ---`, and `coga validate` does not report it as `orphan-extension`.
- [ ] `coga validate` errors with kind `bad-shape` when `megalaunch` is present but not a YAML boolean (for example `"true"`, `1` or null). `megalaunch: false` is valid and means the same as absence.
- [ ] `[ticket.fields.megalaunch]` in `coga.toml` stops config load with the existing canonical-collision `ConfigError`.
- [ ] `coga mark megalaunch <ref>` sets `megalaunch: true`. It preserves every other field, the body and the blackboard, and appends one `events.log` line `human:<current_user>` with message `megalaunch approved`. It prints `<id-slug>: megalaunch approved`. It does not post to Slack, run an exit step script or emit a done marker.
- [ ] `coga mark megalaunch <ref> --off` deletes the key and logs and prints `megalaunch approval withdrawn`.
- [ ] Both forms exit 2 with a red message and leave the ticket bytes and log untouched when:
  - `COGA_SUPERVISED` is set, meaning any supervised agent session, not only the ticket's own. The message tells the owner to run it from their own shell.
  - The ticket is `done` or `canceled`.
  - The value would not change (already approved, or `--off` on an unapproved ticket).
  - The prospective ticket fails `assert_task_valid` (validate before writing, like `commands/owner.py`).
- [ ] Bare sweep (`coga megalaunch`) and directory sweep (`coga megalaunch <dir>`) skip unapproved tickets, `active` and `blocked`, with no result row, no budget use and no drain.
- [ ] The dependency drain considers only approved blocked tickets. An unapproved blocked ticket gets no `skipped-unresolved-blocker` row, and the drain never auto-answers or releases its asks.
- [ ] Non-explicit `_launch_chain` rechecks approval at every exact reread, both before the first launch and between chained steps. When approval was withdrawn, it stops with `skipped-human-gate` and detail `megalaunch approval withdrawn`, and that consumes no `--max-tasks` slot when nothing launched. The drain's captured-bytes recheck reports the same instead of `failed`.
- [ ] `--pick` / `--pick <dir>` (explicit selection) and `coga launch <ref>` ignore the field. `launchable_candidates` (the picker list) is unchanged.
- [ ] `coga bump`, `coga block`, `coga unblock` and launch preparation never write or clear the field, so approval survives step changes and owner gates. Cover this with a test.
- [ ] The docs listed under Proposed shape are updated in the same PR, including the upgrade note: after this ships, existing tickets are no longer swept until approved.
- [ ] `python -m pytest` passes and `coga validate --json` is clean on this repo, with receipts per coga-dev/testing.

### Proposed shape

1. **Core schema** (`src/coga/ticket.py`, `src/coga/validate.py`)
   - Add `"megalaunch"` to `CANONICAL_TICKET_KEYS` and `OPTIONAL_TASK_KEYS`. Update the comment above `OPTIONAL_TASK_KEYS` so it says "approval verdict read only by megalaunch's edge ticket.py".
   - In `_check_frontmatter_schema`, add `if "megalaunch" in fm and not isinstance(fm["megalaunch"], bool)`, which emits `Issue(kind="bad-shape", severity="error")` with a message naming `coga mark megalaunch`. YAML 1.1 `yes`/`on` load as bool; accept them, since that is not worth fighting.
   - `_omit_empty_optional` needs no change: `False` stays on disk and is valid.
2. **Writer** (`src/coga/commands/mark.py`)
   - New `@app.command("megalaunch")` with `task` argument and `--off` bool option. Follow `commands/owner.py`'s body: `_load(task)`, terminal refusal via `TERMINAL_STATUSES`, the `COGA_SUPERVISED` refusal (any value, any ticket), unchanged refusal, a prospective `Ticket` copy with key set to `True` or popped, `assert_task_valid(cfg, ref, action="mark megalaunch", ticket_override=prospective)`, `prospective.write(ref.ticket_path)`, then `append_log(cfg, ref.id_slug, f"human:{cfg.current_user}", ...)`.
   - No `preflight_post`, `preflight_exit`, `run_exit_after_transition` or `emit_done_marker`: this is not a transition.
   - Update the module docstring ("Two subcommands … each verb is the literal status value") and the Typer `help=` ("Close a ticket (done / canceled).") to cover the approval verb.
   - Keep the logic inline in the command, or as a small `mark_megalaunch` in `src/coga/mark.py` only if a second caller appears. It has one consumer today, so inline is preferred.
3. **Edge policy** (`src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py`)
   - Add `_approved(ticket: Ticket) -> bool: return ticket.frontmatter.get("megalaunch") is True`.
   - `_run_sweep`: right after the `_owner_in_scope` check, `if not _approved(ticket): continue`. Update its docstring.
   - `_drain_satisfied_blockers`: at the first `_owner_in_scope(...) or ticket.status != "blocked"` check, also `continue` silently when not approved. At the post-capture recheck, a lost approval yields `_result(ref, "skipped-human-gate", "megalaunch approval withdrawn", ...)` rather than the `failed` "ticket changed" row.
   - `_launch_chain`: beside `if not explicit and not _owner_in_scope(...)`, add `if not explicit and not _approved(ticket)`, which returns `skipped-human-gate` / `megalaunch approval withdrawn`. Check that drain launches reach `_launch_chain` with `explicit=False`, so they inherit the recheck.
   - Update the module docstring and the `run_megalaunch` docstring.
4. **Tests**
   - `tests/test_validate.py`: bool accepted, non-bool `bad-shape`, no `orphan-extension`.
   - `tests/test_ticket.py`: render placement relative to the extensions marker.
   - A config test (wherever `[ticket.fields.created]` collision is tested): `[ticket.fields.megalaunch]` refused.
   - `tests/test_mark.py`: on/off, audit line, each refusal (supervised env via `monkeypatch.setenv("COGA_SUPERVISED","1")`, terminal, unchanged), no write on refusal.
   - `tests/test_megalaunch.py`: existing sweep/drain fixtures gain `megalaunch: true`. New cases: unapproved active/blocked skipped silently in bare and dir sweep; `--pick` launches an unapproved ticket; drain ignores an unapproved blocked dependent; withdrawn approval between chained steps gives `skipped-human-gate` and no budget used.
   - Persistence: `bump` across an owner gate keeps `megalaunch: true`.
   - Update `tests/fixtures/seeded-repo/` tickets that the megalaunch smoke path sweeps.
5. **Docs (same PR)**
   - `src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md`: a new short "### Approval" section (field, writer, persistence, agents never write it, upgrade note). In "Bare sweep", add unapproved to the silent-ignore list. In "Explicit selection", `--pick` ignores the field. In "Dependency drain", only approved tickets. Directory sweep follows the bare sweep rules.
   - `.../contexts/coga/tickets/SKILL.md`: add a "Frontmatter validation" bullet for `megalaunch` (boolean, absence = false, `bad-shape`, canonical so `[ticket.fields.megalaunch]` collides). In "Who writes what", name it as owner-only via `coga mark megalaunch`.
   - `.../contexts/coga/lifecycle/SKILL.md`: under "Launch readiness", say approval is not readiness. `coga launch` ignores it, nothing in the lifecycle clears it, and it survives step changes and owner gates. Link to coga/megalaunch#approval.
   - `.../contexts/coga/cli/SKILL.md`: the `mark` row also points to coga/megalaunch for `mark megalaunch`.
   - `src/coga/resources/ticket.md` (the "Ticket guide" comment): add an example line `megalaunch: true   # Owner's approval for unattended megalaunch sweeps; set with coga mark megalaunch, never by hand or by agents.`
   - `docs/contexts/coga-dev/microkernel/SKILL.md` "Lifecycle command placements": one sentence saying `mark megalaunch` stays direct for the supervised-identity refusal, like `owner`.

### Out of scope

- Reintroducing `draft` or any new status. Approval is orthogonal to status.
- Showing approval in `coga status` / `coga show` or the picker, and a summary count of unapproved tickets. Possible follow-ups; see Open Questions.
- A `coga create --megalaunch` flag, or letting `coga ticket` authoring set the field.
- Auto-clearing approval on completion, cancellation, or after N nights.
- Making the supervised-session refusal a security boundary. An agent can still hand-edit YAML; the base prompt's frontmatter allowlist already forbids that, and validate cannot tell who wrote a value.
- Publishing the approval to the base. Like `coga owner`, the writer changes the local checkout. Sync and session publish behave as today.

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
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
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

The recurring runner writes delegate on recurring run tickets. It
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

## Open Questions

1. **Writer spelling.** `coga mark megalaunch <ref>` / `--off` follows the ticket's suggestion but breaks `mark`'s "each verb is the literal status value" convention. Alternatives: `coga approve <ref>` / `coga approve --revoke <ref>` as a new top-level head, or `coga megalaunch --approve <ref>` (that is an alias into an edge script, which loses the supervised-identity refusal). Spec assumes `mark megalaunch`.
2. **Assist sessions.** The spec refuses whenever `COGA_SUPERVISED` is set, which includes an owner-step assist agent (e.g. during `review-design`) that the owner asks to "approve this for tonight". Should an assist session on that ticket's owner step be allowed, since the owner is present and asked? Spec assumes no: the owner runs it from their own shell, which keeps "agents never write it" literal.
3. **Unapproved blocked tickets.** The spec drops them from the sweep and drain entirely, with no `skipped-unresolved-blocker` row and no auto-answer, treating approval as a scope filter like `owner`. The alternative keeps their row for visibility, or still auto-resolves finished-dependency asks without launching.
4. **Fail-loud on upgrade.** The day this ships, every overnight sweep runs nothing until tickets are approved. Should the summary print a one-line count, e.g. `3 active ticket(s) in scope not approved for megalaunch`? The ticket asks for "ignored silently"; the spec honours that and only documents the upgrade.

## Evaluator review

Needs owner decisions before implementation. The spec composes correctly and fits the frozen `code/design-then-implement` workflow and attached contexts. One PR is reasonable. The canonical boolean, direct writer and edge filter fit the existing boundaries. `src/coga/validate.py::_check_frontmatter_schema` requires declared extensions to be present and strings, and `src/coga/launch_script.py::run_script_phase` strips `COGA_SUPERVISED`.

### Must fix

1. **Close two paths that can still launch after withdrawal.** In `src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py::_launch_chain`, the proposed owner-adjacent check runs only at loop entry. After `run_enter_before_step`, a fresh ticket goes straight to preparation. After `run_script_phase`, a same-step `phase.ticket` can go straight to the agent. Require non-explicit checks on both fresh views before starting more work. Test withdrawal during enter (no script or agent) and during a script that leaves its step open (no agent). Preserve `stops_run=True` when enter ran without a handoff, per coga/megalaunch “Sessions”. Keep explicit picks exempt.
2. **Define who may approve or withdraw.** “Owner-only” conflicts with a writer that accepts any unsupervised human. `src/coga/commands/owner.py::owner` checks session identity, never equality with the recorded owner. `tests/test_owner.py::test_owner_reassigns_non_terminal_ticket` even uses different humans. As proposed, Marc can approve Zach's ticket for Zach's next sweep. If owner-only is literal, require `cfg.current_user == ticket.owner` for both forms and test refusal without writes. Otherwise document and test that any human operator may act. Specify whether reassignment retains the previous owner's approval.
3. **Correct the budget test.** Proposed shape §4 expects no slot consumed between chained steps. Acceptance limits that exemption to cases where nothing launched. Both `_run_sweep` and `_drain_satisfied_blockers` count a skipped result when `result.launched` is true. Preserve `launched=launched` on withdrawal. With two ready tasks and `--max-tasks 1`, withdrawal before the first launch leaves room for task two. Withdrawal after a script or agent ran consumes the slot and prevents task two.

### Recommendations

- Specify the withdrawal guarantee at snapshot boundaries. In the same queue file, `_resolve_partial_dependency_blockers` rereads the blackboard without checking approval and `_release_for_launch` writes a prepared copy that can restore a stale true value. Document the single-writer assumption or require a changed snapshot to abort before either write. Test a withdrawal visible at drain capture with no answers or release.
- Include approval in the `megalaunch()` CLI help for repeatable directory batches. Qualify the upgrade note for local forks. Under coga/edge-code “Local-first resolution”, an older `coga/bootstrap/megalaunch/` still runs its old sweep until updated.
- `tests/test_config.py::test_ticket_fields_reject_reserved_name` already iterates all canonical keys. `tests/test_megalaunch.py::repo` builds a temporary repo, so opt in its sweep cases and keep picks unapproved. I found no seeded-repo sweep requiring edits. Add the promised block/unblock and launch-preparation persistence cases alongside the owner-gate bump.

Baseline verification passed 15 existing cases covering reserved keys, cross-owner reassignment, launch budgets and explicit selection. These checks exercise current behavior only.

## Dev

branch: coga/overnight-1-opt-tickets-into-megalaunch-with-a-m
base: main
remote: origin

## Retro

status: processed
skill: retro/done-ticket
result: knowledge-pr
title: New context: megalaunch selection options the owner declined
