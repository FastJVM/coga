---
title: Manage Coga skills
---

## Description

This stateless script ticket owns the `coga skill` command contract. Its
sibling `ticket.py` is the entry point; `skill_manager.py` installs, updates,
removes and reports skills, and `skill_update_pr.py` runs the `--pr` flow.
There is no agent phase, workflow, task or blackboard. Skill shapes,
provenance rules and the rules for managed packs belong to
[coga/skill-management](context:coga/skill-management).

### Two aliases, one directory

- `coga skill` is the default alias `launch bootstrap/skill-manage --`. It
  runs the writers under ordinary launch.
- `coga skill-status` is the default alias
  `launch --read-only bootstrap/skill-manage -- --read-status`. A script
  child cannot see whether it was dispatched read-only, so the alias passes
  `--read-status` as the first script operand. With that operand first the
  script accepts only `--check`, `--json` and `--help`; any writer
  subcommand or other operand exits 2 before configuration loads. The alias
  appends user argv, so `coga skill-status update --all` is refused.
  `coga skill --read-status` also runs the reader; it is stateless and writes
  nothing either way.

The two-word reader spelling was retired: a `status` operand to `coga skill`
exits 2 naming `coga skill-status`, before configuration loads. A user alias whose expansion targets the former
`skill` built-in fails configuration with a pointer to
`launch bootstrap/skill-manage --`.

### Subcommands

| Command | Effect |
| --- | --- |
| `coga skill install <owner/repo or URL> [skill]` | Install a GitHub-backed skill through `gh skill`. |
| `coga skill install-local <path> [skill]` | Install a local directory or bundle through `gh skill --from-local`. A relative `<path>` resolves against the repository root, where the script runs, not the caller's working directory. |
| `coga skill install-url <url> [skill-or-path] [--force]` | Download a non-GitHub URL and record `.coga-source.json` provenance. `--force` overwrites a locally adapted URL skill. |
| `coga skill update <skill>` / `update --all [--json]` | Update one exact skill or every managed skill. `--json` prints the summary (`counts`, `results`, `verification`, `pr_url`) as the only stdout. |
| `coga skill update --all --json --pr [--pr-title T] [--base B] [--remote R]` | Update every managed skill and publish the clean results as a draft PR (below). |
| `coga skill remove <skill>` | Remove one exact installed path as a normal Git delete. |
| `coga skill-status [--check] [--json]` | One row per installed skill with its source and state. `--check` fetches URL sources to classify update availability with the update vocabulary. `--json` prints a list as the only stdout. |

Writers need a configured user; the reader does not, and needs no agent,
TTY or network unless `--check` fetches. `coga skill` with no arguments
prints help and exits 2. `--help` follows the
[script-tickets](context:coga/script-tickets) help contract.

Exit codes: 0 on success, including an update run whose rows need
follow-up; 2 for argument, configuration and skill-management errors
(printed on stderr). `--pr` requires `--all`; `--pr-title`, `--base` and
`--remote` require `--pr`.

Stderr carries the alias framing (`→ coga launch bootstrap/skill-manage -- ...`).
A stateless script launch writes no audit line. An explicit `coga launch
--agent <agent> bootstrap/skill-manage -- ...` uses the standard launch
handling for script targets.

### The `--pr` flow

The weekly `skill-update` recurring job runs this command through the public
CLI. In order, it:

1. Refuses, listing each path, local work the switch to the shared
   `coga/skill-update` branch would fail on or sweep up: unmerged paths,
   staged or unstaged edits or untracked files at paths that differ on the
   base branch, any local edit under the skills tree, or a skills tree that
   differs from the base branch.
2. Refuses when that branch's open PR carries a commit that is neither the
   job's own (exact message `Update Coga-managed skills`, empty body) nor
   already on the push destination's base branch by ancestry or by patch.
   The branch's push URLs must name one github.com repository; the lookup
   uses that host and repository explicitly.
3. Runs the update, then rebuilds the branch from the base, commits only the
   skills tree, runs `coga validate --json`, force-pushes with a lease on the
   remote head observed in step 2, and opens or updates a draft PR.
4. Restores the original branch and prints the summary JSON.

Nothing is written before steps 1 and 2 pass. A refusal exits 2.

### Customizing

Copy this whole directory to `coga/bootstrap/skill-manage/`. That fork
governs `coga skill`, `coga skill-status` and the weekly job together. Wheel
upgrades do not update it; delete it to return to stock. Commit the fork
before the weekly job runs: an uncommitted fork at a path tracked on the
base branch trips the `--pr` preflight.
