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
- `publish` reads that JSON on stdin and commits every Coga-root path that
  differs from the verified base OID. The commit is built in a temporary index
  read from that OID and pushed as an ordinary fast-forward. A rejected push
  keeps the commit at `refs/coga/migration/pending` and restores the
  pre-apply bytes. Without a remote the commit lands on the local base only.
- `restore` reads the same JSON and puts every changed Coga-root path back to
  the verified base OID after a worker failed.
