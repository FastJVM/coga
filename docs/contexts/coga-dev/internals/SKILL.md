---
name: coga-dev/internals
description: Index of the implementation notes behind coga launch, prompt composition, agent config, notifications, usage capture, megalaunch and the recurring runner, with one line and a link per internals page; attaching it loads only this index, not the child pages.
---

# Internals

The kernel operates on local ticket and audit files. Read the
[code map](../codebase/SKILL.md) for module owners.

- [Agent spawn](agent-spawn/SKILL.md) covers prompt and agent execution.
- [Compose](compose/SKILL.md) covers prompt files, layers and argv delivery.
- [Agent config](agent-config/SKILL.md) covers `[agents.*]` parsing and resolution.
- [Activity capture](activity-capture/SKILL.md) covers the per-session usage record.
- [Usage pricing](usage-pricing/SKILL.md) covers facts a future price table must handle.
- [Notifications](notifications/SKILL.md) covers `post`/`notify` and the preflight gate.
- [Assist attribution](assist-publication/SKILL.md) covers owner-held sessions.
- [Blackboard I/O](blackboard-io/SKILL.md) covers ticket-body boundaries.
- [Audit log](spool-merge/SKILL.md) covers append and retention.
- [Recurring admission](recurring-admission/SKILL.md) covers scheduled dispatch.
- [Recurring clone](recurring-clone/SKILL.md) covers clone-scoped template runs.
- [Recurring autofix](recurring-autofix/SKILL.md) covers the analyst run record and parsing.
