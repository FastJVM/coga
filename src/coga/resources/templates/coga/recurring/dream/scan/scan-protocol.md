# Scan Protocol

Dream's two decide-half scans — `knowledge-scan.md` and `contract-audit.md`,
beside this file in Dream's definition directory — are read-only sweeps over the repo's
own corpus: Coga's, when Dream runs in the Coga source repo, and the client's
own knowledge — never the installed Coga OS files — when it runs in a client
repo (see "Repo identity" below). Both once specified a single full-corpus read whose entire value arrived
in one final message. That design has two failure modes and hit both: the corpus
outgrew what one subagent can hold, and a subagent that stopped early returned
nothing at all, which Dream could not tell apart from a clean repo.

This protocol is the shared fix and both scans follow it. Work is bounded per
subagent, findings land on disk the moment they are decided, and every shard
ends by stating how many it found — including zero.

## The scan directory

Dream creates one scan directory per phase and passes its absolute path to every
shard subagent along with that shard's assignment. The directory lives at
`$TMPDIR/dream-scans/<phase>/`, inside the launch scratch directory that Coga
holds locked for the whole Dream launch and removes when it ends — never in
the checkout, and never under bare `/tmp` or a `mktemp -d` outside `$TMPDIR`.
Storage outside the launch scope can be reaped underneath a running scan by
the OS, the agent harness, or the sandbox, and a reap between the shards'
writes and Dream's merge turns real findings into an empty `findings.md` that
reads as a clean `no-op`. Because the directory does not outlive the launch,
Dream merges every phase's findings, complete or `partial`, into its
blackboard before the launch ends.

It holds four files:

- `manifest.md` — a Dream-written, append-only assignment log. A shard row
  records its id, attempt number, exact owned paths, any duplicated evidence
  paths, and their total bytes. An owned path may carry a **range allowance**
  (see "Ranged ownership" below), in which case the row's byte total counts
  that allowance rather than the file's full length. A supersession row records
  that a failed parent was replaced by one or more retry children. Dream owns
  this file; shards read it and never write to it.
- `index.md` — Dream-written, the full corpus index for the phase: every
  candidate path, its size and kind, plus compact routing metadata when the
  phase's scan file requires it. The index is a discovery map, not permission to read
  the whole corpus again.
- `findings.md` — append-only, shared by every shard. This is where findings
  are delivered.
- `progress.md` — append-only, shared by every shard. Heartbeat and completion
  lines. Nothing in it is unique: shards interleave their lines, and the same
  shard's completion line can appear more than once. A line in this file
  identifies its shard only by the shard id it carries.

Dream initializes all four as empty regular files immediately after creating
the directory, before it launches any shard. It then writes `index.md` once and
appends assignment rows to `manifest.md`. `findings.md` therefore exists even
when every shard reports zero findings; a missing findings file is never a
clean-scan result.

Write `index.md` once before launching. Append every later record with `>>` and
never rewrite the shared files; concurrent shards share them.

## Repo identity

[coga/context-layout/ownership](../../../bootstrap/contexts/coga/context-layout/ownership/SKILL.md)
owns the source-repo test, Rule A (per-file exclusion of Coga-owned paths in
a client repo, with the block that derives the owned set) and Rule B
(`owner: coga` findings). Read it before writing an index.

Dream evaluates the test **once per run** and writes the verdict as the first
line of each phase's `index.md`:

```
repo-identity: client | coga-source
```

Shards read that line. Nothing re-derives it — not a shard, not a later phase.

When `repo-identity: client`, Dream subtracts the owned set from the corpus
**as it writes `index.md`** and writes the count on the second line, beneath
the identity line:

```
repo-identity: client
excluded-coga-owned: <N>
```

That is the only place Rule A is applied. Shards read an index that already
lacks those paths and need no filter of their own. When
`repo-identity: coga-source`, the index gains the identity line and nothing
else. A non-zero exit from the owned-set block is a failed scan: record the
phase as `partial` with the block's stderr and a `human-needed` line in the
run summary, and stop the phase there. Under Rule B a shard writes an
`owner: coga` finding (see the finding block below); Phase 6 routes it.

## Manifest records

Use these manifest record shapes:

```
shard <id> attempt=<1 | 2> bytes=<N> owns: <paths>; evidence: <paths or none>
supersede <parent-id> -> <child-id>[, <child-id> ...]
```

