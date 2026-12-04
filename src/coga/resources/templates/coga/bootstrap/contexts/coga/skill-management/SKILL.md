---
name: coga/skill-management
description: The shapes skills take in a Coga repo (authored, GitHub-installed, local-installed, hand-vendored, bundled), how `coga skill` installs and updates them, and how to bring in an external skill.
---

# Skill management

Coga resolves a skill ref from the directory path: project-local
`coga/skills/<ref>/` first, then the package's `bootstrap/skills/`. Agents see
the effective set through the generated `coga/.agent-skills/` view. Every
install is explicit: `coga init` installs no skills and makes no `gh` call.

The generated view uses relative symlinks where possible. On Windows, links
to skills on another drive use absolute targets. This machine-local view
is rebuilt by init and launch and is not committed to the repository.

## Skill shapes

- **Repo-authored, namespaced**: `coga/skills/<ns>/<name>/`, copied from
  `_template/`. Frontmatter normally uses the Coga ref
  (`name: <ns>/<name>`); a skill meant to satisfy the portable Agent Skills
  grammar may keep a leaf `name:` (`ns/foo` may declare `name: foo`).
- **GitHub-backed, flat**: `coga skill install <owner/repo> <skill>` lands
  `coga/skills/<ref>/` under its upstream name. Membership is provenance, not
  a list: a skill is GitHub-backed exactly when its `SKILL.md` frontmatter
  carries `gh skill`'s `metadata.github-repo`. There is no
  manifest; a pack never installed, or removed, stays absent.
- **Local install**: `coga skill install-local <path>`. `gh skill` records it
  as `local-path` and skips it; the update report has no row for it. Treat it as pinned and reinstall explicitly;
  absence from a weekly report does not mean it was checked.
- **Hand-vendored**: committed under a namespace with `ATTRIBUTION.md` or
  `NOTICE.txt` plus `LICENSE.txt` recording source, license, and
  modifications, and no installer metadata. Refresh by re-copying the
  reviewed upstream revision and deliberately reapplying recorded changes.
  Keep the upstream leaf `name:`.
- **Bundled**: package-backed under `bootstrap/skills/`; `coga skill` never
  writes into `coga/bootstrap/`. See [coga/context-layout](../context-layout/SKILL.md).
  A repo copy of a bundled skill shadows it and `coga skill-status` reports it
  as `local-override`. Upgrading `coga` refreshes the package copy, never the
  repo override; an override that exists but is unusable fails rather than
  falling back to the package. Agent discovery uses the same override check;
  an incomplete local directory cannot expose stock instructions through the
  generated skill view. Repair that override before launching.

## Bringing in an external skill

Install a skill published on GitHub with `coga skill install`. For anything
`gh skill` cannot install (another host, a skill buried in a larger project,
or a pruned subset), hand-vendor it as above: copy the reviewed files into a
namespace, keep the upstream leaf `name:`, and add `ATTRIBUTION.md` (source,
upstream revision, removed paths, manual refresh) plus the upstream license.

Coga once had `coga skill install-url`, which downloaded any URL and tracked
it with `.coga-source.json` digests and an `include` allowlist. It was
removed (owner decision, 2026-12-03): it served one skill whose repository
ships a whole project around a root `SKILL.md`, and the generic digest,
pruning and archive machinery was not worth keeping for that case. The
accepted loss is automatic updates for such skills and installing from hosts
other than GitHub; a real need for either reopens the decision.
`coga skill update` deletes a leftover `.coga-source.json` and reports a
`removed-url-provenance` row; the skill is then unmanaged.

## `coga skill` commands

`coga skill` and `coga skill-status` are default aliases over one editable
stateless command ticket, [bootstrap/skill-manage](../../../skill-manage/ticket.md),
which owns the command contract: subcommands, exit codes, `--json` output,
the `--pr` guards and how to fork it. The writer subcommands are `install`,
`install-local`, `update` and `remove` (exact name, a normal
Git delete); `coga skill-status` is the read-only report. Flags are in
`coga skill <subcommand> --help`.

