# Retro Done Ticket

Retro is Dream's Phase 4 procedure, a prompt-only knowledge-extraction gate
for retiring done and canceled tickets. This file sits in Dream's definition directory; the
caller passes its absolute path to the Retro subagent, which reads it whole
before starting. Dream may call it for eligible terminal tasks, but Retro
is not Dream, not a Python worker, and not a cleanup command. Its job is to
read one terminal ticket — or every eligible done and canceled ticket Dream
passes in a single run — compare the evidence against the repo's context corpus,
and decide whether each task contains durable knowledge worth adding to Coga.
A run loads the corpus once and processes every slug it was given. It then
partitions the tickets that hold new knowledge into coherent themes and opens
one reviewable PR per theme with the knowledge edits and, for each contributing
source on the base, its `## Retro` marker and deletion. For a source on the
base carrying no new durable knowledge, use the reference-pin PR if
**Inbound references** finds a reference. For an unreferenced source with no
new knowledge, leave deletion to Dream when follow-ups remain. Otherwise run
`coga delete <slug>` in the isolated checkout and record the deletion through
ordinary Git. Recovery for sources on the base is via `git restore`.

Retro runs only inside a subagent that works in a dedicated isolated
checkout: its cwd, or, when the agent's subagents take no cwd (Codex), the
absolute path the caller names for every command. Prefer the agent's native linked-worktree isolation, then a
caller-created linked worktree. If the managed sandbox makes the caller's
`.git` metadata read-only, use the documented independent
`git clone --no-hardlinks` fallback under `/tmp`, repointed to the configured
real remote. The caller fetches the configured base branch first and bases a
unique temporary branch on that fresh tip. It also passes a read-only snapshot
of the live Retro inputs, then explicitly removes the isolated checkout after
every mutation is durable. Every Retro branch switch and direct delete
happens inside that boundary, never in the caller's or operator's primary
checkout.

## Retro Contract

- Purpose: extract durable knowledge from one terminal ticket or every
  eligible done and canceled ticket in a single run, hand each ticket's
  follow-ups to Dream, and determine how to delete every processed source task
  under step 9.
- Runs: one subagent that reads this file and processes
  `<task-slug> [<task-slug> ...]`, with a dedicated isolated checkout as its
  cwd, after a human chooses one exact terminal
  ticket or Dream passes every eligible done and canceled ticket in one run. Native
  `isolation: worktree`, a caller-created `git worktree add` checkout, and the
  independent-clone fallback provide the boundary. The run partitions the
  tickets into coherent PR batches itself.
- Inputs: a caller-created read-only snapshot of each source task's complete
  resolved artifact (its full task directory, including sibling
  attachments and its `events.log`), Dream's live `## Findings` when
  present, and every local context file; plus the packaged
  `bootstrap/contexts/` corpus. Load the snapshot and
  packaged corpus once before ticket-by-ticket extraction.
- May change: warranted context files, including procedure contexts, and the exact
  resolved source task artifacts under `coga/tasks/` that exist on the base —
  a knowledge-bearing ticket deleted in its theme's knowledge PR,
  a no-durable-knowledge ticket deleted via the reference-pin PR or directly
  via `coga delete` — plus the lines of any tracked file that hold a live-tree reference to a deleted source
  task (see **Inbound references**).
- Action: `pr-required` for knowledge edits and the source-task deletions
  bundled with them and for reference repairs; `direct-delete` for
  unreferenced no-durable-knowledge source tasks without follow-ups.
  Return `pending-delete` for those with follow-ups.
  Every Retro knowledge edit lands in a reviewable PR; the caller's knowledge
  files stay unchanged. Review the scoped diff before committing each batch.
- Idempotency: skip absent sources and sources touched by open PRs. A
  pending deletion stays on the base until Dream publishes the follow-ups
  and deletion together. If interrupted, the source remains eligible.
  A processed `## Retro` marker alone does not settle the task.
- Stop and ask: the cwd is not a verified linked worktree or independent clone
  distinct from the caller's checkout, the caller did not supply a complete
  evidence snapshot and caller repo root, the isolated checkout lacks a valid
  machine-local config copy, any slug is ambiguous, any task is neither
  `status: done` nor `status: canceled`, any required evidence file is missing, a single coherent
  theme still exceeds the per-PR hard limits, or the diff would touch anything
  outside the allowed files or the exact source task directories.
- Output: one coherent PR per knowledge theme, each with knowledge edits and
  the deletion of contributing sources on the base;
  one reference-pin PR for referenced sources without knowledge edits,
  and direct deletions or pending deletions for the rest.
