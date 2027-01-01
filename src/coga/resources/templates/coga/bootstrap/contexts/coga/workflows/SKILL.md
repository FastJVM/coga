---
name: coga/workflows
description: Workflow definitions and the frozen snapshot — step format, resolution, freezing and what stays live, role routing, launch gating, `requires:` step gates, step contexts and step scripts, and rules for editing a shared workflow.
---

# Workflows

A workflow is an ordered list of steps in a markdown file:
`coga/workflows/<ref>.md` locally, else the package's bundled
`bootstrap/workflows/<ref>.md`; local wins. Shipped workflows, including
`direct/body` (which runs the ticket body's ordered phases), resolve from the
package's `bootstrap/workflows/`; `coga init` copies only the ignored
`workflows/_template.md` authoring starter into the repo.

An existing local entry always wins, including an unreadable file, directory,
or broken symlink: it must be repaired, never bypassed with bundled text. A
file used as a workflow directory is also an error, including on Windows
where the filesystem reports the nested path as missing. A malformed or
unreadable definition names its path and cause and refuses launch. When a
frozen ticket needs inline instructions from a definition that has since
been removed, composition uses the missing-definition placeholder.

An unresolved name gets a one-line diagnostic from commands such as
`coga create --workflow`, launch preparation, bump, and recurring checks.
`coga validate` reports it as a validation error. A ref naming a workflow
group such as `code` lists the workflow refs inside it. Other unknown refs
get close matches when available, drawn from both local and bundled workflows.

## Definition format

A workflow lists ordered steps in Markdown frontmatter. A step names its
role with `assignee:`, can attach procedure contexts with `contexts:` for
judgment work, and can use `run: <script-ref>` to run a step script.

Validation checks each step's procedure refs both on frozen tickets and on
tickets that name the workflow to freeze at launch.

A step's `contexts:` resolves like a ticket's: local
`<contexts-root>/<ref>/SKILL.md` first, then the packaged copy
([coga/context-layout](../context-layout/SKILL.md)). Each composes as the
step layer for that step only
([coga/prompt-composition](../prompt-composition/SKILL.md)). The shipped
step procedures are under `coga/steps/`, for example
`coga/steps/code/implement` and `coga/steps/direct/body`. A step with no
`contexts:` and no script can use an inline `## <step>` section in the
workflow body instead. Owner steps hand work to the human.

Declare an agent role for a script step. An inherited owner role cannot
execute a script. See [script tickets](../script-tickets/SKILL.md)
for deterministic dispatch.

## Step scripts

A script ref such as `git/ticket-enter` resolves to
`<coga root>/workflows/_scripts/<ref>/run.py`, else the packaged
`bootstrap/workflows/_scripts/<ref>/run.py`. A local
`workflows/_scripts/<ref>/` directory owns the whole directory. Each script
directory has a `README.md` that documents it and never composes.
`workflows/_scripts/` is not itself a workflow group. The shared Git helpers
live in `_scripts/git/_lib/`; [coga/edge-code](../edge-code/SKILL.md) owns
how scripts import them.

Optional top-level `enter: <script-ref>` and `exit: <script-ref>` name step
scripts: launch runs the script's `run.py` the same way it runs a `run:`
step, with the ticket environment and no secrets.

- `enter` runs before each step starts: the first step of a launch, each
  step the supervisor or megalaunch chains, and each script step. A failure
  refuses the step before its executor starts.
- `exit` runs once after `coga bump`, `coga mark done|canceled` and
  `coga block` have written the ticket. A failure keeps that write, makes
  the command exit non-zero and stops both chained steps and new launches.
  The CLI records the failure under `## Step exit failure` in the local
  blackboard: the time, the exit code, the script's stderr (Git's own message
  for the Git scripts) and how to recover. The ticket's `events.log` gets the
  same error on one line starting with `checkout-failure:`, which stays after
  the section is cleared. Both keep at most the last 4,000 characters of the
  stderr and drop credentials from URLs. Before each run it clears the section so the hook can publish
  the cleared ticket. If the hook fails again, the CLI records the new
  failure locally, including if publication succeeded and a later local
  Git operation failed.

  `coga launch` also runs `exit` when an agent session ends without a step
  change: Ctrl+C, `/exit`, a crash or a time limit. Agent CLIs handle Ctrl+C
  themselves and exit normally, so launch cannot tell these apart. The ticket
  keeps its step, and the next launch resumes it. When the supervisor
  reports that the agent executable failed to start, there was no session
  and launch skips this exit. Recurring runs and
  megalaunch keep their own handling of unfinished sessions.

  Ctrl+C while `exit` runs goes to the script. Coga waits for it to stop, so
  it can put live files back, then records the interruption as a failure.

  To recover, fix the cause and rerun the script with `coga sync <ticket>`,
  which runs `exit` on demand without writing lifecycle state. Or finish the
  failed handoff and delete the section by hand. When rerunning a publishing
  script directly, remove the section before the retry so the cleared ticket
  is published. Restore the section if the retry fails.