- `coga skill` wraps GitHub CLI `gh skill` (public preview, **gh 2.90.0+**);
  when it is unavailable Coga fails loud with an upgrade hint. `gh` is an
  external CLI, never a Python requirement.
- `update --all` emits one row per installed GitHub-backed skill. They are
  updated one `gh skill update --dir coga/skills
  --all <ref>` call at a time, so every outcome names that skill. Here `--all`
  only suppresses gh's confirmation; the explicit ref still selects one skill.
  Each outcome is `updated`, `unchanged`, `fetch-failed`, or `skipped-pinned`;
  gh output Coga does not recognise is `failed`, carrying gh's own words, so an
  unexpected gh change lands under follow-up rather than reading as a clean
  no-op. `gh` is probed once before any write. A
  GitHub-backed skill nested below the root (`ns/<name>`) is `failed` without
  calling `gh`, which would move it to `coga/skills/<name>`.
- Bundled refs without GitHub provenance emit no row in `update --all`,
  whether or not a repo override exists; those repo definitions are
  maintained in the repo. Other unmanaged directories also get no row.
  GitHub provenance still selects `gh skill` when a skill shares a bundled
  ref.
- An explicit `update <bundled-ref>` without GitHub provenance still reports
  `skipped-bundled`: a local override is maintained in the repo, while an
  uninstalled ref is refreshed by upgrading the Coga package.
- `coga skill update --all --json --pr` updates managed skills and opens or
  updates a draft PR on the shared `coga/skill-update` branch
  ([coga/git](../git/SKILL.md)), after `coga validate --json`. Before writing
  any skill file it refuses local work the branch switch would fail on or
  sweep up, and hand-pushed commits on the branch's open PR (see Rules for
  managed packs). Only the skills tree is committed; harmless edits elsewhere
  stay in place. The command ticket lists each guard.
- `coga skill-status` reports bundled skills as `package-backed` and a
  same-ref local skill as `local-override`. A `status` operand to `coga skill`, the retired reader
  spelling, exits 2 naming `coga skill-status`.

## Rules for managed packs

- **Treat GitHub-backed directories as read-only.** Nothing guards them
  against local edits: a local edit survives only until upstream moves, then the weekly job
  replaces it and its PR shows the upstream change, not the lost edit. Fix
  upstream, or convert to a hand-vendored namespaced copy.
- **Refresh only through `coga skill update`.** The weekly
  `recurring/skill-update` job runs `coga skill update --all --json --pr`. Ignore a
  pack's own bootstrap instructions (for example a skill telling the agent
  to run the pack's setup command); following them installs an unmanaged
  second copy.
- **Don't push fixes onto the open skill-update PR.** Each skill-update PR run
  rebuilds `coga/skill-update` from the base branch and force-pushes it.
  Before writing anything, it refuses when the branch's open PR carries a
  commit that is neither the job's own nor already on the push destination's
  base branch, by ancestry or by patch. The error lists each commit as
  `<short-sha> <subject>`, and the weekly job exits 2 until a human resolves
  it, even in weeks with no upstream change. Merge the PR, move the commits
  elsewhere, or close the PR to discard them deliberately, then retry. With no
  open PR, commits are not inspected. The job's own commit is recognized only
  by its exact message, `Update Coga-managed skills` with an empty body.
  Hand edits inside a merge commit's conflict resolution are not detected.
- **Keep Coga-managed skills flat** at `coga/skills/<ref>/`; `gh skill update
  --dir` has a known bug that relocates skills in nested directories.

## Dependencies

Coga installs nothing for a skill. The convention is a `requirements.txt`
beside `SKILL.md` that the operator installs into whatever Python runs the
skill's script; a failing import should name it. Upstream
`metadata.requires.bins` / `metadata.requires.install` frontmatter is read
nowhere by Coga; it only informs the reading agent.
