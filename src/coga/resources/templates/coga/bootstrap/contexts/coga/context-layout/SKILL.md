---
name: coga/context-layout
description: The `coga/` directory layout, local-first then bundled resolution, and relocating contexts with `[layout] contexts` (checkout-root anchor, rejection cases, trackability, publication, uninstall ownership).
---

# The `coga/` layout and the contexts root

```
coga/
  coga.toml          shared config (committed)
  coga.local.toml    machine-local config (gitignored; user, overrides)
  context.md         repo-context layer of every composed prompt
  log/               session logs (CLI-managed)
  log/retired/       logs of deleted tickets (CLI-managed)
  tasks/             tickets: <slug>/ticket.md plus attachments
                     (events.log is CLI-managed), at any sub-directory depth
  recurring/<name>/  local recurring definitions or package-backed state
  recurring/jobs.toml explicit recurring activation choices
  contexts/<ref>/    project-local contexts (default contexts root)
  workflows/<ref>.md project-local workflows
  workflows/_scripts/<ref>/  project-local step scripts (run.py + README.md)
```

Every context is `<contexts-root>/<ref>/SKILL.md`, and the ref is the
directory path. Owners of the other pieces: tickets and attachments in
[coga/tickets](../tickets/SKILL.md) and
[coga/script-tickets](../script-tickets/SKILL.md), recurring templates in
[coga/recurring](../recurring/SKILL.md), workflows and step scripts in
[coga/workflows](../workflows/SKILL.md), and which files a checkout owns
versus Coga in [coga/context-layout/ownership](ownership/SKILL.md). Prompt layers and
ticket templates are packaged source with no repo override
([coga/prompt-composition](../prompt-composition/SKILL.md)).

## Context audiences

A **user** topic is knowledge an agent or human in a repo adopting Coga needs
to configure, launch, author, recover, or understand a shipped command's
refusal. Anything a shipped command, prompt, workflow, or recurring
template requires the reader to read is a user topic. User topics live under
`coga/` and ship as bootstrap fallbacks, so the namespace states the
audience: `coga/` ships with every install, `coga-dev/` never does.

The **Coga-dev** set explains how Coga itself is built, tested, released, or
steered. It lives under the `coga-dev/` namespace in Coga's own context
library and is never packaged. An adopting repo cannot attach it from the
package.

A user topic states the user-visible facts itself and never depends on a
Coga-dev topic. Optional navigation to development detail uses an absolute
GitHub URL, not a relative link or a required context ref. Source comments
and docstrings serve developers and do not make a topic a user dependency.

Shipped prose (packaged contexts, workflows, bootstrap tickets and recurring
templates) speaks about the reader's repo, not Coga's own checkout. It never
cites a path, context, skill or pack that exists only in the Coga source repo
as if the reader had it; it uses generic examples instead, and a note about
Coga's own repo belongs in a Coga-dev topic.

## Local first, then bundled

Resolution is per ref. Coga reads `<contexts-root>/<ref>/SKILL.md` and, only
when that local file is genuinely absent, falls back to the installed
package's copy of the ref. Every `coga/*` topic ships that way. Workflows,
step scripts, bootstrap tickets and recurring jobs follow the same
local-then-package order (recurring jobs also need selection; see
[coga/recurring/templates](../recurring/templates/SKILL.md#selection-and-state)).
The package is the single committed owner of each shipped definition, and
packaged copies are never materialized into a repo, so a local file at the
same ref is an override and an upgrade changes the fallback without touching
the repo. Resolution is by artifact, never by merging text: a local
context, step script, bootstrap ticket or recurring job owns its directory and supporting
files, and a local workflow owns its file. An override that exists but is
unusable (a directory or dangling link where the definition belongs, or
supporting files with no definition) fails visibly instead of selecting the
stock text. A ref that resolves nowhere fails composition, and `coga validate`
and `coga create` reject it statically. A few scaffolds, such as
`contexts/_template/`, are instead copied once by `coga init`; the repo then
owns them, and the packaged originals are never read again.

Before testing existence or falling back, Coga checks the local path at
either root. Symlinked artifacts or ancestors (internal
links, chains, dangling links, cycles), entries inside Git metadata or a
nested checkout, and non-regular files are rejected. On Windows this includes
links recorded in the Git index, even when `core.symlinks=false` materializes
them as ordinary files. Replace the link
with a regular file or directory and stage that replacement before retrying.
In a Git checkout the file must also be tracked or untracked-but-unignored,
so a fresh clone composes the same bytes. An uncommitted, unignored file is fine. Invalid
artifacts raise actionable errors, surface as `broken-context` in
`coga validate`, and stop composition before their bytes reach a prompt.
This policy covers context refs only, not ordinary attachments.

**Do not repair a missing bundled resource by copying it into
`coga/bootstrap/`.** Fix package data or the resolver; a mirror hides the bug
and drifts. Deliberate authoring there is fine: a repo mints its own command
ticket or intentionally overrides a shipped one.

## Relocating: `[layout] contexts`

```toml
[layout]
contexts = "docs/contexts"
```

Contexts are the one primitive humans hand-edit as prose, so a repo may keep
them beside its docs. Unset (the default) means `coga/contexts/`. Ref
resolution, composition,
`coga validate`, `coga create` / `coga ticket` checks and authoring sync, the
`mark done` product-stranding guard (which excludes the Coga root and the
current contexts root from its diff), and `coga init` / `coga uninstall` all
follow it.

**Anchor.** The value is relative to the **Git checkout root**, not the Coga
root. The Coga root is `<checkout>/coga/` in the nested layout but the
checkout itself in the root layout. The checkout root is above both, so `docs/contexts` always means
`<checkout>/docs/contexts`. A Coga root deeper in a monorepo spells the full
path (`tools/ops/docs/contexts`).

**Rejected at config load**, because a quiet miss is catastrophic: bundled fallback would keep
`coga/architecture` resolving while every local context vanished from
prompts. Rejected values are a non-string or empty value; an absolute path;
Git pathspec magic (leading `:`, `*`, `?`, `[`); no enclosing checkout; the
checkout root itself; symlinked path components; anything outside the
checkout (`..` escapes); the Coga root or one of its ancestors; Git's
`.git` directory or a nested checkout; and a target that does not exist or
is not a directory.

**Trackability**: the root must not be
gitignored, must contain at least one tracked or unignored file (use a
`.gitkeep` for an intentionally empty root), and every real `SKILL.md` under
it passes the artifact check above. The ignored `_template/` scaffold is
exempt. `[layout]` is rejected in `coga.local.toml`: where a repo keeps its
prose is a repo fact.

## Moving the contexts root

Move the existing tree and update the config together. Commit the destination
files, old-path deletions and config as one change when using Git.

For fresh scaffolds, see [how init chooses the contexts location](../init/SKILL.md#contexts-location).
`coga uninstall` deletes the entire configured root, other files included
([coga/uninstall](../uninstall/SKILL.md)). Keep indexes and non-context
material outside it.
