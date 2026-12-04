---
title: Dream
status: done
owner: nicktoper
agent: claude
contexts:
- coga/period-task
workflow:
  name: recurring/body
  enter: git/recurring-enter
  exit: git/recurring-exit
  steps:
  - name: execute
    skills:
    - direct/body
    assignee: agent
---

## Description

Run the Dream cleanup pass for this Coga repo.

This template owns Dream's procedure and contract. With no `workflow:`,
it runs as `recurring/body`. The alias `coga dream` launches this recurring
template; the scheduler runs Dream last so it sees the periods that
the same sweep finished (see `coga/recurring/scheduling`).

Dream is Coga's generic cleanup pass. It runs in two halves. The **decide**
half reads the whole repo while it is still intact and classifies every
housekeeping repair and knowledge change worth making. The **execute** half
turns those decisions into reviewable PRs, tracked draft tickets, and safe
repairs. Every Dream finding ends in a durable artifact — a PR, a draft
ticket, or a recorded marker — never only in this task's blackboard, which a
later Dream run retires along with the task.

Dream is not REM. Repo/user-specific recurring maintenance belongs in a
separate REM task under `coga/recurring/`, with its own cadence, skill
order, and output conventions.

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
PRs, draft tickets, and markers a finding has to end in.

### Run order

Dream runs six phases in order. Phases 1–3 **decide** — they read the repo and
record what to change. Phases 4–6 **execute** — they make the changes. Deciding
before executing is deliberate: the knowledge scan and contract audit read the
corpus while every done ticket still exists (Phase 4 may delete the eligible
ones), so nothing is missed, and their findings steer the Retro pass.

1. **validate-drift** — deterministic repo hygiene (edge worker).
2. **knowledge scan** — sharded corpus read; classifies every finding.
3. **contract audit** — sharded check of the contract surface against code
   reality.
4. **retro/done-ticket** — extracts durable knowledge from every eligible done
   ticket in one pass.
5. **cleanup-orphan-markers** — delete-only orphan cleanup (edge worker).
6. **disposition + run summary** — routes every finding to a durable home.

This body is the dispatch contract. Do not auto-discover skills, scan a plugin
folder, or invent another maintenance phase during the run. Adding or removing
a Dream phase is a normal change to this template. A phase failing does not
permit a replacement: record the result and continue only with later phases
whose inputs do not depend on the blocked one. If a repo wants a different
maintenance loop, make another task with its own body and ordered phase list.

Destructive actions must be deterministic, narrow, and explicitly named
in the invoked skill's `May change`; otherwise propose the change for
review. Missing or failed phases grant no substitute action.

The two deterministic phases (1 and 5) run Python workers directly from
this Dream task. Before each run, read the matching skill's
`## Known Skill Contract`, keep reads and writes inside its declared scope,
then invoke the exact command below with the Python interpreter that runs
`coga`. The worker inherits this task's `COGA_TASK_*` context, writes its
`## Dream Skill: <name>` section directly to this task's blackboard, and never
advances this task. An interpreter that cannot import the worker is a failed
phase, not permission to substitute another command. Do not create child worker tasks.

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

Read `bootstrap/dream/tasks/validate-drift`, then run
`python -m coga_edge.validate_drift`. The worker runs the same deterministic
surface as `coga validate --json`, classifies every issue, and appends
`## Dream Skill: validate-drift` to this task's blackboard.

The skill's default safe-repair pass runs `coga validate --json --fix`
repo-wide. It appends a missing blackboard fence and rendered region to an
existing ticket, either a standalone Markdown file or a directory's
`ticket.md`. The repair preserves the ticket's frontmatter and body. It also
deletes orphan launch tmp areas under the ignored `.coga/tmp/`. The validator
reports successful deletions as machine-local `orphan-tmp` fixes, which the
worker excludes from commits. It reports failed deletions as warnings.

The worker's three buckets are inputs to Phase 6, not results. `direct-fix`
repairs land in the safe-repair pass; Phase 6 routes `pr-proposal` issues to
proposal PRs or covering tickets; `human-needed` issues are routed to hygiene
draft tickets, one per validator `kind`, by the Phase 6 rule below. The
`## Dream Skill: validate-drift` section is deleted with this task at the next firing, so an
issue left only there was never reported.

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
1. **Create the scan directory** under this Coga workspace's gitignored
   `.coga/`, never under `/tmp`, `mktemp -d`, or `$TMPDIR`. Pick one run id per
   Dream run (`date -u +%Y%m%dT%H%M%SZ`). From the directory holding
   `coga.toml`, create one directory per phase, named for the phase's scan
   skill (`knowledge-scan`, `contract-audit`):
   `mkdir -p .coga/dream-scans/<run-id>`, then
   `mkdir .coga/dream-scans/<run-id>/<phase>`. Keep its absolute path.
   Temporary storage is reaped
   underneath long runs by the OS, the agent harness, or the sandbox, which
   silently empties a live scan and leaves a `partial` result pointing at
   nothing. Both scans and the shard subagents follow
   `bootstrap/dream/scan/scan-protocol`, which defines the directory's
   `manifest.md`, `index.md`, `findings.md`, and `progress.md`. Immediately
   create all four as empty regular files before indexing or launching any
   shard. `findings.md` must exist even when every shard reports zero findings;
   absence is never a clean result.
2. **Index and shard.** Size the phase's corpus portably with
   `find <paths> -type f -name '*.md' -exec wc -c {} \;` — do not use GNU-only
   `find -printf`. Enrich those sizes with the compact routing metadata the
   phase skill names and write the full index to `index.md`, with
   `repo-identity: client | coga-source` as its first line. In a client repo,
   subtract the Rule A owned-path list from the corpus **as you write the
   index** — this is the only place the exclusion happens, so no shard needs a
   filter — and write `excluded-coga-owned: <N>` as the second line so the
   decision is auditable. In the Coga source repo apply no exclusion: the index
   gains the identity line and its corpus paths are unchanged. Then build the
   phase skill's ownership + evidence assignments at no more than 150 KB across
   at most 40 distinct files, keeping a task directory's Markdown together. A
   file is never split across two owning shards; the one departure from
   whole-file ownership is the protocol's **ranged ownership** for a file over
   the 60 KB whole-read limit, which stays with a single owner and is priced at
   its declared allowance rather than its full length. Append one attempt-1
   shard row per assignment to `manifest.md`.
3. **Run the shards.** Delegate each shard to a subagent using the phase's scan
   skill, passing the scan directory's absolute path, the shard id, and that
   shard's exact paths. Shards append to the shared `findings.md` and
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
   leaf still does not complete, the phase result is `partial`: keep the scan
   directory, and record its absolute path, the unread paths, and a
   `human-needed` line in the run summary. The path must still resolve when a
   human reads the summary days later; that is why it lives under `.coga/`.
