---
title: Address, verify, review and merge open PRs
# No `agent:` on purpose: a stateless bootstrap target with no explicit
# main-agent choice resolves to the configured default, so a repository
# without Claude still runs the delegated sweep with its own agent.
---

## Description

Command ticket for the `merge-prs` verb. One sweep over the repository's open
pull requests takes each PR as far as it can go: address its unresolved review
threads and unanswered comments, verify the head, review the change, and merge
it once verification and review pass. After the last PR it runs
`coga close-merged`, so an owning ticket waiting at its final owner gate closes
the same day its PR merges.

`coga merge-prs` is a default alias for `coga launch bootstrap/merge-prs`. Pass
one PR number or URL to scope the run, for example `coga merge-prs 631`; omit it
to sweep every open PR. The optional selector arrives in the composed prompt's
`## Launch arguments` JSON array. The `recurring/merge-prs` template runs the
same command daily.

This target is stateless: do not create a task per run, edit this ticket, write
results to any ticket blackboard, or run `coga bump`. Print the per-PR report,
run `coga close-merged`, post the roll-up through `coga slack`, then end the
session with `coga mark done bootstrap/merge-prs`.

There is no attending human. Nothing here asks and waits. A request or finding
that needs a human answer gets one marker comment saying which decision is
needed, and the PR is reported `needs-human` and left unmerged. `coga block` is
not available: this target has no ticket to park.

### Scope

The target set is **open PRs targeting `main`**. With no selector, enumerate it
with `gh pr list --state open --limit 10000`; the default 30-result limit is
not a complete sweep. If that returns exactly 10,000 rows, treat the result as
truncated and finish enumeration with paginated `gh api` calls before changing
anything. With one selector, resolve that PR with `gh pr view` and require it
to be open. Do not enumerate worktrees, ticket `branch:` lines, or branches
without an open PR.

Read the `## Launch arguments` JSON array exactly when the section is present;
an absent section means the launch had no positional arguments:

- no section (equivalent to `[]`) means all open PRs.
- `[PR]` means only that PR number or URL.
- Any other arity is invalid: print `usage: coga merge-prs [PR]`, make no
  changes, and stop the run.

Comments from **every author** count: the owner, teammates, bots, and
`/code-review` output alike. Only this command's own markers (step 3) take a
comment out of scope.

Rebasing is not this command's job. A PR GitHub reports `CONFLICTING` is
reported `conflicting` and skipped: `resolve-conflicts` rebases it, and the
next sweep picks it up.

### Owning ticket and merge authority

The sweep merges a PR only when nothing else is still working on it. Before
touching a PR, look for its owning ticket: a live (`active` or `blocked`)
ticket under the Coga root's `tasks/` whose `## Dev` block records `pr:` equal
to the PR URL ([Ticket Git record](context:coga/git)).

- No owning ticket: the PR is in scope.
- An `active` owning ticket on its final workflow step, held by `owner`: in
  scope. This is the owner review gate that `coga close-merged` closes after
  the merge.
