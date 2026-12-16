# Recurring work in a temporary worktree

`coga recurring`, `coga recurring launch <name>` (and aliases such as
`coga dream`) and each repository of `coga recurring --all` no longer run
in the checkout they are started from. Each repository's work runs in a
temporary linked worktree at a fresh fetch of `<remote>/<base>`, and
everything the jobs changed is pushed to `<remote>/<base>` in one
`coga: recurring run` commit when the work ends. The worktree is then
removed. See `coga/recurring` ("Checkout policy" and "Publication").

What changes for an operator:

- Your checkout is never read for state, never blocks a run and is never
  modified. Being on a ticket branch or having uncommitted ticket edits no
  longer refuses a sweep, and `--all` no longer skips such checkouts.
- Pull the base to see what recurring work published.
- A Git repository with no remote now refuses recurring work.
- The run's commit is rebased once onto the base fetched at the end. A
  rebase conflict or a rejected push is not retried: the alert names the
  unpushed commits; reconcile them by hand, for example with
  `git cherry-pick <start>..<head>`.
- A run you finish by hand in your own checkout (`coga unblock`, then
  `coga launch recurring/<name>`) is deleted there by `git/recurring-exit`,
  which no longer publishes. Commit and push the removal yourself.

Removed: the per-step publication in `git/recurring-exit`, its
`run.py publish-state` mode, the `recurring/publish-state` recovery workflow
and the `git/recurring-publish` script. A leftover recovery ticket from
before this change can be deleted. The core module `coga.git_carry` is gone;
its helpers moved into the `git/_lib/ticket_git.py` script library, so a
local `git/_lib` override that imported `coga.git_carry` must take
`TicketGitError` and the carry helpers from `ticket_git` instead.
