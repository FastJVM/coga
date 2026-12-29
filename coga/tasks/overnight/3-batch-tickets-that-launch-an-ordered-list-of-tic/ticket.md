---
title: Batch tickets that launch an ordered list of tickets
status: canceled
owner: nicktoper
created: 2026-12-10 15:52
contexts:
- coga-dev/principles
- coga/megalaunch
agent: claude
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
---

## Description

The owner wants to turn an agent's end-of-session recap ("here is what is left, most useful first: 1. coga launch core/0-gate/7-..., 2. ..., 3. ...") into a ticket that, when launched, runs those tickets in that order. Today megalaunch only takes a numbered directory or an unsaved `--pick`, so an ordered selection across directories, with a reason per entry, cannot be kept or replayed.

Add a batch ticket: its body holds an ordered list of ticket refs, from any directory, each with one line saying why it is there. `coga launch <batch>` runs them through megalaunch with explicit-selection rules (stop at owner gates, skip blocked tickets, honour the budget), likely from a sibling `ticket.py` at the edge rather than in core. The batch's blackboard records each entry's outcome (launched, stopped at review, failed); relaunching resumes where it stopped. The batch is done when every entry is terminal or waiting at an owner step. Listing a ticket in a batch counts as owner approval, like overnight/1's `megalaunch: true`, and overnight/2's loop can run batches.

The design must state when to use a batch, the `megalaunch:` field, or a numbered directory, so the three do not overlap. Decide whether a batch is a workflow, a ticket template with `ticket.py`, or a megalaunch argument (for example `coga megalaunch --batch <ref>`). Proposed with the owner on 2026-12-10. Depends on overnight/1 and overnight/2. Update coga/megalaunch in the same PR.

### Design decision: a packaged workflow whose step script drives a megalaunch batch mode

A batch is an **ordinary task ticket whose workflow is the new packaged `megalaunch/batch`**. The workflow has one agent-held step, `run`, with `run: megalaunch/batch`. That names a thin packaged step script, `bootstrap/workflows/_scripts/megalaunch/batch/run.py`. The script delegates the queue work to a new megalaunch mode, `coga megalaunch --batch <ref>`, and then makes the batch's own lifecycle transition. No other agent session ever runs for the batch.

Why this combination and not one of the three alone:

- **Not a ticket template carrying its own `ticket.py`.** Every batch would hold a copy of the code. Under coga/edge-code, each copy is a fork that package upgrades never reach. A workflow `run:` script resolves local-first, then from the package, with one owner.
- **Not only a megalaunch argument.** The batch needs a status, a blackboard that persists between runs, a `coga launch` entry point, and visibility to the overnight/1 sweep and overnight/2 loop. Only a ticket has those.
- **The queue policy stays in megalaunch.** The ordered launch chain, gates, budgets, branch return, session publish and result rows all live in `bootstrap/megalaunch/ticket.py`. Another edge script may not import that file (only stdlib, declared deps, public `coga` modules and bare-name siblings). Megalaunch also needs stdout to be a TTY, so a wrapper cannot capture and parse its summary. The step script can therefore reach the queue only through the CLI. Results come back through the batch's blackboard (written by megalaunch) and an exit code.
- **The transition is made by the step script, not by megalaunch.** The script runs with `COGA_SCRIPT_TASK` naming the batch, so its `coga bump` / `coga block` are credited to `system`. A nested `coga launch bootstrap/megalaunch` clears that marker, and its writes would be credited to the local human (coga/script-tickets, "Completion attribution").

### When to use which (no overlap)

Document this table in coga/megalaunch:

- **`megalaunch: true` (overnight/1):** standing, per-ticket approval. "This ticket may run unattended whenever a sweep reaches it, tonight or any later night." It runs in service order (`created:`). Use it for independent work with no ordering requirement.
- **Numbered directory (`tasks/<dir>/1-…`, `2-…`):** the tickets *are* one plan. The order is part of their identity and they live together. `coga megalaunch <dir>` runs the block, and each ticket still needs `megalaunch: true` under overnight/1.
- **Batch:** a one-off ordered selection across directories, chosen now, with a reason per entry (for example, pasted from a recap). Listing an entry approves it **for runs of that batch only**: the entry's own `megalaunch:` field is neither read nor written. The batch is finished when its entries settle. Do not move tickets into a directory just to order them, and do not use a batch to sequence a directory's own plan. A ticket that is listed in a batch *and* has `megalaunch: true` can also be swept on its own. That is harmless, because each launch rereads live state, but it is not what a batch is for.

