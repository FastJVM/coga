---
name: git/migration-publish
description: Temporary (simplify/13, removed by simplify/9 after 2027-03-09) — check, commit and publish the automatic format migration as one base commit.
---

`coga.format_bridge` runs this script; do not list it as a workflow step or
run it by hand. `coga/git` ("Format migration bridge") owns the contract.

- `check` requires the checkout to be on the base with a clean index and work
  tree (no untracked files anywhere, and no ignored files under
  `<coga root>/tasks/`, `<coga root>/log/` or `<coga root>/log.md`). With a
  remote it also requires the local base to be at the fetched
  `<remote>/<base>`. It prints the verified state as JSON.
- `publish` reads the check result and the path to the worker receipts on
  stdin. It verifies the original file entries against the base, builds a
  tree from the workers' converted bytes, and pushes its commit to the
  base. Local catch-up carries unrelated index entries across. A rejected
  push keeps the commit at `refs/coga/migration/pending`. The bridge uses
  the receipts for rollback. Without a remote the commit lands locally.
