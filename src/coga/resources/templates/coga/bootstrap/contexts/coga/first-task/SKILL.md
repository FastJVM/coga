---
name: coga/first-task
description: A short walk from a first ticket to a merged PR, with the readiness checks to run and links to the topics that own each step.
---

# Your first task

This walk assumes Coga is installed ([Get started](https://github.com/FastJVM/coga/blob/main/README.md#get-started)) and
the repo is initialized with your name set ([coga/init](../init/SKILL.md)).
Each step links to the topic that owns its contract.

## 0. Check readiness

Use a macOS, Linux or native Windows terminal; Windows needs the
README's [native Windows notes](https://github.com/FastJVM/coga/blob/main/README.md#get-started).
For this walk's GitHub PR, start on clean, current `main` (or your configured
base branch) in a repo with a remote you can push to. Install GitHub CLI
and run `gh auth login`; Git push credentials must also work.

The example uses `code/with-review`. With the default configuration it needs
both Claude Code and Codex installed and authenticated, because the second
agent reviews the first agent's work. If you use only one agent, choose
`code/with-self-review` in the create command below. It keeps the final human
PR gate but uses the same agent for implementation and self-review
([coga/workflows](../workflows/SKILL.md)). Keep the human gate for a first
task; `code/agent-merge`, where the agents merge the reviewed PR themselves,
is for later work once you trust the loop.

```sh
coga validate            # repo and task structure; non-zero exit on errors
coga validate --json     # the same, machine-readable
coga status              # the task triage view
```

A repo-wide `coga validate` also requires every file that starts with a `#!`
line under the workflow scripts root (`workflows/_scripts/`) or the packaged
`bootstrap/workflows/_scripts/` to be executable;
a shebang declares the file is run directly, so a missing executable bit is a
`non-executable-script` error. `coga validate --task <slug>` does not run this
check. Fix your own file with `chmod +x <file>` and commit the new mode, or
use `git add --chmod=+x <file>` where Git ignores filesystem modes. A hit
under the packaged `bootstrap/workflows/_scripts` comes from the installed Coga, not your
repo: upgrade or reinstall Coga (`uv tool upgrade coga` for the recommended
uv install). The check reads the working-tree mode and never the Git index,
so it still reports a file whose mode Git ignores until you also `chmod` it.
It does not run on Windows.

Run `coga validate` again after any config, workflow, or ticket change. It
warns when `user` is unset. The network probe is opt-in:
`coga validate --check-slack` checks the Slack webhook
([coga/notifications](../notifications/SKILL.md)). It does not combine with
`--task`.

Validation remains a core command. Its CLI and `python -m coga.validate`
entry share execution and JSON/text rendering; Dream's
`validate-drift` worker consumes the module entry. Both need no configured user.
Validation itself never publishes, including `--fix`. The CLI still ends with
the ordinary [session publish](../git/SKILL.md#session-publish), which can push
pending Coga state; the module entry does not. The only ticket repair `--fix` makes appends a missing blackboard fence and region;
it never rewrites frontmatter or existing body. A repo-wide `--fix` (no `--task`) also
removes orphan launch tmp areas ([coga/launch](../launch/SKILL.md#run-state)).

These checks do not test agent authentication or complete a first task.

On an empty repo, `init` seeded an onboarding ticket. `coga build` is a
default alias for `launch coga-build`: one question, an agent-led chat, a
short vision, then a batch of starter tickets, offered for launch only once
you approve the vision and the batch
([build/onboarding](../../../workflows/build/onboarding.md)). Use `coga build --agent
codex` for Codex. It dispatches through `coga launch`, so it needs an
initialized repo. Follow the [agent CLI setup in coga/init](../init/SKILL.md#agent-clis)
if the launch reports a missing executable. There is no separate `coga setup`.

## 1. Create a ticket

A ticket is one unit of work: a markdown file under `coga/tasks/`
([coga/tickets](../tickets/SKILL.md)). Either scaffold one:

```sh
coga create "Add a health-check endpoint" --workflow code/with-review
```

then fill in `## Description` and `## Context`, or let an agent interview
you into one with `coga ticket "Add a health-check endpoint"`. To plan a
batch, talk it through in `coga chat` and let the session create the tickets.
Stubs are cheap and need no workflow yet, but a ticket cannot be launched
without a workflow and a `## Description`
([coga/lifecycle](../lifecycle/SKILL.md#launch-readiness)).

For a Codex interview, use
`coga ticket "Add a health-check endpoint" --agent codex` or
`coga chat --agent codex`. The interviewer's selection is separate from the
task's main agent. New tasks use the configured default when their first step is seeded; see
[agent configuration](../configuration/SKILL.md#choosing-an-agent).

## 2. Launch it

Use `coga launch <slug> --prompt-report` to inspect an agent step's context.
Then `coga launch <slug>` starts the workflow. For the code workflows the
`enter` step script prepares the feature branch, and each step change
publishes the ticket back to the base. The agent implements and verifies
the change. The review step records its evidence before the PR script
runs. [Git](../git/SKILL.md) describes the handoff.

## 3. Review and merge

Review and merge the open PR, then run the final `coga bump <slug>`: its
`exit` step script publishes the finished ticket to the base. The PR carries
no ticket state, so the order does not matter. Follow [Git](../git/SKILL.md).

## What you touched

- **Ticket**: the durable unit of work, in files rather than a session.
- **Workflow**: ordered steps, frozen into the ticket at `coga create --workflow`
  (or at first launch of a ticket carrying a bare workflow ref).
- **Blackboard**: scratch memory that survives torn-down sessions.
- **Composition**: each prompt is rebuilt from files on disk at launch.
- **Correction loop**: when an agent is misled, fix and commit the context
  or workflow that misled it; the next launch composes the fix
  ([coga/architecture](../architecture/SKILL.md)).