6. **Merge into the blackboard.** Read `findings.md` and merge it into this
   task's `## Findings`, de-duplicating across shards — two shards may describe
   one underlying issue from different evidence; re-read a named file when you
   are unsure whether two findings are the same. Group the `extract` findings by
   the context/skill area they touch.

Delete the scan directory only after its findings are merged into the
blackboard, and only when the phase completed; nothing else removes it. Remove
the `<run-id>` directory once it is empty, so a surviving one always means a
`partial` phase a human still has to read. Report each scan's result as
`reported` with the shard and merged finding counts, `no-op` when every active
leaf completed and the de-duplicated findings across all attempts total zero,
or `partial` when any active leaf did not complete. Superseding a shard changes
the coverage check; it never discards findings that shard already appended.

### Phase 2 — knowledge scan

Shard this phase to subagents using the `bootstrap/dream/scan/knowledge-scan`
skill, following the scan mechanics above. This decide-half scan happens before
Phase 4 so done-ticket evidence is still available.

Merge the shards' findings into this task's blackboard under `## Findings`;
Phase 4 reads that section when batching knowledge PRs. Keep each `extract`
finding's `source:` line, each `gap` finding's `owner:` line, and every
`owner: coga` line on any class, through the merge — Phase 6 routes on them.

### Phase 3 — contract audit

Shard this phase to subagents using the `bootstrap/dream/scan/contract-audit`
skill, following the scan mechanics above. This decide-half audit complements
Phase 1's deterministic repo-hygiene check.

Merge the shards' findings into this task's blackboard under `## Findings`,
alongside the Phase 2 findings; Phase 6 reads that section when routing
proposal PRs.

### Phase 4 — retro/done-ticket

Extract durable knowledge from done tickets, then delete every eligible one.
This pass processes **every eligible done ticket in a single run** — there is
no per-run ticket cap and nothing is deferred to a later run. One corpus read
with one running delta across all tickets is both cheaper than repeated capped
runs and better at de-duplicating repeated facts.

A done ticket is eligible when it passes the source checks below and:

- its resolved task directory under `coga/tasks/` still exists; and
- its blackboard `## Dev` section records no **live checkout**. Check every
  real `branch:` line (`autoclose.parse_branch_names`), not just the first.
  Use `retire_worklist.is_discharged`'s existence and ownership rule: resolve
  `worktree:` relative to this repository's root, identify its owning
  repository with `worktree_owner`, and check the branches in that repository
  (`owner_branch_remains`), not only in Dream's checkout. A primary checkout
  is exempt from directory debt, **not** from branch debt: a branch held only
  in an independent sandbox clone still blocks Retro. Also require every
  recorded branch to be absent from the configured remote
  (`git ls-remote --heads <remote> refs/heads/<branch>`). A non-primary
  worktree directory that still exists blocks Retro. A line naming a branch
  and worktree already gone — the shape autoclose leaves after deleting a
  merged ticket's branch — does not block Retro, and neither do absent, empty,
  or placeholder values such as `(not yet created)`. A probe that cannot
  answer (an unreadable branch list, an unreachable remote) counts as live; and
- no open PR is adding its `## Retro` marker or deleting that resolved task
  directory.

A done ticket with a live checkout is retirement debt, not Retro input. Do
not delegate it to `retro/done-ticket` and do not invoke `coga retire` from
Dream. Leave the ticket and its `## Dev` evidence on disk so the human can
manage the checkout with Git and delete the ticket with `coga retire <slug>`.
Phase 4 also leaves canceled tickets for retirement. For a canceled ticket,
`coga retire <slug>` launches a review task from `retire.md` to carry forward
lasting knowledge or file follow-ups before removing the source. List both
kinds as deferred retirement debt in the run summary. After retirement
removes the source ticket, the ordinary existence gate excludes it from
Dream's candidate set.

A ticket whose directory is already gone is not a candidate; git history holds
its record. A processed `## Retro` marker on a still-present directory does not
settle the ticket — its deletion PR has not merged, so it stays eligible. Do
not infer completion from branch names, stale comments, or old Dream notes —
only the on-disk directory and open-PR state count.

The `retro/done-ticket` skill owns extraction and the disposition of sources
present on the base. Read recurring periods' `## Gotchas` before classifying
them. Unresolved adjacent bugs or unshipped scope are durable knowledge
unless the owning corpus already preserves them.

Fetch the configured remote base before selecting sources or creating the
isolated branch. For each candidate, resolve the exact slug to the complete
repository-relative task artifact (a Markdown file or a directory). Use
`git ls-tree <remote>/<base> -- <resolved task path>` with the literal path
to check whether it exists on that base. A successful empty result establishes
absence. Route candidates absent from the base through **Untracked period
tickets** below. Record a failed Git probe as `human-needed` and leave the
affected ticket in place. If no tickets qualify, skip delegation and record
the deferrals and unresolved tickets in the run summary.

Before delegation, create a unique writable temporary run directory outside
every checkout. Copy the live Retro inputs into its read-only `evidence/`
snapshot: every eligible resolved task artifact (the bare task
Markdown file or the complete task directory, including sibling attachments),
the repo-global `coga/log.md`, local contexts and skills, and this Dream task's
current `## Findings`. Use ordinary copies, not symlinks back to Dream's
mutable checkout. Create a writable `progress.md` alongside `evidence/`, not
inside it. Pass the snapshot path and Dream's absolute repo root to the
subagent so Phases 2–3 and other uncommitted evidence are not lost when the new
worktree starts from a commit.

Pass `## Findings` to Retro as it stands, `owner: coga` lines included, and
tell the subagent in the delegation prompt: a finding marked `owner: coga` is
knowledge whose source of truth is the Coga package, not this repo, and Retro
must not write that fact into a local context or skill — Phase 6 routes it
upstream. Everything else the same ticket holds is extracted as usual, so a
ticket that teaches one local fact and one Coga-owned fact contributes the
local one and still gets deleted like any processed done ticket. The
`retro/done-ticket` skill carries the matching rule; the prompt line is what
makes it fire. In the Coga source repo no finding carries the mark and the
handoff is unchanged.

Delegate the entire Retro pass to one subagent in a dedicated **isolated git
checkout**, running `retro/done-ticket <slug> [<slug> ...]` there and passing
every eligible slug. Start it with a fresh context and a self-contained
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
gitignored `coga.local.toml` to the same repo-relative path in the isolated
checkout; never symlink, snapshot, stage, or commit it. The skill verifies the
checkout boundary before reading evidence, loads the snapshot/corpus once,
carries one running delta, and partitions coherent PR batches within the hard
limits (≤5 source tickets, ≤3 knowledge files, ≤1 new context/skill file, one
theme). It first appends a `start` line to the writable `progress.md`, before
any remote mutation, then records each classified ticket, opened PR, landed
direct delete, and untracked handoff, and finally `complete`. Read that file
when the subagent returns or terminates, before removing any paths. A missing
required `pr`, `deleted`, or `handoff` receipt means the outcome is unknown:
the remote mutation may have succeeded before
the worker stopped. Follow the skill's reconciliation checks against the fresh
remote base branch and branch/PR state before retrying. Without `complete`,
report the phase as `partial` with the file's contents and preserve the run
directory and isolated checkout for recovery; a final message alone does not
establish completion.

