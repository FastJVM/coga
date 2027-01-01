---
schedule: "0 9 * * 1"
schedule_comment: "Every Monday at 9am — Coga's generic ticket cleanup pass"
title: "Dream"
# Dream runs interactively: it writes live console progress, delegates to
# subagents, and exercises agent judgment. A weekly `coga recurring` run
# creates and launches the Dream task when its schedule is due; `coga dream`
# (alias for `coga recurring launch dream`) creates and launches it now.
---

## Description

Run the Dream cleanup pass for this Coga repo.

This template owns Dream's procedure and contract. With no `workflow:`,
it runs as `recurring/body`. The alias `coga dream` launches this recurring
template.

Dream is Coga's generic cleanup pass. It runs in two halves. The **decide**
half reads the whole repo while it is still intact and classifies every
housekeeping repair and knowledge change worth making. The **execute** half
turns those decisions into reviewable PRs, tracked tickets, and safe
repairs. Every Dream finding ends in a durable artifact — a PR, a ticket,
or a recorded marker. Completion deletes this task and its blackboard.

Dream is not REM. Repo/user-specific recurring maintenance belongs in a
separate REM task under `coga/recurring/`, with its own cadence, phase
order, and output conventions.

### Definition directory

Dream's phases read supporting files that sit beside this template in its
effective definition directory: `validate-drift/` and
`cleanup-orphan-markers/` (each a `run.py` worker with a `README.md`
contract), `scan/scan-protocol.md`, `scan/knowledge-scan.md`,
`scan/contract-audit.md`, and `retro-done-ticket.md`. Recurring creation
copies none of them beside this task, so never look for them here. Before
Phase 1, from the checkout root and with the Python interpreter that runs
`coga`, print the directory once:

```
python -c 'from coga.config import load_config; from coga.recurring import resolve_template_source; s = resolve_template_source(load_config(require_user=False), "dream"); d = None if s.error else s.definition_dir; print(d) if d else exit(s.error or "dream has no definition directory")'
```

It prints the packaged definition, or a full local `coga/recurring/dream/`
override when one exists; a state-only local carrier holds no definition and
does not count. Keep the printed absolute path as `<dream-dir>` for every
phase below. A non-zero exit fails the run before Phase 1: record its error
and escalate as the preflight does.

### Console Progress

Write short progress updates to the console before and after each phase:
agent capability preflight, validate-drift, knowledge scan, contract audit, Retro pass,
cleanup-orphan-markers, disposition, and the final status mark. Include the
command or file path being
acted on and the result count when available. For the sharded scan phases, say
how many shards were launched and how many wrote a completion line. If a phase
is skipped, say why.
The blackboard is this run's record of what happened; console progress is for
the human watching it happen. Neither is durable — that word belongs to the
PRs, tickets, and markers a finding has to end in.

### Run order

Dream runs six phases in order. Phases 1–3 **decide** — they read the repo and
record what to change. Phases 4–6 **execute** — they make the changes. Deciding
before executing is deliberate: the knowledge scan and contract audit read the
corpus while every done and canceled ticket still exists (Phase 4 may delete
the eligible ones), so nothing is missed, and their findings steer the Retro pass.

1. **validate-drift** — deterministic repo hygiene (edge worker).
2. **knowledge scan** — sharded corpus read; classifies every finding.
3. **contract audit** — sharded check of the contract surface against code
   reality.
4. **Retro** — retires every eligible done and canceled ticket in one
   pass, carrying forward durable knowledge and remaining work.
5. **cleanup-orphan-markers** — delete-only orphan cleanup (edge worker).
6. **disposition + run summary** — routes every finding to a durable home.

This body is the dispatch contract. Do not auto-discover procedures, scan a plugin
folder, or invent another maintenance phase during the run. Adding or removing
a Dream phase is a normal change to this template. A phase failing does not
permit a replacement: record the result and continue only with later phases
whose inputs do not depend on the blocked one. If a repo wants a different
maintenance loop, make another task with its own body and ordered phase list.

Destructive actions must be deterministic, narrow, and explicitly named
in the phase contract's `May change`; otherwise propose the change for
review. Missing or failed phases grant no substitute action.

The two deterministic phases (1 and 5) run Python workers directly from
this Dream task. Before each run, read the worker's
`<dream-dir>/<name>/README.md` `## Worker Contract`, keep reads and writes
inside its declared scope, then invoke the exact command below with the
Python interpreter that runs `coga`. The command runs
`<dream-dir>/<name>/run.py`. The worker inherits this task's
`COGA_TASK_*` context, writes its `## Dream Skill: <name>` section directly to
this task's blackboard, and never advances this task. A worker that is missing
or cannot run is a failed phase, not permission to substitute another command.
Do not create child worker tasks.

### Agent capability preflight

Run this once, from Dream's checkout, before Phase 1. The execute half
uses Git and GitHub for the isolated Retro changes. Determine the remote
and base from the repository's Git and GitHub configuration, then check the
capabilities before starting the decide half.

1. **The Git common dir is writable.** Resolve
   `git rev-parse --path-format=absolute --git-common-dir`, create a uniquely
   named probe file in that directory (for example
   `mktemp "<common-dir>/coga-dream-preflight.XXXXXX"`), then remove it. A
   permission-bit check does not count, and the probe never uses a Git lock
   name.
2. **The remote is reachable.**
   `git ls-remote <configured-remote> <base>` succeeds.
3. **The GitHub CLI is authenticated.** `gh auth status` succeeds.

