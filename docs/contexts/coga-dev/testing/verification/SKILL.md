---
name: coga-dev/testing/verification
description: Coga's no-hosted-CI policy, the per-change and release-only verification tiers, the Python 3.11 floor evidence, and the exact receipt fields reviewers expect.
---

# Verification tiers and receipts

**Coga has no hosted test CI** (owner decision, 2026-11-05). Agents and the
release operator run every check on real machines. The only workflow is the
publish-only `.github/workflows/release.yml`
([coga-dev/releasing](../../releasing/SKILL.md)).
It builds, runs `twine check` (metadata only), and uploads. It runs no tests.

History, so nobody re-adds CI without the reasons: a 2026-09-24 no-CI policy
was reversed on 2026-10-23 by PR #1097, which added a `Test` workflow running
the suite on Linux and Windows for every pull request and every push to
`main`. Automatic ticket/log publication turned that into repeated full runs,
and a packaging-twin inconsistency (live blocker-reminders template published
before its package twin) made every run fail and notify. The owner disabled
the workflow on 2026-10-26 and deleted it on 2026-11-05
(`v1/13-repair-ci-and-resume-with-release-focused-triggers`). The tradeoff:
nothing mechanical blocks a merge or an upload. Verification is a
procedure enforced by the implementer, the reviewer and the release
operator. In exchange there are no hosted runs, queues or failure
notifications, and platform checks run natively on the AWS harnesses.

**Native checks are release-only** (owner decision, 2026-11-12). Windows
and macOS full-suite receipts are required before release, not for
implementation, peer review or merge, including platform-sensitive changes.
Do not allocate native test hosts as a routine PR gate. This concentrates
native verification on the release candidate; the tradeoff is that a native
regression may first be found during release preparation and must be fixed
before tagging.

1. **Every change.** Implement, self-QA and review steps run the full suite
   locally (Linux) and record receipts.
   Record native verification as deferred to release in the PR and ticket,
   when present; Linux receipts do not provide native Windows or macOS
   evidence.
2. **Every release, before tagging.** Run the full suite at the exact commit
   to be tagged on Linux, natively on Windows through the
   [Windows AWS harness](../clean-install/windows-aws/SKILL.md#long-native-runs),
   and natively on macOS through the
   [macOS AWS harness](../clean-install/macos-aws/SKILL.md#full-suite-at-a-commit),
   plus the build, `twine check` and clean-install checks. Record the receipts
   with the release ticket. [coga-dev/releasing](../../releasing/SKILL.md)
   owns the release procedure. A failure or missing receipt on any platform
   means no tag. A changed release commit needs new receipts; earlier PR
   receipts do not substitute for verification of that commit.

**Python 3.11 floor evidence.** At least one release suite run uses a real
Python 3.11 interpreter, Coga's `requires-python` floor. Examples are the
Linux clean-install harness's Python 3.11 container, or the Windows
harness's `checkout`, which syncs the test environment with a uv-managed
Python 3.11 (`uv sync --python 3.11 --extra test`). A green 3.12 run
is not evidence for the floor. For per-change checks, when 3.11 is unavailable,
report that gap with the actual interpreter and results. Reusable workflows
cannot assume Python 3.11 is installed in a user's environment. Raising
`requires-python` requires an owner decision.

`requires-python` deliberately has no upper bound (owner-reviewed, v1/47,
PR #1235). A cap does not make `uv tool install coga` choose an older
interpreter: a resolver on a newer Python falls back to the newest *uncapped*
release on PyPI (0.4.1), silently installing stale Coga. The too-new-Python
failure is that uv picks the newest CPython (3.15), PyYAML has no wheel for it,
and the source build needs macOS developer tools or MSVC on Windows. Pinning
the interpreter at install time solves it: the README, init's PATH step
(`commands/init.py`), and the clean-install harnesses all use
`uv tool install --python 3.11`. Do not add a cap without re-deciding this.

**Receipt fields.** Each run records the full commit SHA, the platform and OS
version, the Python version, the exact command, pass/skip/fail counts, and
runtime. For example: `3f1c…` (full SHA), Ubuntu 24.04, Python 3.12.12,
`PYTHONPATH=$PWD/src .venv/bin/python -m pytest` -> `4058 passed, 10 skipped`
in 410s. "Tests pass" with no command and counts is not evidence. A receipt
is evidence for exactly its commit, interpreter and platform. Runs on
uncommitted changes count for a commit only when the committed tree is
identical.

**Local-run environment.** The POSIX migration-runbook test requires ripgrep
(`rg`) on PATH. Set `TERM=dumb` when output formatting matters (for example
under a forced-terminal environment), so Typer does not insert ANSI codes
into plain-text assertions. The suite runs `coga validate` only against
fixture and temporary repos, so run it separately on this checkout. It does
not run interactive launch (checked on EC2) or anything needing a real agent
CLI, network or AWS; such tests must skip cleanly rather than be excluded.
Windows skips about 90 more tests than Linux. The native Windows run exists
for behavior that differs there (paths, processes, locks, encoding), not for
extra Windows-only tests.

- **Verify fix claims by exact token.** A done ticket's claim that it fixed a
  failing test is not proof of what reached `main` (a half-applied fixture fix
  once stayed red for weeks while four tickets re-diagnosed it). Check with
  `git log -S'<exact token>' -- <test file>` and the absolute-`PYTHONPATH`
  run, and record a partial fix as half-applied, not absent.
- **Scope validation with `coga validate --task <slug>`.** The repo-wide run
  has no known error baseline: its last standing error sat on a ticket now
  parked under `_v2/`, which validation never reads. Any repo-wide error is a
  real change, not drift to report and move on from.