Retro hands PR FYIs back as `pr` receipts in `progress.md` and never runs
`coga slack` in the isolated checkout (skill step 12). After it returns, Dream
posts each FYI from its own checkout with
`coga slack --task <this-dream-task>`, which appends the audit line locally.

For sources present on the base, a ticket that contributed durable
knowledge is deleted in its theme's knowledge PR, which also records its
`## Retro` marker. For an unreferenced ticket carrying no durable knowledge,
follow Retro's local deletion and explicit Git handoff. Recovery is via
`git restore`. Retro never opens a marker-only PR. Retro also searches tracked
files for durable references to each source task on the base, such as a README
or doc link on `blob/<base>`. Before a deletion lands, it repoints each one
to a commit permalink in a PR. A no-durable-knowledge ticket with such a
reference therefore leaves in the run's reference-pin PR, not by direct
delete. The skill's **Inbound references** section owns the rule. The
eligibility gates above do not cover it.

After the subagent returns, fetch the remote base branch and verify:

- every PR branch is pushed and the PR is open against that base, or the PR
  has merged into the fetched base;
- every direct delete is present on the remote base branch;
- the isolated checkout holds nothing unlanded, by the check the
  `retro/done-ticket` skill's **Isolation boundary** defines;
- each delegated untracked slug has one valid `read` and one subsequent
  `handoff` receipt, and every handoff names a delegated untracked slug.
  An `extract` handoff requires at least one verified knowledge PR receipt
  naming that exact slug before the handoff. A reference-pin PR receipt or
  a `deleted` receipt cannot settle an untracked slug.

After these checks pass, finish and verify the local cleanup in **Untracked
period tickets** below. Then remove the copied `coga.local.toml` and explicitly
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

A done `recurring/<name>` ticket from this sweep is eligible like any other
when it records no feature checkout. Before selecting it, resolve the
period ticket and check it with `coga.step_scripts.exit_failure(cfg, ref)`.
This reads the blackboard and honors pre-upgrade markers in linked
checkouts. If it returns a message, leave the ticket in place and report
the pending handoff. A period with no
publication step can exist only in Dream's checkout.
Period tickets often carry only the notification post or PR they already
produced. Read the blackboard, including `## Gotchas`, before choosing the
disposition. Never direct-delete on the ticket's class alone. A period ticket
with no durable knowledge or inbound references can be deleted with
`coga delete recurring/<name>`, in Retro's checkout for a source on the base
or in Dream's checkout for a verified handoff. Leave the template's
serviced-period record intact. If a completed period ticket survives into a
later firing, the recurring scanner deletes it before creating that period's
fresh task. The previous Dream run is removed by that scanner fallback before
this Dream task is created, so Dream never sees or deletes its own predecessor.

#### Untracked period tickets

An otherwise eligible done `recurring/<name>` ticket absent from the fetched
base qualifies for the local handoff when
`git ls-files -- <resolved task path>` and
`git ls-tree HEAD -- <resolved task path>` both succeed with empty output for
the literal path, including any directory attachments. Checking `HEAD` covers
a staged removal of a locally committed ticket.
Defer a period ticket present in the index or `HEAD` but absent from the base
to the recurring scanner. Report an ordinary ticket missing from the base as
`human-needed`, naming the slug and path that need reconciliation. Leave both
in place and omit them from the delegation.

The owner chose this local route on 2026-11-27 and rejected two alternatives.
Leaving untracked period tickets to the recurring scanner's prior-period
fallback would delete them without Retro and lose any `## Gotchas`. Having
the sweep commit period tickets would make every sweep a Git writer on the
operator's branch.

Snapshot untracked period tickets with the other eligible tickets. Pass their
slugs to Retro in the same run, listed separately in the delegation message as
`untracked: <slug> [<slug> ...]`. Retro classifies them like any other ticket.
The skill's **Untracked period tickets** section defines the knowledge PR and
`handoff <slug>` receipt for this route.

After the post-return verification passes, Dream handles each `handoff` slug
from its own checkout:

1. Immediately before deletion, re-resolve the exact slug. Require the same
   path, `status: done`, no failed handoff record, successful Git checks for
   absence from the index, local `HEAD`, and the freshly fetched base, and a
   byte-for-byte match with the snapshot.
   Compare the complete artifact, including hidden attachments and directory
   entries, and the exact slug's creation, launch, completion, and
   serviced-period audit lines in the live and snapshot logs. A rerun may
   reuse the path with identical ticket bytes.
2. Run `coga delete recurring/<name>` only for a verified match, from Dream's
   checkout. Keep each check and its delete together in the sequential sweep.
3. Verify that the task path is gone and that
   `git status --porcelain -- <resolved task path>` prints nothing.

Leave the live ticket in place if it resolves to a different artifact, has
changed, or fails a recheck before deletion. Record the reason and the
scanner fallback in the summary. If a delete command or its post-delete check
fails, stop and use the Phase 4 `partial` recovery path. The snapshot may
hold the only recoverable copy. Delete the snapshot only after every local
delete has been verified and the outcome has been recorded.

Summarize each knowledge PR — and the directly-deleted no-knowledge tickets,
the locally deleted untracked period tickets, any period tickets left for
the scanner fallback, and unresolved ordinary tickets — in this run's blackboard.

### Phase 5 — cleanup-orphan-markers

Recovery path for done tickets whose blackboard carries a processed Retro
marker from a knowledge PR but whose task directory was not deleted by that
PR. Phase 4 knowledge PRs delete the source directory in the same PR, so this
pass should usually find nothing. A no-durable-knowledge ticket is direct-deleted
by Phase 4 in the run and never carries a `## Retro` marker, so it can never be a
candidate here; the gate still excludes any `result: no-new-durable-knowledge`
marker left behind by an older run.

Read `bootstrap/dream/tasks/cleanup-orphan-markers`, then run
`python -m coga_edge.cleanup_orphan_markers`. The worker detects cleanup
candidates and gates deletion through `bootstrap/delete-task`
(`coga run delete-task`). That delete surface ships, but until its cleanup
PR-dispatch wiring is finished the worker reports `human-needed` and deletes
nothing.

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

Every Phase 1 `pr-proposal` or `human-needed` issue and every Phase 2 and Phase 3
finding gets a durable home. The `## Findings` and
`## Dream Skill: validate-drift` blackboard sections are an index of what Dream saw, not where decisions go to
rest — this task is retired and its blackboard with it. A finding whose only
record is this blackboard was lost, not reported.