The kernel only runs the named scripts; the Git work lives in them. The
shipped `code/*` and `docs/with-review` workflows declare `git/ticket-enter`
and `git/ticket-exit` ([coga/git/step-scripts](../git/step-scripts/SKILL.md#branch-step-scripts)).
Recurring templates cannot use that pair; the shipped recurring workflows
declare `git/recurring-enter` and `git/recurring-exit`
([coga/git/step-scripts](../git/step-scripts/SKILL.md#recurring-step-scripts)). The removed `git:` launch
mode is a load error except for its old `main` default.

## Frozen snapshot, live content

Creation with `--workflow` and launch preparation freeze the ordered step names, roles, step contexts, run
refs and requirements in the ticket, with `enter`/`exit` after `name`.
Validation reports a frozen step script whose `run.py` does not resolve,
and a leftover frozen `git:` mode, as `bad-shape`. A later workflow edit affects newly
frozen tickets. Step context files, script files and inline instructions
resolve from current definitions. Older snapshots retain their positions and step
names. A legacy `checkout:` key on a frozen step is ignored, and validation
does not report it: leave the snapshot as it is.

When the current definition no longer lists a frozen step, composition and
validation look for an inline `## <old-step-name>` section in the workflow
body. When renaming or removing a step that uses inline instructions, keep
that heading and its instructions until every live ticket using the old step
has finished.

## Roles are the routing

`assignee:` is `owner`, `agent`, or `other-agent`. One pure resolver derives
the operator for every consumer (launch, transitions, script handoffs,
status/show, notifications, sweeps), and nothing is written back:

- `owner` → the ticket's `owner:`, a human handoff.
- `agent` → the ticket's `agent:` main-agent choice.
- `other-agent` → that agent's `[agents.<type>].peer` when set, else the only
  other configured type. Peers are one-directional live configuration, not
  frozen.
- An omitted `assignee:` inherits the nearest preceding declared role in the
  frozen steps; before any declaration it is `owner`.

Human gates are identified by role, never by whether a name is absent from
`[agents.*]`. A live ticket with a missing or inconsistent workflow/step is a
structural error, never a fallback: guessing could skip a human gate. Direct
launch and megalaunch derive routing from the prepared ticket before
preflight or any durable write. Validation checks every frozen
`other-agent` step against current config (`unresolvable-step-assignee`),
using the prospective default agent for a ticket without `agent:`. Agent types and `peer` are
explained in the shipped `coga.toml` comments ([coga/configuration](../configuration/SKILL.md));
how launch chains across role changes is [coga/launch](../launch/SKILL.md).

## Required at launch, not at creation

A bare workflow reference is accepted on a ticket with no `step:` (launch,
or `coga bump`, freezes it and seeds step 1) and on a canceled ticket,
preserving terminal history. A workflow-less ticket is valid. `coga launch`
refuses a ticket without one, pointing at `workflow:` or `coga ticket`
([coga/lifecycle](../lifecycle/SKILL.md#launch-readiness)). Machine-created
one-shots use a default when their source declares no workflow. Recurring
periods use `recurring/body` and `coga retire` tasks use `direct/body`.

## Step completion gates (`requires:`)

A forward `coga bump` checks the current step's requirement. The `branch`
and `pr` gates read the ticket's `## Dev` record. The artifact must be
recorded before the step can advance. See [Git](../git/SKILL.md).

## Code review gate

Code workflows can use a peer or self-review step before the PR workflow
script. Where a final owner gate exists, the owner reviews the PR on GitHub
and decides when to bump and merge. The owner can instead run
[`coga merge-prs`](../../../merge-prs/ticket.md) by hand: it merges a PR whose ticket
waits at that gate once its own verification and review pass, then
`coga close-merged` closes the ticket. In `code/agent-merge` the final script
verifies the recorded reviewed head and merges the approved change.
[Git](../git/SKILL.md) owns the branch-to-merge sequence.

## Obligations that outlast a merge

Before `git/push-and-open-pr` runs, file work that continues after merge
(such as a release publication, an attended check, or a check on another
platform) as its own ticket with `coga create` and link it from the handoff.
For work that belongs in the same ticket, use a workflow with a step for it
before completion. Check for open obligations before a manual
`coga mark done` as well. Each composed path that runs `coga mark done`
directly (`coga/steps/code/implement` on its already-satisfied path,
`coga/steps/direct/body`) runs this check before it closes.
