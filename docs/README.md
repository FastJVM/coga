# Coga documentation

The [project README](../README.md) explains what Coga is and shows the
workflow. This index is for finding the details: using Coga in a repository,
understanding its files and commands, or contributing to Coga itself.

## Start

1. [Get started](../README.md#get-started) — install Coga and check prerequisites.
2. [Set up a repo](../src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md) — fresh, or a clone already using Coga.
3. [Take a first task](../src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task/SKILL.md) from idea to PR.
4. [Remove Coga](../src/coga/resources/templates/coga/bootstrap/contexts/coga/uninstall/SKILL.md) if you need to.

The project README's Get started section is the only install path. The
native Windows boundary is in
[coga/launch](../src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md#options-and-exits).

## Understand

Coga keeps work readable and editable across agent sessions. Its
[building blocks](../README.md#what-lives-in-your-repo) are
[tickets](../src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md) for units of work,
[contexts](../src/coga/resources/templates/coga/bootstrap/contexts/coga/knowledge/SKILL.md) for lasting knowledge,
[workflows](../src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md) for steps and review gates,
and [history](../coga/log/) for recorded transitions.

- [Architecture](../src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md) — the model and the
  correction loop.
- Working with tickets: [discovery](../src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/discovery/SKILL.md),
  [authoring](../src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/SKILL.md),
  [lifecycle](../src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md), and
  [blackboard](../src/coga/resources/templates/coga/bootstrap/contexts/coga/blackboard/SKILL.md).
- [Prompt composition](../src/coga/resources/templates/coga/bootstrap/contexts/coga/prompt-composition/SKILL.md) — what an
  agent receives; [knowledge placement](../src/coga/resources/templates/coga/bootstrap/contexts/coga/knowledge/SKILL.md) —
  which context belongs with a task.
- The [annotated ticket template](../src/coga/resources/ticket.md) explains
  the fields in new tickets.

## Operate

- Commands: the [CLI index](../src/coga/resources/templates/coga/bootstrap/contexts/coga/cli/SKILL.md) points each command
  at its owning topic.
- Configuration: [coga.toml and local config](../src/coga/resources/templates/coga/bootstrap/contexts/coga/configuration/SKILL.md),
  [directory layout](../src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md),
  [secrets](../src/coga/resources/templates/coga/bootstrap/contexts/coga/secrets/SKILL.md).
- Running work: [launch](../src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md),
  [script tickets](../src/coga/resources/templates/coga/bootstrap/contexts/coga/script-tickets/SKILL.md),
  [megalaunch queue](../src/coga/resources/templates/coga/bootstrap/contexts/coga/megalaunch/SKILL.md).
- Recurring jobs: [overview](../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md),
  [templates](../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md),
  [scheduling](../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md)
  ([inactivity](../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/inactivity/SKILL.md)),
  [delegation](../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/delegation/SKILL.md),
  [autofix](../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/autofix/SKILL.md),
  [period tasks](../src/coga/resources/templates/coga/bootstrap/contexts/coga/period-task/SKILL.md),
  [Dream](../src/coga/resources/templates/coga/recurring/dream/ticket.md).
- Working with Git and pull requests. [Git conventions](../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md) ([step scripts](../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md), [session publish](../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/session-publish/SKILL.md), [format migration bridge](../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/format-migration/SKILL.md)), [PR preparation](../src/coga/resources/templates/coga/bootstrap/contexts/coga/pr-publication/preparation/SKILL.md).
- [Notifications](../src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/SKILL.md) and [usage records](../src/coga/resources/templates/coga/bootstrap/contexts/coga/usage/SKILL.md).
- [Extension choices](../src/coga/resources/templates/coga/bootstrap/contexts/coga/extension-model/SKILL.md), [packaged ticket and workflow-script code and forks](../src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/SKILL.md), and [agent sandboxes](../src/coga/resources/templates/coga/bootstrap/contexts/coga/sandboxes/SKILL.md).

## Develop Coga

If you want to change Coga, start with [Contributing](../CONTRIBUTING.md).
The local-only Coga-dev topics cover implementation:

- [Design principles](contexts/coga-dev/principles/SKILL.md),
  [patterns](contexts/coga-dev/patterns/SKILL.md), and the
  [microkernel boundary](contexts/coga-dev/microkernel/SKILL.md).
- [Internals index](contexts/coga-dev/internals/SKILL.md) for execution, recurring admission and activity capture.
- [Codebase](contexts/coga-dev/codebase/SKILL.md) source map and
  [gotchas](contexts/coga-dev/codebase/gotchas/SKILL.md).
- [Testing](contexts/coga-dev/testing/SKILL.md), its
  [test environment](contexts/coga-dev/testing/environment/SKILL.md),
  [verification tiers and receipts](contexts/coga-dev/testing/verification/SKILL.md),
  [known suite failures](contexts/coga-dev/testing/known-failures/SKILL.md),
  [reviewer test environment](contexts/coga-dev/testing/reviewer-environment/SKILL.md),
  and the clean-install harnesses
  ([Linux](contexts/coga-dev/testing/clean-install/SKILL.md),
  [macOS on AWS](contexts/coga-dev/testing/clean-install/macos-aws/SKILL.md),
  [Windows on AWS](contexts/coga-dev/testing/clean-install/windows-aws/SKILL.md),
  [attended human walk](contexts/coga-dev/testing/clean-install/human-walk/SKILL.md)
  on a [fresh VM](contexts/coga-dev/testing/fresh-vm/SKILL.md)),
  [packaging](contexts/coga-dev/packaging/SKILL.md),
  [releasing](contexts/coga-dev/releasing/SKILL.md), and
  [verifying a recurring job change](contexts/coga-dev/recurring/verify/SKILL.md).
- [Rolling out a format migration](contexts/coga-dev/migration/SKILL.md)
  across known repositories: attach `coga-dev/migration` to the rollout ticket.
- This repo's posture (dated, local to this repo):
  [current direction](contexts/coga-dev/current-direction/SKILL.md),
  [project stage](contexts/coga-dev/project-stage/SKILL.md).

## How this library works

The same Markdown topics are read by people and can be attached to agents'
prompts. A ticket attaches a
context by its ref (for example, `contexts: [coga/launch]`); a Markdown
link is only navigation and does **not** load that topic into the prompt.

There are two audiences. [User topics](../src/coga/resources/templates/coga/bootstrap/contexts/coga/) under `coga/`
describe what an adopting repository needs to run Coga and ship as packaged
fallbacks. [Coga-dev topics](contexts/coga-dev/) under `coga-dev/`
describe Coga's implementation and stay in this source repository.
[Context layout](../src/coga/resources/templates/coga/bootstrap/contexts/coga/context-layout/SKILL.md#context-audiences)
defines the boundary; [knowledge placement](../src/coga/resources/templates/coga/bootstrap/contexts/coga/knowledge/SKILL.md)
defines where facts belong. For older context refs, see the
[migration note](release-notes/context-audiences.md). Shipped definitions are
owned by the package and resolved local-first; the
[package-definitions note](release-notes/package-definitions.md) covers
recurring selection, state carriers and migrating an existing repo. This
source repo uses those package owners directly; there is no second user-topic
tree under `docs/contexts/`. Its local topics are the Coga-dev library above.
Upgrade notes for adopting repos are indexed under
[release notes](release-notes/README.md).

## Proposals and history

These are historical documents, **not current instructions**. Dated evidence
and earlier decisions can be useful, but agents must not read or search the
archive without an explicit human request
([archive access rule](contexts/coga-dev/archive-access/SKILL.md#archive-access)).

- [Archived evidence](archive/evidence/) — dated investigations, comparisons,
  and test results.
- [Archived designs](archive/design/) — proposals that may never have shipped.
- [Other history](archive/) — origins, prior positioning, migrations, and
  retired plans; see the [superseded decisions](archive/superseded-decisions.md)
  and [context migration record](archive/context-migration.md) for those topics.
