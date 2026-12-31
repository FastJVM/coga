---
name: coga-dev/internals/activity-capture
description: How Coga captures one bounded, secret-redacted usage record per agent session — the schema-2 record fields, the post-session capture point and its gates, Claude versus Codex transcript matching and token counting, and why ambiguity yields unknown rather than a guess.
---

# Session activity capture

The read side and store are [`coga/usage`](../../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md). This page
owns what is written and how it is derived. All parsing, bounding, and rollup
logic lives in `src/coga/usage.py`; `launch.py` and the read-side
`usage` bootstrap ticket's `ticket.py` stay thin.

## Record schema (`USAGE_SCHEMA = 2`)

Identity and tokens (unchanged from schema 1): `ts` (session end, used by
date filters), `title`, `slug`, `step`, `agent`, `cli`, `provider`, `model`,
`session_id`, `input_tokens`, `cache_creation_input_tokens`,
`cache_read_input_tokens`, `output_tokens`, `usage_status` (`ok` | `unknown`).

Activity (schema 2): `started_at`, `ended_at`, `elapsed_seconds`,
`human_turns`, `agent_turns`, `request`, `outcome`, `content_status` (`ok` |
`unknown`), and `outcome_status` (`completed`, `failed`, `timed_out`,
`interrupted`, `unknown`). `usage_reason` carries the parser's reason when
`usage_status` is `unknown` (the text capture prints to stderr, with every
absolute or home-relative path replaced by `<path>` because the log is
committed) and is null otherwise. `exit_code` (int) and `exit_kind`
(`natural` | `done` | `timeout` | `crash`) copy the supervisor's normalized
`ReplOutcome` ([agent-spawn](../agent-spawn/SKILL.md)) and are null when no
outcome was returned (an exception, including `KeyboardInterrupt`). They are
not raw child wait status: done teardown reports 0 and timeout reports 124
even when the child then died by signal, and a crash code names the signal,
not who sent it. On native Windows `exit_code` is the agent's unsigned
32-bit DWORD (an NTSTATUS crash such as `3221225477` for 0xC0000005, a
`natural` code up to 0xFFFFFFFF), never the signed value the CLI passes to
Python 3.11's `SystemExit`.

