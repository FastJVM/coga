---
title: Onboarding v2 — first-run experience after removing coga build
status: active
owner: nicktoper
agent: claude
workflow: null
---

## Description

Decide what first-run onboarding should become after v1. In v1 only the
`coga build` command goes away: `coga init` on an empty repo seeds an ordinary
`plan-your-project` ticket that the user starts with `coga launch`
(`v1/08-make-onboarding-a-ticket-and-built-ins-agent-agnostic`). It asks one
question, agrees a short vision and creates starter tickets.

This ticket is deliberate concept-capture: the shape isn't settled, so it
stays a workflow-less draft until we decide what onboarding v2 actually is.

## Context

Open questions to settle before this gets a workflow:

- Is the launched `plan-your-project` ticket enough, or should `coga chat`
  also detect an empty repo and guide setup?
- What must a first session produce — vision doc, first tickets, agent
  config, secrets setup?
- The `build/onboarding` workflow is what v1 ships; start from how real first
  runs of it went.

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.
