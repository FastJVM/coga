---
title: A ticket held by a dead session can be taken over silently from another clone
status: canceled
owner: nicktoper
created: 2026-12-15 15:21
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

**Problem.** The log redesign (simplify/log README, owner decisions 2026-12-04) rests on 'one writer per ticket log: only one checkout holds a ticket at a time', with a prefix check in session publish as a backstop that only detects (no lock, no merge; simplify/log/3 'Out of scope'). Nothing enforces or even surfaces who holds a ticket. When a launch dies without publishing, its clone keeps uncommitted ticket state and an open launch line, while every other clone sees the last published state and can launch, bump and finish the ticket. The rule is broken silently; the breakage surfaces only when the dead clone next tries to publish, possibly days later, as a refusal that blocks both 'git pull' and 'coga sync' and must be reconciled by hand.

**Observed case (magicator2, 2026-12-11 to 12-15), ticket core/0-gate/bring-the-weekly-full-suite-live-on-aws, workflow brief-for-human.**
1. 12-11 15:37, clone A: Codex brief step ends normally, publishes (commit bb545d84a), bumps to step 2 (human-executes).
2. 12-11 15:45, clone A: owner launches step 2 with Codex (operator=nick). The session works at least six hours: creates two GitHub deploy keys (IDs 172950824, 172950827), stores their private keys in Secrets Manager, deploys a CloudFormation stack (created 12-12 05:59 UTC), and writes all this on the blackboard. Then the supervising coga process is killed: no [system] session-end line, no session log under coga/log/, no 'coga: session state' commit. Clone A is left with modified ticket.md and events.log, uncommitted.
3. 12-14 09:18 to 12-15 10:20, clone B (human:nicktoper): ticket authoring, then a Claude launch on the same step 2, which finds the keys and stack already there and records step 2 as 'done by the owner, before this session' (wrong: the dead Codex session did it), runs steps 4-5, bumps, verifies, marks done. Nothing in clone B indicated the ticket had an open launch elsewhere.
4. 12-15, clone A: 'git pull' refuses (local changes to both files). 'coga sync' refuses both: events.log 'the remote log has lines this checkout lacks' (session_publish.conflicts, prefix rule) and ticket.md 'changed on the remote since this checkout's HEAD'. Both refusals are correct per the design.
5. Manual reconciliation: stash, fast-forward, re-append the orphan launch line at the end of events.log (the prefix rule forbids inserting it in order, so the log is now out of chronological order), add a 'Reconciled' note to the blackboard carrying the facts only clone A had (who created the keys, key IDs), coga sync (published as d63de25fc). Stash 'stale codex step-2/3 ticket state (2026-12-11)' kept in clone A.

**Costs.** Facts recorded only in the dead clone were invisible for four days and the ticket closed with a wrong attribution; a second agent redid discovery work; a non-expert owner had to diagnose a two-file refusal; the ticket log lost chronological order.

**What the migration does not change.** simplify/log 3, 5, 6 make per-ticket events.log the only ticket log and remove merge=union; this case already ran on that format. The prefix backstop is working as designed; the gap is upstream of it.

**Questions to settle in design (with the owner).** Where should 'this ticket is held elsewhere' become visible: at launch/bump/mark in another clone (needs published holder state, e.g. the launch line already in events.log once published at launch start, or a holder field), at the next command in the dead clone (see sibling ticket surface-ticket-state-stranded-by-a-killed-launch), or both? Should a launch publish its 'launched' line (and maybe a holder marker) immediately so other clones can see an open session, and what clears a stale one (heartbeat, pid+host, explicit 'coga release', timeout)? Should taking over a ticket with an open session elsewhere be refused, warned, or allowed with an explicit flag that records the takeover? When the dead clone later publishes, should it get a guided recovery (a 'coga sync --reconcile' that rebases its blackboard additions and appends orphan log lines) instead of a raw refusal? Does the answer keep the fail-loud and no-line-merge decisions, or revisit them?

Done when the owner has chosen a design and it is implemented with a test reproducing this case: launch in clone A killed before session-exit, ticket advanced from clone B, then the chosen detection or refusal fires at the chosen point.

### Recommended design (for the owner to confirm in review-design)

