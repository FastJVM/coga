---
title: Complete the authenticated clean-install audit
status: blocked
owner: nicktoper
workflow:
  name: direct/body
  steps:
  - name: execute
    contexts:
    - coga/steps/direct/body
    assignee: agent
step: 1 (execute)
agent: claude
---

## Description

Complete the authenticated first-task verification left unfinished by marketing/fix-installer/run-clean-installs-and-file-issues. That dated audit closed with authentication blockers on all four runs; it does not prove a completed first task. This ticket owns the readiness rerun, not product fixes or release publication.

1. In an attended session, review README.md, `coga/install`, `coga/init`, `coga/first-task`, and the Linux (`coga/skills/coga/testing/clean-install/SKILL.md`) and macOS (`coga/skills/coga/testing/clean-install/macos-aws/SKILL.md`) clean-install runbooks. Coordinate with v1/32-finish-the-readme-launch-checks-left-open-by-readm and the existing fix-installer tickets: offer-agent-cli-install-and-setup-at-init, document-the-macos-command-line-tools-prerequisite, and pin-python-3-11-in-the-macos-clean-install-harness. Verify relevant fixes have landed before testing them. Ask the owner if readiness or access is missing; do not silently substitute older evidence.
2. Run fresh Linux and macOS environments on Python 3.11 against both the current unpinned PyPI release and a wheel built from fetched main. Record date, OS, exact Python and Coga versions, commands, source commit where applicable, wheel hashes, and evidence paths. Reuse the existing harnesses; old 0.2.0/0.3.2 receipts and the separate 0.4.0 install/init smoke are historical, not passes for this matrix.
3. For every run, follow prerequisites, uv tool install, coga --version, scratch git init, coga init --user, owner agent login, coga ticket, and coga launch through the first task's actual done state. Use an owner-approved harmless direct/body task unless the owner chooses another workflow. Record which workflow ran and inspect its result and terminal status; a zero exit or successful init alone is insufficient. The owner authenticates in each environment; do not copy personal credentials between machines. Run launch only from an owner terminal or an appropriate separate test session, never recursively inside a supervised agent launch.
4. Record each failure, its exact reproduction and any test-only workaround. Search coga/tasks for an existing owner before filing a distinct draft on code/with-review. Distinguish PyPI-only, main-only and shared failures; patched-package runs do not count as unmodified artifact passes. No product repairs belong in this ticket.
5. Keep the run-to-step-to-finding matrix on the blackboard, preserve receipts, remove disposable environments and verify any approved AWS resources are terminated/released. Obtain owner review, then hand the evidence to v1/14-publish-coga-1-0-as-the-final-v1-step and v1/32-finish-the-readme-launch-checks-left-open-by-readm.

Done requires all four runs to complete an authenticated first task, evidence and issue ownership recorded, cleanup verified, and owner review. A recorded login blocker alone does not satisfy this follow-up; ask the attending owner and retain the unfinished work. Finish with coga mark done only after these criteria are met.

Use the owned-Mac route from v1/28-affordable-macos-testing-on-owned-macs-and-per-min when available. Any new AWS host allocation needs explicit owner spend approval; prior approval and released resources do not carry over. No release, paid service signup, GitHub repository creation, or other personal-account mutation is authorized by this draft. v1/14-publish-coga-1-0-as-the-final-v1-step separately owns verification of the final published 1.0 artifact; this ticket provides pre-release readiness evidence and does not replace that check.

## Context

Previous ref: `marketing/fix-installer/complete-the-authenticated-clean-install-audit` (renamed 2026-10-27); earlier audit lines retain that ref.

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.

## Readiness review — 2026-10-05 (attended, claude)

Base: local main == origin/main `44ce9a05d` after fetch. pyproject 0.4.0; PyPI latest 0.4.0. Host has uv 0.11.28, python3.11, Docker.

