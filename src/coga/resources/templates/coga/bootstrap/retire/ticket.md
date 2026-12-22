---
title: Retire a finished ticket
---

# Retire a finished ticket

Use `coga retire <slug>` for a terminal ticket in this checkout. It deletes
a done ticket. For a canceled ticket, it creates a follow-up task to review
what should be carried forward before removing the source. Use `--no-launch`
to inspect that task first. Manage merged branches separately with Git.
This is the manual path for one ticket: Dream's Phase 4 retires every
eligible done and canceled ticket on its weekly run.
After deleting a done ticket it warns about docs that still link to it; see
[the live-link warning](../contexts/coga/tickets/discovery/SKILL.md#live-link-warning).
