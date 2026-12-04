---
schedule: "0 9 * * 1"
schedule_comment: "Every Monday at 9am — update GitHub-backed skills into one reviewable PR"
title: "Skill update"
# The reserved `ticket.py` sibling is this task's deterministic half: `coga
# launch` runs it directly, with no agent and no composed prompt. The one-step
# workflow keeps the period task's lifecycle and skill contract legible.
workflow: skill-update/run
---

## Description

Update every installed GitHub-backed skill in one reviewable PR.

Imported skills live as plain directories under `coga/skills/`. GitHub-backed
installs are tracked by `gh skill`'s own metadata and are the only skills this
job updates. `coga skill install-local` directories carry `gh skill`'s
`local-path` record, which its updater skips. Hand-vendored packs have no
managed update source either. A freshly initialized repo has no installed
skills at all — `coga init` installs none — so every directory this job sees
was installed explicitly by an operator (`coga skill install` for a GitHub
pack such as the Google agent skills, or `install-local`), and this job only
updates what is installed: it never installs a pack that is absent. Once a
week this ticket fires on its schedule and its `ticket.py` runs the installed
`coga_edge.skill_update` job (by hand, `python -m coga_edge.skill_update`; a
full local fork is that one module copied over `ticket.py`, see
[coga/edge-code](context:coga/edge-code)). The job runs
`coga skill update --all --json --pr` (the
[`bootstrap/skill-manage`](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/skill-manage/ticket.md)
command ticket; a local fork of that directory governs this call), which:

1. walks every installed skill under `coga/skills/`: a skill whose
   `SKILL.md` frontmatter carries `gh skill`'s `metadata.github-repo` is
   GitHub-backed and gets its own `gh skill update --dir coga/skills --all
   <ref>` call. Bundled twins without that metadata, local-backed installs,
   and hand-vendored directories are outside the updater path,
2. reports what `gh` actually did to each skill — `updated`, `unchanged`,
   `fetch-failed`, or `skipped-pinned` — following `gh skill`'s own
   stored-tree-SHA policy, and deletes any `.coga-source.json` left by the
   retired `install-url` (a `removed-url-provenance` row),
3. commits the clean updates onto the dedicated `coga/skill-update` branch
   and opens or updates one draft PR.
   The branch is rebuilt each run, so before any update is applied the run
   refuses if its open PR carries hand-pushed commits, listing them (see
   [coga/skill-management](context:coga/skill-management)), and
4. appends a `## Skill Update` report to this period task's blackboard with
   one row per emitted result, bucketed by its status. Bundled refs without
   GitHub provenance get no row, whether or not a repo twin exists; see
   [coga/skill-management](context:coga/skill-management).

A fetch failure or unrecognised `gh` outcome is listed under the report's
follow-up heading for a human to resolve. GitHub-backed directories are
upstream-owned by `gh skill update`; when its recorded tree SHA differs from
upstream, re-downloading can overwrite local modifications before the draft
PR is opened. That PR reviews the resulting upstream update; it does not
recover overwritten edits. Do not keep local adaptations in those directories.
Local-backed installs are pinned until an operator reviews their source and
reinstalls explicitly. They currently produce no per-skill update result, so
the weekly report neither lists nor verifies them; omission is not evidence
that their source or installed bytes are current. Hand-vendored directories
have the same unmanaged update posture.
Attribution for such a skill is a human-readable `ATTRIBUTION.md` beside its
`SKILL.md`. In Coga's own source checkout, the hand-vendored
`anthropic/skill-creator` carries one (pinning `anthropics/skills` at
`f458cee3`); that directory is not part of the package, so it exists only
where an operator vendored it.
Bundled (package-backed) skills are not touched here — they refresh when the
coga package is upgraded. An unmanaged repo twin shadows the package copy and
is maintained in the repo; `coga skill-status` still inventories it.

A week with no upstream changes is a quiet no-op: nothing is committed and no
PR is opened. The exception is an open `coga/skill-update` PR that carries
hand-pushed commits: the run refuses before checking upstream, so it exits 2
every week until a human merges or closes that PR. Two non-zero exit codes keep a run visible. Each writes the
`## Skill Update` report before exiting, but that write is best-effort — an
unwritable blackboard leaves the exit code as the only signal:

- **Exit 1 — follow-ups to resolve.** Every skill was classified, but some
  need human follow-up and no PR was opened to carry them, so the period task
  stays visible until a human resolves or parks it. `--pr` mode only: under
  `--no-pr`, a run full of follow-ups still exits 0.
- **Exit 2 — the update failed.** `coga skill update` exited non-zero, or
  emitted output that was not valid JSON, so nothing was classified. The report
  carries the attempted command and the failing output under a `### Failed`
  heading in place of the per-skill buckets. A refusal over hand-pushed
  commits on the open PR lands here, with the PR URL and each commit's short
  SHA and subject in that output.

Exit 2 has a second source: `ticket.py` passes through `coga bump`'s exit code
once the update succeeds, and `coga bump` exits 2 on most of its own refusals.
An exit 2 whose report has the per-skill buckets and no `### Failed` block is a
failed bump, not a failed update.

**Do not treat a standing exit 1 as a steady state.** `ticket.py` exits before
it reaches `coga bump`, so the period task is left unfinished and `active`.
The recurring runner records that failure and keeps sweeping — the templates
ordered after `skill-update` still run for the period — but the sweep exits
non-zero and names this template in every sweep summary and run record until
the follow-up is resolved or the template is parked. Resolve it or park the
template rather than living with it.

<!-- coga:blackboard -->

This blackboard persists across every run of this recurring task. Each period
task gets its own blackboard; the `skill-update` run appends its
`## Skill Update` report there, not here. This template keeps no durable state
— every run's output is the skill-update PR and the period task's report.
