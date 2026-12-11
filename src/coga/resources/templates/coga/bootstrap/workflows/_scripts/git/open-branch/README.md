---
name: git/open-branch
description: Switch to the ticket branch or create it from its base, record the Git fields, and bump.
---

Use this script as a workflow `run: git/open-branch` step. Run its sibling
`run.py --no-bump` to prepare a branch during an existing step. Use
`--base <branch>` to supply the base explicitly. The script uses the
current ticket environment.

Without a recorded or supplied base, the base is the checked-out branch,
unless that is another ticket's `coga/*` branch or HEAD is detached; then it
is the default branch (`origin/HEAD`, else `gh`). A new branch starts at its
base, not at HEAD, so tickets never stack on each other by accident. The
live ticket (with its attachments) is carried onto the new branch even when
the base lacks it or holds an older copy. Commit or unstage staged changes
to the ticket or its attachments before creating the branch.