Coordinating tickets — **none of the relevant fixes has landed**:
- `offer-agent-cli-install-and-setup-at-init`: active step 1, owner decisions recorded 2026-10-01, nothing implemented (waits for relaunch on code/with-review). Until it lands, agent CLI install/login stays a manual step in each env.
- `document-the-macos-command-line-tools-prerequisite`: draft. Mac walks will hit the CLT stop again; headless `softwareupdate` remains the test-only workaround.
- `pin-python-3-11-in-the-macos-clean-install-harness`: draft; `container.sh` still bare `python3`. Mac walks need the explicit 3.11 test-only workaround again.
- `affordable-macos-testing-on-owned-macs-and-per-min`: draft, no owned-Mac SSH path exists yet. Mac route today = AWS (new allocation needs fresh spend approval, ~USD 15.60/24h min) or an ad-hoc owner Mac.
- `marketing/readme-top`: draft at this October 5 review; `build-the-launch-plan`: in_progress, human-owned step. Current README recipient (2026-10-26): `finish-the-readme-launch-checks-left-open-by-readm`; `marketing/readme-top` has retired.

Predecessor (`run-clean-installs-and-file-issues`) retired; its matrix recovered from git (`598104e10^`). Codex was the chosen agent; device login expired; no first task ran. Prior AWS host released 2026-10-02.

Leftover local Docker containers still running from earlier tickets: `installer-{main,pypi}-20261001`, `clean-{main,pypi}`, `clean-{main,pypi}-20260929`, plus 4 exited unnamed. Not this ticket's resources; candidates for cleanup with owner OK. Not reused as fresh runs.

Asked owner: proceed now vs wait for fixes; Mac route + spend; agent choice; first-task body.

### Owner decisions — 2026-10-05
- **Wait for fixes** before running the matrix: offer-agent-cli-install-and-setup-at-init, document-the-macos-command-line-tools-prerequisite, pin-python-3-11-in-the-macos-clean-install-harness. No runs started; no environments or AWS resources created.
- Mac route: **owned Mac via SSH** (no AWS spend). Depends on owner providing SSH access (and/or affordable-macos-testing-on-owned-macs-and-per-min landing).
- Agent: **both** Claude Code and Codex (scope per env to confirm on resume).
- First task approved: direct/body "Write a short NOTES.md in the scratch repo summarizing what coga init created, then mark the task done"; must reach status done.
- Agent scope confirmed: **both Claude Code and Codex in each of the four environments** (8 authenticated first tasks).
- Owner approved deleting leftover containers; removed 2026-10-05: `installer-{main,pypi}-20261001`, `clean-{main,pypi}`, `clean-{main,pypi}-20260929`, `loving_germain`, `dreamy_mcnulty`, `confident_sanderson`, `peaceful_visvesvaraya`. Unrelated `magicator-llvm14` and `coga-retest2` left untouched. Host receipts under `.coga/clean-install/` kept.
- Owner asked to park: blocked until the three fix tickets merge and owned-Mac SSH access is available.

---

### Resume check — 2026-10-08 (attended, claude)
- Fixes **landed** on origin/main: offer-agent-cli-install-and-setup-at-init (`src/coga/agent_cli_setup.py`, wired into `commands/init.py`), document-the-macos-command-line-tools-prerequisite (`coga/install` + macos-aws topic), pin-python-3-11-in-the-macos-clean-install-harness (`container.sh` requires 3.11; `macos-walk.sh` provisions 3.11). All three tickets `done`.
- Owned-Mac route **still unavailable**: `affordable-macos-testing-on-owned-macs-and-per-min` is blocked (2026-10-07) on deploying the Mac test env + SSH target; PR #976 closed unmerged, branch `owned-mac-clean-install` retained.
- Owner decision: re-block on Mac SSH access only; run all four environments together once it exists (no Linux-only partial run, no AWS spend). No environments created this session.

### Blocker-resolution check — 2026-10-28 (codex)

- Surfaced both open Mac-access asks (October 8 and October 9). The owner
  answered "yeah" when asked whether both could be cleared, with SSH access
  ready and attendance for Claude Code/Codex logins. Treat this as readiness
  confirmation; it did not include a connection target.
- Asked for the owned Mac's `user@host` or SSH alias; that detail remains
  pending. No local SSH config or owned-Mac run record supplied a target;
  `.coga/clean-install/mac1/resources.env` belongs to the historical AWS run.
  No SSH connectivity or disposable-environment readiness has been tested.