**Filing rules for every draft ticket Dream creates.** File at the top level:
`coga create "<title>" ...` with no `/` in the title; put paths in the
description. Dream never files
into a parked (`_`-prefixed) directory such as `coga/tasks/_v2/` — parking is
the human's decision, made after reading a draft, and a Dream draft parked
there by construction decays unread. The `--description` names the Dream run (period, phase, shard) and the
target path or validator `kind`, so a later run can find the owner by grep.
Before any `coga create`, search for an existing owner (the per-class rules say
what to search for): an open ticket — any status but `done` or `canceled` —
whose title or body already covers the finding is the owner. Create nothing for
an owned finding; report it as "already ticketed as `<slug>`" in the run
summary. Dream does not edit another ticket's body or blackboard to add
members or evidence. Wherever a rule below files a `code/with-review` draft,
first check `[agents.*]` in `coga/coga.toml` and `coga.local.toml`: in a
one-agent repo — only one agent configured, or three or more with no `peer =`
on the main agent — file it with `code/with-self-review` instead.

**Phase 1 blackboard state edits.** `large-blackboard` and
`unsynthesized-draft-blackboard` are `human-needed` owner-directed state edits,
even when an older recipe lists them in `PR Proposal`. Reroute those entries
here before applying the PR-proposal rule. Read `coga/blackboard` for the
remedy: done tickets follow Phase 4's Retro/retirement split, and a recurring
writer's own state goes to that writer's owner. Do not create slimming drafts
for done tickets. For live tickets needing cleanup or an owner decision,
apply the grouping and ownership rule below to file or reuse a
`brief-for-human` draft with no branch or PR requirement. The owner can edit locally and share changes through ordinary Git. Dream does not rewrite another ticket's blackboard.

Route the remaining Phase 1 `human-needed` issues by validator `kind`, one draft ticket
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
  that are new since the owner was filed. If none does, create one draft:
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
`code/with-review` draft under the filing rules above. Its description must
preserve the finding, source evidence, target, and overlapping PR link so it
can be handled after that PR's review. An overlap noted only on this run's
blackboard is not a disposition.

**Phase 1 PR proposals.** Read every issue in the `PR Proposal` bucket of
`## Dream Skill: validate-drift`, including its validator `kind`, target path,
message, and suggested remediation. Route blackboard state edits by the rule
above before handling the remaining proposals. Apply the proposal-ownership rule above to
each issue before opening anything: report the covering ticket or PR, or
preserve uncovered overlap in a scoped draft. For an unowned issue with an
evidenced correction, open a proposal PR applying that correction to the named
reference, template, or other contract. Group only coherent fixes, edit each
shipped definition at its package owner, and include the Dream period,
`validate-drift: <kind>`, affected paths, original messages, and validation results.
Validate each affected task with `coga validate --task <slug> --json`; for
template or shared-contract fixes, compare repo validation before and after
and account for any remaining issues. If the correction needs a human choice,
file or reuse a scoped `code/with-review` draft preserving the issue,
remediation, and specific decision needed under the filing rules above.
These are `pr-required` proposals: never apply them directly on `main` or
auto-merge them. List each issue's PR or owner draft in the run summary; an
entry left only in the worker's disposable blackboard bucket is unfinished.

**Coga-owned findings go upstream, whatever their class.** Before routing by
class, take every Phase 2 and Phase 3 finding that carries `owner: coga` — a
client-owned file making a claim only Coga's implementation can settle, per
the scan protocol's Rule B — and append it to `<checkout-root>/coga/upstream-coga.md`.
They are **not** routed to a proposal PR, a draft ticket, or a local knowledge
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

Route each remaining Phase 2 and Phase 3 finding by class:

- `extract` — by the finding's `source:` line, which the knowledge-scan shard
  records from the source ticket's `status:` and `## Dev` section:
  - `done` — already handled by Phase 4 (a knowledge PR, or — when the ticket
    carried nothing durable — a direct `coga delete`). If Phase 4 skipped it
    because an open PR already edits that ticket, it is in flight; report the
    PR and do nothing.
  - `done+checkout` — the source ticket is retirement debt, deliberately left
    on disk so the human-typed `coga retire <slug>` stays valid. `coga retire`
    deletes a done ticket without Retro, so this finding is the only route
    for what it saw. Apply the proposal-ownership rule above before opening
    anything. Open a proposal PR that edits the target context or skill with
    the durable fact when no existing proposal or overlap draft owns it,
    citing the source ticket by slug. The PR is `pr-required` like `stale`,
    and Dream leaves the ticket on disk. Also list the ticket under the run
    summary's retirement-debt section so the human can retire it.
  - `canceled` — the source ticket is retirement debt, deliberately left on
    disk so the human can retire it. That ticket is the durable artifact and
    retirement is its consumer: `coga retire` launches a task to review the
    source and carry forward lasting knowledge or file follow-ups. Open no PR
    and file no carrier ticket, because a second copy decays while the source
    stays fresh. List the finding in the run summary's retirement-debt section
    with its slug, area, and one-line summary so the human can prioritize the
    review. This is a standing condition
    while the retirement backlog exists; the same findings recur until the
    tickets are retired, and reporting them again each run is correct.
- `stale` — open a proposal PR that edits the named context or skill to match
  reality. The PR is `pr-required`: a human reviews and merges it; Dream never
  auto-merges and never edits a context or skill directly on `main`. Apply the
  proposal-ownership rule to existing PRs, including those opened by Phase 4.
- `drift` — open a proposal PR that fixes the named contract: correct the doc
  to match code, repoint or remove a dead reference, or resync a diverged
  packaged/live copy pair. Like `stale`, the PR is `pr-required` and Dream
  never auto-merges. Apply the same proposal-ownership rule.
- `gap` — reconcile against open tickets before creating anything. The shard
  already searched its own area and wrote `owner: <slug>` when it found one;
  Phase 6 repeats the search with the whole corpus in view, because a shard
  sees one area and the owner is often filed elsewhere. Grep `coga/tasks/`
  (bare `.md` files and every `ticket.md`, titles and bodies) for the
  finding's target path and two or three of its distinctive terms, read each
  hit's title and description, and treat an open ticket that covers the same
  gap as its owner — including a draft an earlier Dream run filed and one
  this run created moments ago for a duplicate finding from another shard.
  A `done` ticket is evidence to inspect, not an open owner. Verify its
  promised change in the current corpus or an open PR before reporting the
  gap as covered, and cite that evidence. If instead the ticket holds
  unextracted durable knowledge, reclassify as `extract` with `source:` and
  `area:` and use that route. If the promised change remains missing, keep
  the `gap` and find an open owner or file it; `status: done` alone must not
  suppress follow-up. For an owned gap, create nothing
  and report "already ticketed as `<slug>`". Otherwise create a tracked
  draft ticket with `coga create "<title>" --workflow code/with-review`
  under the filing rules above. A gap needs human design judgment about
  whether and how to add the context, skill, or workflow; a draft ticket is
  where that judgment happens, and unlike a blackboard note it survives this
  task's retirement.