An owned path is either a bare path (owned whole) or `<path>@<allowance>`, a
ranged path whose allowance is the bytes the shard is budgeted to read from it:

```
shard k3 attempt=1 bytes=112400 owns: coga/tasks/recurring/**, coga/contexts/<ns>/<large-topic>/SKILL.md@20000; evidence: none
```

The active manifest is its **leaf assignments**: shard rows whose ids have not
appeared on the left of a `supersede` row. Reconciliation checks only those
leaves. This keeps the log append-only without requiring a failed parent to
later produce an impossible completion line.

## Shard budget

A shard's owned and evidence paths together are at most **150 KB of Markdown
across at most 40 distinct files**. Evidence may appear in more than one shard,
but every corpus file has exactly one owning shard — a ranged path is no
exception: it is owned by exactly one shard, which reads part of it rather than
all of it. A file is never split across two owners. Dream sizes files portably
before launching anything; for example:

```
find <paths> -type f -name '*.md' -exec wc -c {} \;
```

Do not use GNU-only `find -printf`; Dream must run with the default BSD tools on
macOS too.

A shard fully reads its owned paths — except a ranged path, which it covers to
its declared allowance (see "Ranged ownership") — and may read the evidence
paths named in its assignment. When a concrete comparison needs another indexed file, use a
targeted grep or range read rather than reading that file whole, and count the
bytes actually read against the same budget. If the comparison cannot fit,
write an `incomplete` line naming the needed evidence so Dream can include it in
the retry assignment. The index alone never substitutes for the comparison.

Two reading rules keep a shard inside its budget:

- **Never read a file over 60 KB whole.** Read it in ranges, or grep it for the
  claims you care about. A single 55 KB context file is a third of a shard.
- **Never read the event logs whole.** The session and retired logs under
  `coga/log/` together outgrow any shard budget. Grep them for an exact slug
  or term.

If your assignment turns out to exceed the budget once you size it, do not read
past the budget. Process what fits, then write an `incomplete` line naming the
paths you did not reach so Dream can re-shard them.

## Ranged ownership

The 60 KB rule and whole-file ownership pull against each other: a file the
protocol forbids reading whole would, priced at full length, charge a shard for
bytes it is never allowed to spend. Sizing a context over that limit at full
length costs roughly half a shard's budget and forces single-file shards. Ranged ownership resolves that, and is the **only** departure from
whole-file ownership.

- **When.** A phase's scan file may declare ranged ownership for a file over the
  60 KB whole-read limit. Nothing else is ever owned in parts.
- **Sizing.** Dream prices a ranged path at its allowance, not its length, and
  that allowance is what enters the row's `bytes=` total. Pick an allowance
  that covers the sections the shard's other paths actually touch.
- **Coverage.** The shard grep-and-range-reads the file for the claims its
  assignment concerns, counting bytes actually read against the allowance. It
  does not read the file whole, and it does not read past the allowance.
- **Completion.** A ranged path is covered when the shard has spent its
  allowance or exhausted the sections its assignment concerns, whichever comes
  first — a completion line therefore asserts coverage of the *declared range*,
  not of the whole file. This is the one case where a clean phase does not prove
  every corpus byte was read; it proves every corpus file was covered to its
  manifest allowance. If the shard needs more of the file than its allowance to
  settle a candidate, it finishes no finding from that candidate and writes an
  `incomplete` line naming the file and the extra range, exactly as it would for
  any other missing evidence.

## Append findings as you decide them

Write each finding to `findings.md` **the moment you decide it**, before you
read the next file. Never accumulate findings in context to emit at the end —
that is exactly the failure this protocol exists to prevent. A shard that dies
halfway has still delivered everything it decided up to that point.

Each finding is one block:

```markdown
### <short title>

- shard: <shard-id>
- class: <extract | stale | gap | drift>
- target: <file path, or ticket slug for `extract`>
- area: <context area>
- owner: <local | coga>

<one paragraph describing the change>
```

`area:` is required for `extract` findings — Phase 4 batches coherent PRs by it —
and optional otherwise. When the finding proposes a new file, append the draft
content under the paragraph in a fenced block.

