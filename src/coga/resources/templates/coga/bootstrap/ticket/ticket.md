---
title: Create a new ticket
agent: claude
---

## Description

`coga ticket [title|ref]` and `coga launch bootstrap/ticket -- [title|ref]`
run this directory's `ticket.py` from the host repository root. Omit the
operand for an empty interview. The script starts one guided session and
validates local edits after a successful interview.

Use `coga create "<title>"` to write a raw ticket directly.

## Context

The interview instructions live in the `coga/tickets/authoring/interview`
context, which resolves local-first; the authoring session attaches it. This command is stateless and can run concurrently.

This file's `agent:` supplies the repository default interviewer. To change
it, copy this directory with `ticket.py` to the local Coga root and edit the
local `ticket.md`. Use `coga ticket --agent <name>` for a single invocation,
or `coga launch bootstrap/ticket -- --agent <name>` on direct launch.
See [ticket authoring](../contexts/coga/tickets/authoring/SKILL.md) for the
full precedence and [edge code](../contexts/coga/edge-code/SKILL.md#forking-ticket-authoring)
for a full local fork.
