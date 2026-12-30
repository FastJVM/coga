---
name: coga-dev/migration
description: Plan, verify and resume one Coga format change across a maintainer's known repositories.
---

# Roll out a format migration

A maintainer starts a rollout explicitly. By owner decision (2026-12-18), Coga
ships no packaged one-time job that recurring sweeps run once per repo after an
upgrade, and keeps no ledger of such jobs. The conversions known then already
had a bridge, so the runner would have had no job to run. It could also replay
a change before an earlier run was published: a ledger entry records an attempt
and does not prove that the conversion reached the base. The accepted cost is
that someone must start each rollout and revisit deferred repos. Reopen this
when a concrete migration can wait for a sweep and safely tolerate a replay.

Attach this local procedure to one Coga development ticket per migration.

```yaml
contexts:
  - coga-dev/migration
```

## Before the first write

Put the following in the ticket body.

- **Change.** Show old and desired bytes, affected paths and refs, and
  the target Coga version. Give a read-only check for both a work tree
  and a commit. It must identify stale items and prove the expected
  replacements, including preserved values. Save the before evidence.
- **Conversion and recovery.** Link the owning command or describe the
  smallest edit. List side effects, what to save and how to recover
  partial work. Keep recovery material beyond the launch's temporary
  directory.
- **Reader order.** If the new reader accepts both formats, upgrade first.
  If it rejects old data, inspect with Git, a compatible version or an
  independent report, convert and repeat the check before relying on it.
  If old readers reject new data, retire them before conversion. When
  neither version reads both, arrange a pause with the owner covering
  launches and sweeps through conversion, upgrade and verification.
- **Scope.** Name the owner's targets, exclusions, required publication,
  and any temporary code and retirement ticket.

**Control publication before running Coga.** An outermost command in
another repo, even `validate` or a failed apply, can
[publish pending tasks and logs](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/session-publish/SKILL.md)
while leaving other edits local. For versions supporting
[session nesting](../testing/SKILL.md), run from the selected Coga root
and scope the environment to each command, including reports and apply.
For example, set `candidate` to the absolute checkout path containing the
target version and its test environment.

```sh
COGA_SESSION_ROOT="$PWD" PYTHONPATH="$candidate/src" \
  "$candidate/.venv/bin/python" -m coga.cli validate --json
```

Stop if you cannot isolate session publication. Nesting still allows
the command's own Git operations.

## Inventory and inspect

1. On the blackboard record each checkout, selected Coga root (directory
   containing `coga.toml`), remote (omit credentials) and authoritative
   base. Group clones of one repo by relative root and base, allowing for URL
   aliases. Publish shared state once. Track independent repos separately.
   List each clone's unpublished work, local settings and follow-up.
   Keep inaccessible and deferred rows with reasons.
2. Discovery grants no permission. Obtain and record this session's grants
   for writes to other repos (including fetch), publication and any branch
   rewrites separately. Renew them on resume. Check command side effects
   even in report mode.
3. Inspect the branch, `git status --porcelain`, index and local commits.
   Compare the local base and tracking ref to
   `git ls-remote <remote> refs/heads/<base>`. Record the OIDs of all
   affected refs. Run the read-only check on the advertised revisions
   and the checkout. If objects are missing, fetch with permission
   or defer. For local-only targets name the authoritative local state
   and verify it in place without claiming publication.
4. Leave current targets untouched. Stop and ask about mixed, unknown or
   conflicting state or a failed check. For confirmed stale data work on
   a clean base matching the checked revision. Preserve unrelated work,
   using a separate authorized checkout if needed.

## Apply and verify

1. Review the planned paths and values, using report mode when available.
   For a command that publishes, verify the destination and planned ref
   updates before apply. Plan to check its published trees even if the
   checkout stays behind. For example,
   [migrate-step-scripts](../../../../src/coga/resources/templates/coga/bootstrap/migrate-step-scripts/ticket.md)
   fetches even to report and can push the base and ticket branches
   together. Verify its results without a second push.
2. Apply once. Review status, untracked files, staged and unstaged diffs
   and any committed changes against the saved revisions. Repeat the
   check and validate the resulting tree with the target version.
   For local edits such as
   [bootstrap/migrate](../../../../src/coga/resources/templates/coga/bootstrap/migrate/ticket.md),
   stage only the intended changes and review the complete staged diff.
   Commit them together and push to the intended base by fast-forward
   if publication is required.
3. For publication, read each affected remote ref again with `git ls-remote`.
   Fetch as authorized. Match the advertised, fetched and expected OIDs.
   Repeat the check at those commits, including any required branch
   cleanup. A successful command alone cannot establish publication.

## Stop and resume

On partial writes, unexpected diffs, failed verification, command errors
or rejected pushes, stop. Record the error, local HEAD and base, status,
recovery refs and observed remote OIDs (or unknown). Preserve the work.
On resume renew grants, repeat inspection and compare both sides with
the saved evidence before choosing an action.

| Verified state | Next action |
|---|---|
| All required refs current | Record verified revisions. Preserve and report any divergent local work. |
| Base stale and unchanged, complete local change | Review and validate again. Publish the missing change only. |
| Base advanced, local conversion unpublished | Reconcile with the new base, check what remains, convert only those items and repeat verification. |
| Partial, lost or conflicting work | Identify what survived locally and remotely. Agree on repair or recovery before retrying. |

Never repeat a destructive step without rechecking its target and grant.
Keep the table below on the ticket. Count only verified outcomes. Before
retiring temporary code, surface deferred, inaccessible and newly discovered
repos and outstanding local work. Require verification across the scope
or an explicit owner decision accepting each gap.

## Worked example

Suppose every ticket requires one integer field. Rename `priority: 2` to
`rank: 2` by hand before upgrading to a reader that rejects `priority`.
The old reader accepts both. From the checkout root, find every
`ticket.md` in the output of
`git ls-tree -r --name-only <oid> -- coga/tasks`. Read frontmatter via
`git show <oid>:<path>` and compare with the working files. Record each
path and value. Require exactly one of the two keys per ticket,
then only `rank` with the same values and all paths accounted for. Missing
or duplicate keys stop the rollout. Undo an uncommitted rename by
reversing only the reviewed hunk against the saved original.

The owner grants inspection, local edits and fast-forward pushes for
alpha and beta. Both checkouts start clean on their remote bases. Alpha
already has matching ranks. In beta the agent renames three keys, checks
the diff and values, validates with session publication suppressed and
commits `c0ffee1`. The push fails. Record the handoff immediately.

| Target / Coga root / base | Before | After | Outcome | Published | Next |
|---|---|---|---|---|---|
| alpha · ~/alpha/coga · origin/main | 2 ranks at a1b2c3d | unchanged | current | — | none |
| beta · ~/beta/coga · origin/main | 3 priorities at 4d5e6f7 | 3 matching ranks on clean main c0ffee1 | non-fast-forward, remote now 7777777 | — | compare both tips |
| gamma · ~/gamma/coga · origin/trunk | uninspected | — | deferred for release freeze | — | owner decision |

The next agent renews edit and push grants and gets permission to fetch
and rebase the unpublished commit. A fresh check at `7777777` shows the
original three priorities and a fourth in a new ticket. Local `main` still
holds the three verified edits based on `4d5e6f7`. Rebase that unpublished
commit onto `7777777`. Recheck the tree. Only the fourth key needs editing.
Review all four changes, repeat the check, validate, commit and push.
Once the advertised and fetched tips agree at `9a8b7c6` and all four ranks
match there, update beta's row to converted with that published revision
and no remaining action. Gamma still blocks retirement.
