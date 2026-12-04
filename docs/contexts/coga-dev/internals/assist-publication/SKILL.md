---
name: coga-dev/internals/assist-publication
description: How launch sets `COGA_ASSIST_AGENT` for an explicitly requested assist on an owner-held step, how `pr_assist.assist_session_from_env` scopes that identity, and that it only attributes lifecycle writes; Git and PR state stay with the owner.
---

# Assist attribution

Launch sets `COGA_ASSIST_AGENT` for an explicitly requested assist on an
owner-held step. `pr_assist.assist_session_from_env` checks the configured
agent and scopes the audit identity to the supervised ticket. Lifecycle
commands use the identity for attribution. The owner handles checkout and
PR state through Git.