- Progress: an append-only `progress.md` beside the read-only `evidence/`
  snapshot in a unique, writable caller-owned run directory outside every
  checkout. Verify it is writable before any remote mutation. It carries one
  line per source task as it is classified, one per PR as it is pushed and
  opened, one per direct delete as it lands, and a
  final completion line. The caller reads it to tell whether the run finished. See
  **Progress on disk** below.

## Scope

Do:

- read the done or canceled ticket directory for each slug passed to this
  run;
- resolve `<contexts-dir>` once from `[layout] contexts` in `coga.toml`,
  anchored at the checkout root; when the key is unset it is `coga/contexts/`;
  read every local `<contexts-dir>/**/SKILL.md` and package
  `bootstrap/contexts/**/SKILL.md`; **reuse that resolved path everywhere below,
  or every local context silently reads as absent and the extraction re-adds
  knowledge the repo already has;**
- read the workflow definitions under local `coga/workflows/**` and package
  `bootstrap/workflows/**` to see which procedure contexts their steps attach;
- decide whether each ticket contains new, useful durable knowledge;
- maintain a running in-memory delta across the whole run — every ticket and
  every PR batch — so later tickets compare against the original corpus plus
  facts already accepted earlier in the run;
- update, create, split, merge, or delete context blocks when warranted;
- update or create a procedure context only when a ticket contains repeatable
  process knowledge that is not already covered;
- for a knowledge-bearing source task on the base, append or update exactly one `## Retro`
  marker in its `ticket.md` blackboard region and delete its directory in the same knowledge
  PR;
- for a source without new knowledge, check **Inbound references** and
  follow step 9 to choose reference-pin PR, pending or direct deletion;
- before deleting any source task on the base, remove or pin every live-tree reference to it in
  the same change;
- open one PR per coherent knowledge theme with the knowledge edits and
  deletion of contributing sources on the base;
- hand each PR's one-line Slack FYI to the caller (step 12).
  The title should carry the new finding.

Do not:

- delete any task directory except the exact source ticket directories passed
  to this run;
- delete local or remote git branches;
- open a delete-only PR, fold a deletion into a `## Pruned` section, or open any
  PR for a no-durable-knowledge ticket other than the run's reference-pin PR;
- land a deletion that leaves a live-tree reference to the deleted task;
- open a marker-only PR — a PR whose only change is a blackboard `## Retro`
  marker with the source task directory left in place;
- mutate ticket frontmatter, `events.log` or `task.lock` before deleting the
  source task directory;
- preserve one-off execution noise, ticket outcomes or temporary status as
  context.

Knowledge type decides the target: domain facts, repo conventions, constraints,
and known failure modes belong in contexts; repeatable instructions for how an
agent should do work belong in procedure contexts. If the process knowledge is
already covered by an existing procedure context, do not duplicate it.

### Coga-owned findings are not local knowledge

When the caller's snapshot `## Findings` marks a finding `owner: coga`, its
source of truth is the Coga package rather than this repo — Dream only writes
that mark in a client repo, where a done ticket's claim about a `src/coga/`
symbol, a `coga` CLI contract, or a packaged template cannot be checked
against local code. Do not write that fact into a local context, and
do not treat it as the reason a ticket is knowledge-bearing: Dream's Phase 6
routes it to the repo's `coga/upstream-coga.md` for the Coga source repo to
sweep. Everything else the same ticket teaches is extracted as usual, so a
ticket holding one local fact and one Coga-owned fact contributes the local
fact and is deleted like any other processed done ticket. Without the mark
(every run in the Coga source repo), nothing changes.

### Current facts, not ticket history

A context describes only the current model (`coga/knowledge`). Keep the rule a
ticket teaches and drop the ticket's own story: its outcome, its counts, its
dates, and its name. "Keep an older test class unless a newer one covers every
case it covers" is a rule; "none of the 11 older classes was subsumed, so all
were kept" is that ticket's result. A number or decision stays when the rule
depends on it, such as a measured limit or an owner decision not to act with
its reason and what would reopen it.

Temporary status is a statement that the next run or a pending action makes
false, such as "no scheduled week has yet run these classes". It never goes
in a context. Drop it when it clears by itself. When someone must act or
check, such as a broken environment or a run to repeat, write a follow-up
(see **Progress on disk**), for a done source as well as a canceled one.

An unfixed defect is not temporary status. **Unresolved adjacent bugs** below
governs it, and its evidence, counts and dates included, stays in the context.

### Corrections to open tickets