Then append one top-level `## Dream Run Summary` section to this task's
blackboard: the generation time, a phase result table using the vocabulary
`no-op`, `reported`, `partial`, `proposed`, `direct-fixed`, `pr-opened`,
`human-needed`, `upstream-captured`, the finding counts with one-line
summaries, the number of entries appended to `coga/upstream-coga.md` (zero in
the Coga source repo), links to every PR
opened and draft ticket created, every `already ticketed as` line, the
already-decided classes with their context citations, reused proposal PRs,
the retirement-debt list with the `extract` findings each retirement unlocks, the
machine-local validator issues, and any `human-needed` decisions or review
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
delete this task.** The run's durable artifacts — every PR, draft ticket, and the Slack
summary — carry the findings, so this `done` task and its blackboard are
disposable, but Dream does not delete itself mid-run. It sits on disk as a
done `recurring/dream` ticket; at the next firing, the recurring scanner deletes
that prior-period artifact and creates a fresh Dream task from this template.
Git history preserves the completed run.

## Context

<!-- coga:blackboard -->
## Dev

base: main
remote: origin


The blackboard is a notepad to be written to often as the human and agent works through a task.

## Dream Skill: validate-drift

Generated: 2026-12-04T18:50:39+00:00
Command: `/home/n/.local/share/uv/tools/coga/bin/python -m coga.validate --json --fix`
Task: `recurring/dream`

Result: 124 issue(s): 0 direct fix, 0 PR proposal, 124 human-needed.

### Human Needed

- `add-the-megalaunch-dependency-resolution-append-lo`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `add-the-megalaunch-dependency-resolution-append-lo`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/with-review' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `add-the-megalaunch-dependency-resolution-append-lo`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `add-the-megalaunch-dependency-resolution-append-lo`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `add-the-megalaunch-dependency-resolution-append-lo`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `add-the-megalaunch-dependency-resolution-append-lo`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `autofix/make-clone-scoped-upstream-coga-no-op-when-coga-lo`: `stale-workflow` (warn) - frozen workflow has an `open-branch` step, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `correct-script-tickets-on-which-supervisor-variabl`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `correct-script-tickets-on-which-supervisor-variabl`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/with-review' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `correct-script-tickets-on-which-supervisor-variabl`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `correct-script-tickets-on-which-supervisor-variabl`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `correct-script-tickets-on-which-supervisor-variabl`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `correct-script-tickets-on-which-supervisor-variabl`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `fix-coga-show`: `empty-description` (warn) - `## Description` is empty — a title-only ticket whose intent is unrecoverable from the repo; write the description down, or cancel with a recorded reason when the author confirms it is lost. Do not cancel it just to clear this warning
  Remediation: A title-only ticket (validate reports `uncomposed-section` instead when the write-up sits under extra `##` headings): only its author can say what the title meant. Ask the owner to write the description in their own words, or to cancel it with a recorded reason when the intent is lost. Do not infer a description from the slug, and never cancel a draft merely to clear this warning — a green validate is a consequence of a correct verdict, not a reason for one.
- `fix-git-sync-failure`: `unfrozen-workflow` (warn) - workflow 'code/with-self-review' is not a frozen dict — likely a hand-authored ticket awaiting first launch
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `fix-logging-so-it-s-only-centralized`: `empty-description` (warn) - `## Description` is empty — a title-only ticket whose intent is unrecoverable from the repo; write the description down, or cancel with a recorded reason when the author confirms it is lost. Do not cancel it just to clear this warning
  Remediation: A title-only ticket (validate reports `uncomposed-section` instead when the write-up sits under extra `##` headings): only its author can say what the title meant. Ask the owner to write the description in their own words, or to cancel it with a recorded reason when the intent is lost. Do not infer a description from the slug, and never cancel a draft merely to clear this warning — a green validate is a consequence of a correct verdict, not a reason for one.
- `fix-the-google-skills-dead-helper-invocation-paths`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `fix-the-google-skills-dead-helper-invocation-paths`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/with-review' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `fix-the-google-skills-dead-helper-invocation-paths`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `fix-the-google-skills-dead-helper-invocation-paths`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `fix-the-google-skills-dead-helper-invocation-paths`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `fix-the-google-skills-dead-helper-invocation-paths`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `fix-the-windows-aws-walk-step-and-add-the-v1-14-at`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `fix-the-windows-aws-walk-step-and-add-the-v1-14-at`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/with-review' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `fix-the-windows-aws-walk-step-and-add-the-v1-14-at`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `fix-the-windows-aws-walk-step-and-add-the-v1-14-at`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `fix-the-windows-aws-walk-step-and-add-the-v1-14-at`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `fix-the-windows-aws-walk-step-and-add-the-v1-14-at`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `implement-the-include-allowlist-that-url-skill-upd`: `unfrozen-workflow` (warn) - workflow 'code/with-review' is not a frozen dict — likely a hand-authored ticket awaiting first launch
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `in-workflwo-manage-beter-on-off-better-it-s-creati`: `empty-description` (warn) - `## Description` is empty — a title-only ticket whose intent is unrecoverable from the repo; write the description down, or cancel with a recorded reason when the author confirms it is lost. Do not cancel it just to clear this warning
  Remediation: A title-only ticket (validate reports `uncomposed-section` instead when the write-up sits under extra `##` headings): only its author can say what the title meant. Ask the owner to write the description in their own words, or to cancel it with a recorded reason when the intent is lost. Do not infer a description from the slug, and never cancel a draft merely to clear this warning — a green validate is a consequence of a correct verdict, not a reason for one.
- `marketing/research-how-agents-make-delegated-decisions-geo`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `name-clone-scoped-recurring-scripts-among-the-scru`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `name-clone-scoped-recurring-scripts-among-the-scru`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `name-clone-scoped-recurring-scripts-among-the-scru`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `name-clone-scoped-recurring-scripts-among-the-scru`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `parse-agents-rejects-cogalocaltoml`: `unfrozen-workflow` (warn) - workflow 'code/with-review' is not a frozen dict — likely a hand-authored ticket awaiting first launch
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `refresh-the-v1-microkernel-task-readmes-after-the`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `refresh-the-v1-microkernel-task-readmes-after-the`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `refresh-the-v1-microkernel-task-readmes-after-the`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `refresh-the-v1-microkernel-task-readmes-after-the`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `report-an-unknown-or-directory-workflow-name-witho`: `stale-workflow` (warn) - frozen workflow has an `open-branch` step, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `stop-creating-linked-worktrees-for-coga-retire`: `unfrozen-workflow` (warn) - workflow 'code/design-then-implement' is not a frozen dict — likely a hand-authored ticket awaiting first launch
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `sweep-orphan-tmp-trees-that-contain-read-only-dire`: `stale-workflow` (warn) - frozen workflow has an `open-branch` step, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `ticket-sync-fails-with-read-only-git-inside-agent`: `unfrozen-workflow` (warn) - workflow 'code/with-review' is not a frozen dict — likely a hand-authored ticket awaiting first launch
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `v1/01-urgent-roll-out-the-04b-edge-shims-on-this-repo-s-blocker`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/01-urgent-roll-out-the-04b-edge-shims-on-this-repo-s-blocker`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/01-urgent-roll-out-the-04b-edge-shims-on-this-repo-s-blocker`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/02-webhook-for-slack-is-public`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `v1/03-use-git-like-everyone-remove-coga-s-publication-ab`: `large-blackboard` (warn) - blackboard region is 45.3 KiB (warning threshold 32.0 KiB); it is included in launch prompts. Consider summarizing old notes.
  Remediation: Ask the owner to choose the `coga/blackboard` remedy. For done tickets, use Dream's Retro/retirement route instead of slimming; recurring writer state needs its owner's decision. For live tickets, promote a file-form task to directory form (a task that already has `<slug>/ticket.md` keeps its directory), move dated evidence into sibling attachments, move abandoned designs into the single `## Superseded designs` section (it does not count toward the size), move material several tickets cite into an unattached context, and leave the current handoff, worklist and verification on the blackboard with a pointer to each. Keep `## Dev` and `## Blockers` in place under the `coga/blackboard` contract; CLI readers do not follow attachment links for that state. Move, do not delete. Publish ticket and attachment edits through `coga/state-publication`; use direct owner editing or a `brief-for-human` draft with no branch or PR requirement.