### Batch ticket format

A batch has a normal `## Description` (prose: what this batch is for) containing a `### Entries` subsection:

```markdown
### Entries

1. `core/0-gate/7-close-the-gate` — unblocks the release; most useful first
2. `overnight/2-make-megalaunch-loop-until-no-approved-work-is-l` — needed before tonight's run
3. `docs/4-refresh-cli-reference` — small, low risk
```

Parser rules (fail loud: any violation refuses the whole batch with exit 2 before anything launches, naming the line):

- Every non-blank line from `### Entries` to the next heading must match `<n>. <ref> — <reason>`. The ref may be wrapped in backticks. The separator is ` — ` or ` - `. `<n>` is informational: list order is run order.
- `<ref>` is an exact path-qualified task `id_slug` as `coga status` prints it. It is not fuzzy-matched, and no `coga launch` prefix is accepted.
- `<reason>` is non-empty.
- Refused: zero entries, a duplicate ref, an unknown ref, the batch itself, or an entry whose workflow is `megalaunch/batch` (batches do not nest).

### Run semantics (`coga megalaunch --batch <ref>`)

Entries run in list order, one at a time, with these rules:

- **Approval:** the owner filter and the overnight/1 `megalaunch:` field are ignored, as for `--pick`. Listing is approval. Per-ticket owner notifications are unchanged.
- **Settled entries are not launched.** An entry that is `done` or `canceled`, or whose current step is owner-held, gets a row and is skipped. This is what makes a relaunch resume where the last run stopped.
- **Blocked entries are skipped, not resumed.** An entry with status `blocked`, or `active` with open asks, gets `skipped-unresolved-blocker`. This is unlike `--pick`: a batch is unattended, so it never composes the resolve-or-re-block preamble.
- **Stubs** get `skipped-unlaunchable`. There is no authoring prompt.
- **No dependency drain**, as for every explicit selection.
- Every other entry runs through the existing `_launch_until_stop` chain: up to 8 steps, stop at an owner gate, idle and max-session backstops, return to the start branch, and session publish when outermost.
- A failed row does not stop later entries. A row with `stops_run` does, and every later entry is recorded as `not-reached` (stopped run). `--max-tasks N` counts launch attempts as today, and entries past the budget are recorded `not-reached` (budget).
- `--agent` applies to each entry's first launched step, as for `--pick`.
- Refused with exit 2: `--batch` combined with `DIR`, `--pick`, `--owner` or `--all-owners`; a ref that is not a task with workflow `megalaunch/batch`; a batch that is `done`, `canceled` or `blocked` ("unblock it first", matching the script-phase rule for blocked tickets); any entry-list parse error.

After the last entry, megalaunch rereads every entry and classifies it as **settled** (terminal status, or current step owner-held) or **open**. It writes the outcomes to the batch blackboard, replacing any earlier `## Batch outcomes` section. The section body under that heading looks like this:

```markdown
Run: 2026-12-19T03:12:00+00:00 — 2 of 3 settled

- core/0-gate/7-close-the-gate: completed — handed off to nicktoper [settled]
- overnight/2-make-megalaunch-loop-until-no-approved-work-is-l: failed — agent exited with code 1 [open]
- docs/4-refresh-cli-reference: skipped-human-gate — current step hands off to nicktoper [settled]
```

It prints the normal run summary (with a `Batch: <ref>` line in place of `Selection:`) and posts the usual single notification line, labeled `batch <ref>`. Exit codes: **0** every entry is settled, **1** any `failed` row, **2** usage or parse refusal (nothing launched, nothing written), **3** no failure but some entry is still open. The `--batch` mode never changes the batch ticket's own status or step.

### The step script and the batch's lifecycle

`bootstrap/workflows/_scripts/megalaunch/batch/run.py` reads `COGA_TASK_SLUG` and runs `[sys.executable, "-m", "coga.cli", "launch", "bootstrap/megalaunch", "--", "--batch", slug]` with inherited stdio. It goes through `launch bootstrap/megalaunch`, not the `megalaunch` alias, because a repo's `[aliases]` may redefine that alias. It then maps the exit code:

- **0:** `coga bump <slug>`. This is the final step, so the batch becomes `done`, credited to `system`. Exit 0.
- **3:** `coga block --task <slug> --reason "Batch entries are not settled: see ## Batch outcomes. Resolve them, then unblock and relaunch this batch."` Exit 0. The script-phase chaining then returns `blocked` to the caller.
- **Anything else:** exit with that code. The batch stays `active` at `run`, launch reports the failure, and a later `coga launch <batch>` reruns the script.

