# Repo resource overrides removed — next release

Coga no longer reads `<coga root>/resources/<name>` (`coga/resources/` by
default) in place of its packaged prompt layers and templates: `prompt.md`,
`prompt-ticket.md`, the session-conduct prompts,
`prompt-blocker-resolution.md`, `blackboard.md`, `ticket.md` and `retire.md`.
These are kernel source; launch, create and retire always use the text
shipped with the installed package, and `--prompt-report` no longer prints a
`Repo resource overrides:` section.

## On upgrade

A repo that still has a `resources` entry under its Coga root gets a
`coga validate` error, `retired-resource-overrides`, naming the path. The
entry no longer changes anything, so validate fails loud instead of letting
the old customization disappear silently. To fix it, move any wording you
still need into the repo `context.md`, an attached context, or a skill, then
remove the retired entry.

Existing tickets keep the text they were created with. A stub copied from a
custom `blackboard.md` now counts as ordinary notes and can appear in the
launch prompt. If draft validation flags it as authoring scratch, remove the
obsolete stub and preserve any working notes before activation.