- `v1/03-use-git-like-everyone-remove-coga-s-publication-ab`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `v1/03-use-git-like-everyone-remove-coga-s-publication-ab`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/03-use-git-like-everyone-remove-coga-s-publication-ab`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/03-use-git-like-everyone-remove-coga-s-publication-ab`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/03-use-git-like-everyone-remove-coga-s-publication-ab`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/03-use-git-like-everyone-remove-coga-s-publication-ab`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/03-use-git-like-everyone-remove-coga-s-publication-ab`: `obsolete-key` (warn) - workflow step #5 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/03-use-git-like-everyone-remove-coga-s-publication-ab`: `obsolete-key` (warn) - workflow step #6 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/03-use-git-like-everyone-remove-coga-s-publication-ab`: `obsolete-key` (warn) - workflow step #7 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/04-script-or-agent-one-executor-model-and-one-launch`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/04-script-or-agent-one-executor-model-and-one-launch`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/04-script-or-agent-one-executor-model-and-one-launch`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/04-script-or-agent-one-executor-model-and-one-launch`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/04-script-or-agent-one-executor-model-and-one-launch`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/04-script-or-agent-one-executor-model-and-one-launch`: `obsolete-key` (warn) - workflow step #5 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/04-script-or-agent-one-executor-model-and-one-launch`: `obsolete-key` (warn) - workflow step #6 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/04-script-or-agent-one-executor-model-and-one-launch`: `obsolete-key` (warn) - workflow step #7 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/05-launch-on-a-stale-feature-branch-leaves-projected`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/06-handle-gh-not-being-installed-by-default`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `v1/06-handle-gh-not-being-installed-by-default`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/07-wire-agent-skills-on-windows-without-symlink-pr`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/08-make-coga-s-built-in-commands-agent-agnostic`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `v1/08-make-coga-s-built-in-commands-agent-agnostic`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/09-make-adding-a-third-agent-one-registry-edit`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/11-verify-the-macos-full-suite-procedure-on-the-ec`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/with-review' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/14-publish-coga-1-0-as-the-final-v1-step`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `v1/microkernel/12-make-packaged-behavior-discoverable-and-editable`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `v1/microkernel/12-make-packaged-behavior-discoverable-and-editable`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/microkernel/13-move-ticket-authoring-to-a-command-ticket`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `v1/microkernel/13-move-ticket-authoring-to-a-command-ticket`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/microkernel/13-move-ticket-authoring-to-a-command-ticket`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/13-move-ticket-authoring-to-a-command-ticket`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/13-move-ticket-authoring-to-a-command-ticket`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/13-move-ticket-authoring-to-a-command-ticket`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/13-move-ticket-authoring-to-a-command-ticket`: `obsolete-key` (warn) - workflow step #5 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/13-move-ticket-authoring-to-a-command-ticket`: `obsolete-key` (warn) - workflow step #6 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/13-move-ticket-authoring-to-a-command-ticket`: `obsolete-key` (warn) - workflow step #7 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/14-move-skill-management-to-command-tickets`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `v1/microkernel/14-move-skill-management-to-command-tickets`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/microkernel/14-move-skill-management-to-command-tickets`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/14-move-skill-management-to-command-tickets`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/14-move-skill-management-to-command-tickets`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/14-move-skill-management-to-command-tickets`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/14-move-skill-management-to-command-tickets`: `obsolete-key` (warn) - workflow step #5 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/14-move-skill-management-to-command-tickets`: `obsolete-key` (warn) - workflow step #6 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/14-move-skill-management-to-command-tickets`: `obsolete-key` (warn) - workflow step #7 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/15-lifecycle-verbs-to-ticket-operations`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `v1/microkernel/15-lifecycle-verbs-to-ticket-operations`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/microkernel/16-second-pass-move-branch-sweep-and-autofix-repl`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `v1/microkernel/16-second-pass-move-branch-sweep-and-autofix-repl`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/microkernel/16-second-pass-move-branch-sweep-and-autofix-repl`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/16-second-pass-move-branch-sweep-and-autofix-repl`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/16-second-pass-move-branch-sweep-and-autofix-repl`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/16-second-pass-move-branch-sweep-and-autofix-repl`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/16-second-pass-move-branch-sweep-and-autofix-repl`: `obsolete-key` (warn) - workflow step #5 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/16-second-pass-move-branch-sweep-and-autofix-repl`: `obsolete-key` (warn) - workflow step #6 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/16-second-pass-move-branch-sweep-and-autofix-repl`: `obsolete-key` (warn) - workflow step #7 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/17-move-autoclose-to-the-edge`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `v1/microkernel/17-move-autoclose-to-the-edge`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/with-review' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `v1/microkernel/17-move-autoclose-to-the-edge`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/17-move-autoclose-to-the-edge`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/17-move-autoclose-to-the-edge`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `v1/microkernel/17-move-autoclose-to-the-edge`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `validate-drift-stuck-in-progress-in-progress-ticke`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `validate-drift-unfrozen-workflow-canceled-tickets`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `warn-when-coga-delete-or-coga-retire-leaves-a-live`: `invalid-status` (error) - status 'in_progress' not in ['active', 'blocked', 'canceled', 'done', 'draft', 'paused']; `in_progress` was removed — migrate the ticket to `active` as `coga/lifecycle` describes
  Remediation: Needs an owner decision because the correction changes task routing, workflow state, or who is expected to act next.
- `warn-when-coga-delete-or-coga-retire-leaves-a-live`: `stale-workflow` (warn) - frozen workflow lacks the `enter:`, `exit:` that workflow 'code/design-then-implement' now declares, so step changes do not publish ticket state; run the step-script migration coga/git describes
  Remediation: A live ticket's frozen workflow predates step scripts, so its state is never published. Ask the owner to review `python -m coga_edge.migrate_step_scripts` and rerun it with `--apply`; the migration pushes to the base and can rewrite a code branch, so Dream does not run it.