A launch **claims** its ticket and **publishes the claim before the agent
starts**. Another launch of the same ticket is **refused** while that claim
is open, unless the human passes **`--take-over`**, which records the
takeover in the ticket log. Nothing clears a claim automatically: no
heartbeat, no timeout, no pid check. The fail-loud and no-line-merge
decisions stay. The prefix backstop in `session_publish.conflicts` is
unchanged; the claim publish uses it at launch start instead of days later.

1. **Claim line.** The `launched …` event that `launch.spawn_agent_session`
   already appends gets a suffix ` [session <coga-session-id> on <host>]`.
   `<coga-session-id>` is `coga.session.session_id(cfg)`, shared by the
   outermost process and every nested `coga` call. `<host>` is
   `socket.gethostname()`.
2. **Open claim.** In a ticket's `events.log`, the latest claim line is
   *open* unless a later event closes it. A close is a usage record (the
   `[system]` JSON line `usage.capture_session` writes in
   `spawn_agent_session`'s `finally`, even on failure) or a takeover line.
   Launch lines without the suffix (legacy) are never claims.
3. **Held check (no writes).** Before a `coga launch` of a task ticket
   writes anything, it reads the local `events.log`. If the open claim's
   session is not this process's session, the launch refuses and names the
   session, host, timestamp and actor. The message also says what to do:
   if that session is dead, its unpublished notes are still in that
   checkout. Publish or copy them, then run `coga launch <slug> --take-over`.
4. **Claim publish.** Right after appending the claim line (and the
   takeover line, if any), and before `before_spawn` and the agent spawn,
   the outermost process runs the `[session] exit` script limited to this
   ticket's directory. If it fails, launch restores `events.log` to its
   exact bytes from before this attempt's appends. Then it refuses with the
   publisher's message, and no agent starts. A clone that is behind the
   remote (it lacks another clone's claim or bumps) therefore refuses at
   launch with the existing prefix or `HEAD` rule, and its log is unchanged.
5. **Takeover.** `coga launch <slug> --take-over` appends
   `[human:<user>] took over from session <id> on <host> (claimed <stamp>)`
   just before its own claim line. Both lines are published together by the
   claim publish. `--take-over` with no open claim held by another session
   refuses ("nothing to take over").
6. **Megalaunch.** A held queue item becomes a `failed` row with the held
   message, and the queue continues. Megalaunch never takes over.

How the observed case plays out: clone A's 15:45 claim reaches the remote
before Codex starts. On 12-14, clone B's `coga launch` refuses and names
A's session and host, so the owner looks in clone A first. Only an explicit
`--take-over` lets B continue, and the log records that B took over from A.
If B had not pulled, its claim publish would have refused on the prefix
rule, with nothing left dirty. When clone A launches again, it refuses as
held by its own dead session. With `--take-over`, its claim publish
refuses because the remote moved. Either way the refusal comes before an
agent spawns, and A's log is unchanged.

### Acceptance criteria

- [ ] An agent launch of a task ticket appends its existing launch message
      plus ` [session <id> on <host>]`. Both writers do this: `coga launch`
      (`launch._launch_log_message`) and megalaunch
      (`bootstrap/megalaunch/ticket.py`, `log_message="launched by megalaunch …"`).
- [ ] That claim line, with this ticket's other pending state, is on
      `<remote>/<base>` before the agent process starts. Verify by reading
      the remote from inside a fake agent.
- [ ] If the claim publish fails (refusal, Git failure, or unreachable
      remote), the launch exits non-zero before spawning. The publisher's
      message is shown, and the ticket's `events.log` is byte-identical to
      what it was before the launch.
- [ ] A launch whose ticket has an open claim from another session refuses
      before any write (`git status` unchanged). The message names the
      session id, host, claim timestamp and actor, and gives the
      `--take-over` remedy.
- [ ] Nested commands in the holding session (the agent's `coga bump`,
      `coga mark`, `coga block`) and the supervisor's later chain steps are
      not refused.
- [ ] `--take-over` appends one takeover line naming the replaced claim and
      then claims normally. With no foreign open claim it refuses.
- [ ] Legacy `launched …` lines without the suffix never count as claims.
- [ ] A held megalaunch item is a `failed` row with the held message, and
      the queue moves to the next item.
- [ ] No claim publish runs for `--prompt-report`/read-only launches,
      bootstrap targets, recurring launches (`recurring_authorized`), nested
      processes (`COGA_SESSION_NESTED=1`), or when `[session] exit = ""`.
      The held check still runs on the local log in the last two cases.
- [ ] **Reproduction test** (two clones of one bare remote):
      1. Clone A launches with a fake agent. The test SIGKILLs the
         supervising `coga` after the agent starts and writes a blackboard
         line. No usage line, and no session-exit run.
      2. Clone B pulls. `coga launch` refuses, names A's session and host,
         and leaves B clean.
      3. B runs `coga launch --take-over`; the takeover and B's claim are
         on the remote, and B bumps.
      4. Clone A runs `coga launch` and is refused as held. With
         `--take-over` it is refused by the claim publish, and A's
         `events.log` bytes are unchanged.
- [ ] Variant: clone B does **not** pull. Its launch is refused by the claim
      publish (the prefix rule), its `events.log` is unchanged, and no
      agent spawns.
- [ ] Docs updated in the same PR: `coga/launch`, `coga/git`,
      `coga/configuration`, `coga/cli`, `coga/megalaunch` (see Proposed
      shape). The full Linux suite passes per `coga-dev/testing`.

### Proposed shape

Order of work: claim parsing → held check and `--take-over` → claim
publish with rollback → megalaunch → tests → docs.

1. **New shared module `src/coga/launch_claim.py`.** It has two consumers,
   `launch.py` and the megalaunch edge `ticket.py`, so it qualifies as core
   under the microkernel rule. It does no Git work.
   - `@dataclass(frozen=True) class Claim: session: str; host: str;
     stamp: datetime; actor: str`.
   - `claim_suffix(cfg) -> str` returns ` [session <id> on <host>]`.
   - `open_claim(raw: bytes) -> Claim | None` folds `logfile.parse_events`.
     A message matching `^launched\b.* \[session (\S+) on ([^\]]+)\]$` sets
     the claim. A `[system]` message that `usage.UsageRecord.from_json`
     accepts, or a takeover message, clears it.
   - `held_elsewhere(cfg, ref) -> Claim | None` is the open claim of the
     ticket's `events.log` (`logfile.ticket_dir_for_ref`) when its session
     differs from `coga.session.session_id(cfg)`.
   - `held_message(slug, claim) -> str` and
     `takeover_message(claim) -> str`.
2. **`launch.py`.**
   - `commands/launch.py` `launch()` gets `take_over: bool = typer.Option(False,
     "--take-over", …)`. Thread it through `launch()` → `_launch` →
     `_LaunchRun.__init__`.
   - In `_LaunchRun._prepare_target`, for a non-recurring `TaskRef` and not
     `prompt_report`/read-only: call `held_elsewhere`. Do this after the
     target resolves, before `_run_initial_script`,
     `_commit_launch_preparation` or `enter`. If the ticket is held and
     `take_over` is off, `_bail(held_message(...))`. If it is held and
     `take_over` is on, store `self.taken_over = claim`. If it is not held
     and `take_over` is on, `_bail("… nothing to take over")`.
   - `spawn_agent_session` gets `claim: bool = False` and
     `taken_over: Claim | None = None`. When `record_launch and claim`:
     - snapshot the `events.log` bytes (or absence);
     - append the takeover line if `taken_over`, then
       `log_message + claim_suffix(cfg)`;
     - call `coga.session.publish_claim(cfg, ref)`. If it returns non-zero,
       restore the snapshot (write the prior bytes with `coga.atomicio`, or
       unlink if the log was absent) and raise a launch error that
       `_LaunchRun` reports and exits on. This happens before
       `before_spawn`/`spawn_started`, so no usage record is written.
   - `_supervise_steps` passes `claim=` for non-recurring, non-bootstrap
     task launches, and passes `taken_over=self.taken_over` on the first step
     only.
3. **`src/coga/session.py`.** Add `publish_claim(cfg, ref) -> int`. It
   returns 0 without running anything when `cfg.session_exit` is empty or
   `NESTED_ENV == "1"`, which is the gate megalaunch's `_publish_session`
   already uses. Otherwise it returns `run_session_exit(cfg, ["--ticket",
   <ticket dir relative to the Coga root>])`. The kernel stays Git-free:
   it only runs the step script.
4. **`git/session-exit` edge script.**
   - `run.py` accepts `--ticket <rel>`, which is exclusive with `--leave`.
   - `session_publish.publish_session(coga_root, *, leaving=False,
     only: str | None = None)` filters `state_candidates` to paths under
     `<tasks_rel>/<only>/`. When `only` is set, it skips the switch-hint note,
     because the launch stays on its ticket branch by design.
   - `conflicts`, the lock, push retry and catch-up are unchanged.
5. **Megalaunch `bootstrap/megalaunch/ticket.py` `_launch_chain`.** Before
   `_write_preparation`/`run_script_phase`, if `launch_claim.held_elsewhere`
   returns a claim, return `_result(ref, "failed", held_message(...),
   launch_agent, launched=False, stops_run=False)`. Pass `claim=True` to its
   `spawn_agent_session` call. Treat a claim-publish failure like the
   existing `AgentPreparationError` path: a `failed` row.
6. **Tests.**
   - `tests/test_launch_claim.py` covers the parsing units, the
     reproduction test and the not-pulled variant. Reuse the bare-remote
     helpers in `tests/test_session_exit.py` (`sx` fixture, `_clone`,
     `_coga`, `_remote_show`), moving them to a shared helper if they are
     imported twice.
   - A fake agent (a script on `PATH`, as in `tests/test_launch.py`) writes
     a marker. The test kills the `coga launch` process group with SIGKILL.
   - Add megalaunch held-row coverage to `tests/test_megalaunch.py` and a
     `--ticket` filter case to `tests/test_session_exit.py`.
   - Existing assertions use `"launched (operator=…)" in log`, so they stay
     valid with the suffix.
7. **Docs (package copies under
   `src/coga/resources/templates/coga/bootstrap/contexts/coga/`).**
   - `launch/SKILL.md`: a new "Launch claims" section, plus the claim
     publish's place in "Agent preflight order".
   - `git/SKILL.md` "Session publish": the claim publish at launch start
     and `--ticket`.
   - `configuration/SKILL.md` `[session] exit`: a custom script receives
     `--ticket <path>`.
   - `cli/SKILL.md`: `--take-over`.
   - `megalaunch/SKILL.md`: the held row.

### Out of scope

- A guided recovery for the dead clone (`coga sync --reconcile`), and any
  merge of blackboards or log lines. The no-line-merge decision stands. The
  dead clone still reconciles by hand, but it learns of the conflict at its
  next launch, before an agent starts.
- Automatic stale-claim clearing: heartbeat, timeout, or pid/host liveness.
- Refusing `coga bump`/`mark`/`block` from another session. Only launches
  are checked; see Open Questions.
- Claims for `ticket.py` script phases (`launched as a script`), bootstrap
  targets and recurring runs.
- A general start-up scan for stranded state in the dead clone (the
  canceled sibling `surface-ticket-state-stranded-by-a-killed-launch`). Here
  the dead clone is caught only when it launches that ticket again.
- Showing the holder in `coga status`/`coga show`.

## Context

### Codebase facts (verified 2026-12-19)

- **Publication today.** Session state publishes only when the outermost
  process exits: `cli._run_with_session` → `session.run_session_exit` → the
  `[session] exit` script (default `git/session-exit`, i.e.
  `bootstrap/workflows/_scripts/git/session-exit/run.py` →
  `session_publish.publish_session`).
  - Step exits of branch workflows also publish the ticket
    (`git/ticket-exit` → `ticket_git.publish_ticket`).
  - A SIGKILLed launch runs neither, which is why its `launched` line and
    blackboard stayed local in clone A. `brief-for-human` has no
    `enter`/`exit`, so in the observed case nothing published until session
    end.
- **The prefix backstop.** `session_publish.conflicts` refuses a log whose
  remote bytes are not a prefix of the local bytes, and any other path
  whose remote entry is no longer `HEAD`'s. Refusal leaves local files
  untouched (`_push_pending` raises `PublishRefused` before pushing). The
  claim publish relies on this unchanged.
- **One spawn point for both launch writers.**
  - `launch.spawn_agent_session` appends the launch line
    (`if record_launch: append_log(cfg, ref.id_slug, actor, log_message)`)
    just before `before_spawn` and `run_with_done_marker`.
  - Its `finally` calls `usage.capture_session` whenever `spawn_started`.
    That always appends the `[system]` usage JSON record through
    `usage.append_record` (best-effort, but unconditional).
  - `_LaunchRun._supervise_steps` builds `log_message` with
    `_launch_log_message`. Megalaunch's `_launch_chain` passes
    `log_message="launched by megalaunch (agent: …)"` and `actor="megalaunch"`.
- **A mid-session publish already exists.** Megalaunch's `_publish_session`
  calls `run_session_exit(cfg)` after each queue item, gated on
  `os.environ.get(NESTED_ENV) != "1"`. `run_session_exit(cfg, args)`
  already forwards args to the script.
- **Session identity.**
  - `session.begin_session` exports `COGA_SESSION_ID` in the outermost
    process, and nested `coga` calls inherit it.
  - `session.session_id(cfg)` returns it.
  - The agent's own `coga bump` therefore shares the supervisor's session
    id, which is what exempts it from the held check.
- **Log parsing.** `logfile.parse_events(raw)` yields `LogEvent` with
  `actor` and decoded `message`. `usage.UsageRecord.from_json` is the usage
  predicate `usage.load_records` uses. `logfile.ticket_dir_for_ref` locates
  the ticket directory.
- **Launch admission order.** `_LaunchRun._prepare_target` resolves the
  target. Script phases (`_run_initial_script`), preparation writes
  (`_commit_launch_preparation`) and `enter` (`_enter_agent_step`) all come
  later, so a held check placed after target resolution precedes every
  write.
- **The kernel stays Git-free** (`coga.session` docstring, `coga/git`
  "Session publish"). All Git work stays in the edge script, so the claim
  publish goes through `run_session_exit` rather than new core Git code.

<!-- Ticket guide — keep this comment when filling in or updating the ticket.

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
    contexts:                              # Optional knowledge to include in every launch; attach only what is needed.
      - service/retries
    workflow: code/with-review             # Bare reference or null; launch freezes it into the mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts and secrets lists. Each secrets entry has exactly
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
          contexts:                        # Optional procedure contexts for this step; else its inline section.
            - coga/steps/code/implement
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

Each has a recommendation, which the spec above assumes. The owner decides in
review-design.

1. **Where "held elsewhere" fires.** Recommended: only at launch (including
   megalaunch), because the cost in the observed case came from a second
   agent starting. Alternative: also refuse `coga bump`/`mark`/`block` from
   another session. That needs `--take-over` on three more commands, and
   blocks an owner bumping from a second terminal while an agent REPL is
   still up.
2. **Clearing a stale claim.** Recommended: only explicit `--take-over`; no
   heartbeat, timeout or pid check, to stay fail-loud and simple.
   Alternative: same-host pid liveness auto-clears. That is cheap, but it is
   rare-case detection code that `coga/context.md` asks us not to add.
3. **Takeover policy.** Recommended: refuse unless `--take-over`, and log
   the takeover. Alternative: warn and proceed. That keeps the silent
   breakage this ticket is about.
4. **Claim publish scope.** Recommended: this ticket only, through a new
   `--ticket <path>` argument to the `[session] exit` script. That is a
   contract change for custom exit scripts. Alternative: publish all pending
   session state, with no contract change, but an unrelated stale ticket
   would then refuse every launch in the checkout.
5. **Unreachable remote at launch.** Recommended: the claim publish fails
   and the launch refuses (fail loud), so launches need the network.
   Alternative: an explicit `--offline` flag that launches unclaimed. With
   no remote configured, or no commit yet, the script already exits 0 with a
   note, and the launch proceeds unclaimed.
6. **Host name in a tracked log.** Recommended: include `socket.gethostname()`
   so the human can tell which clone holds the ticket. Alternative: session
   id only. That is more private, but the human cannot tell which clone it
   is.
7. **Guided recovery for the dead clone** (`coga sync --reconcile`).
   Recommended: not here. Keep no-line-merge, and file a separate ticket if
   wanted, since this design already surfaces the conflict before an agent
   runs.

## Evaluator review

**Needs revision before implementation.** The body sections compose correctly,
the frozen workflow fits, and the shared check plus Git edge script make one
coherent PR. The existing prefix check can reject a second clone's competing
append if the claim actually reaches the same remote log.

### Must resolve, highest impact first

1. **Make publication verifiable.** Proposed shape §3 passes a Coga-root-relative
   `tasks/group/x`, while §4 prepends `tasks_rel` (already `coga/tasks` in
   `git/session-exit/session_publish.py:StatePaths.for_root`). The resulting
   empty selection returns success and silently admits both clones. Specify one
   convention, e.g. `--ticket group/x`, and require the selected log to be
   published on a configured remote. Exclude nested tickets as
   `git/_lib/ticket_git.py:_task_files` does. Test a nested slug, dirty child
   and unrelated ticket from inside the agent. State the local-only exceptions
   in acceptance too. `publish_session` also succeeds outside Git, without a
   commit or without a remote.
2. **Make refusal side effects explicit.** In `src/coga/cli.py:_run_with_session`,
   even a launch bail runs the unrestricted exit script in `finally`. A refused
   relaunch in A can publish its stranded notes and change Git status before
   the owner intervenes. Specify suppression on held and invalid takeover
   refusals (see `src/coga/session.py:suppress_session_exit`) and decide whether
   a failed claim may trigger a second, unfiltered publish. Test with pre-existing
   dirt and assert local status, remote tip and hook calls after CLI exit.
3. **Define the rollback boundary.** The snapshot in `src/coga/launch.py:
   spawn_agent_session` follows `_commit_launch_preparation`, which already
   writes the ticket and an event. `src/coga/launch_script.py:run_script_phase`
   can also log and advance before spawn. Restoring the snapshot cannot promise
   pre-launch bytes for these paths or later chain steps. Prefer preserving
   completed work and undoing only this attempt's takeover and claim. Test
   a bare workflow and a script-to-agent handoff with a rejected push. Decide
   whether a held script-only step may run with `--take-over` when no spawn
   would ever log that takeover.
4. **Cover branch workflows.** `git/ticket-enter/run.py:enter` creates a local
   branch and writes `## Dev`. The proposed publish exposes that record before
   `git/ticket-exit/run.py:exit_` first pushes the branch. Kill A on its first
   step and B's takeover fails in `enter` for a missing branch. Specify the
   manual recovery or supported takeover behavior and test it. Also settle
   which remote/base owns the claim when the recorded base differs from the
   remote default (`session_publish._remote_for` and
   `src/coga/recurring_checkout.py:_expected_base`). Claim and step exit
   must agree or refuse before spawn.
5. **Guard megalaunch before mutation.** In `bootstrap/megalaunch/ticket.py`,
   `_drain_satisfied_blockers` can rewrite the ticket and log via
   `_release_for_launch` before `_launch_chain`. The chain itself runs
   `run_enter_before_step` before `_write_preparation`. Check before release
   and enter. Test a held dependency retry retaining its open ask and a held
   branch ticket followed by a runnable item. Preserve the existing queue stop
   on a publish failure after enter (`stops_run=entered`).

### Recommendations

- Document the open-claim fallback after a successful push but failed spawn.
  `spawn_agent_session` resets `spawn_started` on `FileNotFoundError`, and
  `src/coga/usage.py:capture_session` can fail to append. Test normal closure
  from another clone as well as the kill case.
- Update `tests/test_session_exit.py:test_a_launch_publishes_its_late_usage_line_in_one_session_commit`.
  Its hook double accepts only `cfg` and it asserts one call and one session
  commit. For the SIGKILL test, give B its own user config (`_clone` omits
  ignored files) and bound the fake agent's lifetime. `src/coga/repl_supervisor.py:
  run_with_done_marker` uses `pty.fork()` in a separate session.

Verification against current behavior, 7 passed with
`PYTHONPATH="$PWD/src" .venv/bin/python -m pytest -q tests/test_session_exit.py -k 'failed_command_keeps or late_append_on_an_old_branch or edit_the_remote_also_changed or a_launch_publishes_its_late_usage or no_remote_warns or unborn_branch_warns or megalaunch_notes'`.

## Dev

branch: coga/a-ticket-held-by-a-dead-session-can-be-taken-ove
base: main
remote: origin

## Retro

status: processed
skill: retro/done-ticket
result: knowledge-pr
title: New context: a killed launch leaves ticket state in its checkout