- Any other owning ticket (blocked, on an agent step, on an earlier owner step,
  or on `code/agent-merge`'s own `merge` step): report `skipped-in-progress`
  with the ticket slug and step, and do not read comments, push, or merge.
  Its workflow still has work that may push the same branch.
- More than one live ticket recording the same `pr:`: report
  `skipped-in-progress` naming both slugs.

### Run order

Process PRs sequentially. Each PR goes through these steps in order and stops
at the first step that reports a final status.

1. **Preflight.** Start from the repository root. Confirm `git` and `gh` can
   read the repository (`gh auth status`). Use the current branch's upstream
   remote, falling back to `origin` if unset. Query PR metadata with
   `gh pr view <n> --json number,title,url,state,isDraft,baseRefName,headRefName,headRefOid,headRepository,headRepositoryOwner,isCrossRepository,mergeable`
   (in sweep mode, from the complete `gh pr list` result above) and keep the
   observed head OID. Report and skip, in this order:
   - title starting with `Human Review needed` → `skipped-human-review`, even
     when it is the selected PR. These legacy conflict PRs stay with their
     owner.
   - base other than `main` → `skipped-base` with the base named;
   - head repository other than this repository (a fork) → `skipped-fork`;
   - draft → `skipped-draft`;
   - owning ticket out of scope (above) → `skipped-in-progress`;
   - `mergeable` is `CONFLICTING` → `conflicting`; if it is `UNKNOWN`, retry
     the read a small, bounded number of times and report `conflicting` if it
     stays unknown.

   Then prove the destination. Require
   `git remote get-url --push --all <remote>` to return exactly one non-empty
   URL that identifies `<headRepositoryOwner.login>/<headRepository.name>`,
   and record it as `<verified-push-url>`. Fetch the head branch from that URL
   into a fresh private ref `refs/coga/merge-prs/<unique-token>` and require
   its OID to equal the observed `headRefOid`. Delete the private ref after
   recording its OID, on success or failure. A missing, multiple, or
   mismatched destination, or a failed head proof, is `push-failed`: report
   the reason and skip the PR without changes or comments.
2. **Inventory what needs addressing.** Three sources, all paginated. The
   URL gives `<owner>/<repo>` (the base repository) and `<n>`.
   - Inline threads, through `gh api graphql` (`gh pr view --comments` does
     not expose thread resolution):

     ```graphql
     query($owner: String!, $repo: String!, $number: Int!, $cursor: String) {
       repository(owner: $owner, name: $repo) {
         pullRequest(number: $number) {
           reviewThreads(first: 100, after: $cursor) {
             pageInfo { hasNextPage endCursor }
             nodes {
               id
               isResolved
               isOutdated
               path
               line
               originalLine
               comments(first: 100) {
                 pageInfo { hasNextPage endCursor }
                 nodes { id body url createdAt author { login } }
               }
             }
           }
         }
       }
     }
     ```

     Call it as
     `gh api graphql -F owner=<owner> -F repo=<repo> -F number=<n> -f query='<query>'`,
     adding `-F cursor=<endCursor>` until `hasNextPage` is false. Fetch the
     rest of any thread with more than 100 comments; never truncate silently.
     Keep threads whose `isResolved` is false. Read outdated threads too: the
     requested behavior may still be missing.
   - Top-level PR comments:
     `gh api --paginate repos/<owner>/<repo>/issues/<n>/comments`.
   - Review summaries:
     `gh api --paginate repos/<owner>/<repo>/pulls/<n>/reviews`, keeping
     reviews in state `CHANGES_REQUESTED` or `COMMENTED` with a non-empty body.
     `APPROVED` and `DISMISSED` are not requests. A summary request that one
     of the same review's threads already states is covered by that thread
     and gets no separate reply; a summary request no thread represents is
     its own item.
3. **Apply the marker-based re-run guard.** The sweep posts through the
   operator's `gh` token, so its comments carry the operator's login; an
   author-based guard would answer its own reply the next day. Every comment
   the sweep posts therefore embeds a fixed HTML-comment marker. A reply
   names the item it answers:

   `<!-- coga:merge-prs reply-to:<thread-or-comment-id> -->`

   For a thread the id is its GraphQL node id; for a top-level comment or
   review summary it is the REST `id`. The rules, applied identically to all
   three sources:
   - A comment containing `coga:merge-prs` or `coga:address-pr-comments` is
     never in the to-address set. The second is the marker of the retired
     `address-pr-comments` sweep, and a reply carrying
     `<!-- coga:address-pr-comments reply-to:<id> -->` counts exactly like a
     `coga:merge-prs` reply to the same id.
   - An item is **addressed** iff a later comment carries a reply marker for
     its id: for a thread, its last comment; for a top-level comment or
     review summary, a later top-level comment.
   - A new non-marker comment after the marker re-opens the item.

   Addressed items are not re-read or re-analyzed.
4. **Select a safe worktree.** Inspect `git worktree list --porcelain`. Never
   touch the `main` checkout. If the PR's head branch already has a worktree,
   use it only when it is clean, has no merge, rebase or cherry-pick in
   progress, and its HEAD equals the observed head OID; otherwise report
   `skipped-dirty` and never stash, reset, or overwrite that work. When no
   worktree owns the branch, fetch `refs/pull/<n>/head`, confirm the fetched
   OID still equals the observed head OID, and create a temporary detached
   worktree at that OID. Record the original head OID before any change.
5. **Address each item.** For every item in the to-address set, decide whether
   it needs a code change, is already satisfied by the current head, or needs
   a human answer. A request that is ambiguous, contradictory, optional in a
   way that changes the PR's intent, or scope-expanding gets no code change:
   it receives one marker reply saying which decision the human has to make,
   and the PR ends `needs-human` after step 9's replies. For the rest, make the
   smallest coherent changes that satisfy them. Keep unrelated cleanup out of
   the diff. Commit with a short factual subject and never stage
   `coga/log/**` or `coga/tasks/**`.
6. **Review.** Review the whole change, `git diff origin/main...HEAD` after
   `git fetch <remote> main`, against the repository's own instructions
   (`AGENTS.md`, `CLAUDE.md`, the Coga repo context and any topic they make
   required reading): correctness, tests for changed behavior, documentation
   the change makes stale, and leftover debugging or unrelated edits. Fix a
   clear, in-scope defect the same way as step 5 and commit it. A finding
   that is a judgment call, would change the PR's intent, or needs knowledge
   the sweep does not have is not fixed: it makes the PR `review-failed`, and
   step 10 posts it in the verdict.
7. **Verify.** On the worktree's final HEAD, run every check the repository's
   instructions require for a change before merge (for example the test
   suite and validators that `AGENTS.md` names), regardless of which paths
   changed. Record each exact command and its result. A failing or
   unavailable required check is `verify-failed`: do not push, restore the
   worktree to the recorded original OID, and go to step 10. Never push first
   and verify afterward.
8. **Push with the observed lease.** Only when steps 5 and 6 committed
   something. Immediately before pushing, refresh the PR's `state`, base, head
   repository, `headRefName`, and `headRefOid` and require it to remain open
   against `main` on the same branch and repository. Repeat the
   single-push-URL check, requiring `<verified-push-url>`; fetch the head from
   that URL into a fresh private ref and require `<verified-remote-oid>` to
   equal the fresh `headRefOid` and the recorded original OID; prove
   `git merge-base --is-ancestor <verified-remote-oid> HEAD`; then run

   `git push --force-with-lease=refs/heads/<head-ref>:<verified-remote-oid> <verified-push-url> HEAD:refs/heads/<head-ref>`

   and require the post-push `headRefOid` to equal `git rev-parse HEAD`. The
   lease is a compare-and-swap guard, not permission to rewrite history; never
   use another force option. If the destination changed, the head moved, or
   the lease rejects, do not weaken or retry it: restore local state and
   report `push-failed`. When nothing was committed, run the same destination
   checks and fetch instead, and require the fetched OID, the fresh
   `headRefOid` and `git rev-parse HEAD` to be identical, so every reply
   describes the PR's current head.

   This is how the sweep reconciles with ticket branches: it only ever
   advances a PR head under an exact lease and never touches `main`. A ticket
   checkout still holding the old head has a stale remote-tracking ref, so
   its next push is rejected instead of discarding the sweep's commits; it
   fetches and rebases first.
9. **Reply without resolving.** Only after step 8's proof succeeds. Threads:

   ```graphql
   mutation($threadId: ID!, $body: String!) {
     addPullRequestReviewThreadReply(
       input: { pullRequestReviewThreadId: $threadId, body: $body }
     ) { comment { id url } }
   }
   ```

   called as
   `gh api graphql -F threadId=<thread-node-id> -f body='<reply>' -f query='<mutation>'`.
   Top-level comments and review summaries:
   `gh api repos/<owner>/<repo>/issues/<n>/comments -f body=<reply>`. Every
   reply embeds the step 3 marker for its item, says what changed (or why the
   current head already satisfies it), names the commit when useful, and
   reports the verification result. Re-read the item immediately before
   replying so a retry does not post twice. Never call `resolveReviewThread`
   or any action that resolves a conversation; the reviewer resolves it.
10. **Merge or hold.** Merge only when the PR has no `needs-human` item, the
    review left no unfixed finding, and every required check passed on the
    pushed head. Then, as `code/merge-pr` does:
    - Refresh the PR with
      `gh pr view <url> --json state,isDraft,baseRefName,headRefOid,mergeable,statusCheckRollup`
      and require it open, not a draft, based on `main`, `headRefOid` equal to
      the verified head, and not `CONFLICTING`.
    - When `statusCheckRollup` is non-empty, run
      `gh pr checks <url> --watch --fail-fast`; a failure is `verify-failed`.
    - Choose the merge method from
      `gh repo view <owner>/<repo> --json viewerDefaultMergeMethod,mergeCommitAllowed,rebaseMergeAllowed,squashMergeAllowed`:
      the viewer's default when it is enabled, otherwise the only enabled
      method. Anything else is `merge-failed`.
    - Run `gh pr merge <url> --<method> --match-head-commit <verified-head>`.
      Do not pass `--delete-branch` or `--admin`. A refusal (branch
      protection, a required review, a moved head) is `merge-failed` with
      GitHub's reason; never retry with weaker flags.

    A PR that is not merged gets one verdict comment, unless one already
    exists for the same head:

    `<!-- coga:merge-prs verdict head:<verified-head-oid> -->`

    followed by the status, the failing checks with their commands, the
    review findings, and the decisions a human must make. On a later run, a
    PR whose head still has a verdict comment and whose to-address set is
    empty is reported `held` without re-reviewing or re-verifying: nothing
    changed since the last verdict. A new comment or a new head re-opens it.

### Restore and cleanup

A PR that is not successfully pushed is left as found. In an existing
worktree, restore the recorded original OID only because it was proven clean
before the run. Remove a temporary detached worktree with
`git worktree remove`, then its empty temporary parent. Never delete a
pre-existing worktree or branch. Never touch, rebase, or push `main`. Always
delete each private fetch ref after recording its OID.

Never run `coga bump` or `coga mark` on a PR's owning ticket. The sweep's
only ticket writes come from `coga close-merged` below, which closes owning
tickets through their own `coga mark done`.

### Close merged tickets

After the last PR, run `coga close-merged` once from the repository root. It
closes each of the operator's own tickets that is `active` on its final owner
step with a merged PR, provided the checkout is on that ticket's `base:`, and
reports every other merged ticket (blocked, someone else's, on another step,
checkout elsewhere) for its owner. Its rules and failure modes are owned by
`bootstrap/close-merged`. Copy its summary line into the report. A non-zero
exit is a command failure: name it in the final report and the roll-up, then
continue to the roll-up.

### Report

Print exactly one stdout line per selected PR as soon as its outcome is known:

`PR #<number> <head-ref> — <status> — <detail>`

Use these status tokens exactly:

- `merged`
- `held`
- `needs-human`
- `review-failed`
- `verify-failed`
- `merge-failed`
- `push-failed`
- `conflicting`
- `skipped-in-progress`
- `skipped-dirty`
- `skipped-draft`
- `skipped-fork`
- `skipped-base`
- `skipped-human-review`

`<detail>` names what was addressed and pushed (commit), the checks run, and
the reason for any hold. A PR that is not merged is left open with its verdict
comment; the next sweep picks it up after a new comment or push.

After the `close-merged` line, post one compact count roll-up naming the PR
numbers that need human attention, then end the session:

`coga slack --task bootstrap/merge-prs --message "<one-line roll-up>"`

`coga mark done bootstrap/merge-prs`

A Slack failure is a command failure and must be surfaced: state it in the
final report, then still run `coga mark done` so the session ends promptly.
The PR comments and the Slack line are the only cross-run record: do not
persist the per-PR lines or roll-up in this command ticket or in any task
file.
