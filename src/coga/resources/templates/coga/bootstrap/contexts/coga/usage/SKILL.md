---
name: coga/usage
description: Where Coga's agent-session usage records live and how coga usage reads them back as token rollups, with optional implementation links for capture and the record schema.
---

# Agent session usage

Coga appends each agent session’s usage record to the ticket or session log.
`coga usage` reads these records locally. The logs travel with the repository
through Git. [Log layout](../git/SKILL.md#logs)

Consumers (agent autorouting, report views) are separate work. This primitive
ships the records and the reader and deliberately defines no budget cap, no
"remaining", and no dollar cost (tokens per task is the question; a price
table is a deferred follow-up; the record facts it must handle are in
[usage pricing](https://github.com/FastJVM/coga/blob/main/docs/contexts/coga-dev/internals/usage-pricing/SKILL.md)).

How a record is captured, matched to a provider transcript, and bounded is
[`coga-dev/internals/activity-capture`](https://github.com/FastJVM/coga/blob/main/docs/contexts/coga-dev/internals/activity-capture/SKILL.md).

## The store — tagged lines in the event logs

There is no `coga/usage/` directory and no ledger file. Each record is an
ordinary log line written through `usage.append_record` →
`logfile.append_log`, which writes the ticket's `events.log`, or the
session log `coga/log/<session-id>.log` when the ref has no ticket
directory. A usage line is written after the agent exits, so it usually
lands after the ticket's last step exit; the
[session publish](../git/session-publish/SKILL.md) publishes it when the
launching `coga` process ends:

```
YYYY-MM-DD HH:MM v1 [<task-ref>] [system] {"schema": 2, ...}
```

- Each ticket and each session has its own log. When two checkouts appended to
  the same log, the [session publish](../git/session-publish/SKILL.md) keeps
  the remote copy and appends the local additions, counting each event once.
- The log is never a prompt-composition layer, so usage records never bloat a
  ticket's later prompts.
- The log outlives the task: `coga delete` and `coga retire` move each
  `events.log` in the task tree to `coga/log/retired/<ref>.log` before
  removing the directory, so a deleted ticket's records still count.

## The read API — `coga usage` and `src/coga/usage.py`

The editable report lives in [bootstrap/usage](../../../usage/ticket.md),
reached through a read-only alias. Shared record reading and rollups stay in core.

`coga usage` is the single accessor; consumers call it (or
`usage.load_records` plus `usage.rollup`) instead of re-parsing the log or
transcripts. `load_records` reads every log file (the session and retired
logs under `coga/log/`, and each ticket's `events.log`),
parsing each file on its own, and keeps only lines whose
message parses as a schema 1 or 2 record; every other line is skipped, not an
error. `append_log` doubles the JSON's backslashes like any message
([encoding details](https://github.com/FastJVM/coga/blob/main/docs/contexts/coga-dev/internals/spool-merge/SKILL.md)), so v1-marked messages are decoded before JSON
parsing. Unmarked legacy messages are parsed raw.

**Each logical record counts once.** A record's identity is its exact JSON
message text (decoded for v1-marked lines): `load_records` keeps the first
occurrence of each message and skips later byte-identical copies, whatever
their timestamp prefix. An interrupted retirement can leave a record in two
files. The logs stay append-only; copies are collapsed only at read time,
and `coga show` still lists every event, with each record as a one-line
summary plus any failure details, and totals the sessions it lists. Messages that differ in any byte stay
separate records, including a schema 1 and a schema 2 line for the same
fields. Each record carries its own launch window to the microsecond, so
distinct launches do not produce identical text in practice. That is
conservative, not a uniqueness guarantee: nothing enforces globally unique
timestamps. `session_id` is not the identity: it can be null, and distinct
launches or resumed segments can share one provider session.

- `--by task|model|agent|step|user` groups rows (default `task`); a record
  with no value for the key groups under `(unknown)`, or `(unattributed)` for
  `user`. Any other value exits 2.
- `--since` / `--until` take an ISO timestamp or a bare `YYYY-MM-DD` (which
  covers the whole day at either end); they filter on `ts`, the session-end
  time. An unparseable value exits 2.
- `--task <slug>` is an exact slug match, not the prefix matching
  `launch`/`show`/`bump` accept.
- `--user <name>` is an exact match on the person the session is attributed
  to: the configured `user` for attended and `coga ticket` sessions, and the
  ticket's owner for recurring runs and unattended sessions. An empty owner
  falls back to the configured `user`. `--user "(unattributed)"` selects
  records written before the field existed.
- `--json` emits the same rollup as one object.

The table prints an `Overall:` line and one row per group with sessions,
unknown, total, input, cache_create, cache_read, and output tokens. The four
token categories stay distinct because Coga's composed context makes cache
tokens dominate. `unknown` counts sessions whose usage could not be
attributed; they count as sessions but contribute zero tokens, so a high
unknown count means the totals are a floor, not a measurement. Each unknown
record carries a path-redacted `usage_reason` saying why; a session that provably never
reached the API is recorded `ok` with zero tokens rather than unknown.
For an incomplete session, check `failure_output` for the agent CLI's last
terminal output (interactive POSIX sessions only) and `failure_exception`
for supervisor errors. For example, when `usage_reason` says `codex rollout
not found`, the tail may contain the CLI's startup error. Coga prints the
available diagnostics to stderr and stores them in the Git-tracked log.
Configured ticket secrets are redacted when known. Local paths remain visible.
Codex rollouts are looked up under `$CODEX_HOME/sessions` when `CODEX_HOME`
is set and non-empty in the environment Coga runs in (used exactly as written,
no `~` expansion), else under `~/.codex/sessions`; a rollout missing from that
root is recorded unknown, not zero. A relative `CODEX_HOME`, or one set only in
the agent's own environment (ticket `secrets:`, agent env config), is not
supported.

`coga usage` is read-only: it reads the local log files. It is the after-the-fact counterpart to `coga launch --prompt-report`,
which estimates the prompt side before a run.

## Reading the numbers honestly

- `elapsed_seconds` is whole-session wall time. It is not active human time,
  and gaps between transcript events are not typing measurements.
- `human_turns` / `agent_turns` count explicit messages only.
- Sessions observed in the same window are workstreams, not proof of
  simultaneous processes or a productivity multiplier.
- Claude records captured before the 2026-10-01 fix (first released in
  0.4.0) overcount tokens, about 1.6× overall and up to about 1.9× for one
  session: they summed every transcript line, and Claude Code repeats a
  response's full `usage` on each content-block line. Capture now counts each
  `message.id` once. Records are never recounted, so a total or trend spanning
  that change is not comparable.

## Retained history

`coga usage --since` queries records still in the local log files, filtering
on JSON `ts`. Ticket, retired and session logs have no retention job. Records
from the retired `coga/log.md` are not read; Git history keeps them for
deliberate investigation.