The script never exits 0 with the step still open, so the agent fallback never runs for a batch.

- `coga launch <batch>`: the outer launch owns the session, so the nested megalaunch skips its per-entry session publish. State is published when the outer launch ends.
- Under an outer `coga megalaunch` sweep or the overnight/2 loop: a batch with `megalaunch: true` is an ordinary candidate and counts as **one** launch attempt of the outer run. A blocked batch is `skipped-unresolved-blocker`. A failed batch is a `failed` row, handled by whatever overnight/2 decides for failures.

### Acceptance criteria

- [ ] `src/coga/resources/templates/coga/bootstrap/workflows/megalaunch/batch.md` exists with one step `run` (`assignee: agent`, `run: megalaunch/batch`), no `enter`/`exit`, and a body explaining the step and pointing to coga/megalaunch#batches. `coga create <ref> --workflow megalaunch/batch` freezes it and `coga validate --json` stays clean.
- [ ] `bootstrap/workflows/_scripts/megalaunch/batch/run.py` (plus a `README.md` like `code/merge-pr`) implements the exit-code mapping above. Tests cover 0 → batch `done` with a `system` bump in `events.log`; 3 → batch `blocked` with the fixed reason; 1 → batch unchanged at step `run`, script exit 1.
- [ ] `coga megalaunch --batch <ref>` runs entries in **list order**, even where service order differs (test entries from two directories whose `created:` order is reversed).
- [ ] Settled entries (done, canceled, owner-held step) are not launched and consume no budget. Blocked or asked entries get `skipped-unresolved-blocker` and are not launched. Stubs get `skipped-unlaunchable`. Owner filter and `megalaunch:` are ignored (test an entry owned by someone else without approval: it launches).
- [ ] Relaunch resumes: after a run where entry 1 reached an owner gate and entry 2 failed, a second run launches only entry 2.
- [ ] A `stops_run` row and a `--max-tasks` cut both record later entries as `not-reached` with the cause, and launch nothing further.
- [ ] `## Batch outcomes` is written in the format above, replaced, not appended, on each run, and lists every entry in list order with `[settled]`/`[open]`.
- [ ] Exit codes 0/1/2/3 as specified. Each exit-2 refusal (flag conflicts, non-batch ref, terminal or blocked batch, each parse rule including self-reference and a nested batch) leaves every ticket and log untouched.
- [ ] Batch mode is unaffected by overnight/1's approval check (`_approved`) at every reread in `_launch_chain`, including between chained steps.
- [ ] A sweep over a batch ticket with `megalaunch: true` launches it through its script phase, and the batch row counts as one attempt (test with a stubbed nested megalaunch or a fake `run:` script).
- [ ] Docs updated in the same PR (see Proposed shape). The new workflow and script paths are listed in `tests/required_package_resources.txt`.
- [ ] `python -m pytest` passes and `coga validate --json` is clean, with receipts per coga-dev/testing. Include one manual TTY receipt of `coga launch <batch>` with two trivial entries: it shows that a stateful script phase (stderr teed) can host the nested interactive megalaunch, and that Ctrl-C returns the checkout to its start branch.

### Proposed shape