- `warn-when-coga-delete-or-coga-retire-leaves-a-live`: `obsolete-key` (warn) - workflow step #1 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `warn-when-coga-delete-or-coga-retire-leaves-a-live`: `obsolete-key` (warn) - workflow step #2 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `warn-when-coga-delete-or-coga-retire-leaves-a-live`: `obsolete-key` (warn) - workflow step #3 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `warn-when-coga-delete-or-coga-retire-leaves-a-live`: `obsolete-key` (warn) - workflow step #4 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `warn-when-coga-delete-or-coga-retire-leaves-a-live`: `obsolete-key` (warn) - workflow step #5 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `warn-when-coga-delete-or-coga-retire-leaves-a-live`: `obsolete-key` (warn) - workflow step #6 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `warn-when-coga-delete-or-coga-retire-leaves-a-live`: `obsolete-key` (warn) - workflow step #7 ignores its legacy checkout key
  Remediation: Review obsolete configuration locally. Leave frozen workflow snapshots intact.
- `(state)`: `legacy-state` (warn) - /home/n/Code/codex/coga/coga/.coga/tmp (0 bytes) remains from a previous Coga version. Review it before deleting it by hand.
  Remediation: Ask the owner to review the retired state and finish any pending handoff before removing the files by hand.

## Run notes (2026-12-04)

- preflight: git-common-dir ok, remote ok, gh ok.
- Phase 1 validate-drift: reported — 124 human-needed (obsolete-key 73, stale-workflow 22, invalid-status 19, unfrozen-workflow 5, empty-description 3, legacy-state 1, large-blackboard 1); 0 direct-fix, 0 PR proposal.
- Dream's checkout (local `main` 55280b650) is 324 commits / 11 days behind `origin/main` (140ed6310) and carries uncommitted coga state. Dream did not pull the operator's checkout. The decide-half scans read a detached `origin/main` worktree instead, at `coga/.coga/dream-scans/20261204T185508Z/base`. A first scan attempt (run 20261204T185052Z) read the stale tree and was stopped and discarded before any shard completed.
- Scan run dir: /home/n/Code/codex/coga/coga/.coga/dream-scans/20261204T185508Z (knowledge-scan 24 shards, contract-audit 8 shards plus the ownership check ca-10, which is clean).
- The predecessor Dream period (`coga/tasks/recurring/dream/ticket.md` on base, status done) is excluded from the scan corpus.

## Findings

Scan run 20261204T185508Z read a detached origin/main (140ed6310). Knowledge scan: 24/24 leaves complete, 40 blocks. Contract audit: 9/9 leaves complete (ca-10 ownership check clean), 13 blocks. After de-duplication: 42 findings. Full text: `.coga/dream-scans/20261204T185508Z/*/findings.md` until merge cleanup; the routing below is the durable index.

### extract
- area coga-dev/current-direction — `v1/03-use-git-like-everyone-remove-coga-s-publication-ab` (source: done): owner decisions (no one-session-per-checkout guard; lost updates between racing local commands accepted); current-direction links the ticket file as its design record. → Phase 4 Retro.
- area coga/script-tickets — `v1/microkernel/14-…` (done+checkout): import only declared runtime deps, not transitive ones (click). `v1/microkernel/13-…` (done+checkout): stateless scripts load config from `COGA_COGA_OS_ROOT`, not by rediscovering from cwd.
- area coga-dev/packaging / coga/context-layout — `stop-shipped-dream-scan-skills-presenting-coga-rep` and `stop-the-shipped-bootstrap-import-skill-presenting` (both done+checkout): shipped prose must not present Coga-source-repo paths as the reader's repo.
- area coga/init — `v1/06-handle-gh-not-being-installed-by-default` (canceled): declined pinned-release gh installer; current gh offer behaviour.
- area coga-dev/codebase — `marketing/fix-installer/add-gemini-as-an-agent-coga-can-drive` (canceled): the host .gitignore managed block reaches only fresh init.
- area coga/edge-code — `v1/microkernel/17-move-autoclose-to-the-edge` (canceled): the removed-recipe caller inventory misses multiline, single-quoted and argv-form calls.

### gap
- coga-dev/packaging: shipped-topic content rules live only in the orphaned `coga/tasks/blocks/README.md` (ks-24).

### stale / drift: owned by `fix-stale-doc-references-left-by-the-plain-git-mig` (open PR #1325)
recurring overview B17, recurring-admission B21, recurring/templates B9, agent-spawn B4, recurring-clone B7, compose B5, resolve-conflicts B12, notifications/producers B16, notifications internals B6, retro/done-ticket B24, gotchas B1 (two findings), activity-capture B2, microkernel B8, internals index B3, assist-publication B20, first-task B11, blackboard-io B23, dream Phase 4 helpers B14, code/design B10, current-direction autoclose, sandboxes B19, usage B13.

### stale / drift: not owned
1. git/push-and-open-pr SKILL says the script commits the handoff (ks-07)
2. coga/pr-publication says it "commits, pushes" (ks-07)
3. pr-publication/preparation hardcodes origin/main (ks-08)
4. code/address-pr-comments lacks the ticket-state exclusion (ks-08)
5. scan-protocol Rule A carves out the removed digest spool (ks-05)
6. validate-drift skill and Dream template place orphan tmp under `.coga/tmp/` (ca-07)
7. phone-home says seven statuses; there are six (ks-01)
8. coga/edge-code promises a dropped discover/copy command (ks-19)
9. bootstrap/ticket treats a workflow-less draft as a valid end state; `coga ticket` rejects it (ks-22)
10. context-layout claims a `mark done` stranding guard; dead `_NO_PR_WORKFLOWS` and `force` remain (ks-20)
11. coga/workflows names the wrong skills as obligation pre-check carriers (ca-04)
12. AGENTS.md places user topics under docs/contexts (ca-08)
13. coga/cli names coga/git as owner of resolve-conflicts/address-pr-comments (ca-03)
14. import and skill-update cite `coga skill status` (ca-05). Covered by PR #1324, whose diff deletes both lines.
15. Leftovers outside #1325's B-list: agent-spawn claims/held-child/commit_log/phases/lease (ks-10, ca-01); compose `blocker_reminders` module path (ks-09); notifications internals `_report_scan_notes`/`ScriptPublicationError`/`record_failure` (ca-01); microkernel stateless completion "reaching control" (ca-01); recurring/templates "coga/git owns worklist setup" (ca-04).

