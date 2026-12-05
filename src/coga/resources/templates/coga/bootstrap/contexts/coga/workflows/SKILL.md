---
name: coga/workflows
description: Workflow definitions and the frozen snapshot — step format, resolution, freezing and what stays live, role routing, activation gating, `requires:` step gates, and rules for editing a shared workflow or step skill.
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
`coga create --workflow`, activation, launch, bump, and recurring checks.
`coga validate` reports it as a validation error. A ref naming a workflow
group such as `code` lists the workflow refs inside it. Other unknown refs
get close matches when available, drawn from both local and bundled workflows.

## Definition format

A workflow lists ordered steps in Markdown frontmatter. A step names its
role with `assignee:`, can attach `skills:` for judgment work, and can use
`run: <skill-ref>` to run the selected skill directory's `run.py`. The local
directory takes precedence over the packaged copy. Declare an agent role for
a script step. An inherited owner role cannot execute a script.

A step with no script or skill can use an inline `## <step>` section. Owner
steps hand work to the human. See [script tickets](../script-tickets/SKILL.md)
for deterministic dispatch.

## Step scripts

Optional top-level `enter: <skill-ref>` and `exit: <skill-ref>` name step
scripts: launch runs the selected skill's `run.py` the same way it runs a
`run:` step, with the ticket environment and no secrets.

- `enter` runs before each step starts: the first step of a launch, each
  step the supervisor or megalaunch chains, and each script step. A failure
  refuses the step before its executor starts.
- `exit` runs once after `coga bump`, `coga mark done|canceled` and
  `coga block` have written the ticket. A failure keeps that write, makes
  the command exit non-zero and stops both chained steps and new launches.
  The CLI records the failure under `## Step exit failure` in the local
  blackboard. Before each run it clears the section so the hook can publish
  the cleared ticket. If the hook fails again, the CLI records the new
  failure locally, including if publication succeeded and a later local
  Git operation failed. A session that ends without a step change runs no
  `exit`.

  To recover, fix the cause and rerun the script with `coga sync <ticket>`,
  which runs `exit` on demand without writing lifecycle state. Or finish the
  failed handoff and delete the section by hand. When rerunning a publishing
  script directly, remove the section before the retry so the cleared ticket
  is published. Restore the section if the retry fails. Pre-upgrade
  `step-exit-failed` files still block a launch or a new recurring run,
  including when a linked worktree finds the file in its primary checkout.
  Finish the handoff and remove the legacy marker at the reported path by
  hand.

The kernel only runs the named scripts; the Git work lives in them. The
shipped `code/*` and `docs/with-review` workflows declare `git/ticket-enter`
and `git/ticket-exit` ([coga/git](../git/SKILL.md#branch-step-scripts)).
Recurring templates cannot use that pair; the shipped recurring workflows
declare `git/recurring-enter` and `git/recurring-exit`
([coga/git](../git/SKILL.md#recurring-step-scripts)). The removed `git:` launch
mode is a load error except for its old `main` default.

## Frozen snapshot, live content

Creation and activation freeze the ordered step names, roles, skills, run
refs and requirements in the ticket, with `enter`/`exit` after `name`.
Validation reports a frozen step script whose `run.py` does not resolve,
and a leftover frozen `git:` mode, as `bad-shape`. A later workflow edit affects newly
frozen tickets. Attached skills, script files and inline instructions resolve
from current definitions. Older snapshots retain their positions and step
names. Legacy checkout-policy keys are ignored and validation reports them
as obsolete.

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
launch and megalaunch derive routing from the prepared activation before
preflight or any durable write. Validation checks every frozen
`other-agent` step against current config (`unresolvable-step-assignee`),
using the prospective default agent for drafts. Agent types and `peer` are
explained in the shipped `coga.toml` comments ([coga/configuration](../configuration/SKILL.md));
how launch chains across role changes is [coga/launch](../launch/SKILL.md).

## Required at activation, not at draft

A bare workflow reference is accepted on a draft awaiting first activation
and on a canceled ticket, preserving parked intent and terminal history
(revisit if one enters another nonterminal status; activation must freeze
it). A workflow-less draft is valid. `coga mark active` (and launch-time
auto-activation) refuses a ticket without one, pointing at `--workflow` or
`coga ticket`. `coga validate` reports a workflow-less `active`,
`blocked` or `paused` ticket as `active-no-workflow` (error). Machine-created
one-shots use a default when their source declares no workflow. Recurring
periods use `recurring/body` and `coga retire` tasks use `direct/body`.

## Step completion gates (`requires:`)

A forward `coga bump` checks the current step's requirement. The `branch`
and `pr` gates read the ticket's `## Dev` record. The artifact must be
recorded before the step can advance. See [Git](../git/SKILL.md).

## Code review gate

Code workflows can use a peer or self-review step before the PR workflow
script. Where a final owner gate exists, the owner reviews the PR on GitHub
and decides when to bump and merge. In `code/agent-merge` the final script
verifies the recorded reviewed head and merges the approved change.
[Git](../git/SKILL.md) owns the branch-to-merge sequence.

## Obligations that outlast a merge

Before `git/push-and-open-pr` runs, file work that continues after merge
(such as a release publication, an attended check, or a check on another
platform) as its own draft with `coga create` and link it from the handoff.
For work that belongs in the same ticket, use a workflow with a step for it
before completion. Check for open obligations before a manual
`coga mark done` as well. `code/open-pr` carries the pre-check, and each composed path
that runs `coga mark done` directly (`code/implement` and `code/self-qa` on
the already-satisfied path, `direct/body`) runs the same check before it
closes; `code/address-pr-comments` flags an obligation that surfaces during
review before the owner merges.