When a finding shows that the plan of an existing open ticket (any status but
`done` or `canceled`) is wrong, the correction belongs in that ticket. Naming
the ticket in a PR body or writing the fact in a context leaves the plan
wrong. Check the named plan in the isolated base checkout, since the source
snapshot includes only the selected terminal tickets. Write a follow-up
(see **Progress on disk**) with a
`corrects: <open-slug>` line. Its description quotes the wrong statement and
gives the right fact and its evidence. Do not edit the open ticket in the
isolated checkout: the caller does that in Phase 6. Also write a context only
when the fact is useful outside that ticket.

### Unresolved adjacent bugs

An unresolved adjacent bug parked on a source ticket's blackboard is durable
knowledge. `coga/steps/code/implement` records these findings while keeping its own
fix scoped; Retro owns carrying them out before the source ticket is deleted.
Read the whole blackboard, including free-form notes without a special heading,
before deciding that a ticket contains no new durable knowledge. A source
ticket's `status: done` says nothing about whether its adjacent bugs are fixed.

Preserve each uncovered bug as a known failure mode in the smallest fitting
context, with:

- the observed symptom, triggering conditions, and affected code or surface;
- the concrete evidence or reproduction recorded in the ticket and its
  attachments, with enough detail to investigate after those files are deleted;
- what remains unresolved, any recorded workaround, and any existing follow-up
  ticket reference. Keep uncertainty explicit; do not invent a fix or claim one
  has landed.

A link to the source ticket, its soon-to-be-deleted attachments, or a follow-up
ticket alone does not preserve the finding. Do not drop it as one-off execution
noise, as obvious from the code, or because it was outside the finished task's
scope. Fixing the bug remains follow-up work; Retro preserves the evidence.

An uncovered bug makes its source knowledge-bearing. Preserve the finding in
the reviewable knowledge PR and use its source's disposition route.
Deduplicate only when the current context corpus already preserves the
same actionable finding, or this run's delta does. For a duplicate covered by
the running delta, keep at least one source carrying the evidence in the PR
that preserves it. Its deletion lands with the knowledge. An
in-memory note alone is not durable.

### Done is a status, not a receipt

`status: done` is a control-plane transition; it carries no proof that the
ticket's `## Description` shipped. Before extracting a done ticket's
`## Implemented` or `## Verification` claim as durable knowledge, or citing the
ticket as the fix for anything, check what the `## Description` scoped — the
named source path, symbol, test, or context token — against the current files
of the isolated checkout, which sits on the fresh base tip. Compare
the scope against those files, not against the ticket's own prose. This is a
read of the current tree like the comparison baseline, not a history search.

When the scoped change is absent or only partly present, the ticket is
unshipped: do not extract its claimed fix, and do not cite it as delivered.
Preserve the gap as a known failure mode, exactly as for an **Unresolved
adjacent bug** above — what the description scoped, what the ticket claimed,
and what the base tip lacks. Treat the source as knowledge-bearing and
follow its disposition route. Report it under
`Unshipped scope` in the PR body and in the run's result so the caller can
route a follow-up ticket; Retro does not file one.

Skip this check for a claim the snapshot marks `owner: coga`. Its scope lives
in the Coga package, not in this checkout, so its absence here proves nothing:
route it as **Coga-owned findings are not local knowledge** directs above,
never as unshipped scope, a local context edit, or a knowledge PR.

### Canceled tickets

Dream passes canceled tickets alongside done ones, and Retro retires them in
the same run with the review rules of `coga retire`'s `retire.md`. Read the
cancellation reason in the ticket's `events.log` (the `canceled` line's
message) before anything else, then the original request and the whole
blackboard. Classify what it holds:

- **Abandoned design** — the approach the ticket set out to build. It is not
  durable knowledge, and neither is its plan or partial implementation notes.
- **Rejected approach and why** — when the ticket tried or weighed an approach
  and found a concrete reason it fails (a measured limit, a contract it
  breaks), that reason is durable knowledge for the topic owning the subject.
- **Owner decision not to act** — what was declined, why, and what would
  reopen it, when the owning topic does not already state it.
  `coga/knowledge` owns where it lands.
- **Discovered facts** — a gotcha, a verified behavior or an adjacent bug
  found along the way; **Unresolved adjacent bugs** applies unchanged.
- **Remaining work** — scope that still matters, but no longer under this
  ticket. When the reason is `Superseded by <new>`, the successor owns it:
  record nothing. Otherwise write one follow-up per coherent piece of work
  (see **Progress on disk**). Do not file it yourself: the caller reconciles
  and files it from its own checkout.

Skip **Done is a status, not a receipt** for a canceled ticket: it claims
nothing shipped. A canceled ticket with knowledge takes the knowledge-PR
route. Check inbound references before choosing a route for the rest.
Never direct-delete a source with follow-ups. The caller files them in
Phase 6, so scratch receipts cannot be the only record left after deletion.