1. **Megalaunch batch mode** (`src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.py`)
   - `megalaunch()` CLI: add `--batch REF` (`metavar="REF"`) and refuse it alongside `DIR`, `--pick`, `--owner`, `--all-owners`. Update the `--pick` help text, which today points repeatable batches at a directory, so it names `megalaunch/batch` tickets too.
   - `parse_batch_entries(body: str) -> list[BatchEntry]` with `BatchEntry(ref: str, reason: str, line: int)`. It finds `### Entries` inside `## Description` (use `coga.taskfile.split_body` for the body region) and applies the parser rules. Raise `MegalaunchError` for usage-type failures.
   - `run_megalaunch(..., batch: str | None = None)`: resolve the batch ref against `_tasks_in_service_order(cfg)`, validate it and its entries (status, workflow name, nesting, existence), keep the start-branch capture and return, then call a new `_run_batch(cfg, batch_ref, entry_refs, ...)` in place of `_run_selection` / `_run_sweep`. `MegalaunchRun` gains `batch: str | None`. `render_run_summary` and `_drain_post_text` print `Batch:` / `batch <ref>`.
   - `_run_batch`: iterate entries in list order. Read the ticket, give a terminal row for `done`/`canceled`, then `_candidate_result(..., explicit=False)`, which already yields `skipped-unresolved-blocker` for blocked or asked tickets, `skipped-unlaunchable` for stubs and `skipped-human-gate` for owner steps, and is never owner-filtered there. Otherwise call `_launch_until_stop(..., explicit=True, owner_filter=None)` with a new flag described next. Budget accounting matches `_run_selection`'s phase 3.
   - `_launch_chain` / `_candidate_result`: today `explicit=True` means two things: it bypasses the owner filter (and overnight/1's approval check), and it resumes blocked tickets. Batch needs the first without the second. Split them, for example with a `resume_blocked: bool` keyword defaulting to `explicit`, or a `Literal["sweep", "pick", "batch"]` mode. Batch passes "bypass filters, do not resume blocked". The implementer picks the spelling; the behavior is fixed.
   - `write_batch_outcomes(path, rows, settled, started_at)`: reuse the `update_blackboard` + section-replace pattern of `trim_megalaunch_blackboard_text` with heading `## Batch outcomes`. Settledness comes from a final reread: `ticket.status in TERMINAL_STATUSES`, or `resolve_operator(...)` returning a human or `None`.
   - Exit code 3 in `megalaunch()` when `run.batch` is set, no row failed and some entry is open.
   - Update the module docstring and the `run_megalaunch` docstring.
2. **Workflow and step script** (new, package-owned)
   - `bootstrap/workflows/megalaunch/batch.md` as specified, with `## run` explaining that the step is script-only and the agent never runs.
   - `bootstrap/workflows/_scripts/megalaunch/batch/run.py` (stdlib plus `subprocess`; ~40 lines) and `README.md`.
3. **Tests**
   - `tests/test_megalaunch.py`: batch-mode cases from the acceptance list, reusing the module's temporary-repo fixture and its stubbed agent sessions.
   - A step-script test (beside the existing `_scripts` tests, e.g. where `code/merge-pr` is tested): exit-code mapping, with the nested megalaunch replaced by a fake executable or monkeypatched `subprocess.run`.
   - `tests/test_packaging.py` / `tests/required_package_resources.txt`: new resources required, and `test_shipped_workflow_refs_resolve_without_a_seeded_copy` covers `megalaunch/batch`.
4. **Docs (same PR)**
   - `src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md`: a new `### Batches` section covering the format, run semantics, settledness, outcomes section, exit codes, lifecycle via the step script, and nesting under a sweep or loop. Add the "when to use which" table. Replace "For a repeatable batch, put its tasks in one `tasks/` sub-directory" in "Explicit selection" with a pointer to the table. Mention `--batch` in "Budget, agent, scope, summary".
   - `.../contexts/coga/workflows/SKILL.md`: list `megalaunch/batch` among shipped workflows, next to `direct/body`.
   - `src/coga/resources/templates/coga/bootstrap/megalaunch/ticket.md`: one sentence noting the batch mode.
   - `docs/contexts/coga-dev/packaging/SKILL.md` if it enumerates packaged workflows or scripts.

### Out of scope

- A command that creates a batch from a pasted recap (`coga batch …`). Authors write the `### Entries` list by hand or through `coga ticket`.
- Nested batches, and entries that are bootstrap or recurring targets.
- Passing an outer run's budget (overnight/2's `--max-tasks` across passes or a stop-by deadline) into a nested batch. See Open Questions.
- Automatically resuming a blocked batch through the dependency drain.
- Validating the `### Entries` format in `coga validate`. The format is edge policy, checked at run time.
- Snapshotting or signing the entry list at approval time. See Open Questions.

## Context

