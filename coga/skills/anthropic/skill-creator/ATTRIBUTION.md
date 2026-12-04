# Attribution

This skill is imported verbatim from Anthropic's public skills repository.

- Upstream: https://github.com/anthropics/skills
- Upstream path: `skills/skill-creator/`
- Vendored here as: `coga/skills/anthropic/skill-creator/`
- Pinned commit: `f458cee31a7577a47ba0c9a101976fa599385174`
- License: Apache 2.0 (see `LICENSE.txt`)

To refresh, re-copy upstream `skills/skill-creator/` over
`coga/skills/anthropic/skill-creator/` from a newer upstream commit and update
the pinned SHA above. Preserve upstream's standards-valid leaf metadata
(`name: skill-creator`); Coga derives the namespaced ref
`anthropic/skill-creator` from the directory path rather than from `name:`.

This skill is deliberately unmanaged: it carries no `metadata.github-repo`
key and sits outside the updater path, so the weekly
`coga/recurring/skill-update` run leaves it alone and this file is its
attribution home (decision recorded by ticket
`vendored-skills-carry-no-coga-source-json-so-coga`). Refresh is the manual
re-copy above. To make it managed, install it with `coga skill install`
(GitHub-backed via `gh skill`) and let `coga skill update` refresh it; see
`coga/skill-management`.