`failure_output` and `failure_exception` explain a session whose
`outcome_status` is anything but `completed`, and are null for a completed
one. `failure_output` is the supervisor's `OutputTail` text (at most 4096
characters of the child's last PTY output, ANSI-stripped; see
[agent-spawn](../agent-spawn/SKILL.md#the-supervisor)), so it keeps an error a
terminal UI printed on its alternate screen and cleared on exit. It is null on
native Windows and in the non-TTY fallback, which capture no output.
`failure_exception` is `"<type>: <message>"` of an exception that escaped the
spawn path after the agent was started (the supervisor itself raising);
`KeyboardInterrupt` is recorded only as `interrupted`. Both have configured
secret values replaced with `[REDACTED]`, like `request` and `outcome`, and
keep local paths because they are diagnostics. Capture drops `failure_output`
when safe redaction is unknown. Typing a challenge clears and disables
the diagnostic tail for the session because interleaved cursor writes
can split secrets. Actual supervisor submissions join the excluded user
texts, so they do not count as human turns. It matches each secret after the same
`terminal_text` normalization as the tail, so a multiline value is found
whatever line endings the PTY produced. It redacts before trimming whitespace and
applying the final character limit so the cutoff cannot split a secret and
replacement markers count toward the limit. When the raw buffer rolls over,
capture also discards a prefix that could contain a partial secret. The
maximum overlap is the longest configured value in UTF-8 bytes minus one,
applied conservatively as a character count before expanding redaction markers.
`coga launch` prints both to stderr after the
REPL exits. `usage_reason`, `exit_code`, `exit_kind`, `failure_output` and
`failure_exception`, and later `user`, were added without a schema bump, so
records written before them read back with them null. Schema-1 records stay readable with activity fields null and roll up
unchanged.

### User attribution

`user` names the person the session's tokens are attributed to.
`launch._usage_user` picks it; first match wins:

1. a delegated recurring run: the recurring run's owner. The session's own
   ticket is the `bootstrap/<name>` delegate, so
   `recurring_runner.run_delegated_task` passes the owner down as
   `delegated_run_owner`;
2. a `coga ticket` authoring session (`stateless_identity`): the configured
   `user`, whatever ticket is being edited;
3. any other recurring run (`ref.directory == "recurring"`), by sweep or by
   hand: the run ticket's owner. `launch_context` cannot decide this, because
   a hand launch is `attended`;
4. an attended session, stateless ones included: the configured `user`;
5. anything else, such as megalaunch: the ticket's owner.

An empty owner falls back to the configured `user`. Records without the field
are reported as `(unattributed)`, never guessed or backfilled.

### Outcome status

`outcome_status` describes how the process ended, independent of token
parsing, and never whether the work succeeded. `spawn_agent_session` derives
it from the supervisor outcome:

- `completed`: done teardown, or a natural exit with code 0.
- `interrupted`: the launching process got `KeyboardInterrupt`, or the
  supervisor returned exactly `crash` with code `128 + SIGINT`. The observed
  case is Codex dying by SIGINT when a human presses Ctrl-C twice quickly;
  the record does not prove who sent the signal.
- `failed`: any other crash, any non-zero natural result (including the
  non-TTY fallback's `natural -SIGINT` and a natural 130), or another
  exception on the spawn path.
- `timed_out`: liveness or session limit teardown.
- `unknown`: no classification was reached.

## Capture point and gates

`usage.capture_session` runs in the `finally` of
`launch.py` `spawn_agent_session`, after the agent process exits (so
it never races the agent's own log appends) and before callers handle
non-zero or timeout results. Because every agent launch goes through that
shared spawn path (`coga-dev/internals/agent-spawn`), ordinary steps, chained
steps, `coga chat`, `coga ticket` and other bootstrap sessions,
and megalaunch children each emit exactly one record. The shared
`run_ticket` loop then classifies the ticket independently. A new blocker
at wrap-up can produce a blocked queue row and a timed-out session record
for the same child.

- **Agent sessions only.** Deterministic scripts and recipes (Dream workers,
  blackboard-size) have no transcript and write nothing; neither does
  a missing agent executable (`AgentCliNotFound`). A `FileNotFoundError`
  elsewhere in the supervisor is recorded as a failure.
- **Never raises.** A missing or unparseable transcript, or an append
  failure, becomes a stderr note and unknown/null fields; capture cannot
  break a launch.
- **Stateless identity stays explicit.** Bootstrap sessions are tagged with
  their bootstrap ref and title and `step: null`; guided authoring stays
  `bootstrap/ticket` even when composed against a real target task.
- After a child starts, `spawn_agent_session` calls
  `usage_tracking.capture_session` during teardown. Its `append_record`
  writes the usage event through `append_log`: to the ticket's `events.log`,
  or to the session log when the ref has no ticket directory.

## Provider matching — never by file mtime

**Launch marker.** `spawn_agent_session` mints a fresh `uuid4` per spawn and
ends the prompt with the line `coga-launch: <uuid>`
([compose](../compose/SKILL.md#launch-marker)),
passing the same value to capture as `launch_marker`. It is only a
tie-breaker: when more than one candidate survives a provider's ordinary
filters, capture keeps the candidates whose own message text carries that
exact line and accepts exactly one. Zero or several marked candidates stay
unknown. Only message text counts, never tool calls or results, so a session
that saw a sibling's argv (for example via `ps`) cannot claim it.
The Windows `.cmd`/`.bat` file pointer separates its prose and marker with
U+2028 rather than CR/LF. `usage._has_marker_line` splits with
`str.splitlines()`, which treats U+2028 as a line boundary, so the marker
still matches only as an exact standalone line. The pointer text is passed
among the excluded launcher texts, so it never counts as human activity.

`usage.parser_key_for_cli` maps the agent's `cli` basename to `claude` or
`codex`; any other CLI records `provider: unknown` with usage unknown.

**Claude** (per-message deltas, **summed**). The agent config's
`session_id_flag` (claude: `--session-id`; codex: unset, mirroring
`name_flag`) keeps `build_agent_command` provider-agnostic. Each iteration
mints a `uuid4`, passes it to the CLI and to capture, which reads
`~/.claude/projects/<cwd-name>/<session-id>.jsonl` (`<cwd-name>` is the
resolved cwd with every character other than an ASCII letter or digit turned
into `-`, as Claude Code names it: `C:\Users\a\tt` becomes `C--Users-a-tt` and
`/home/a/my_app` becomes `-home-a-my-app`) and counts
`message.usage.*` once per `message.id` among `assistant` lines whose
`timestamp` falls inside the session window. The last in-window line for each
ID supplies its usage, including any updated streaming output count; lines
without a message ID count individually. A resumed session keeps writing to
the transcript it resumed from, so the pinned file may not exist; capture
then considers transcripts in
the same project directory with a per-line `timestamp` in the window and
adopts the match's stem as `session_id`. Two or more in-window candidates
(a resume plus a concurrent session in one cwd) are narrowed to those with an
in-window `user` line carrying the launch marker; otherwise usage is
unknown. A discussion launch (`coga chat`, `coga ticket`) passes its prompt
through `--append-system-prompt`, so the marker never reaches the transcript
and that case stays unknown.
Known open (2026-11-06, unfixed, no ticket filed): the Claude transcript root
is hard-coded to `~/.claude/projects` (`usage._claude_project_dir` uses
`Path.home()`) and ignores Claude Code's `CLAUDE_CONFIG_DIR`. A user with that
override set gets every Claude session recorded `unknown` with no other
diagnostic; it is unsupported until fixed, unlike `CODEX_HOME` below.

**Provably empty.** When the pinned transcript itself exists, every nonblank
line parses as JSON, and it has no in-window assistant usage, the record is
`ok` with all four token counts zero. Malformed or truncated JSON prevents
this empty-session classification and keeps usage unknown. This applies only
to the pinned file; a fallback candidate with no usage proves nothing about this launch and stays
unknown, and a missing Codex rollout is never treated as zero (absence is not
proof).

Claude model attribution takes the last non-`<synthetic>` model, falling back
to `<synthetic>` when that is the only model present. Synthetic assistant
lines still contribute all token counts; sessions that switch real models
remain attributed to the last real model.

**Codex** (cumulative counts, **last event**). The rollout root is
`$CODEX_HOME/sessions` when `CODEX_HOME` is set and non-empty in Coga's own
environment, else `~/.codex/sessions`, matching codex-rs `find_codex_home`:
empty counts as unset and the value is used as written, with no `~` expansion.
`usage._codex_sessions_root` decides it once, so the pre-spawn snapshot and the
post-run diff read the same root; the agent child inherits that environment.
Unsupported: a relative `CODEX_HOME` (Codex resolves it against the checkout,
Coga against its own cwd) and a `CODEX_HOME` set only in the child's
environment through ticket `secrets:` or agent env config. With no session-id flag,
capture snapshots `<root>/**/rollout-*.jsonl` before spawn and claims the one new file whose `session_meta.payload.cwd` equals the session
cwd (and whose start time is in the window). Subagent rollouts are skipped
first: every codex child writes its own rollout with the parent's cwd, so a
rollout whose `session_meta.payload` has `thread_source == "subagent"` or a
non-empty `parent_thread_id` never matches. A parent plus N children resolves
to the parent; subagent tokens are deliberately not counted (parity with a
parent-only session). Several top-level matches (concurrent launches in one
cwd) are narrowed to the one whose `user` or `developer` `response_item`
message carries the launch marker: an ordinary prompt is a user message after
codex's own AGENTS.md/environment user message, a discussion prompt is a
developer message. None, or several after the tie-break (a child-only set
included) → usage unknown. A resumed rollout predates the pre-spawn snapshot
and is never a candidate, so a resumed Codex session stays unknown. `token_count` events carry cumulative `info.total_token_usage`, so the
last event is taken and never summed, which makes resume and compaction
double-counting a non-issue. Mapping: `cached_input_tokens` → cache-read,
reasoning folded into output, cache-create null (Codex exposes no split).

**A missing Codex rollout can be legitimate.** Codex creates a thread, its
rollout and a `~/.codex/history.jsonl` entry only once a turn is submitted. A
launch that exits first — an argument-parse failure (`exit_code: 2` in under
0.4s), a process that never initialised (no `logs_2.sqlite` rows), or,
inferred from version boundaries, a human accepting Codex's startup update
prompt and exiting — leaves no rollout, so `unknown` with
`codex rollout not found for cwd` is the correct record, not a matcher miss
(verified 2026-11-04). To tell it apart from a filter rejection without reading
transcript content: parse only the first-line `session_meta` of every rollout
under the root, match its timestamp or mtime against the session window
±120s, attribute each hit to its launch by `session_id` in the event logs, and
check `history.jsonl` for prompts submitted in the window.

Ambiguity is never resolved by guessing: mis-attributing tokens is worse than
an unknown row.

## Bounded, redacted activity content

Only explicit human/user and agent/assistant text inside the window counts.
System/developer prompts, Coga's composed prompt, launcher kickoff text such
as `Begin`, tool calls, and tool results are excluded. For Codex, startup
context before the first `turn_context` is injected, not human activity.

- `human_turns` / `agent_turns` count messages with explicit text left after
  those exclusions.
- `request` joins the human text in order; `outcome` is the last assistant
  text.
- Exact configured ticket-secret values are replaced with `[REDACTED]` (longest
  first) before whitespace is normalized to one line and the text is capped
  at `MAX_ACTIVITY_CHARS` (500) including the `…` marker.
- If extraction or redaction cannot complete safely (including when the secret
  values could not be resolved), `request` and `outcome` are null and
  `content_status` is `unknown`; timing, turn counts, identity, process
  outcome, and independently parsed tokens are kept.

`elapsed_seconds` is whole-session wall time; together with the turn counts it
describes the interaction honestly. It is never labeled active human time.
Dated analyses built on these records (archive; read only on request):
`docs/archive/evidence/velocity.md` and the one-machine Claude cache-TTL mix
survey `docs/archive/evidence/claude-cache-ttl-survey.md`.