- Overnight/1 (`overnight/1-opt-tickets-into-megalaunch-with-a-megalaunch-fi`, at review-design when this was written) adds canonical `megalaunch: bool`, `coga mark megalaunch`, and `_approved()` checks in `_run_sweep`, `_drain_satisfied_blockers` and non-explicit `_launch_chain` rereads. Batch mode must take the explicit path past those checks. Implement after overnight/1 lands and rebase onto its final shape. Its evaluator asked for extra checks after `run_enter_before_step` and after `run_script_phase`. Batch mode must bypass those too.
- Overnight/2 (`overnight/2-make-megalaunch-loop-until-no-approved-work-is-l`) was not yet designed when this was written. This spec needs nothing from it beyond "a batch ticket with `megalaunch: true` is an ordinary sweep candidate". If overnight/2 changes how failed rows are retried across passes, a failed batch follows that rule.
- `bootstrap/megalaunch/ticket.py`, `_run_megalaunch_from()`: explicit selection filters the *service-ordered* queue by `id_slug`, so pick order never sets run order. Batch mode needs its own ordered path rather than a new `selection` value.
- `_run_selection()` is the model for phase-3 budget accounting. It counts an attempt when `result.launched` is true or the outcome is not `skipped-*`, and it breaks on `result.stops_run`.
- `_candidate_result(explicit=…)`: `explicit=True` lets a blocked ticket with asks through (resume preamble). `explicit=False` returns `skipped-unresolved-blocker` for status `blocked` or for `active` with open asks.
- `_launch_until_stop()` wraps `_launch_chain()` in `run_state.launch_tmp_scope`, returns to `_START_BRANCH`, then `_publish_session()`. The latter returns early when `coga.session.NESTED_ENV` is set, which is the case under `coga launch <batch>` because `session.begin_session()` marks non-outermost processes nested.
- `src/coga/launch_script.py`, `run_script_phase()`: a stateful script phase (`stateless=False`) runs `[sys.executable, entry]` via `_run_teeing_stderr`, inheriting stdin and stdout and teeing stderr. It strips `COGA_SUPERVISED` / `COGA_EXPECTED_*` and sets `COGA_SCRIPT_TASK`. Megalaunch's TTY check (`interactive_stdio_has_tty`) looks at stdin and stdout, so it should pass. The manual TTY receipt confirms this.
- Existing step scripts call the CLI as `[sys.executable, "-m", "coga.cli", "bump", slug]` (`_scripts/code/merge-pr/run.py`, `_scripts/git/push-and-open-pr/run.py`).
- `src/coga/aliases.py`: built-in `megalaunch = "launch bootstrap/megalaunch --"`. The step script uses the expansion directly.
- `coga block` accepts an already-blocked ticket (`src/coga/commands/block.py` allows `active` and `blocked`), so repeated unsettled runs add asks rather than failing.
- Step scripts require an agent-held step role (coga/script-tickets, "Classifier"). The batch therefore needs a derivable agent (repo default or `agent:`), even though no agent runs.

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, stale notes, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal stub has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: active                         # CLI state: active, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
    agent: codex                           # Optional configured main agent; launch supplies the default if absent.
    contexts:                              # Optional facts to include in every launch; attach only what is needed.
      - service/retries
    skills:                                # Optional ticket-wide procedures, in addition to workflow step skills.
      - infra/testing-conventions
    workflow: code/with-review             # Bare reference or null; launch freezes it into the mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts, skills, and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow and a non-empty Description must be in place before launch.
Creation with --workflow, or launching with a bare reference, freezes its steps. CLI transitions manage step;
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
default seeds it, and required prevents launch while it is empty. Actual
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

## Open Questions

1. **Approval laundering through the entry list.** Listing counts as approval, but the base prompt lets agents edit ticket bodies, so an agent session could add entries to an approved batch. The spec relies on review: the batch's `megalaunch: true` is owner-set, and body edits show in Git. The alternative is for `coga mark megalaunch` on a batch to record a digest of `### Entries`, with `--batch` refusing a list that changed since approval. That couples overnight/1's core writer to edge batch policy. Accept the review-based stance, or require the digest?
2. **Is a blocked entry settled?** The ticket counts only terminal and owner-step entries as settled, so a blocked entry blocks the batch with a generic ask, and the owner must unblock both the entry and the batch, then relaunch. Alternative: treat a blocked entry as settled for the batch, since the entry already notified its owner. The batch then finishes, and the entry is left to its own lifecycle. The spec follows the ticket's wording.
3. **Budget passthrough from overnight/2.** A nested batch counts as one outer attempt, and its entries run unbounded except for the per-entry 8-step cap and liveness backstops. If overnight/2 adds a whole-run wall-clock or stop-by limit, should it pass into nested batches (for example through an env var that `--batch` reads), or is "one batch = one attempt" acceptable for v1? Depends on overnight/2's design. That design did not exist when this spec was written.
4. **Pasted recaps.** Entry lines must be bare refs. Should the parser also accept a leading `coga launch ` so a recap can be pasted with less editing? The spec says no: one format, fail loud.
5. **Is `coga megalaunch --batch` a user-facing spelling?** It has to exist as a CLI because the step script calls it. It also gives a budgeted partial run (`--max-tasks`) that leaves the batch's status alone. Document it as user-facing (the spec does), or as an internal engine with `coga launch <batch>` as the only documented entry?

## Design notes