### Inbound references

Deleting a source task breaks every durable reference that resolves it
against the live tree: a `blob/<base>/` GitHub link, a relative
Markdown link, or a bare path a reader is told to open in a README, doc,
context, or code comment. The open-PR and live-checkout gates do not
see these references, and a navigation test goes red on the base branch the
moment the delete lands. Before choosing a base source's deletion path, search the
isolated checkout's tracked files for both the task's path relative to the
Git root and its final slug component (`<task-leaf>`). The leaf search also
catches relative links such as `../<task-leaf>/ticket.md` that omit the
full task-root prefix. Leave
out the task root and the event logs:

```bash
git grep -n -F -e '<tasks-root>/<slug>' -e '<task-leaf>' -- . ':!<tasks-root>' ':!<coga-os>/log'
```

Honor the repository's search restrictions: add exclusion pathspecs for
restricted trees before running the command (for example `':!docs/archive'`).
If those restrictions prevent establishing safe deletion, stop and escalate
rather than searching them or deleting unchecked.

Inspect each hit and resolve relative targets from the referring file. A longer
slug that shares the prefix, or the same relative path inside another repo tree
such as a test fixture, is not a reference. Existing commit permalinks already
preserve the source and need no rewrite.
`coga delete` then prints a deterministic
[live-link warning](../../bootstrap/contexts/coga/tickets/discovery/SKILL.md#live-link-warning)
that may still list hits judged here as non-references; that is expected.
Links from other live tickets are out of scope, because tickets are transient.
For every real reference, first ask whether the reader needs the ticket:

- **Remove** a reference that only says where a fact or file came from, such
  as which ticket wrote a test suite. Keep the rest of the sentence true and
  readable, and delete the whole sentence when it is only history.
- **Pin** a reference only when the text relies on something that exists only
  in the ticket, such as evidence the reader must open. Repoint it to a
  commit permalink of the fresh base tip that the isolated branch is based on
  (`git rev-parse <remote>/<base>`, full OID). That commit still contains the
  task, because it is a source on the isolated base. A relative link becomes
  the absolute permalink. Reword a bare path in prose so it reads as history
  and add the permalink. Leave everything else in the sentence as it is.

Never add a new live-tree link to a source task you are deleting. The same
test applies to text you write: cite a permalink only when the reader needs
the ticket, never for provenance.

Where the repair lands depends on the source:

- **Knowledge-bearing source:** in the knowledge PR that deletes it. Files
  changed only to repair a reference do not count toward the per-PR
  knowledge-file limit. List each one under `Removed references` or
  `Repointed references` in the PR body.
- **No-durable-knowledge source with references:** it does not take the direct
  delete, because `coga delete` only removes the task directory, and a
  repaired doc needs review like any other edit. Collect every such source in
  the run into one reference-pin PR, even when every repair is a removal. That
  PR removes or pins their references and
  deletes those source tasks, and changes nothing else. It carries no `## Retro`
  marker. For a source without references use step 9.

## Isolation boundary

Run only inside a subagent whose cwd is a dedicated isolated checkout. Use the
first available shape:

1. Claude callers may supply native `isolation: worktree`.
2. A caller whose agent tool has no isolation argument (including Codex)
   creates a linked checkout with `git worktree add` under a root that is
   already writable to the session (Dream uses `<run-dir>/checkout` inside
   its `mktemp -d` run directory, and probes write access there before
   delegating), then tells the subagent to run every
   command from that exact absolute path. A Codex child takes no cwd: it
   starts in the caller's cwd. The delegation message therefore names the
   checkout's absolute path, and every shell command sets that path as its
   working directory.
3. If and only if the managed sandbox prevents writing the caller's `.git`
   branch lock, create an independent `git clone --no-hardlinks` under `/tmp`.
   Repoint its configured remote name to the caller's real remote URL; never
   leave it pointed at the local primary checkout. This fallback only works
   around a read-only `.git`: fetch, push, and PR creation still need
   network access, which the Dream agent capability preflight establishes
   before any phase runs.

Use the remote and base named by the caller. Fetch that exact ref and create a
unique temporary branch from the fresh
`<configured-remote>/<base>` tip. The subagent never
creates a second isolated checkout.

Before reading the corpus or changing anything, require the caller's absolute
repo root and prove the current checkout is different:

```bash
test "$(git rev-parse --show-toplevel)" != "<caller-repo-root>"
current_common="$(git rev-parse --path-format=absolute --git-common-dir)"
caller_common="$(git -C "<caller-repo-root>" rev-parse \
  --path-format=absolute --git-common-dir)"
```

Equal common dirs identify a linked worktree; different common dirs identify
the independent-clone fallback, whose configured remote URL must also match the
caller's. Stop if neither proof holds. Every `git checkout` and `coga delete`
command must run inside the verified checkout; never switch, stage, merge, or
dirty the operator's primary checkout's branch, index, and files.

Before any Coga command, ordinary-copy the caller's machine-local config to
`coga.local.toml` at the same repo-relative Coga OS path in the isolated
checkout and restrict it to the current user. The source is the file
`COGA_LOCAL_CONFIG` names when it is set (a recurring run's temporary
worktree has no `coga.local.toml` of its own), otherwise the caller's
gitignored `coga.local.toml`. Never symlink it, put it in the
evidence snapshot, stage it, or commit it. Stop if the caller has no valid
machine-local config or the copy fails.

The caller owns teardown because a mutating Claude subagent may retain its
worktree and Codex has no native worktree lifecycle. Leave nothing unlanded
in the checkout and report its kind, path, temporary branch, PR URLs, and
direct-delete verification. The caller verifies "nothing unlanded" against
the freshly fetched `<remote>/<base>`:
`git log <remote>/<base>..HEAD` prints nothing, and every path
`git status --porcelain` lists (none may be untracked) already matches that
tip, checked in one call:
`git diff --name-only <remote>/<base> -- <every listed path>` prints
nothing. After checking every result is durable, remove the copied
`coga.local.toml`. For a linked checkout, run `git worktree remove <path>` from
outside it and delete the caller-created temporary branch with
`git branch -d <temporary-branch>`. For an independent clone, delete only the
exact temporary clone directory. If durability or cleanup cannot be verified,
preserve the checkout for recovery and stop instead of force-removing it.

## Comparison baseline

The baseline is the caller's **current working-tree state**, captured before
delegation in a read-only evidence snapshot, plus the packaged roots
(`bootstrap/contexts/`, `bootstrap/workflows/`) available in the isolated
checkout. The snapshot must include local `<contexts-dir>`, local `coga/workflows/`, the
complete resolved task directory for every selected task (including sibling
attachments and its `events.log`), and the
caller task's live `## Findings` when present. Copies must be ordinary files,
not symlinks back to the mutable caller checkout. Load the snapshot and
packaged corpus once at the start of the run.

Use snapshot files for classification and the isolated worktree for edits. Do
not copy unrelated uncommitted caller changes into a knowledge PR. If a
warranted Retro edit overlaps a snapshot-only change and you cannot isolate the
Retro delta cleanly, stop and preserve the worktree for recovery.

Do not:

- run `git log`, `git show`, `git diff`, or `git blame` to decide what is
  already covered;
- read prior PR descriptions or commit messages for the source task;
- inspect old revisions of context files.

If a fact is present in the current file on disk, it is covered. If another
ticket already added the fact to this run's running delta, it is covered for
the rest of the run. Otherwise it is not covered. That is the only test.

## Progress on disk

This is the one Dream phase that deletes things, and until this rule existed it
was also the only phase with no on-disk progress contract: the scans append
findings and completion lines to shared files as they go (`scan-protocol`), so
a shard that dies mid-run leaves a legible partial result, while Retro's whole
outcome lived in the subagent's final message. A Retro run that stops
after pushing two of three knowledge branches, or after three of seven direct
deletes, has already changed the remote — and the caller could not tell that
from a run that never started, except by re-deriving it from `git log` and
`gh pr list`. One run only survived because its agent happened to keep an
ad-hoc progress log; that hedge is now the contract.

The caller creates a unique writable `<run-dir>` outside every checkout,
containing the read-only snapshot at `<run-dir>/evidence/` and a writable
`<run-dir>/progress.md` alongside it. Never put the progress file *inside* the
read-only evidence tree or make the evidence writable to accommodate it.
Append the `start` line before any remote mutation to verify the progress path
is writable; stop if that fails. Use `>>`, one line per event as it happens,
not batched at the end:

```
start — <slug>[, <slug> ...]
read <slug> — <extract | delete>
follow-up <slug> — follow-ups/<slug>-<n>.md
pending-delete <slug>
pr <theme | pin-references> — <url> — <slug>[, <slug> ...]
deleted <slug>
complete — <N> PRs, <M> direct deletes, <K> tickets
```

`read` is written when a ticket's classification is settled (step 6).
`follow-up` is written once per piece of a canceled ticket's remaining work,
per temporary status someone must act on, and per correction to an open
ticket, after `read` and before any deletion of that source: first write
`<run-dir>/follow-ups/<slug>-<n>.md`, holding a slash-free `title:` line, a `target:`
line naming the path or area the work touches, a `corrects: <open-slug>` line
when it corrects an open ticket, and a plain-prose
description with no `## ` heading that states the work, why it still
matters and, for a canceled source, its cancellation reason. Then append the receipt.
For a source left to Phase 6, append `pending-delete` after all its follow-up
receipts. Count it in the ticket total only, never as a direct delete.
Append `pr` when its branch is pushed and the PR exists (step 11), naming every source
task it deletes or carries knowledge from; `deleted` after each direct
`coga delete` lands (step 9);
`complete` as the run's last action before its final message, only after every
selected slug has a verified disposition recorded. The final message repeats
the completion line's numbers.

These receipts are not atomic with remote mutations: a process can die after
a delete lands or a branch/PR is published but before appending its receipt.
A `read` line without its route's required receipt means **unknown
disposition**. Before
retrying, fetch the configured remote base branch and inspect its source
path and deletion evidence; check remote branches and PRs for any published
knowledge batch. Use that inspection only to reconcile actions, not to decide
which knowledge the corpus already covers. Record verified missing receipts;
preserve the run directory and isolated checkout and escalate if the outcome
cannot be established. Do not recreate a missing source or repeat a delete or
PR creation based only on a missing progress line.

After the subagent returns or terminates, a missing `complete` line means the
caller reports the run as `partial`, with the progress contents and retained
paths. A final message alone cannot replace the receipt or justify cleanup.

## Inputs

The caller passes one or more exact done or canceled ticket slugs. The
delegation prompt must also carry the caller's absolute repo root and the
absolute read-only evidence-snapshot path at `<run-dir>/evidence/`, with its
writable sibling `<run-dir>/progress.md`. Work from the isolated repo root.
Resolve each slug to its actual task path; every task is a `<slug>/`
directory holding `ticket.md`, at any depth under `coga/tasks/`. Dream passes every eligible done
and canceled ticket in one run. In that run, Retro partitions them into
coherent PR batches.

Dream checks for live checkouts in [Phase 4](ticket.md#phase-4--retro)
before delegation. A recorded branch whose tips are all merged can still
exist. Accept that source without repeating branch discovery in the
isolated checkout, which may lack the caller's local branches. Leave the
recorded branches intact.

Required files:

- snapshot copy of each selected task's complete resolved artifact, including
  its ticket body, blackboard region, and any sibling files
- snapshot copy of the caller task's live `## Findings`, when present
- snapshot copy of local `<contexts-dir>/**/SKILL.md`
- package `bootstrap/contexts/**/SKILL.md`
- snapshot copy of local `coga/workflows/**`
- package `bootstrap/workflows/**`

If you need the filesystem path for the installed package bootstrap root, run:

```bash
python -c "from importlib.resources import files; print(files('coga.resources').joinpath('templates', 'coga', 'bootstrap'))"
```

Stop and ask if the isolated-checkout preflight or machine-local config setup
fails, the caller root or snapshot path is missing, any task slug is ambiguous,
any snapshot task is neither `status: done` nor `status: canceled`, any
required evidence file is missing,
a selected source task does not exist in the isolated base, a
single coherent theme cannot be kept within
the per-PR hard limits, or an open PR touches any file under the resolved
task directory. Stop if open PR coverage cannot be verified.

## Workflow

1. **Inventory contexts once.**
   Read all snapshot-local `<contexts-dir>/**/SKILL.md` and package
   `bootstrap/contexts/**/SKILL.md`. For each context, note its path, `name`,
   `description`, headings, and the knowledge it already covers. This inventory
   is the baseline for deciding whether ticket knowledge is new.

2. **Inventory procedure contexts once.**
   Read all snapshot-local `coga/workflows/**` and package
   `bootstrap/workflows/**`, and note which procedure contexts each step
   attaches through `contexts:`. For each procedure context in the step 1
   inventory, note the process it already covers. This inventory is the
   baseline for deciding whether ticket knowledge belongs in a procedure
   context and whether the process is already covered.

3. **Read ticket evidence one ticket at a time.**
   For each selected slug, read its snapshot ticket (body + blackboard region),
   relevant sibling files from its resolved artifact, its `events.log`, and the
   snapshot `## Findings` supplied by Dream
   when present.
   Extract candidate durable knowledge: domain facts, repo conventions, sharp
   gotchas, durable decisions, corrected assumptions, known failure modes, and
   boundaries future agents should inherit. Apply **Unresolved adjacent bugs**
   above to parked follow-up findings, **Current facts, not ticket history**
   and **Corrections to open tickets** to every candidate, **Done is a status, not a receipt**
   to each claimed fix of a done ticket, and **Canceled tickets** to each
   canceled ticket, before classifying any ticket as carrying no new
   durable knowledge. Read the ticket files themselves —
   do not consult git history, prior PRs, or old revisions for any of this.

4. **Maintain the running delta.**
   As you accept new knowledge from a ticket, add it to an in-memory run delta
   before reading the next ticket. Compare later tickets against the original
   corpus plus that delta. The delta spans the whole run, across every PR
   batch: if two tickets teach the same fact, only the first contributes a
   knowledge edit, even when the two tickets land in different PRs.

5. **Partition the run into coherent PR batches.**
   Process every slug passed to the run — there is no per-run ticket cap. After
   reading the evidence, group the tickets that hold new knowledge into
   coherent PR batches and open one PR per batch. Each PR batch may include at
   most five source tickets, touch at most three knowledge files, and create at
   most one new context file; all of a batch's extracted facts must
   fit one obvious theme or one existing context area. Treat a batch as
   too broad when it would touch unrelated `coga/*` topic areas, touch both
   fact and procedure contexts for unrelated reasons, create more than one new
   context file, or need "and" in the PR title to describe the knowledge
   change. Split a too-broad batch into more PRs rather than dropping tickets —
   the run still covers every slug. If a single coherent theme cannot fit
   within one PR's limits, stop and ask.

   Tickets with no new durable knowledge are not a batch theme — they are not
   extracted and not bundled into any knowledge PR. Run the **Inbound
   references** search for every source task on the base. For a
   no-durable-knowledge source on the base, use the reference-pin PR when
   referenced. Otherwise follow step 9.

6. **Classify each candidate.**
   Use this table:

   | Classification | Action |
   | --- | --- |
   | Already covered | Drop; mention only in notes if important. |
   | New detail for an existing context | Patch the smallest fitting context block. |
   | New coherent topic | Create a focused context under `<contexts-dir>/<namespace>/<name>/SKILL.md`. |
   | Duplicate or stale existing context | Merge, rewrite, or delete the obsolete block/file. |
   | Repeatable process knowledge | Update an existing procedure context, or create a focused one if none fits. |
   | Unresolved adjacent bug | Preserve the actionable finding as a known failure mode in a fitting context. |
   | Unshipped scope | Preserve the missing scope as a known failure mode in a fitting context. Omit the claimed fix. |
   | Correction to an open ticket's plan | Write a follow-up with `corrects:`. Edit a context only if the fact is useful outside that ticket. |
   | Temporary status | Write a follow-up when someone must act; otherwise drop. |
   | One-off execution detail or ticket outcome | Drop. |

   "New and useful" means a future launched agent would make a better decision
   because this knowledge is present. Do not preserve facts that are already
   obvious from the code, only mattered during the finished task, or are merely
   lifecycle bookkeeping.

7. **Edit knowledge blocks once.**
   Keep edits readable and reviewable. Prefer a small targeted patch to a broad
   rewrite. Create a new context only when no existing context can carry the
   knowledge cleanly. Create a new procedure context only when the ticket
   contains repeatable process instructions and no existing one can carry them
   cleanly. Delete a context block only when it is obsolete, duplicated, or
   replaced by the new edit.

8. **Record the Retro markers for knowledge-bearing tickets.**
   For each source task on the base that contributed new durable knowledge, append or update
   exactly one `## Retro` section in its `ticket.md` blackboard region:

   ```markdown
   ## Retro

   status: processed
   skill: retro/done-ticket
   result: knowledge-pr
   title: <PR title>
   ```

   Reserve markers for these sources. Never open a marker-only PR that
   writes the marker and leaves the directory in place.

9. **Delete processed sources on the base.**
   Before any deletion, verify that every unresolved adjacent bug and every
   unshipped scope is preserved as required above, and that every piece of a
   canceled source's remaining work, every temporary status someone must act
   on and every correction to an open ticket has its `follow-up` receipt. A source with an uncovered
   bug or unshipped scope cannot take the direct-delete path, even when it
   contains no other durable knowledge.
   A source task that contributed new durable knowledge is deleted inside the PR
   that records its `## Retro` marker, after recording that marker — in its
   theme's knowledge PR, together with the repair of its inbound references.
   A no-durable-knowledge source task with inbound references is deleted in the
   reference-pin PR, together with those repairs. Include every follow-up
   for a PR source in that PR's body (see **PR Body**).

   For an unreferenced source with no new durable knowledge but with
   follow-ups, record `pending-delete <slug>` and leave the source intact. Dream
   deletes it in Phase 6 once every correction has a disposition and all
   other follow-ups have owners.

   Only an unreferenced source with neither new knowledge nor follow-ups is deleted
   **directly** from a clean, unique temporary branch based on the freshly
   fetched base. Run `coga delete <slug>` (it moves each `events.log` in the
   task directory to `coga/log/retired/<ref>.log`, removes the directory and
   writes no log line), review the deletion, and make a path-limited Git
   commit for it. Every deletion commit, in a PR or direct, also adds each
   deleted source's `coga/log/retired/<ref>.log` with `git add -f` (an
   ignore rule such as `*.log` may match it), so its history survives. Use the
   caller's approved Git handoff and stop if any operation fails. Leave
   unpushed work available for recovery. Use `git restore` to recover files
   from history.

10. **Self-review the diff.**
   Confirm each knowledge PR changes only context files,
   the exact source task directories that contributed knowledge, and inbound
   reference repairs, unless the human explicitly asked for something else.
   Confirm every knowledge-bearing source on the base is deleted in exactly
   one PR, every no-durable-knowledge source on the base is routed to direct
   deletion, pending deletion or the reference-pin PR. Re-run
   the inbound-reference search against each branch, and against the tree before
   each direct delete. It must find no live-tree reference to any task that the
   branch or delete removes.

11. **Open the PRs.**
   Work only in the caller-provided isolated checkout; do not create a second
   checkout. For each coherent knowledge batch, branch off
   `<configured-remote>/<base>` inside it with
   `git checkout -b codex/retro-<ticket-slug>-knowledge \
   <configured-remote>/<base>` for a single source task or
   `codex/retro-<theme>-knowledge` for a multi-ticket batch, make that batch's
   edits and source-task deletions there, commit, push, and open the PR, then
   return the isolated checkout to the configured remote control ref for the
   next batch. Title each knowledge PR for its knowledge change, not the act of
   running Retro. Prefer
   `New context: <finding>` or `New procedure: <finding>`. When the run has
   referenced no-durable-knowledge tickets, open the reference-pin PR the same
   way, from a unique `codex/retro-pin-references-<run-id>` branch, titled
   `Clean up links to deleted tickets`. Never reuse another run's branch. After
   pushing the knowledge branches, perform only step 9's direct deletions
   from the isolated checkout's clean temporary branch. Never branch-switch or refresh the
   caller's checkout.

12. **Hand PR FYIs to the caller.**
   Do not run `coga slack` here: it appends a log line in this isolated
   checkout, where the line lands only if the temporary branch is pushed, and
   the caller's verification then finds the checkout dirty. Each `pr` receipt
   in `progress.md` is the handoff. If Slack is configured, the caller posts
   one short message per PR from its own checkout, useful without opening
   GitHub: `<PR title>. PR: <url>`.
   Append `complete`. Include the direct-deleted tickets, any
   reference-pin PR and every follow-up file in the result.

## PR Body

Knowledge PR — use this shape:

```markdown
## Summary
- Extracted durable knowledge from done or canceled ticket(s): `<slug>`, ...
- Updated/created/deleted: <short file list, including deleted source tasks>.

## Source
- Tickets: deleted `<task-dir>`, ...
- Markers: PR history for each deleted ticket records its `## Retro`
  with `status: processed`.

## Classification
- Moved into context: <bullets>
- Moved into procedure context: <bullets or "none">
- Unresolved adjacent bugs: <finding and target context, or "none">
- Unshipped scope: <ticket, missing scope, and target context, or "none">
- Removed references: <file → what was removed, or "none">
- Repointed references: <file → permalink OID, or "none">
- Already covered: <bullets or "none">
- Dropped as one-off: <bullets or "none">

## Test Plan
- Reviewed context diff against ticket evidence, the existing knowledge
  inventory, and the per-PR coherence limits.
```

For both PR types, include a `Follow-ups` section whenever any source has
follow-ups. Copy each follow-up's `corrects:` line when present and its
full title, target and description under its source slug into the PR body at creation. Never link to scratch.

Include the applicable Source bullets. The reference-pin PR uses the same shape. Its Summary names the
no-durable-knowledge tickets, its Source omits the Markers bullet (there are no
markers), and its Classification lists only the `Removed references` and
`Repointed references`. Its
Test Plan records the repeated inbound-reference search and verification that
each permalink resolves the original source task.

Other no-durable-knowledge sources on the base use step 9.

## Quality Bar

Each knowledge PR should make future task prompts better, and must stay small
enough to review and describe with one clear title — that is what the per-PR
limits protect. Splitting a run into several focused PRs is correct; a single
sprawling PR is not. A ticket with no new durable knowledge contributes no
knowledge edit. It leaves via direct or pending deletion when unreferenced
or through the reference-pin PR when referenced. Never open a
marker-only PR.
