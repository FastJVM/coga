---
name: coga/architecture
description: Overview of Coga's model — durable files versus transient runtime, the primitives, the correction loop — and a map of every topic by reader need; attaching it does not load any linked child contract.
---

# Coga architecture

Coga manages what an agent works from. Durable state is markdown in git;
runtime is transient. No database, daemon, or hidden memory: each launch
rebuilds its prompt from files.

## Keep work visible

Keep Coga work and the files it produces inside the repository where it
started. [Recurring work](../recurring/SKILL.md#checkout-policy) runs in a
temporary worktree of the fetched base, never in the owner's checkout, and
pushes what it changed to the base when it ends. Keep durable state visible in human-readable, tracked
files under the Coga root. Put disposable launch scratch outside the
checkout in the launch directory. Follow the checkout policy for Git work.
[Run state](../launch/SKILL.md#run-state) · [Checkout policy](../git/SKILL.md#checkout-policy)

## Durable files

- **Tickets** under `coga/tasks/`: frontmatter, body, and a blackboard of
  working state composed into the next launch; disposable once done.
- **Logs**: CLI-written, never composed: each ticket's `events.log`, and
  session and retired logs under `coga/log/`
  ([layout](../git/SKILL.md#logs)).
- **Contexts**: facts, contracts and procedures, attached per ticket or per
  workflow step.
- **Workflows**: ordered steps with roles and gates, frozen into tickets;
  their step scripts live under `workflows/_scripts/`.
- **Recurring templates** and stateless **bootstrap targets**.
- **Config**: shared `coga.toml`, machine-local `coga.local.toml`.

Contexts are `SKILL.md` files. They, workflows, step scripts and bootstrap
targets resolve local-first, then from the package's bundled batteries.
Links never load content; only attached refs compose.

## Transient runtime

`coga launch` runs a ticket's `ticket.py` phase, if any, then composes one
prompt and supervises one agent session per step. There is no lock or
live-session registry. Status says whether work happens. The current step's
assignee says who holds the ticket ([lifecycle](../lifecycle/SKILL.md)).
What a session learns survives only in files.

## The correction loop

An agent errs. The human fixes the owning file, and the next launch
composes the fix. Use the repository’s normal Git workflow to share it.

## Who Coga acts as

Coga acts as the OS user, through tools they already authenticate (`git`
and its remote, `gh`); it stores no GitHub token and has no hosted account.
A missing login fails with a setup hint. Coga sends no telemetry. A ticket's `secrets:` declares intent, not confinement
([secrets](../secrets/SKILL.md)).

## Topic map

- **Start**: [install](https://github.com/FastJVM/coga/blob/main/README.md#get-started), [init](../init/SKILL.md),
  [first-task](../first-task/SKILL.md), [uninstall](../uninstall/SKILL.md),
  [cli](../cli/SKILL.md).
- **Model**: [knowledge](../knowledge/SKILL.md),
  [tickets](../tickets/SKILL.md), [lifecycle](../lifecycle/SKILL.md),
  [blackboard](../blackboard/SKILL.md), [workflows](../workflows/SKILL.md),
  [prompt-composition](../prompt-composition/SKILL.md).
- **Configure**: [configuration](../configuration/SKILL.md),
  [context-layout](../context-layout/SKILL.md),
  [secrets](../secrets/SKILL.md).
- **Run work**: [launch](../launch/SKILL.md),
  [script-tickets](../script-tickets/SKILL.md),
  [megalaunch](../megalaunch/SKILL.md),
  [human-assist](../human-assist/SKILL.md),
  [recurring](../recurring/SKILL.md),
  [period-task](../period-task/SKILL.md).
- **State**: [Git](../git/SKILL.md),
  [notifications](../notifications/SKILL.md),
  [important](../important/SKILL.md),
  [usage](../usage/SKILL.md).
- **Extend and ship code**: [extension-model](../extension-model/SKILL.md),
  [edge-code](../edge-code/SKILL.md), [sandboxes](../sandboxes/SKILL.md),
  [pr-publication](../pr-publication/SKILL.md),
  [changing-coga](../changing-coga/SKILL.md).

Each topic links its own children.
