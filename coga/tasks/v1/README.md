# V1 execution queue

Owner scope decision: 2026-10-27. This numbered queue owns the execution order;
each linked ticket owns its requirements and current workflow step. Numbers
are priority labels, not automatic dependencies or permission to skip owner gates.
Independent work may proceed in parallel. Run `coga status v1 --order-by slug`
for current status.

The release must work on macOS and native Windows, install easily, and have a
finished README with matching user documentation. Linux verification remains
in the existing clean-install matrix. Usage reporting and commit/log work
remain in v1. Since 2026-11-12 the [microkernel group](microkernel/README.md)
is also in v1, so Coga ships hackable. Its hackability demo, further context cleanup,
Dream fixes, and the other deferred work are in [`../_v2/`](../_v2/README.md).

## Execution order

Renumbered 2026-11-19 after the plain-Git decision. Only open tickets are
listed; done and canceled tickets keep their old numbers until deleted.

| # | Ticket |
| --- | --- |
| | **Security** |
| 02 | [webhook for slack is public](02-webhook-for-slack-is-public/ticket.md) |
| | **Architecture: plain Git and one executor model** |
| — | [One child environment and one script runner](one-child-environment-and-one-script-runner/ticket.md) (before 04) |
| 04 | [Script or agent: one executor model and one launch loop](04-script-or-agent-one-executor-model-and-one-launch/ticket.md) |
| — | [Make push-and-open-pr fit large diffs under GitHub's PR body limit](make-push-and-open-pr-fit-large-diffs-under-github/ticket.md) |
| | **Agents and Windows** |
| 07 | [Wire agent skills on Windows without symlink privilege](07-wire-agent-skills-on-windows-without-symlink-pr/ticket.md) |
| 08 | [Make onboarding a launched ticket and built-in commands agent-agnostic](08-make-onboarding-a-ticket-and-built-ins-agent-agnostic/ticket.md) |
| 09 | [Make adding a third agent one registry edit](09-make-adding-a-third-agent-one-registry-edit/ticket.md) |
| | **Install and release evidence** |
| 10 | [Test install on Windows](10-test-install-on-windows/ticket.md) |
| 11 | [Make Zach's Mac the macOS test machine and retire the EC2 Mac harness](11-verify-the-macos-full-suite-procedure-on-the-ec/ticket.md) |
| 12 | [Complete the authenticated clean-install audit](12-complete-the-authenticated-clean-install-audit/ticket.md) |
| | **Release** |
| 14 | [Publish coga 1.0 as the final V1 step](14-publish-coga-1-0-as-the-final-v1-step/ticket.md) |

## Dependencies and release evidence

- 03 is done (its ticket was deleted in 1a90dded7); 04 and the microkernel
  placements are no longer gated on it. The microkernel group has no open
  tickets.
- The microkernel group must leave the `coga-dev/microkernel` "Open command
  placements" table empty before 14.
- 10, 11 and 12 supply the macOS/native Windows first-task and clean-install
  evidence. The owner dropped the live PostHog proof (13) when Coga retired
  telemetry.
- 14 is the final product-delivery step: completed v1 fixes, 04 and
  its first half (one child environment and one script runner), the
  microkernel group, install evidence and README/docs acceptance precede
  publication. Verify the public 1.0 artifact afterwards. The
  public launch is not a v1 step (parked in `_v2/marketing/build-the-launch-plan`).

## Renames and history

Ticket bodies record their previous refs; `coga/log.md` is unchanged. Lifecycle
statuses, workflow snapshots, owners, agents, PR records, and attachments were
preserved. Existing feature branches must reconcile the renamed control tickets
before further work; parked work needs an explicit owner pull-forward decision.
