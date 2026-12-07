---
name: coga/skill-management
description: How Coga resolves a skill reference and attaches its instructions to a ticket or workflow step.
---

# Resolving and attaching skills

Use the directory path as the skill ref. For example, `code/implement` selects
`coga/skills/code/implement/SKILL.md` when the repo supplies it. Otherwise Coga
reads the bundled `bootstrap/skills/code/implement/SKILL.md`. An incomplete
local override raises an error so the operator can repair it.

Attach the ref under `skills:` on the ticket or on a workflow step. Coga
includes the selected skill's instructions in the composed prompt. The agent
can open supporting files linked from those instructions as needed.
[Prompt composition](../prompt-composition/SKILL.md)

Init and launch also rebuild the Git-ignored `coga/.agent-skills/` directory
for agent discovery. It exposes the same local and bundled definitions through
relative links where possible and absolute links across Windows drives.

## External skills

Coga does not install, pin, track, or update externally supplied skills.
Place the skill's directory under `coga/skills/<ref>/` by any means (a copy,
`gh skill install`, a vendored tree) and attach its ref; the skill's owner
handles updates. Coga ships no skill-management command and no recurring job
that refreshes skills: the owner removed both on purpose (2026-12-03).
