---
name: coga-dev/current-direction
description: Short, dated product decisions currently in force for Coga, with links to the topics that own each contract; read it to avoid re-litigating closed decisions.
---

# Coga — current direction

Each entry is a decision with its date and the topic that owns the resulting
contract. Enduring rules live in those topics, not here. Live execution state
is `coga status` and the ticket bodies; stage posture is
[`coga-dev/project-stage`](../project-stage/SKILL.md). Replaced decisions are in
[`docs/archive/superseded-decisions.md`](../../../archive/superseded-decisions.md).

## In force

- **Plain Git, orthogonal to the kernel (2026-11-19).** Coga stops
  abstracting Git. The kernel runs tickets (read, pick the step's executor,
  run, record status) and knows nothing about Git; executors are script
  (deterministic by default), agent (judgment) or text; version control is
  plain Git used by humans and agents, with branch and PR helpers only as
  workflow script steps. No control branch, automatic publication, sweep,
  locks or `coga sync`; the owner is a ticket's single writer; unclean
  operations stop rather than recover; `git.py` goes. This reverses the
  publication and claim guarantees that the microkernel work preserved, and
  cancels the `git-sync/` group. Two consequences are accepted, not gaps to
  fix: there is no one-session-per-checkout guard (two sessions in one
  checkout are the human's business, like two editors on one repo), and with
  no lock or mutex of any kind, two local commands racing on one ticket can
  lose an update. The change landed in #1279. The design ticket was
  `v1/03-use-git-like-everyone-remove-coga-s-publication-ab`, since deleted
  ([last revision](https://github.com/FastJVM/coga/blob/2120cf207ba4b27557db10ed2370ec6ece4b8bdc/coga/tasks/v1/03-use-git-like-everyone-remove-coga-s-publication-ab.md)).
  **Amended 2026-11-25 (owner):** a workflow may declare `enter:` / `exit:`
  step scripts. The kernel stays Git-agnostic: it runs the named workflow
  script's `run.py` before each step starts and once after each step change (`coga
  bump`, `coga mark done|canceled`, `coga block`) or unfinished session, as it runs a step's
  `run:`. The packaged branch workflows declare `git/ticket-enter` /
  `git/ticket-exit`: code goes to the ticket branch, and only the current
  ticket and its log lines are published to the base at each step change, so
  ticket state no longer rides the PR. This replaces the earlier
  `git: ticket-branch` launch mode and reverses v1/03's "the final bump on
  the branch reaches main with the PR merge" and C3's ticket commit in the PR
  script. Design:
  [`run-a-workflow-step-script-that-publishes-only-the`](https://github.com/FastJVM/coga/blob/9489095eba8e3b5489a85806ad639a09907b82b2/coga/tasks/run-a-workflow-step-script-that-publishes-only-the/ticket.md);
  contract: [coga/git/step-scripts](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md#branch-step-scripts).
  **Amended 2026-11-25 (owner):** `coga sync <ticket>` returns as the
  manual publish path, a thin caller of the ticket workflow's `exit` script
  (for example after a rejected push or offline work). It writes no
  lifecycle state and refuses a workflow with no `exit`. This reverses
  v1/03's removal of the name only; the kernel still does no Git work. Design:
  [`add-coga-sync-to-run-a-ticket-s-exit-script-manual`](https://github.com/FastJVM/coga/blob/9489095eba8e3b5489a85806ad639a09907b82b2/coga/tasks/add-coga-sync-to-run-a-ticket-s-exit-script-manual/ticket.md);
  contract: [coga/git/step-scripts](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/step-scripts/SKILL.md#manual-publish-coga-sync).
  **Amended 2026-12-04 (owner):** when the outermost `coga` process ends, it
  runs the `[session] exit` script, which publishes the pending ticket state
  and logs to the base. The remote is the truth (2026-12-08). The kernel
  itself still does no Git work. This reverses v1/03's ban on automatic
  publication, and publishing and log appends now take locks; the accepted
  lack of a one-session-per-checkout guard stands. Landed in #1343; contract:
  [coga/git/session-publish](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/session-publish/SKILL.md).

- **Keep Coga work visible and in the repository (2026-11-23).** The
  [filesystem policy](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/architecture/SKILL.md#keep-work-visible)
  and [checkout policy](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md#checkout-policy)
  apply across Coga. [Recurring runs](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md#checkout-policy)
  are the sole exception to using the original checkout. Implementation
  keeps each run in the checkout selected for its jobs and its records
  visible across runs.
- **V1 ships for first users and ships hackable (2026-10-27, amended 2026-11-12).**
  The owner requires easy installation and working first-task paths on macOS
  and native Windows, a finished README with matching user documentation, and
  the existing release evidence. Usage reporting and commit/log
  work remain in scope. The [numbered execution queue](../../../../coga/tasks/v1/README.md)
  owns the retained tickets and order. On 2026-11-12 the owner pulled the
  microkernel cleanup and the recurring-recipes refactor back into v1
  (`coga/tasks/v1/microkernel/`), reversing their 2026-10-27 deferral:
  hackability is a base promise of the open-source release, and a contributor
  could not customize the peer-review step without finding a package-only
  workflow and a hidden core checkout table. Every open command placement
  must be settled before v1 again. Its hackability demo, further context
  restructuring, and Dream fixes stay parked under `coga/tasks/_v2/`. The
  implemented kernel boundary remains owned by
  [`coga-dev/microkernel`](../microkernel/SKILL.md). The owner clarified the
  target as a ticket-centred microkernel with accessible, editable behavior
  and a simpler program; [microkernel objectives](../microkernel/objectives/SKILL.md)
  owns that direction, including customization of wheel-delivered behavior.
- **Documentation is one library under `docs/` (2026-09-22).** Reusable
  knowledge is `docs/contexts/<ref>/SKILL.md`, read by humans and composed
  into prompts; dated evidence, proposals and history sit outside the
  contexts root. History:
  [`docs/archive/context-migration.md`](../../../archive/context-migration.md).
  Authoring rule: [`coga/knowledge`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/knowledge/SKILL.md).
- **Marketing planning contexts are retired (2026-10-15).** The README is
  the public presentation; the idea-piece and launch tickets carry their own
  briefs and remaining publication decisions. Do not recreate a permanent
  campaign context library. Revisit only if recurring work needs shared
  guidance beyond those deliverables.
- **README demo accuracy (2026-10-26).** The July 18, 2026
  [demo](https://www.youtube.com/watch?v=iwnewxJvRPc) is removed from the
  README's onboarding path: its visible top-level `assignee` edits and
  linked-worktree recovery instructions no longer match the current ticket
  and checkout contracts. A generic command-name caveat did not explain
  those differences. Reconsider the link after those scenes are corrected;
  a new recording is not a launch prerequisite. Current reader path:
  [README](https://github.com/FastJVM/coga/blob/main/README.md) and
  [first task](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task/SKILL.md).
- **PostHog adoption/activity measurement shipped (decided 2026-09-20,
  landed 2026-09-22).** Default-on, opt-out weekly aggregate snapshots; no
  per-command or agent/session/token instrumentation. It reversed the earlier
  instrumentation ban. **Retired (2026-12):** the owner deleted the phone-home
  job and its debug reporting as unneeded; Coga sends no telemetry, and
  `[telemetry]` is accepted but inert.
- **v2 is a parked wish list (2026-09-20, landed 2026-09-29).** It lives in
  `coga/tasks/_v2/`, outside `coga status`, validation, and Dream; its
  entries may be stale or contradictory and owe no verdict. Pull one forward
  only by explicit decision, through the premise check in
  [`coga/tasks/_v2/README.md`](../../../../coga/tasks/_v2/README.md); the
  parked-directory rule is [`coga/tickets`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md).
- **Reliability before convenience (since 2026-09-02).** Bugs that block
  installation, launch, state sync or review take precedence over new
  convenience surfaces. Marketing and documentation work proceed
  independently when they do not change the core task model. (The former
  `coga/roadmap` is archived at
  [`docs/archive/roadmap.md`](../../../archive/roadmap.md).)
- **Recurring runs are ordinary tickets with a stable identity (by
  2026-09-02).** One `recurring/<name>` task per template, the serviced
  period recorded as `serviced_period:` in the template blackboard's `## Recurring` section,
  finished runs deleted by their `git/recurring-exit` step script,
  `--force` as a real forced run, and `--all <path>` as the one scheduler
  entry point. Contracts: [`coga/recurring`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/SKILL.md),
  [`coga/recurring/scheduling`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/scheduling/SKILL.md),
  [`coga-dev/internals/recurring-admission`](../internals/recurring-admission/SKILL.md).
- **Dream is a recurring template plus an alias; REM is repo-owned recurring
  maintenance; dev hygiene is outside Dream.** Done-ticket cleanup is
  Retro-first, and every processed done ticket is deleted — in a knowledge PR
  when it holds durable knowledge, otherwise directly. Contract:
  [`coga/recurring/dream/ticket.md`](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/dream/ticket.md).
- **Dream retires canceled tickets too (owner, 2026-12-18).** Nobody ran
  `coga retire` once per canceled ticket, so they piled up (38 in one client
  repo). Dream's Phase 4 now passes eligible canceled tickets to Retro with
  the `retire.md` review rules, behind the same gates as done tickets, and
  Retro hands remaining work back as `follow-up` receipts that Phase 6 files.
  A bulk `coga retire` was rejected: it stays manual, so the debt returns.
  `coga retire <slug>` itself is unchanged and still does not delegate to
  Retro (removed in `91c688048`; restoring it would duplicate the
  isolated-checkout PR machinery in a second caller). Contract:
  [`recurring/dream/ticket.md`](../../../../src/coga/resources/templates/coga/recurring/dream/ticket.md).
- **Ticket metadata is cut to what is read; routing is derived.** Operators
  come from the frozen step's role (`owner` | `agent` | `other-agent`) through
  one pure resolver; `agent:` is frozen when the step is first seeded;
  overrides are ephemeral; removed fields are rejected, not tolerated.
  Contracts:
  [`coga/tickets`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/SKILL.md), [`coga/lifecycle`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md),
  [`coga-dev/internals/agent-config`](../internals/agent-config/SKILL.md).
- **Four statuses; readiness is checked at launch (2026-12-09).** Statuses
  are `active`, `blocked`, `done`, `canceled`; `draft`, `paused` and the
  activation step are gone. A new ticket is `active`; `coga launch` refuses
  one with no workflow or an empty `## Description` and prepares the rest
  in memory. Waiting on a human is `blocked` with an ask. Contract:
  [`coga/lifecycle`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md#launch-readiness).
- **Delegated recurring periods are bounded to one explicit agent step.**
  Contract: [`coga/recurring/delegation`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/delegation/SKILL.md).
- **Thin tickets are designed before they are built.** Use
  `code/design-then-implement` (design → cold evaluation → owner
  `review-design` gate) for one- or two-sentence tickets and
  `code/with-review` when the spec is clear, or `code/agent-merge` when the
  owner has opted out of the PR gate and audits after the merge. All three
  have the other agent review the code; `code/with-self-review` is the
  single-agent fallback. Contract:
  [`coga/workflows`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md).
- **Capability-gap detection stays judgment-based.** Unresolved context refs are
  already errors (`coga validate`, composition hard-fails); a
  context that *should* exist is found at authoring (`bootstrap/ticket`) or by Dream/Retro, not by a lint.
- **`coga create` makes a raw, Slack-silent `active` ticket; `coga ticket` runs the
  guided interview** on a new or existing ticket. Contract:
  [`coga/tickets/authoring`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/authoring/SKILL.md).
- **Aliases are positional pass-through only** and print their expansion.
  Contract: [`coga/extension-model`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/extension-model/SKILL.md).
- **Manual edits stay silent.** Editing a ticket, blackboard or context does
  not post or log; notifications are for agent-driven transitions. Contract:
  [`coga/notifications`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/notifications/SKILL.md).
- **Control and data planes stay split.** `coga launch` writes no status
  when a step starts; `coga bump` owns `step:`; a human rewind is
  recovery when a step went wrong but the premise holds. When the premise is
  wrong, cancel the ticket with its reason, fix the owning context and start
  a new one. Contract: [`coga/lifecycle`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md).
- **No detection of unpublished blackboard notes in other checkouts (owner,
  2026-10-06).** Notes written in one checkout and never committed or
  published are invisible to any comparison of Git refs. The owner declined a
  general detector: the loss is rare and low-stakes, which does not justify
  finding every checkout and telling real divergence from normal lag. Revisit
  on concrete incidents of lost notes, and then only report, never repair.
- **Init offers selected missing supporting CLIs (owner reversal,
  2026-09-30).** Users read a missing `gh` as a broken, unprofessional
  install and churn. Interactive `coga init` offers `git` and `gh`; it notes
  `op` without installing it, installs no Python package, and runs
  nothing without a yes. Agent CLI installation offers and links were removed
  2026-11-05, and 2026-11-07 made missing agent CLI errors point to the
  configuration. Why no agent CLI install
  (owner decision 2026-11-04): Coga's audience already uses an agentic coding
  tool, so leading someone through installing `claude` or `codex` on a fresh
  machine is not a job Coga owns, for either agent; reopening it needs an
  owner reversal on audience. Contract:
  [`coga/init`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md#agent-clis).
- **Native Windows is supported (2026-11).** The core port (2026-10-23)
  runs non-interactive commands and deterministic work;
  `v1/14-interactive-coga-launch-on-native-windows` adds attended agent
  sessions through an inherited console and a Job Object, with no
  liveness-interval. Windows Server 2025 is the tested version.
  User-facing contracts: [README "Get started"](../../../../README.md#get-started),
  [`coga/launch`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/launch/SKILL.md#phases-and-routing).
- **No branch freshness guard at bump (2026-10-06).** The proposed
  branch/worktree freshness check predates ordinary tickets' move to the
  launch checkout; branch existence cannot tell a wrong old branch from a
  legitimate resumed one, and `git/push-and-open-pr` already refuses a
  checkout whose current branch disagrees with the recorded `branch:`.
  Revisit on a concrete wrong-branch handoff under the current
  ordinary-ticket workflow; recurring worktrees are outside it.
  See [the ticket Git record](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md#ticket-git-record).
- **No base-prompt rule against committing Coga state (owner, 2026-10-01).**
  After an agent's hand commits of ticket state made local `main` diverge, the
  owner declined a prompt rule: agent-side prevention would let agents fix and
  hide the real issue. Detection stays deterministic: the session publish
  refuses and names the unpushed commits. Contract:
  [`coga/git/session-publish`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/session-publish/SKILL.md).
- **The code review step stays a human gate (2026-09-13), with a manual
  merging command (2026-12-19).** Rather than auto-launching a fix-up agent
  or blocking merges on unresolved threads, the owner reads them at the
  `review` gate before merging. The owner then chose
  [`merge-prs`](../../../../src/coga/resources/templates/coga/bootstrap/merge-prs/ticket.md)
  to replace `address-pr-comments`: run by hand, it addresses, verifies,
  reviews and merges PRs whose ticket waits at that gate, and
  `coga close-merged` closes them. It is a command with an alias and must
  never be a recurring job: PR #1389 shipped one, and the owner had it removed
  on 2026-12-21. On 2026-12-22 the owner also declined folding rebases into it
  and renaming it `coga merge`: a conflicting PR takes `coga resolve-conflicts`,
  then `coga merge-prs`. The `address-pr-comments` step context, command and recurring sweep
  were deleted on 2026-12-20; the `review` step is an inline owner
  instruction.
  Contract: [`coga/workflows`](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/workflows/SKILL.md) ("Code review
  gate", "Obligations that outlast a merge"). Evidence for the
  obligations rule (Dream 2026-W43): three tickets closed with recorded,
  unowned obligations — `marketing/fix-installer/release-0-4-1-so-new-context-files-publish`
  closed on the merge of PR #998 with its PyPI publication and
  clean-install checks owed, `marketing/readme-top` marked done with a "Still
  open" list, and
  `marketing/fix-installer/add-an-attended-coga-build-step-to-the-clean-insta`
  leaving the macOS walk without a build passthrough. Retro W43 proposed
  them as known gaps, but only PR #1046 (macOS harness) merged; #1058 and
  #1059 closed unmerged. 0.4.1 has since published, with its attended gate
  skipped by owner decision (`coga-dev/releasing`). The remaining README checks
  were assigned to a follow-up on 2026-10-26; retiring `marketing/readme-top`
  did not discharge them. First-task claims still need the authenticated
  install evidence, not just an install/init smoke.
  When measuring this queue, a ticket still on `review` with a merged PR is not backlog
  (it awaits only the owner's final bump); count only open PRs as the live queue, and
  gate a measurement over retired tickets and merged PRs on a closed time
  window, never on an empty live queue.

## Open intent, not live direction

- **`workflow` → `playbook` rename.** Parked as
  `_v2/rename-workflow-primitive-to-playbook`. It touches a reserved
  frontmatter key, so it needs a design pass (alias versus migration) before
  any mechanical rename. Until it merges, `workflow` is the canonical term;
  do not hand-edit the `workflow:` key ahead of the code change.

## Deliberately deferred

- Inbound Slack → ticket creation (`_v2/use-slack-as-a-sync-channel-for-tickets`)
  and an enriched outbound inbox (`_v2/issue-inbox-slack`).
- Multi-workspace Slack; one workspace is assumed.
- Real-time sync through a server. Git push/pull is the sync layer through
  about five people; revisit at ten or more.
- `coga update-workflow` to re-snapshot a workflow into in-flight tickets;
  edit frontmatter by hand.
- A scheduler wrapper; operators run `coga recurring` themselves.
- A scanner, a `coga validate` finding or a `--fix` for leftover `.coga/`
  files (owner decision 2026-12-24). Nothing in `src/coga` reads or writes
  `.coga/` any more, so leftovers cannot grow; code to detect or repair a rare
  case conflicts with [Fail loud](../principles/SKILL.md); and `.coga/data`
  can hold the only copy of some work, so a person must inspect it. Accepted
  cost: Coga does not tell upgraders about a leftover vendored install. The
  manual cleanup is in the
  [release note](../../../release-notes/retired-coga-state.md).
- A ticket-split contract (owner decision 2026-09-25): no split procedure,
  `## Split` roster, or `Split from` cross-link convention (#889 closed), and
  no oversized-ticket instruction in the `coga/steps/code/*` step contexts (#899, removed
  in `2ffcd4f8b`). The rationale, sibling practice, and criterion for revisiting
  the decision belong to
  [coga/tickets/discovery](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/tickets/discovery/SKILL.md).
