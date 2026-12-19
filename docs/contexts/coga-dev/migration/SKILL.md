---
name: coga-dev/migration
description: Roll out one Coga format change across a maintainer's known repositories — define the change, inventory targets, inspect before writing, apply and verify on the remote base, stop and resume from actual state, and leave a per-repo handoff on the rollout ticket.
---

# Roll out a format migration

Use this procedure when a Coga change needs existing repositories' state
converted. A maintainer starts each rollout explicitly from a ticket.
Nothing here runs by itself. It is local to Coga development: adopting
repos get a conversion through its owning command and the
[release notes](../../../release-notes/README.md), not through this topic.

## Start a rollout

Create one ticket per migration and attach this topic:

```yaml
contexts:
  - coga-dev/migration
```

The ticket body supplies what this topic leaves open:

- **Change**: the five items under [Define the change](#define-the-change).
- **Targets**: the owner's list of repositories, and any exclusions.
- **Grants**: which repos the session may edit, whether it may push, and
  whether it may rewrite published branches. Record each grant on the
  blackboard, as the base prompt requires for writes outside this repo.
- **Target Coga version**: the package that reads the new format.
- **Retirement**: the temporary code this rollout lets someone delete, if
  any, and the ticket that deletes it.

The inventory and per-repo results live on that ticket's blackboard. A new
migration needs a new ticket, not an edit to this topic.

## Define the change

Write these in the ticket before touching any repo:

1. **Old state.** Concrete paths, keys and an example of the old bytes.
2. **Desired state.** The same paths after conversion.
3. **Read-only check.** A command that classifies a tree as *current*,
   *needs conversion* or *ambiguous* and writes nothing: the owning
   command's report mode, a `coga validate` issue kind, or a `git grep`.
   It must run against a ref (`git grep <pattern> <remote>/<base> --`)
   as well as a work tree, so it can judge the remote base.
4. **Conversion.** The owning command, linked to its ticket (for example
   [bootstrap/migrate](../../../../src/coga/resources/templates/coga/bootstrap/migrate/ticket.md)),
   or the smallest hand edit. Note whether it commits, pushes or rewrites
   branches itself.
5. **Recovery.** How to undo a partial write: the files to restore, a ref
   the command keeps, or the command's own recovery section.

Then state the **reader order**, the safe order between upgrading Coga and
changing the data:

- **The new reader accepts both formats.** Upgrade first and convert in
  any order.
- **The new reader rejects old state.** Do not rely on it in a repo until
  that repo is converted. Run the read-only check first: a report mode or
  `--read-only` launch, the old package, or `git grep`. Convert and
  verify, then run the new reader. A sweep or launch on an upgraded
  machine meets the old state too, and this procedure cannot pause
  recurring work. Convert before that machine upgrades, or record the
  refusals it will produce until conversion.
- **The old reader rejects new state.** Convert only after every machine
  and clone that launches or sweeps the repo runs the new version.

## Inventory

Record one row per target on the blackboard:

- **Checkout and Coga root.** The path, and the directory holding
  `coga.toml` that commands select there.
- **Authoritative base.** `<remote>/<base>`, where ticket state lives
  ([coga/git](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md#branch-to-merge)).
  `git -C <path> remote -v` and `git ls-remote <remote> refs/heads/<base>`
  read it without writing.
- **Clones and repos.** Clones of one remote URL form one target: convert
  and publish once, then have the other clones pull and recheck. Repos with
  different remotes, or none, are separate targets.
- **Checkout-local work.** List uncommitted changes, unpushed commits,
  ticket branches, `coga.local.toml` and local-only state separately. The
  base does not hold them, so the conversion does not reach them.
- **Deferred or inaccessible.** Keep the row and give the reason.

Finding a repo on disk grants nothing. Editing, fetching into it and
pushing need the owner's grant for that repo.

## Inspect before writing

For each target:

1. Read its state: current branch, `git status --porcelain`, the local base
   against the remote base OID, and unpushed commits.
2. Run the read-only check against the remote base and the checkout.
3. Classify:
   - **Current.** Record the evidence and leave the repo untouched.
   - **Ambiguous.** Mixed or conflicting state, an unknown shape, or a
     check error. Stop on this target, record it and ask the owner.
   - **Needs conversion.** Continue only with a grant for this repo, and
     with a separate grant if the conversion rewrites published branches.
4. Work only on a tree at the remote base: the checkout's base when it is
   clean and equal to the remote, otherwise a temporary worktree at
   `<remote>/<base>` once a grant covers it. Never stash, reset or discard
   unrelated work to make room.

## Apply and verify

1. Run the conversion's report mode and review the plan.
2. Apply it with the command or the smallest edit.
3. Review the diff (`git status --porcelain`, `git diff`): only the
   intended paths changed.
4. Repeat the read-only check: the tree is now current.
5. Validate from that Coga root with the target version, for example
   `PYTHONPATH=<candidate>/src python -m coga.cli validate --json`. Record
   unrelated existing errors; do not fix them here.
6. Publish according to the command's own behavior:
   - A command that commits and pushes (as
     [bootstrap/migrate-step-scripts](../../../../src/coga/resources/templates/coga/bootstrap/migrate-step-scripts/ticket.md)
     does) needs no second commit.
   - A command that only writes (as `bootstrap/migrate` does) needs an
     ordinary commit and a fast-forward push to the base.
   - Any outermost `coga` command also runs the
     [session publish](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md#session-publish),
     which may push changed `coga/tasks/` and `coga/log/` paths by itself,
     and refuses when an unpushed local commit touches them. Read the
     resulting Git state; do not assume it.
7. Verify on the remote: `git ls-remote <remote> refs/heads/<base>` names
   the commit you expect, and the read-only check against the fetched
   remote base reports *current* for every path the migration changes.

## Stop and resume

Stop the target on a partial write, a failed check or validation, an
unexpected diff, a command error or a rejected push. Do not retry, reset,
force-push or rerun the apply.

Record what is actually there: local HEAD and base OIDs, `git status
--porcelain`, the remote base OID, any ref or scratch the command kept, and
the exit code and message. Leave the work recoverable: keep the local
commit or working tree, and keep anything the command retained.

To resume, read both sides again and decide from that evidence:

| Remote base | Local | Next action |
|---|---|---|
| Check reports current | any | Published. Record the remote OID; fast-forward the clone. |
| Stale, unchanged since the attempt | Holds the converted commit | Re-verify the commit and push it again. |
| Stale, moved since the attempt | Holds the converted commit | Rebase the commit, rerun the check on the result, convert only what the new base added, validate, push. |
| Stale | Conversion lost or partial | Restore with the recovery path, then start again from the report. |
| Conflicts with the change | any | Ambiguous: stop and ask the owner. |

The blackboard records evidence. It never shows that a conversion was
committed or pushed: only the check against the remote base does. A
destructive step, such as a branch rewrite, force push or deletion, is
never repeated without rechecking its target and holding its grant.

## Handoff

Keep one table on the rollout ticket's blackboard and update rows in
place:

```markdown
| Target | Root / base | Before | After | Outcome | Published | Next |
|---|---|---|---|---|---|---|
| alpha | ~/src/alpha · origin/main | check: current @ a1b2c3d | — | current | — | none |
| beta | ~/src/beta · origin/main | check: 3 stale @ 4d5e6f7, 4 @ 7777777 | check: current @ 9a8b7c6 | converted | 9a8b7c6 | none |
| gamma | ~/src/gamma · origin/trunk | not inspected | — | deferred: owner freeze until 01-15 | — | owner decision |
```

Only verified rows count as done. A deferred or inaccessible repo keeps
its row until the owner decides it.

Temporary migration code (a one-shot command, a bridge or a compatibility
read) may retire when every listed target is verified current on its
remote base or explicitly accepted by the owner as uncovered. Name any
deferred, inaccessible or unlisted repos in one line for that decision.
The retirement itself belongs to the ticket that owns the code.

## Worked example

Hypothetical change: ticket frontmatter key `priority:` becomes `rank:`,
and the target version rejects `priority:`. Read-only check:
`git grep -l '^priority:' <ref> -- coga/tasks`. Conversion: a hand edit of
the key. Recovery: `git restore` the listed files. Reader order: convert
before relying on the new reader in each repo. Grants: edit and push alpha
and beta, no branch rewrites. Targets: alpha, beta and gamma.

**alpha.** The check against `origin/main` at `a1b2c3d` lists nothing.
Outcome: current. Nothing is written.

**beta.** The checkout is clean on `main`, equal to `origin/main` at
`4d5e6f7`. The check lists three tickets. The agent edits them, sees three
one-line diffs, reruns the check (empty), validates with the target
version and commits `c0ffee1`. The push is rejected as non-fast-forward.
The agent stops and records:
`local main c0ffee1 (parent 4d5e6f7); origin/main 7777777; not published`.

**gamma.** The owner froze it for a release. Recorded as deferred.

**Resume.** A new agent reads the beta row and does not trust it. It
fetches `origin/main` (now `7777777`), runs the check there and finds
`priority:` in four tickets. Three are the ones converted in `c0ffee1`.
The fourth was added upstream since. The local commit still holds the
conversion, so the row "stale, moved since the attempt" applies. The agent
rebases `c0ffee1` onto `7777777`. The three edits come along and are
not reapplied. It runs the check on the rebased tree, which now lists one
ticket, and edits only that one. It amends, validates and pushes
`9a8b7c6`. `git ls-remote` returns `9a8b7c6`, and the check against
`origin/main` is empty. Only now does the row say converted.

The rollout is not finished: gamma stays deferred. The bridge may not
retire until the owner accepts gamma as uncovered or a later session
converts it.
