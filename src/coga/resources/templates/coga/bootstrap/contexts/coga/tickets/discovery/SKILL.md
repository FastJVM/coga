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
  switch-back-or-rebase recovery instead (see [coga/git](../../git/SKILL.md)).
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

A task may reserve the exact sibling `ticket.py` as its
deterministic phase ([coga/script-tickets](../../script-tickets/SKILL.md)); no
other attachment changes dispatch. Attachments are never composed.

## Deleting a task

`coga delete <ref>` (or the `coga run delete-task <ref>` recipe) removes one
task from the working tree regardless of status: the whole task directory
and its attachments. The command makes no commit or audit
entry. After an unstaged deletion, `git restore -- <path>` recovers tracked
files. Use [`coga retire`](../../../../retire/ticket.md) for routine cleanup of
a `done` or `canceled` ticket.
