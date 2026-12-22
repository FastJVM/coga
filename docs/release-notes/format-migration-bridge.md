# Automatic format migration release notes

This release adds a temporary bridge that brings repos still holding older
Coga state up to the current formats. simplify/9 removes it after
**2027-01-31**. [coga/git/format-migration](../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/format-migration/SKILL.md)
owns the contract.

What changes for operators:

- **Active repos migrate on their next sweep.** When a repo has live
  `status: in_progress` tickets or recurring serviced periods only in
  `coga/log.md`, `coga recurring` runs the two packaged migrations. It
  publishes them as one base commit, `coga: migrate legacy ticket and
  recurring state`, then sweeps as usual.
- **Inactive repos are left alone.** A sweep in an inactive repo prints the
  applicable commands and skips the repo, even with `--force`. When you work on such a repo again,
  `coga launch` asks before migrating. Answer `y`, or run the commands
  yourself:

  ```bash
  coga launch bootstrap/migrate-in-progress -- --apply
  coga launch bootstrap/migrate-recurring-state -- --apply
  ```

- **Stale frozen workflows refuse.** A live ticket frozen before step scripts
  stops ordinary task launches and sweeps in that repo. Run
  `coga launch bootstrap/migrate-step-scripts` yourself; it can rewrite
  published branches.
- **The migration needs a clean base checkout** that matches the remote.
  Publish or remove pending changes first (`coga sync`). A rejected push
  leaves the checkout as it was and keeps the commit at
  `refs/coga/migration/pending`. Fix the cause and rerun.
