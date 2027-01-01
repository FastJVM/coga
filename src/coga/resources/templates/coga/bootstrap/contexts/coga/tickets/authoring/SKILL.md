---
name: coga/tickets/authoring
description: Creating, authoring and showing tickets — `coga create`, the guided `coga ticket` interview, how its authoring agent is chosen, and `coga show`.
---

# Creating, authoring, showing

Part of [coga/tickets](../SKILL.md). Installed `coga <cmd> --help` is the
syntax authority for every flag.

- `coga create "<dir/>Title"` writes a raw `active` ticket (no Slack, no launch). A
  `/` separates an optional group path (created if missing) from the title
  leaf, which is slugified for the ref and kept verbatim as the title. It
  rejects `..`, nesting inside an existing task, and non-slug-like group
  components. A `_`-prefixed segment makes the target parked
  ([discovery](../discovery/SKILL.md)). A workflow is optional at creation; launch
  refuses a ticket without one or with an empty `## Description`
  ([coga/lifecycle](../../lifecycle/SKILL.md#launch-readiness)). A supplied description may not
  contain a `##` heading outside a closed code fence or an own-line blackboard
  fence anywhere. A blank description is meant only for stubs and parked captures, and
  `coga validate` warns `empty-description` on non-terminal tickets.
- `coga ticket [title|ref]` expands to `coga launch bootstrap/ticket -- [title|ref]`.
  Both run one guided interview from the host repository root, using the
  Coga workspace selected from the invocation directory. Omit the operand
  for an empty interview. A qualified ref or unique bare leaf edits
  an existing ticket at any status. A new title can include a group path.
  Ambiguous refs and parked targets refuse.
  The interviewer chooses workflow, contexts and main agent with the human
  and can repair an out-of-vocabulary status.
  On native Windows an agent command no transport can represent refuses
  before a new ticket is created, including after `--pick-agent`
  ([coga/launch](../../launch/SKILL.md#options-and-exits)).
  The interview procedure is the context
  [`coga/tickets/authoring/interview`](interview/SKILL.md), attached to the
  `contexts:` of that prompt's ticket projection only and never written to the
  ticket; a local copy of that ref overrides it
  ([coga/context-layout](../../context-layout/SKILL.md)). Standard
  `claude`/`codex` receive the prompt as system/developer context
  (`[agents.<type>].discussion` overrides the argv template).
  The interview uses the same [managed run state](../../launch/SKILL.md#run-state)
  as a launch.
- **Authoring agent.** The same resolution picks who runs the interview for
  `coga ticket` and megalaunch's picked stubs; the first set term wins:
  (1) `--agent`, `coga megalaunch --agent`, or the `--pick-agent` answer;
  (2) `COGA_AUTHORING_AGENT`; (3) `[authoring] agent` in `coga.local.toml`;
  (4) the target ticket's `agent:`; (5) `agent:` in a repo-local copy of
  `bootstrap/ticket` (the packaged one sets none); (6) the configured default agent. An unknown name
  from any term fails loud naming that term, never falling through. The
  choice selects the interviewer only and is never written to the ticket.
  `--pick-agent` (TTY only) lists the configured types and marks the would-be
  default; it writes no config. Megalaunch never prompts: an unresolvable
  agent is reported and the stub left.
- `coga show <ref>` answers where a ticket is, what it cost and whether it
  validates, then prints its text: fields and workflow, history, token usage,
  body and blackboard. Read files directly for scripting. The editable report
  and its exact behavior are owned by
  [bootstrap/show](../../../../show/ticket.md), reached through a read-only alias.

The interview preserves the ticket's guide comment and supplies only the
authoring process and its metadata-edit exception; readers need no separate
editing procedure.

Use `coga launch bootstrap/ticket -- --agent <name>` to pass an interviewer
override through direct launch. A configured alias targeting the former
built-in must use `launch bootstrap/ticket --` followed by its arguments.
To change the repository's default interviewer, copy the packaged
`bootstrap/ticket/` directory into the repository's Coga root and edit
`agent:` in its `ticket.md`. The copied `ticket.py` is then a local fork
that no longer follows wheel upgrades. [Forking ticket authoring](../../edge-code/SKILL.md#forking-ticket-authoring)
covers changing the procedure itself.

After the interviewer exits successfully, the command validates new and
changed local tickets and resolves the named target again to validate it
even when unchanged. A ticket the interview created that is left without a
workflow fails validation; an existing stub may stay workflow-less. Validation
failures exit 2 and retain edits. A failed interview returns its process
status and skips validation. The command itself commits nothing. When the
outermost `coga` process ends, the
[session publish](../../git/session-publish/SKILL.md) pushes new and edited
tickets and the interview audit to the base, including edits retained after a
validation failure. Contexts and workflows the interview created stay local
for the operator's Git workflow.

Megalaunch runs the same command with inherited streams and a preselected
interviewer. The child clears outer task and supervisor identity and passes
`COGA_AUTHORING_EXISTING_TARGET=1`. The stock script consumes that marker
before the interview and requires the picked qualified slug to match
exactly. An interview failure leaves the stub for the queue's check phase.