`owner:` is optional and defaults to `local`. Write `owner: coga` when the
finding's source of truth is Coga's implementation rather than this repo
("Rule B" above); `coga` is a reserved value, so a ticket slug never means it.
The knowledge scan also uses `owner: <slug>` on a `gap`
finding to name an open ticket that already covers it. One finding carries one
`owner:` line: a Coga-owned finding is routed upstream and never searched for a
local ticket owner, so the two uses never meet on the same block.

On a local `gap` that corrects an open plan, include `corrects: <open-slug>`
as described in [the knowledge scan](knowledge-scan.md#findings). This names
the ticket that needs the correction. An `owner:` names an existing solution.

## Heartbeat

After each file you finish reading, append one line to `progress.md`:

```
<shard-id> <ISO-8601 timestamp> read <path> (<bytes>) — <N> findings so far
```

It is a cheap liveness record. A shard that stops mid-sweep leaves a trail
showing exactly how far it got and what it had found.

## Completion line — this is what ends your shard

The last action of every shard is to append its completion line to
`progress.md`:

```
<shard-id> complete — <N> findings
```

**`0 findings` is a real result and the line is still required.** A clean shard
that writes `shard-03 complete — 0 findings` is how Dream learns the shard ran
and found nothing. A shard that writes no line at all is treated as a shard that
never returned, not as a clean one.

Write the line once. If you cannot tell whether your append landed, append it
again rather than leaving it out — a duplicate is harmless because Dream
reconciles by shard id, and a missing line is not.

If something prevents you from finishing, append this instead and stop:

```
<shard-id> incomplete — <reason>, last read <path>, unread <paths>
```

## Your final message is not the delivery

Dream reads findings from `findings.md` on disk. It does not parse your final
message. Keep that message to one line — the same text as your completion line —
and put everything else on disk. Do not summarize your findings back in the
message; do not hold any finding that is not already in `findings.md`.

## What Dream does with this

Dream reconciles the active leaf assignments in `manifest.md` against the
**set of distinct shard ids** that wrote a completion line to `progress.md`.
Every leaf id must be in that set. Leaf completion proves corpus coverage; the
phase's finding total comes from the de-duplicated `findings.md` across **all**
attempts, including durable findings written by a parent before it was
superseded. Supersession changes coverage expectations, never delivery:

- every leaf complete → the phase result is `reported`, or `no-op` only when
  the merged findings total is zero;
- any shard missing a completion line, or carrying an `incomplete` line → Dream
  appends a `supersede` row, appends one or more smaller attempt-2 child rows,
  and retries those children **once**. Use a single child when one indivisible
  file merely needs a fresh attempt. A superseded parent's late completion does
  not satisfy or invalidate its children. If any attempt-2 leaf still does not
  complete, the phase result is `partial`: the findings that did land are
  merged and the unread paths go into the run summary as `human-needed`.

### Two rules that make reconciliation mean what it says

**Count distinct shard ids, never completion lines.** `progress.md` is
append-only and shared, and a shard can append its completion line more than
once, so the number of lines in the file is not the number of shards that
finished. Extract the shard id from each completion line, de-duplicate the ids,
and compare that set against the leaf ids. With eight leaves, one duplicated
line makes seven finished shards look like eight. That is how Dream superseded
a healthy shard on 2026-08-24: `ca-06` wrote its completion line twice, the
count read 8/8 while `ca-04` was still working, and `ca-04` was mistaken for a
shard that never returned. The inverse is worse — a duplicate standing in for a
shard that is genuinely absent reports full corpus coverage, exactly the
outcome this protocol exists to prevent. Because a duplicate can only inflate
the count, a line total that merely matches the leaf count is not evidence;
only the id set is.

**Reconcile at the barrier, never while shards are still reporting.** Wait
until every shard subagent Dream launched for this attempt has returned, then
read `progress.md` once. A shard that goes idle after writing its completion
line has finished, and several normally do; a partial read taken mid-flight
cannot distinguish that from a shard that has not started writing yet. Do not
poll `progress.md` and act on an early total — its growth is not a reliable
signal of progress, and no reading of it before the barrier justifies a
supersession.

Dream then merges `findings.md` into the Dream task's blackboard `## Findings`
section, de-duplicating across shards. Because de-duplication now happens over
the bounded findings file rather than over the raw corpus, two shards can report
the same underlying issue from different evidence; Dream merges those into one
finding and may re-read a specific named file to confirm they are the same.
