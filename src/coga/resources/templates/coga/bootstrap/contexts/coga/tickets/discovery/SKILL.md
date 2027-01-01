---
name: coga/tickets/discovery
description: Where tickets live and how they are named — task discovery, the one ticket shape (a directory holding `ticket.md`), parked and group directories, task refs, deleting a task, finding a retired task in Git, and the reserved `ticket.py` sibling.
---

# Where tasks live and how they are named

Part of [coga/tickets](../SKILL.md).

Discovery walks `coga/tasks/` at any depth:

- **A task is a directory** holding `ticket.md`, plus any attachments the
  ticket owns. `coga create` always writes `<slug>/ticket.md`. A task
  directory owns its descendants. Discovery stops at that directory.
- **No file form.** A loose `<slug>.md` outside a task directory is the
  retired single-file shape. Discovery refuses the whole tree with
  `FileFormTaskError`, listing every such path. Commands that discover tasks
  exit nonzero. Plain `coga validate` prints the refusal on stderr and
  `coga validate --json` includes one `file-form-ticket` error in its report.
  Convert the tree with `coga launch bootstrap/migrate -- --apply`
  ([`bootstrap/migrate`](../../../../migrate/ticket.md)). On a `coga/*`
  ticket branch cut before the conversion, the refusal names the
  switch-back-or-rebase recovery instead (see [branch step scripts](../../git/step-scripts/SKILL.md#branch-step-scripts)).
- `README.md` is never a task; it documents its directory. Names starting
  with `_` are skipped at every level: `_template` is reserved (below), and
  any other `_`-prefixed directory is **parked**.
- A **parked** directory (such as `_v2/`) keeps files Coga never lists,
  launches, validates, or scans for Dream; they remain ordinary tracked files
  you commit with Git. It holds captures and wishes that need not be current or consistent.
  `coga create "_v2/<title>"` writes there, title-only is fine, and `coga
  ticket` refuses a parked target. `_template` is reserved at every level:
  `coga/.gitignore` ignores it, so `coga create` refuses it as a component. Pull an item forward with `git mv` out of
  the parked tree; it is then an ordinary ticket and must pass validation.
- Other directories are plain folders managed with `mkdir`/`mv`/`rm`; Coga
  has no command for them.
- **The directory is the group.** Related tickets sit side by side in a plain
  folder whose `README.md` holds shared material; the folder has no workflow,
  status, owner, or completion. There is no parent or umbrella ticket: when
  splitting work, give every deliverable to a real sibling ticket, then
  [delete the original](#deleting-a-task). Pick a group path other than
  the original's own path: `coga create` refuses to nest a ticket inside a
  task. Do not put `ticket.md` at a group root; that makes it a
  task, and discovery stops there. Coga deliberately has no split contract
  (no split procedure, roster section, or cross-link convention): agents rarely
  used the added instructions, so they were prompt noise. Reopen only on
  evidence of repeated oversized-ticket failures.

A task's identity is its **path under `tasks/`**: the bare leaf at top level,
otherwise the relative path (`marketing/social/relaunch`). Refs and log tags
use forward slashes on every platform, including native Windows. A ref resolves when
it is an exact ref or a unique prefix; a nested task's bare leaf does not
resolve, and ambiguous prefixes fail listing the matches. Agents use the exact
task directory printed in the composed prompt header rather than rebuilding it
from the ref. Log lines are tagged with the ref and never rewritten, so moving
a task orphans its history under the old tag: record the prior ref in the body
and grep for it.

A retired or deleted task (`coga retire`, `delete-task`, Retro) leaves its
body and blackboard only as a Git blob; `coga show` no longer finds it. Find
the deleting commit on the repo's default branch, then read the file from its
parent. `<control>` is the remote default branch (for example `origin/main`),
or the local default branch in a repo with no remote:

```bash
git log <control> --diff-filter=D --name-only -- \
  ':(glob)coga/tasks/**/<slug>.md' ':(glob)coga/tasks/**/<slug>/**'
git show <commit>^:<path>
```

The pathspecs name the slug exactly at any group depth, so a task whose slug
merely starts with `<slug>` is not matched. They keep the `<slug>.md` form
because history holds both shapes: tickets were single `<slug>.md` files
(file form) until every ticket became a directory. The newest hit that
deletes `<slug>/ticket.md` (or, for an older retirement, `<slug>.md`) is the
retirement; older hits are the `<slug>.md` → `<slug>/ticket.md` conversion or
an attachment removed earlier. Older tasks kept the blackboard in a sibling
`blackboard.md`; read it the same way.

A ticket's events, including why it was canceled, are in its `events.log`, or
in `coga/log/retired/<ref>.log` once it is deleted. Events from before
per-ticket logs existed are in neither, even for a ticket that is still live.
They are in the Git history of the retired shared log `coga/log.md`. Find the
commit that deleted that file and read it from the parent:

```bash
git log <control> --diff-filter=D --format=%H -1 -- coga/log.md
git show <commit>^:coga/log.md | grep -F '[<ref>]' | grep 'canceled ('
```

Drop the last filter for the ticket's full history. The file was sometimes
trimmed, so for a missing older line search its earlier revisions with
`git log <control> -S'[<ref>]' -- coga/log.md`.

A task may reserve the exact sibling `ticket.py` as its
deterministic phase ([coga/script-tickets](../../script-tickets/SKILL.md)); no
other attachment changes dispatch. Attachments are never composed.

## Deleting a task

`coga delete <ref>` (or the `coga run delete-task <ref>` recipe) removes one
task from the working tree regardless of status: the whole task directory
and its attachments, after moving each `events.log` to
`coga/log/retired/<ref>.log`. The command itself makes no commit and writes no
audit entry. When the outermost `coga` process ends, the
[session publish](../../git/session-publish/SKILL.md) pushes the removal and
the retired log to the base. Until then, `git restore -- <path>` recovers
tracked files; afterwards, recover them from the deleting commit's parent, as
above. Dream's Phase 4 retires eligible `done` and `canceled` tickets on its
weekly run ([coga/lifecycle](../../lifecycle/SKILL.md)); use
[`coga retire`](../../../../retire/ticket.md) to retire one sooner.

### Live-link warning

`coga delete` and `coga retire` on a `done` ticket each remove a task for
good. Each warns on stderr about lines that still link
to the task's live path. The warning lists `<file>:<line>: <text>` rows and
never changes the exit code or stops the removal. A line counts when one of
its tokens names `<tasks-root>/<ref>` (or a path under it) relative to the
checkout root, resolves there as a relative link from its file, or is a
`/blob/<ref>/` or `/tree/<ref>/` URL to that path whose ref is not a 7-40
character hex commit. A hex-shaped ref is taken as a permalink without
checking. These do not count: a longer slug sharing the prefix, a copy of the
path inside another tree such as a test fixture, and a bare leaf or another
path ending in the leaf.

URL rows can be false (known limitation, no follow-up ticket). The scan does
not check the URL's host or repository, and it reads everything between
`/blob/` and the task path as the Git ref. It therefore reports a link to the
same path in another repository, and a link to a copy such as
`/blob/main/tests/fixtures/<name>/coga/tasks/<ref>`. Ignore those rows.

The scan runs no Git. It reads regular files under the checkout root (the
directory holding `.git`, else the Coga root), skipping dot-prefixed
directories, the tasks root, `log/`, `log.md`, symlinks and special files
such as named pipes. A NUL byte marks the whole file as binary and excludes it.
Untracked files and restricted trees such as `docs/archive` are read too, so
the operator judges each row. Links from other live tickets are out of scope.
A recurring period task (`recurring/<name>`) is recreated every period and is
never scanned. A filesystem error prints one `reference check skipped
(<reason>)` line and the removal proceeds. The `delete-task` recipe and
recurring replacement do not scan.

To fix a row, remove the reference when it only says where something came
from. When the reader needs the ticket, repoint it to a commit permalink of a
commit that still holds the task: the deleting commit's parent (`<commit>^`, found as above), or the
committed tip before the deletion is committed.