- Fetched main and verified a clean, current control checkout at
  `42444bc8e9998323679863949f54c684769ae0a7`. The dependency
  `v1/28-affordable-macos-testing-on-owned-macs-and-per-min` still records
  blocked status. GitHub confirms PR #976 remains closed and unmerged,
  with head `812ff1b92a226ac3adf5aa98bed0d22589bde594` on
  `owned-mac-clean-install`; its saved implementation is not on main.
- The existing access asks remain unresolved until the connection detail
  is supplied. No `coga unblock`, readiness audit, environment creation,
  agent login, or first-task run occurred. No AWS resources were allocated.
  Preserve the approved scope: all four environments together, both agents
  in each (eight authenticated first tasks), and no AWS spend.
- Resume with the SSH target, record the completed access resolution using
  `coga unblock`, then follow the ticket's readiness review, including the
  saved owned-Mac implementation's current status. This check is not an
  audit pass or owner review of audit results.

## Blockers

- [x] [2026-10-05 16:28] [agent:claude] id=20261005T162853 Waiting on fixes to land before the 4-run matrix: offer-agent-cli-install-and-setup-at-init, document-the-macos-command-line-tools-prerequisite, pin-python-3-11-in-the-macos-clean-install-harness merged; plus owner SSH access to the spare Mac (owned-Mac route). Unblock and relaunch when ready.
  resolved: [2026-10-08 11:24] [human:nicktoper] Fix tickets landed on main (agent-CLI init offer, macOS CLT prerequisite docs, Python 3.11 harness pin). Owned-Mac SSH access still unavailable; owner chose to re-block on that alone.

- [ ] [2026-10-08 11:24] [agent:claude] id=20261008T112407 Needs owner SSH access to the spare Mac (owned-Mac route) before the 4-run matrix can start; depends on v1/28-affordable-macos-testing-on-owned-macs-and-per-min. Fix tickets have already landed on main. Unblock and relaunch when the Mac SSH target is available.

- [ ] [2026-10-09 20:36] [agent:claude] id=20261009T203619 Still waiting on owner SSH access to the spare Mac (owned-Mac route); depends on v1/28-affordable-macos-testing-on-owned-macs-and-per-min, itself blocked on deploying the Mac test env + SSH target (PR #976 closed, branch owned-mac-clean-install retained). Fix tickets already on main. Re-checked 2026-10-09: no change. Unblock and relaunch when the Mac SSH target exists; all four environments run together, no AWS spend.

- [ ] [2026-10-28 22:35] [agent:claude] id=20261028T223551 Provide the owned Mac SSH target (user@host or SSH alias) to finish resolving the October 8 and October 9 access asks. Owner confirmed readiness on 2026-10-28, but the connection target is still pending and access has not been tested. Depends on v1/28-affordable-macos-testing-on-owned-macs-and-per-min for the deployed test target. Preserve all four environments together, both agents in each, and no AWS spend.


---

## Blocker reminders

- 9c1da4d0e822 last_reminded: 2026-10-06 10:36

- 5ea8dbecc3c8 last_reminded: 2026-10-09 13:48

- 7977c2de5d10 last_reminded: 2026-10-12 10:35

- 561238409c94 last_reminded: 2026-10-30 11:14

- 85c1d8db51d4 last_reminded: 2026-10-30 11:14

- 94ce03df09bc last_reminded: 2026-10-30 11:14
## Documentation coordination — 2026-10-29

`v1/33-review-all-doc` audited documentation candidate
`bd72b19d2a13972005285252b53df7504350bbc7` (unreleased wheel 0.4.1, SHA256
`bccf26b653fe092d05ae04b592e5ef896cabcc548bcbcaff89b480e4db5bae08`). Its
blackboard records command/link/rendering checks, none of which completed an
authenticated task. Ticket 33's mistaken summary of eight completed runs was
corrected to eight approved/required runs, using this ticket's October 28
access check. Final documentation acceptance still needs this ticket's fresh
Linux/macOS × PyPI/main × both-agent receipts, on the eventual candidate after
relevant installer changes. Preserve the existing owned-Mac access blocker,
all-four-together scope, and no-AWS-spend decision. No rerun occurred here.