Print one console line with the result, for example
`preflight: git-common-dir ok, remote ok, gh ok`. If any check fails, the
preflight fails before Phase 1: do not start Phase 1 or any later phase. Name
the missing capability and the failing command's error, and point at the
agent sandbox grant recipe in the `coga/sandboxes` topic, under
`## Restricted sandboxes`. Then escalate per this prompt's Session conduct
layer: attended, ask the human and wait; unattended, run
`coga block --task <this-dream-task> --reason "<missing capability>; see the
coga/sandboxes Restricted sandboxes recipe"`. A sandbox grant takes effect only
in a new agent session, so after fixing it the human relaunches Dream. An
agent with ordinary machine access passes all three checks unchanged.

### Phase 1 — validate-drift

Read `<dream-dir>/validate-drift/README.md`, then run
`python "<dream-dir>/validate-drift/run.py"`.
The worker runs the same deterministic surface as `coga validate --json`,
classifies every issue, and appends `## Dream Skill: validate-drift` to this
task's blackboard.

The worker's default safe-repair pass runs `coga validate --json --fix`
repo-wide. It appends a missing blackboard fence and rendered region to the
task directory's `ticket.md`, preserving its frontmatter and body. It also
deletes orphan launch tmp areas in the out-of-checkout launch work root. The validator
reports successful deletions as machine-local `orphan-tmp` fixes, which the
worker excludes from commits. It reports failed deletions as warnings.

The worker's three buckets are inputs to Phase 6, not results. `direct-fix`
repairs land in the safe-repair pass; Phase 6 routes `pr-proposal` issues to
proposal PRs or covering tickets; `human-needed` issues are routed to hygiene
tickets, one per validator `kind`, by the Phase 6 rule below. The
`## Dream Skill: validate-drift` section disappears with this task when the
run completes, so an issue left only there was never reported.

### Decide-half scan mechanics (Phases 2 and 3)

Both decide-half scans are read-only sweeps over this repo's own corpus — which
is Coga's in the Coga source repo and the client's own knowledge, never the
installed Coga OS files, in a client repo — and both run the same way: **bounded shards writing durable findings to disk**, never one
subagent sweep whose result arrives only in its final message. The corpus is
larger than a subagent can hold, and a scan that stops early after delivering
nothing is indistinguishable from a clean repo. Run each scan like this:

0. **Decide the repo identity once per run**, before the first scan directory
   exists: this checkout is the Coga source repo when
   `src/coga/resources/templates/coga/` is a directory under the checkout
   root, and a client repo otherwise — the test the protocol's "Repo identity"
   section owns. Keep the verdict for both phases; no shard and no later phase
   re-derives it. In a client repo also run the protocol's Rule A block once,
   under the interpreter that backs the active `coga`, and keep its owned-path
   list; a non-zero exit is a failed run of both scans (`partial`, with the
   block's stderr and a `human-needed` line in the run summary), never an
   empty owned set.
1. **Create the scan directory** in this launch's scratch directory,
   `$TMPDIR`, which Coga points at a token directory it holds locked for the
   whole launch and removes when the launch ends. Never use bare `/tmp` or
   `mktemp -d` without `$TMPDIR`: storage outside the launch scope can be
   reaped underneath a long run, which silently empties a live scan. Never
   write it inside the checkout. Create one directory per phase, named for the
   phase's scan file (`knowledge-scan`, `contract-audit`):
   `mkdir -p "$TMPDIR/dream-scans/<phase>"`. Keep its absolute path.
   Both scans and the shard subagents follow
   `<dream-dir>/scan/scan-protocol.md`, which defines the directory's
   `manifest.md`, `index.md`, `findings.md`, and `progress.md`. Immediately
   create all four as empty regular files before indexing or launching any
   shard. `findings.md` must exist even when every shard reports zero findings;
   absence is never a clean result.
2. **Index and shard.** Size the phase's corpus portably with
   `find <paths> -type f -name '*.md' -exec wc -c {} \;` — do not use GNU-only
   `find -printf`. Enrich those sizes with the compact routing metadata the
   phase's scan file names and write the full index to `index.md`, with
   `repo-identity: client | coga-source` as its first line. In a client repo,
   subtract the Rule A owned-path list from the corpus **as you write the
   index** — this is the only place the exclusion happens, so no shard needs a
   filter — and write `excluded-coga-owned: <N>` as the second line so the
   decision is auditable. In the Coga source repo apply no exclusion: the index
   gains the identity line and its corpus paths are unchanged. Then build the
   phase's ownership + evidence assignments at no more than 150 KB across
   at most 40 distinct files, keeping a task directory's Markdown together. A
   file is never split across two owning shards; the one departure from
   whole-file ownership is the protocol's **ranged ownership** for a file over
   the 60 KB whole-read limit, which stays with a single owner and is priced at
   its declared allowance rather than its full length. Append one attempt-1
   shard row per assignment to `manifest.md`.
3. **Run the shards.** Delegate each shard to a subagent, passing the
   absolute paths of the phase's scan file and `scan-protocol.md` under
   `<dream-dir>/scan/`, the scan directory's absolute path, the shard id, and
   that shard's exact paths. Shards append to the shared `findings.md` and
   `progress.md`; they do not report findings back through their final message.
   Start every shard subagent with a **fresh context**: the delegation message
   is self-contained and the subagent inherits none of this conversation
   (codex: `spawn_agent` with `fork_turns: "none"`; its default forks the
   whole history and spends the shard's budget before it reads a file). Run
   the shards in **waves** no larger than the agent's concurrent-subagent
   limit (codex: 3), and let each wave join — every subagent in it has
   returned — before launching the next. A wave's join only frees slots:
   manifest rows not launched yet are pending, not missing, and never retry
   candidates.
4. **Reconcile before believing the result.** A subagent has *returned* when
   its final answer has been delivered to you. Reconcile only at the barrier,
   once per attempt, after every wave of that attempt has joined and every
   shard subagent you launched for it has returned; a
   shard that goes idle after writing its completion line has finished, and a
   mid-flight read of `progress.md` cannot tell that apart from a shard that
   has not written yet. Compare the active leaf shard rows in `manifest.md`
   against the **set of distinct shard ids** that wrote
   `<shard-id> complete — <N> findings` to `progress.md`. Count distinct shard
   ids, never completion lines: `progress.md` is append-only and shared, a
   shard can append its line twice, and a duplicate can make the line total
   reach the leaf count while a leaf is genuinely missing. `0 findings` is an
   explicit, valid result, and a shard with no line at all is a shard that
   never returned. Do not treat a missing line as zero findings.
5. **Retry once, then report honestly.** For any missing or `incomplete`
   assignment, append a manifest `supersede <parent> -> <children>` row plus
   smaller attempt-2 child rows and retry those leaves once, in waves as in
   step 3. If an attempt-2
   leaf still does not complete, the phase result is `partial`: merge the
   findings that did land (step 6), and record the unread paths and a
   `human-needed` line in the run summary. The scan directory is launch
   scratch and is gone when the launch ends, so everything a human needs from
   a partial scan goes on the blackboard.
6. **Merge into the blackboard.** Read `findings.md` and merge it into this
   task's `## Findings`, de-duplicating across shards — two shards may describe
   one underlying issue from different evidence; re-read a named file when you
   are unsure whether two findings are the same. Group the `extract` findings by
   the context area they touch.

Merge a phase's findings into the blackboard before the launch ends; Coga
removes the scan directory with the launch scratch. Report each scan's result as
`reported` with the shard and merged finding counts, `no-op` when every active
leaf completed and the de-duplicated findings across all attempts total zero,
or `partial` when any active leaf did not complete. Superseding a shard changes
the coverage check; it never discards findings that shard already appended.

### Phase 2 — knowledge scan

Shard this phase to subagents that follow
`<dream-dir>/scan/knowledge-scan.md`, using the scan mechanics above. This decide-half scan happens before
Phase 4 so done- and canceled-ticket evidence is still available.

Merge the shards' findings into this task's blackboard under `## Findings`;
Phase 4 reads that section when batching knowledge PRs. Keep each `extract`
finding's `source:` line, each `gap` finding's `owner:` and `corrects:` lines
when present, and every `owner: coga` line on any class through the merge.
Phase 6 routes on them.

### Phase 3 — contract audit

Shard this phase to subagents that follow
`<dream-dir>/scan/contract-audit.md`, using the scan mechanics above. This decide-half audit complements
Phase 1's deterministic repo-hygiene check.

Merge the shards' findings into this task's blackboard under `## Findings`,
alongside the Phase 2 findings; Phase 6 reads that section when routing
proposal PRs.

### Phase 4 — Retro

Extract durable knowledge from terminal tickets and pass their follow-ups
to Phase 6: remaining work from canceled tickets, temporary status someone
must act on, and corrections to open tickets. This pass processes **every eligible
done and canceled ticket in a single run** — there is no per-run ticket cap
and nothing is deferred to a later run. One corpus read with one running delta
across all tickets is both cheaper than repeated capped runs and better at
de-duplicating repeated facts. Dream is the scheduled retirement path for both
statuses. Deletions in reviewable PRs land when those PRs merge.

A done or canceled ticket is eligible when it passes the source checks below
and:

- its resolved task directory under `coga/tasks/` still exists; and
- its blackboard `## Dev` section records no **live checkout**. Check every
  real `branch:` line. For these probes use the ticket's recorded `remote:`
  and `base:`, defaulting each missing field to Dream's configured value.
  Collect the OIDs for the exact `refs/heads/<branch>` from both
  `git for-each-ref --format='%(objectname) %(refname)' refs/heads` and
  `git ls-remote --heads <remote> refs/heads/<branch>`. A branch absent
  from both places does not block Retro.

  A branch found in either place is live unless **every tip** is an
  ancestor of the freshly fetched `<remote>/<base>`. Fetch any missing
  remote tip and run `git merge-base --is-ancestor <tip> <base-oid>` for
  each distinct OID, even when local and remote tips differ. Only exit 0
  proves ancestry. An unmerged tip or a failed probe blocks Retro.
  A merged head left on the remote holds no unique work. A squash or
  rebase often leaves the original tip outside the base history, so it
  stays live.

  For an older ticket with a `worktree:` line, resolve the path relative
  to this repository's root. An existing path blocks
  Retro unless it is a primary checkout. Use `git -C <path> worktree list
  --porcelain` to identify the primary checkout and check exact local branch
  names in that repository too, including when it is a separate clone.
  Absent, empty and placeholder values such as `(not yet created)` do not
  block Retro. A probe that cannot answer (an unreadable branch list, an
  unreachable remote) counts as live; and
- no open PR touches any file under that resolved task directory. Check
  changed paths, including attachments, renames and deletions. If PR coverage
  cannot be verified, skip and report the ticket as `human-needed`; and
- it is not a recurring run (`recurring/<name>`). A finished run is deleted at
  completion; one still on disk is an open run, a pending exit handoff or a
  closed run the next sweep deletes, not Retro input.

Eligibility gates are the same for both statuses; the status only changes
which Retro review rules apply. A done or canceled ticket with a live
checkout, or with an open PR editing its directory, is skipped, not Retro
input. Do not delegate it to Retro and do not invoke `coga retire` from
Dream. Leave the ticket and its `## Dev` evidence on disk so the human can
manage the checkout with Git; a later run retires it once the checkout is
gone, or the human retires it sooner with `coga retire <slug>`. List each
skipped live-checkout ticket, with its status and the live branch or path, as
retirement debt in the run summary, and each open-PR skip with its PR. After
retirement removes the source ticket, the ordinary existence gate excludes it
from Dream's candidate set.

A ticket whose directory is already gone is not a candidate; git history holds
its record. A processed `## Retro` marker on a still-present directory does not
settle the ticket. Check for an open PR before considering it again. Do
not infer completion from branch names, stale comments, or old Dream notes —
apply all the eligibility gates above.

`<dream-dir>/retro-done-ticket.md` owns extraction, the canceled-ticket
review, and the disposition of sources present on the base. Unresolved adjacent bugs or unshipped scope are durable knowledge
unless the owning corpus already preserves them.

Fetch the configured remote base before selecting sources or creating the
isolated branch. For each candidate, resolve the exact slug to its
repository-relative task directory. Use
`git ls-tree <remote>/<base> -- <resolved task path>` with the literal path
to check whether it exists on that base. A successful empty result establishes
absence. Report a candidate absent from the base as `human-needed`, naming
the slug and path that need reconciliation, leave it in place and omit it
from the delegation. Record a failed Git probe as `human-needed` and leave the
affected ticket in place. If no tickets qualify, skip delegation and record
the deferrals and unresolved tickets in the run summary.

Before delegation, create a unique writable temporary run directory outside
every checkout. Copy the live Retro inputs into its read-only `evidence/`
snapshot: every eligible resolved task artifact (the complete
task directory, including sibling attachments
and its `events.log`), local contexts and workflows, and this Dream task's
current `## Findings`. Use ordinary copies, not symlinks back to Dream's
mutable checkout. Create a writable `progress.md` alongside `evidence/`, not
inside it. Pass the snapshot path and Dream's absolute repo root to the
subagent so Phases 2–3 and other uncommitted evidence are not lost when the new
worktree starts from a commit.

Pass `## Findings` to Retro as it stands, `owner: coga` lines included, and
tell the subagent in the delegation prompt: a finding marked `owner: coga` is
knowledge whose source of truth is the Coga package, not this repo, and Retro
must not write that fact into a local context — Phase 6 routes it
upstream. Everything else the same ticket holds is extracted as usual, so a
ticket that teaches one local fact and one Coga-owned fact contributes the
local one and still gets deleted like any processed done ticket. The
Retro file carries the matching rule; the prompt line is what
makes it fire. In the Coga source repo no finding carries the mark and the
handoff is unchanged.

Delegate the entire Retro pass to one subagent in a dedicated **isolated git
checkout**: the subagent reads `<dream-dir>/retro-done-ticket.md` and runs
Retro there over `<slug> [<slug> ...]`, every eligible slug. Start it with a fresh context and a self-contained
delegation message, as for the scan shards (codex: `fork_turns: "none"`).
Base the checkout's unique temporary branch on the tip fetched for source
selection. Use native
`isolation: worktree` when the agent supports it; otherwise create a temporary
linked checkout with `git worktree add` at `<run-dir>/checkout`, inside the
temporary run directory above, which is already writable to this session.
Before delegating, check write access there by creating and removing a
uniquely named probe file in the new checkout; if that fails, preserve the
paths and escalate as the preflight does. An agent without native isolation
(codex) starts the subagent in Dream's cwd, so the delegation message names
the checkout's absolute path and tells the subagent to run every shell command
with that path as its working directory. If
the managed sandbox makes the primary `.git` metadata read-only, use an
independent `git clone --no-hardlinks` under `/tmp`, repointed to the configured
real remote, instead. Do not run Retro in Dream's checkout or fall back to an
unisolated subagent. Before any Coga command, ordinary-copy the caller's
machine-local config to `coga.local.toml` at the same repo-relative Coga OS
path in the isolated checkout; never symlink, snapshot, stage, or commit it.
The source is the file `COGA_LOCAL_CONFIG` names when it is set (a recurring
run's temporary worktree has no `coga.local.toml` of its own), otherwise the
caller's gitignored `coga.local.toml`. Retro verifies the
checkout boundary before reading evidence, loads the snapshot/corpus once,
carries one running delta, and partitions coherent PR batches within the hard
limits (≤5 source tickets, ≤3 knowledge files, ≤1 new context file, one
theme). It first appends a `start` line to the writable `progress.md`, before
any remote mutation, then records each classification, follow-up, pending
deletion, opened PR and landed direct delete, and finally `complete`. Read that file
when the subagent returns or terminates, before removing any paths. A missing
required `pr`, `pending-delete` or `deleted` receipt means the outcome is unknown:
the remote mutation may have succeeded before
the worker stopped. Follow the Retro file's reconciliation checks against the fresh
remote base branch and branch/PR state before retrying. Without `complete`,
report the phase as `partial` with the file's contents and preserve the run
directory and isolated checkout for recovery; a final message alone does not
establish completion.

Retro hands PR FYIs back as `pr` receipts in `progress.md` and never runs
`coga slack` in the isolated checkout (Retro step 12). After it returns, Dream
posts each FYI from its own checkout with
`coga slack --task <this-dream-task>`, which appends the audit line locally.

Retro also never files or edits other tickets in the isolated checkout. For a
canceled ticket's remaining work, a temporary status someone must act on or a
correction to an open ticket it writes a `follow-up` receipt in `progress.md`
naming the source slug and a follow-up file under `<run-dir>/follow-ups/`
that holds the proposed title and description. Before removing the run
directory, copy each one into this task's `## Findings` as a `gap` finding
with `target:` and any `corrects:` line from the file,
`follow-up-of: <source-slug>` and the file's
title and description verbatim. Phase 6 reconciles and files every such gap.
A scratch file or this blackboard alone cannot justify deletion. For each
source with follow-ups, verify one of two outcomes before cleanup:

- A knowledge or reference-pin PR deletes the source and its body includes
  every follow-up in full, so the work survives an interrupted run.
- Retro recorded `pending-delete <slug>` and left the unreferenced source
  with no new knowledge intact for Phase 6. Copy that receipt alongside its
  findings. Only these sources can be deleted by Dream itself.

For sources present on the base, a ticket that contributed durable
knowledge is deleted in its theme's knowledge PR, which also records its
`## Retro` marker. For an unreferenced ticket carrying no durable knowledge
and no follow-ups, follow Retro's local deletion and explicit Git handoff. Recovery is via
`git restore`. Retro never opens a marker-only PR. Retro also searches tracked
files for durable references to each source task on the base, such as a README
or doc link on `blob/<base>`. Before a deletion lands, a PR removes each one
that only gives provenance and pins to a commit permalink each one the reader
needs. A no-durable-knowledge ticket with such a
reference therefore leaves in the run's reference-pin PR, not by direct
delete. The Retro file's **Inbound references** section owns the rule. The
eligibility gates above do not cover it.

After the subagent returns, fetch the remote base branch and verify:

- every PR branch is pushed and the PR is open against that base, or the PR
  has merged into the fetched base;
- every direct delete is present on the remote base branch;
- the isolated checkout holds nothing unlanded, by the check the
  Retro file's **Isolation boundary** defines;
- every `follow-up` receipt is copied into `## Findings` and its source
  has the verified PR or pending deletion described above.

After these checks pass, remove the copied `coga.local.toml` and explicitly
remove the linked worktree and its temporary branch, or delete the exact independent-clone
directory. After recording the verified outcome on Dream's blackboard, delete
the temporary run directory (snapshot and progress file) too. Agent-native
cleanup is not guaranteed after a mutating run.

If durability or cleanup cannot be verified, or Phase 4 is `partial`, stop
deleting and preserve the run directory, the isolated checkout, and
its temporary branch, because they may hold the only copy of the work. Record
under `### Stranded Retro work` on this task's blackboard the temporary branch,
the checkout or clone path, the run directory, the commits it holds
(`git log --oneline <remote>/<base>..<branch>`), the unlanded paths
(`git diff --stat <remote>/<base>...<branch>` plus uncommitted
changes), and the affected slugs. Record the exact commands a human runs to
reconcile the receipts, recover from the snapshot if needed, and remove
the temporary paths after verification.
This run then ends blocked, never `done` — see the closing rule under
`### Slack`.

Summarize each knowledge PR, the directly-deleted no-knowledge tickets, the
canceled tickets, every source's follow-ups (distinguish pending deletions from
landed ones), the skipped
live-checkout and open-PR tickets, and unresolved ordinary tickets in this
run's blackboard.

### Phase 5 — cleanup-orphan-markers

Recovery path for done tickets whose blackboard carries a processed Retro
marker from a knowledge PR but whose task directory was not deleted by that
PR. Phase 4 knowledge PRs delete the source directory in the same PR, so this
pass should usually find nothing. Retro adds no marker to a ticket with
no new knowledge. The gate still excludes any `result: no-new-durable-knowledge`
marker left behind by an older run.

Read `<dream-dir>/cleanup-orphan-markers/README.md`, then run
`python "<dream-dir>/cleanup-orphan-markers/run.py"`.
The worker detects cleanup candidates and gates deletion through
`coga run delete-task` (`coga/tickets/discovery`, "Deleting a task"). Until
its cleanup PR-dispatch wiring is finished the worker reports `human-needed`
and deletes nothing.

For each candidate, cleanup must open a PR that deletes only the resolved task
directory under `coga/tasks/`. The deletion goes in the PR, not the working
tree, so a human can review it before merge. Cleanup gate:

- the marker is present in the task directory's `ticket.md` blackboard region;
- the marker does not have `result: no-new-durable-knowledge`;
- no open PR is currently editing that task directory;
- the exact task slug is known; do not use prefix matching for deletion;
- the PR deletes only that resolved task directory;
- the PR body states that git history is the audit trail.

Result line: `pr-opened` when the PR is opened. If any gate is unclear, write
`human-needed` instead of opening the PR. Do not auto-merge.

### Phase 6 — disposition + run summary

Every Phase 1 `pr-proposal` or `human-needed` issue, Phase 2 or 3 finding
and Phase 4 follow-up gets a durable home. The `## Findings` and
`## Dream Skill: validate-drift` blackboard sections are an index of what Dream saw, not where decisions go to
rest — this task is retired and its blackboard with it. A finding whose only
record is this blackboard was lost, not reported.

**Filing rules for every ticket Dream creates.** File at the top level:
`coga create "<title>" ...` with no `/` in the title; put paths in the
description. Dream never files
into a parked (`_`-prefixed) directory such as `coga/tasks/_v2/` — parking is
the human's decision, made after reading a ticket, and a Dream ticket parked
there by construction decays unread. The `--description` names the Dream run (period, phase, shard) and the
target path or validator `kind`, so a later run can find the owner by grep.
Before any `coga create`, search for an existing owner (the per-class rules say
what to search for): an open ticket — any status but `done` or `canceled` —
whose title or body already covers the finding is the owner. Create nothing for
an owned finding; report it as "already ticketed as `<slug>`" in the run
summary. Dream does not edit another ticket's body or blackboard to add
members or evidence; **Corrections to open tickets** below is the one
exception. Wherever a rule below files a `code/with-review` ticket,
first check `[agents.*]` in `coga/coga.toml` and `coga.local.toml`: in a
one-agent repo — only one agent configured, or three or more with no `peer =`
on the main agent — file it with `code/with-self-review` instead.

**Phase 1 blackboard state edits.** `large-blackboard` is a `human-needed`
owner-directed state edit, even when an older recipe lists it in `PR Proposal`.
Reroute those entries
here before applying the PR-proposal rule. Read `coga/blackboard` for the
remedy: done and canceled tickets follow Phase 4's Retro/retirement split, and a recurring
writer's own state goes to that writer's owner. Do not create slimming tickets
for done or canceled tickets. For live tickets needing cleanup or an owner decision,
apply the grouping and ownership rule below to file or reuse a
`brief-for-human` ticket with no branch or PR requirement. The owner can edit locally and share changes through ordinary Git. Dream does not rewrite another ticket's blackboard.

Route the remaining Phase 1 `human-needed` issues by validator `kind`, one ticket
per **systematic class**, never one per issue:

- Machine-local kinds — `missing-user`, `unset-secret-env`, `slack-*`,
  `github-*` — describe the operator's environment, not the committed corpus.
  They get no ticket: list them in the run summary and the Slack line.
  A config-only `unresolvable-step-assignee` issue belongs here too when its
  message and the effective agent configuration show that the remedy is a
  local `peer` setting. Do not classify it as shared drift merely because it
  names a committed ticket. A correction to a frozen role or shared workflow
  still needs the repo-state route below.
- Group the remaining `human-needed` issues that need a committed-state
  decision by `kind`. For each kind, search all statuses under `coga/tasks/`
  and the effective contexts for the exact tag line `validate-drift: <kind>`;
  also read any context decision linked from a matched completed owner.
  First check recorded decisions: a context carrying the tag must state the
  decision, rationale, and conditions or members it covers. Report current
  issues within that scope as already decided, citing the context and count;
  do not refile them just because the validator still emits the warning.
  Issues outside that scope still need an owner. A completed ticket alone is
  not a disposition, and a decision about one subset does not waive the kind.
  For the remaining issues, check for an open owner by tag or by matching its
  title and description under the filing rules above. If one covers them,
  create nothing, and report the class in the run summary as
  "already ticketed as `<slug>`" with this run's member count and the slugs
  that are new since the owner was filed. If none does, create one ticket:
  `coga create "validate-drift: <kind> — <one-line class description>"
  --workflow brief-for-human --description "<...>"` whose description carries
  the tag line `validate-drift: <kind>` verbatim, the worker's remediation
  text, this run's member slugs with their messages, and the instruction that
  `coga validate --json` is the live member list. Membership is not copied
  from run to run: the ticket is the durable record that the class needs a
  decision, the validator is the source of truth for which tickets are in it,
  and the owner ticket stays open until the class is empty or the decision is
  recorded in a context. Include that completion rule in the description:
  before closing with accepted warnings remaining, preserve the same tag,
  decision, rationale, and scope in the appropriate context, so the decision
  survives the owner's retirement and later runs can apply it. `brief-for-human`
  is the workflow because the
  decision is the human's; Dream does not change lifecycle, workflow, or
  assignee state.

**Proposal ownership.** Before opening a proposal below, check for an open
ticket owning the same target and fact, then inspect all open PRs, including
earlier runs' Phase 6 proposals (also match the source slug for an `extract`).
Report an existing owner instead of opening another proposal. Reuse a PR only
when its diff or description actually carries the finding; report its link
and create no duplicate. A shared target path alone is not coverage. If an
overlapping PR does not carry the finding, file or reuse a scoped
`code/with-review` ticket under the filing rules above. Its description must
preserve the finding, source evidence, target, and overlapping PR link so it
can be handled after that PR's review. An overlap noted only on this run's
blackboard is not a disposition.

**Phase 1 PR proposals.** Read every issue in the `PR Proposal` bucket of
`## Dream Skill: validate-drift`, including its validator `kind`, target path,
message, and suggested remediation. Route blackboard state edits by the rule
above before handling the remaining proposals. Apply the proposal-ownership rule above to
each issue before opening anything: report the covering ticket or PR, or
preserve uncovered overlap in a scoped ticket. For an unowned issue with an
evidenced correction, open a proposal PR applying that correction to the named
reference, template, or other contract. Group only coherent fixes, edit each
shipped definition at its package owner, and include the Dream period,
`validate-drift: <kind>`, affected paths, original messages, and validation results.
Validate each affected task with `coga validate --task <slug> --json`; for
template or shared-contract fixes, compare repo validation before and after
and account for any remaining issues. If the correction needs a human choice,
file or reuse a scoped `code/with-review` ticket preserving the issue,
remediation, and specific decision needed under the filing rules above.
These are `pr-required` proposals: never apply them directly on `main` or
auto-merge them. List each issue's PR or owner ticket in the run summary; an
entry left only in the worker's disposable blackboard bucket is unfinished.

**Coga-owned findings go upstream, whatever their class.** Before routing by
class, take every Phase 2 and Phase 3 finding that carries `owner: coga` — a
client-owned file making a claim only Coga's implementation can settle, per
the scan protocol's Rule B — and append it to `<checkout-root>/coga/upstream-coga.md`.
They are **not** routed to a proposal PR, a ticket, or a local knowledge
edit: the repo that owns the code is the Coga source repo, and its
`recurring/upstream-coga` job sweeps this file from every configured client
checkout and files real tickets there. Nothing here reaches into that repo.
Create the file when it is missing, with exactly this header:

```markdown
  # Upstream Coga findings

  Findings about Coga itself that this repo's Dream runs could not settle
  locally. Append-only: entries are added in order and never reordered,
  rewritten, or removed. The Coga source repo's `recurring/upstream-coga` job
  sweeps this file and files a ticket per entry.
```

Then append one entry per finding, in finding order, in exactly this shape
(shown indented so the example heading cannot end this `## Description`
section — write the real header and entries flush left):

```markdown
  ## <title>

  - id: 2026-09-09-phase-6-names-a-dead-recipe
  - repo: multiply
  - date: 2026-09-09
  - class: drift
  - target: coga/recurring/dream/ticket.md
  - evidence: coga/contexts/multiply/developer-flow/SKILL.md:44

  <one paragraph: the claim, why only Coga can settle it, and what the client
  file says>
```

`id` is `<YYYY-MM-DD>-<slug-of-title>`, suffixed `-2`, `-3`, … when that id is
already in the file. `repo` is this repo's name, `date` is the run date,
`class` and `target` are the finding's, and `evidence` is the in-corpus client
path and line the conclusion came from. The file is **append-only**: never
reorder, rewrite, or remove an entry, because the sweep keeps a per-checkout
cursor by id and treats a vanished id as a broken file. Record the entries
appended as `upstream-captured` in the run summary with their count. In the
Coga source repo no `owner: coga` finding arises — every Coga-owned file is in
this repo's own corpus — and this route does nothing.

**Corrections to open tickets.** When a finding carries
`corrects: <open-slug>` or otherwise shows that an open ticket's plan is
wrong, handle the correction before routing by class. Naming the ticket in
a PR or a summary is not a disposition. Route any fact useful outside that
ticket separately under its usual class, checking for coverage by Phase 4.
Re-read the ticket and verify the evidence, then:

- If the ticket is closed or already right, change nothing and report that.
- If it has no live checkout by Phase 4's test and the correction keeps what
  the owner asked for, edit the wrong statement in its body in Dream's
  recurring worktree. Leave its frontmatter and scope alone, and add one
  blackboard line outside reserved sections with the Dream period, what
  changed and the evidence.
  Recurring publication commits the edit.
- Otherwise file or reuse a `brief-for-human` ticket under the filing rules
  above. It names the open ticket, quotes the wrong statement and gives the
  correction and its evidence. Editing a ticket another checkout is working
  on can conflict with that checkout's own publish, and a change of intent is
  the owner's decision.

List each corrected ticket, or the ticket filed for it, in the run summary.
If verification or filing fails, leave any pending source intact and
escalate under Session conduct.

Route each remaining Phase 2 and Phase 3 finding and every other Phase 4 follow-up by class:

- `extract` — by the finding's `source:` line, which the knowledge-scan shard
  records from the source ticket's `status:` and `## Dev` section:
  - `done` or `canceled` — use the actual Phase 4 disposition. Report the
    knowledge PR, reference-pin PR, direct deletion or deferral. Process
    any `follow-up-of:` gaps separately, including pending deletions. If an
    open PR prevented retirement, report the PR and leave the ticket alone.
  - `done+checkout` — the source ticket is retirement debt, deliberately left
    on disk so the human-typed `coga retire <slug>` stays valid. `coga retire`
    deletes a done ticket without Retro, so this finding is the only route
    for what it saw. Apply the proposal-ownership rule above before opening
    anything. Open a proposal PR that edits the target context with
    the durable fact when no existing proposal or overlap ticket owns it.
    Apply the Retro file's **Current facts, not ticket history**, and name
    the source ticket in the PR body, not in the context. The PR is `pr-required` like `stale`,
    and Dream leaves the ticket on disk. Also list the ticket under the run
    summary's retirement-debt section so the human can retire it.
  - `canceled+checkout` — the source ticket is retirement debt, left on disk
    with its live checkout. Open no PR and file no carrier ticket: the source
    stays the durable artifact, and the Phase 4 run that follows the
    checkout's removal reviews it, as does `coga retire <slug>`, which
    launches a task to review the source and carry forward lasting knowledge
    or file follow-ups. List the finding in the run summary's retirement-debt
    section with its slug, area, and one-line summary. The same finding recurs
    each run while the checkout stays live, and reporting it again is correct.
- `stale` — open a proposal PR that edits the named context or workflow to
  match reality. The PR is `pr-required`: a human reviews and merges it; Dream
  never auto-merges and never edits a context or workflow directly on `main`. Apply the
  proposal-ownership rule to existing PRs, including those opened by Phase 4.
- `drift` — open a proposal PR that fixes the named contract: correct the doc
  to match code, repoint or remove a dead reference, or resync a diverged
  packaged/live copy pair. Like `stale`, the PR is `pr-required` and Dream
  never auto-merges. Apply the same proposal-ownership rule.
- `gap` — reconcile against open tickets before creating anything. The shard
  already searched its own area and wrote `owner: <slug>` when it found one;
  Phase 6 repeats the search with the whole corpus in view, because a shard
  sees one area and the owner is often filed elsewhere. Grep the titles and
  bodies in each live-tree `ticket.md` under `coga/tasks/` for the
  finding's target path and two or three of its distinctive terms, read each
  hit's title and description, and treat an open ticket that covers the same
  gap as its owner — including a ticket an earlier Dream run filed and one
  this run created moments ago for a duplicate finding from another shard.
  A `done` ticket is evidence to inspect, not an open owner. Verify its
  promised change in the current corpus or an open PR before reporting the
  gap as covered, and cite that evidence. If instead the ticket holds
  unextracted durable knowledge, reclassify as `extract` with `source:` and
  `area:` and use that route. If the promised change remains missing, keep
  the `gap` and find an open owner or file it; `status: done` alone must not
  suppress follow-up. For an owned gap, create nothing
  and report "already ticketed as `<slug>`". Otherwise create a tracked
  ticket with `coga create "<title>" --workflow code/with-review`
  under the filing rules above. A gap needs human design judgment about
  whether and how to add the context or workflow; a ticket is
  where that judgment happens, and unlike a blackboard note it survives this
  task's retirement.
  A `gap` with `follow-up-of: <source-slug>` and no `corrects:` is a canceled
  ticket's remaining work, or temporary status someone must act on, from
  Phase 4. Reconcile it the same way; when nothing owns
  it, file it with its recorded title and pass its description through
  `--description`, naming the source slug so readers can find its
  history in `coga/log/retired/` after retirement. Record the owning ticket
  for each follow-up.
  If filing fails, leave the source intact where present and escalate under
  Session conduct before completing the run.

**May change — pending deletions.** Only after a complete, verified Phase 4,
for each `pending-delete <slug>` require at least one follow-up. Check every
follow-up for that exact source. Each `corrects:` follow-up needs a disposition
under **Corrections to open tickets**. The open ticket with the wrong plan
alone never suffices. Every other follow-up needs an existing or newly created
open ticket. Fetch the base again.
Recheck Phase 4's eligibility gates and verify the source still
matches the fetched base. Repeat Retro's inbound-reference search and
require no live references. If any check fails, leave the source in
place and report why. Otherwise run `coga delete <slug>` in Dream's recurring
worktree. Let recurring publication commit the deletion and retired log
together with any new tickets and corrections. Do not commit or push separately. Never
delete a PR source here.

Then append one top-level `## Dream Run Summary` section to this task's
blackboard: the generation time, a phase result table using the vocabulary
`no-op`, `reported`, `partial`, `proposed`, `direct-fixed`, `pr-opened`,
`human-needed`, `upstream-captured`, the finding counts with one-line
summaries, the number of entries appended to `coga/upstream-coga.md` (zero in
the Coga source repo), links to every PR
opened and ticket created, every corrected open ticket, every `already ticketed as` line, the
already-decided classes with their context citations, reused proposal PRs,
the retirement-debt list (live-checkout tickets only) with the `extract`
findings each retirement unlocks, the canceled tickets retired directly or
awaiting PR merge, the machine-local validator issues, and any `human-needed` decisions or review
gates. Keep it short enough for a human to scan.

### Slack

The Phase 1 and 5 workers write their durable results to this Dream task's
blackboard; the Dream run sends the broader one-line summary. Call:

`coga slack --task <this-dream-task> --message "<summary>"`

Keep the message to one line, for example:
`Dream: validate-drift clean, 2 knowledge PRs, 1 stale-fix PR, 1 gap ticket.`

If Phase 4 preserved any path under `### Stranded Retro work`, the run is not
done: its work is stranded where no downstream consumer can see it. Say so in
the Slack summary, then end the run with
`coga block --task <this-dream-task> --reason "Retro work stranded on <branch> at <checkout path>. Follow the recovery steps under Stranded Retro work."`
instead of `coga mark done`. In an attended session, first show the human the
stranded record and ask whether they will resolve it now. Verify the recovery
before removing the preserved paths and closing normally. If recovery remains
pending, the block makes the sweep count the run as a problem.

Otherwise, run `coga mark done <this-dream-task>` once the blackboard is up to
date and the Slack summary is posted. That is the last action — **do not
delete this task yourself.** The run's durable artifacts — every PR, ticket,
and the Slack summary — carry the findings, so this run ticket and its
blackboard are disposable: completion's exit step publishes its removal and
deletes it. Git history preserves the completed run.

<!-- coga:blackboard -->

This blackboard persists across every run of this recurring task. A run reads
it at the start to pick up where the last run left off, and updates it at the
end with whatever the next run needs.

Dream's run ticket is deleted at completion. Dream keeps no durable state
here — every finding ends in a PR, a ticket, or a recorded marker
instead. `coga recurring` keeps Dream's serviced period in this blackboard's
`## Recurring` section; each ticket's `events.log`, retired to
`coga/log/retired/` when the ticket is deleted, keeps its history.