- The spec was written against `main` at 5090dac21. Overnight/1's design is on its own branch and not merged. The implement step should rebase onto overnight/1's final `_approved` / `_launch_chain` shape.

## Evaluator review

**Needs revision before implementation.** The requirements compose under Description and Context. The frozen `code/design-then-implement` workflow and attached topics fit. The packaged workflow, thin script and ordered path in `bootstrap/megalaunch/ticket.py` fit one PR. Keep the queue policy there. Overnight/1 is at owner review and overnight/2 is still at design, so neither approval nor loop behavior is available to test on this base.

### Must fix

1. **Preserve a checkout stop across the nested CLI.** In `bootstrap/megalaunch/ticket.py`, `_launch_until_stop` deliberately leaves a stopped checkout for recovery. Exit 1 loses the distinction between that stop and an ordinary failed entry. Outer `_launch_chain` sets `stops_run=entered` on script failure, which is false for the proposed workflow without `enter`. The outer queue can switch branches and launch another ticket. A stop can even be a `completed` row after enter. Define a distinct stop signal or conservatively stop on batch failure. Test a nested failed handoff with another outer ticket queued. Require no further launch or drain until recovery, even if all entries now appear settled. Specify where to record outcomes if the stopped branch lacks the batch or has an older copy. Do not write over stale ticket state.
2. **Define settlement independently of the displayed operator.** `src/coga/bump.py::resolve_operator` returns the owner for every stepless live ticket. A workflow-less stub or a bare agent-first ref beyond the budget would therefore count as settled and could finish the batch without running. Require terminal status or a genuine owner step, using `src/coga/readiness.py::prepared_copy` for bare refs without persisting preparation. Specify precedence for blocked or asked owner steps (recommend open), stubs and unreadable or removed entries. `_launch_chain` permits removal by a script. Test a stub alone, a budget cut before a bare agent step, an owner-first bare ref and a missing final reread. Require failure to take precedence over settlement.
3. **Enforce entry restrictions at dispatch.** Initial validation cannot prevent an earlier entry changing a later one into a batch. In `_launch_chain` the post-enter reread goes straight to preparation, and an unchanged step after `run_script_phase` can fall through to the agent. Require the batch path to recheck nesting, blocked status and open asks on fresh views before more work, while bypassing only owner and approval filters. Test a changed later workflow and an ask added during a script. Define a row for a change after work began, since a no-write exit 2 is then impossible.
4. **Scope the lifecycle and interrupt guarantees to the actual launcher.** `src/coga/commands/common.py::completion_identity` credits a script bump to system. `src/coga/commands/block.py::block` uses the routed operator instead. Accept that attribution or explicitly scope a shared change. `src/coga/launch_script.py::run_script_phase` logs stateful script start and exit even on refusal. Limit the untouched-log criterion to direct batch validation and test the outer audit separately. Require failed bump/block commands to propagate failure so `run_script_chain` cannot fall through to an agent. For Ctrl-C, `_run_teeing_stderr` kills the stateful child on interruption. Only the stateless wait defers interrupts. Test interruption after a real branch switch and verify cleanup finishes before the caller returns, or narrow the guarantee and specify recovery.

### Recommendations

- For Open Questions 1 and 3, explicitly acknowledge that approval covers future edits, including cross-owner additions, and that a single outer attempt can overrun overnight/2's proposed deadline. Reconcile this with its final loop contract before implementation.
- Use `src/coga/taskfile.py::body_sections` and `markdown_lines` after `split_body`. Require one real Entries heading and test a fenced example. Reject conflicting flags before `_resolve_selection` can open the picker.
- Extend `MegalaunchOutcome`, `MegalaunchRun.counts` and `render_run_summary` together. The counter indexes by outcome, so an unregistered `not-reached` raises before reporting. Test both cuts through the CLI. Include literal `--workflow megalaunch/batch` in shipped docs for `tests/test_packaging.py::test_shipped_workflow_refs_resolve_without_a_seeded_copy`.

Baseline at `5090dac21` passed 18 focused cases in `tests/test_megalaunch.py`, `tests/test_launch_script.py` and `tests/test_packaging.py`. Two disposable fixture probes confirmed that a sweep ran both no-enter scripts after the first exited 1, and that raw operator resolution returned human for both a stub and a bare agent-first ref. These checks cover current behavior only.

## Dev

branch: coga/overnight-3-batch-tickets-that-launch-an-ordered
base: main
remote: origin

## Retro

status: processed
skill: retro/done-ticket
result: knowledge-pr
title: New context: megalaunch selection options the owner declined