### Phase 4 outcome (verified)
- Retro receipts: `complete — 1 PRs, 7 direct deletes, 1 handoffs, 9 tickets`.
- Knowledge PR https://github.com/FastJVM/coga/pull/1329 (open on main): v1/03's owner decisions go into coga-dev/current-direction, which deletes the ticket. It touches the same file as #1325, but a different hunk.
- Direct-deleted by commit 1122089b8, which is on origin/main: refresh-the-v1-microkernel-task-readmes-after-the and recurring/{address-pr-comments,blackboard-size,blocker-reminders,phone-home,resolve-conflicts,trim-log}.
- Untracked recurring/usage-report: no knowledge. After rechecking that it was done, absent from the index, HEAD and the base, and byte-identical with matching log lines, Dream deleted it locally with `coga delete`. Path verified gone.
- The checkout, temp branch and run dir were removed after verification. Slack FYI posted for #1329.
- run dir: /tmp/coga-coga-eaac7ac6/df2e2ab3/dream-retro.hp9BER (evidence/, progress.md)
- checkout: …/dream-retro.hp9BER/checkout, linked worktree, temp branch `dream-retro-20261204` from origin/main 2120cf207
- delegated: refresh-the-v1-microkernel-task-readmes-after-the, v1/03-use-git-like-everyone-remove-coga-s-publication-ab, recurring/{address-pr-comments,blackboard-size,blocker-reminders,phone-home,resolve-conflicts,trim-log}; untracked: recurring/usage-report
- deferred as retirement debt (done, but the remote branch still exists): add-the-megalaunch-dependency-resolution-append-lo, run-a-workflow-step-script-that-publishes-only-the, report-an-unknown-or-directory-workflow-name-witho, stop-the-shipped-bootstrap-import-skill-presenting, fix-the-google-skills-dead-helper-invocation-paths, give-recurring-runs-their-own-enter-and-exit-step, correct-script-tickets-on-which-supervisor-variabl, stop-the-test-suite-from-deleting-files-in-the-rea, make-retro-check-inbound-doc-links-before-deleting, move-the-assembler-trial-evidence-out-of-the-shipp, fix-the-windows-aws-walk-step-and-add-the-v1-14-at, let-dream-retro-handle-period-tickets-that-were-ne, stop-shipped-dream-scan-skills-presenting-coga-rep, in-workflwo-manage-beter-on-off-better-it-s-creati, v1/microkernel/13-move-ticket-authoring-to-a-command-ticket, v1/microkernel/14-move-skill-management-to-command-tickets, decide-whether-coga-retire-runs-retro-on-canceled, restore-coga-init-contracts-and-a-delete-topic-tha, v1/no-weird-state-in-personal-dir, sweep-orphan-tmp-trees-that-contain-read-only-dire, correct-migration-claims-the-fix-stale-branch-s-fi, remove-the-in-progress-status
- human-needed: `name-clone-scoped-recurring-scripts-among-the-scru` and `v1/01-urgent-roll-out-the-04b-edge-shims-on-this-repo-s-blocker` are done in Dream's stale local HEAD but already deleted on origin/main (merged Retro, #1282). The local checkout just needs to catch up; Dream did not touch it.

## Dream Skill: cleanup-orphan-markers

Generated: 2026-12-04T19:10:21+00:00
Task: `recurring/dream`

Result: no-op. No cleanup-eligible processed done tickets still have task directories.

## Dream Run Summary

Period 2026-W49, run 20261204T185508Z. Scans read origin/main because the local `main` (55280b650) is 324 commits behind. Every finding below has a durable home.

**Phases**
- Preflight ok.
- Phase 1, validate-drift: 124 human-needed on the stale local tree. Rechecked on origin/main, 4 classes remain (below).
- Phase 2, knowledge scan: 24/24 shards complete.
- Phase 3, contract audit: 9/9 shards complete.
- Phase 4, Retro: complete. 1 PR, 7 direct deletes, 1 untracked handoff deleted locally.
- Phase 5, cleanup-orphan-markers: no-op.

**Proposal PRs (pr-required, not merged)**
- #1326 git/push-and-open-pr and pr-publication describe what the script actually does; address-pr-comments excludes ticket state (findings 1–4).
- #1327 scan-protocol drops the removed digest carve-out; validate-drift skill orphan-tmp location (5, 6 skill half).
- #1328 phone-home: six statuses, not seven (7).
- #1330 script-tickets: config from COGA_COGA_OS_ROOT; import only declared deps (extracts from v1/microkernel/13 and /14).
- #1329 Retro knowledge PR: v1/03 owner decisions (no session guard or lock).

**Draft tickets**
- remove-plain-git-leftovers-that-the-fix-stale-doc: items 6 (template half), 10, 15. Land after #1325.
- write-the-shipped-prose-authoring-rule-into-a-live: the ks-24 gap plus the shipped-prose extracts.
- fix-three-stale-pointers-in-edge-code-agents-md-an: items 8, 12, 13.
- stop-bootstrap-ticket-offering-a-workflow-less-dra: item 9.
- decide-who-carries-the-obligations-pre-check-that: item 11 (owner choice).
- validate-drift-empty-description-three-new-title-o: brief-for-human for fix-coga-show, fix-logging-so-it-s-only-centralized, v1/bug-in-recurring-compile-problem.

**Already ticketed or covered**
- 22 plain-Git stale findings → fix-stale-doc-references-left-by-the-plain-git-mig (PR #1325).
- Item 14 (`coga skill status`) → fixed by #1324, merged during the run.
- validate-drift obsolete-key (11) → validate-drift-obsolete-key-frozen-workflow-steps.
- unfrozen-workflow (7) → validate-drift-unfrozen-workflow-canceled-tickets. Its live member list now includes the drafts add-the-coga-merge-pr-helper and add-the-coga-sync-git-helper.
- large-blackboard v1/03 → validate-drift-large-blackboard-v1-03-blackboard-o (#1329 deletes the ticket).
- large-blackboard recurring/dream → this period ticket, trimmed when the period rolls.

**Retirement debt** (done or canceled; Retro skipped them)
- 22 done tickets whose branches are still on origin, listed under Phase 4 outcome above.
- Canceled tickets carrying extracts that `coga retire` should route through Retro:
  - v1/06-handle-gh-not-being-installed-by-default (coga/init gh decision)
  - marketing/fix-installer/add-gemini-as-an-agent-coga-can-drive (host .gitignore managed block reaches only fresh init)
  - v1/microkernel/17-move-autoclose-to-the-edge (removed-recipe caller search misses multiline, single-quoted and argv forms)

**Human-needed**
- fix-stale-doc-references-left-by-the-plain-git-mig is blocked on its base branch, which merged as #1308. The block is probably clearable with `coga unblock`.
- The local checkout is 324+ commits behind origin/main and should be updated. The stale tree still shows name-clone-scoped-recurring-scripts-among-the-scru and v1/01-urgent-roll-out-the-04b-edge-shims-on-this-repo-s-blocker, which were already deleted on main by #1282.
- #1329 and #1325 both edit coga-dev/current-direction, in different hunks.
- Pre-existing test failures on clean origin/main in this environment: tests/test_open_pr.py (8) and the recurring/telemetry suites (23). They appear on unmodified main, so they did not come from these PRs. Worth a look.
