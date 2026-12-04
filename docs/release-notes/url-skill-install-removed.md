# URL skill install removed — next release

`coga skill install-url` is gone. `coga skill` now installs only through
GitHub CLI `gh skill` (`install`, `install-local`), and `coga skill update`
updates only GitHub-backed skills.

- **Removed commands and flags.** `coga skill install-url` and
  `coga skill-status --check` (which only fetched URL sources) no longer
  exist. The `conflict`, `skipped-local-adaptation`, `locally-adapted`,
  `upstream-changed`, `up-to-date` and `not-checked` statuses are no longer
  emitted.
- **Existing URL installs.** A skill installed with `install-url` stays where
  it is and keeps working, but it is now unmanaged. The next
  `coga skill update` (including the weekly skill-update job) deletes its
  `.coga-source.json` and reports a `removed-url-provenance` row, so the
  delete shows up in the update output and the skill-update PR. Until then,
  `coga skill-status` lists the skill as `unmanaged` and names the stale file.
- **What to do instead.** Install a GitHub-published skill with
  `coga skill install`. For a skill `gh skill` cannot install, hand-vendor it
  under a namespace with an `ATTRIBUTION.md` and the upstream license, and
  refresh it by hand. See
  [coga/skill-management](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/contexts/coga/skill-management/SKILL.md#bringing-in-an-external-skill).

Coga's own repository no longer carries the URL-installed `clarity` skill or
the `marketing/write-post` skill that depended on it.
