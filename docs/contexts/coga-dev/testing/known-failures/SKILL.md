---
name: coga-dev/testing/known-failures
description: Full-suite failures with known environmental or timing causes to rule out before blaming the change under test.
---

# Known suite failures

Rule these out before blaming the change under test.

- **The full suite can exhaust `/tmp` inodes.** Each run creates thousands of
  fixture repositories. On a `/tmp` with free bytes but few free inodes, one
  run ended with 1,413 passed, 10 skipped and 2,708 errors, with 36 inodes
  left. Check `df -i /tmp`, remove only that run's fixtures, and rerun with
  `TMPDIR` on the main disk.
- **A Windows checkout and temp directory on different drives** break
  `os.path.relpath`, which raises `ValueError` across drives. A path computed
  between package resources and a fixture repo must fall back to an absolute
  target. The retired hosted Windows
  runner (package on `D:`, temporary repos on `C:`) failed 228 tests this
  way; the Windows AWS harness's default layout keeps both on `C:`, so it
  does not exercise this split.
- **`tests/test_repl_supervisor.py::test_terminal_ticket_backstop_waits_for_a_live_pending_command`
  failed once under full-suite load** (2026-11-18, Linux, docs-only diff):
  `assert seen and all(seen)` failed, then the test passed 3/3 in isolation
  and the next full run did not reproduce it. It drives a real POSIX PTY
  child that writes a `.pending-$$` witness, sleeps one second, then marks
  `released`; the assertion says the terminal-status probe was never
  consulted while the pending witness was live. The likely cause is a timing
  window under load, but the cause is unconfirmed and no fix or ticket
  exists. On 2026-12-17 (Linux, Python 3.12.12) it failed again in a full run
  (1 failed, 3179 passed, 27 skipped), then failed one of three isolated
  reruns. Its file passed 41/41 and a later full run passed, so load from the
  full suite is not required. Rerun it several times in isolation before
  blaming an unrelated change; one isolated failure does not prove a
  regression, but a consistent failure is a real backstop regression.
- **`tests/test_config.py::test_layout_context_artifact_symlink_rejected`
  fails on Python 3.11 on bases before its fix** with `DID NOT RAISE
  ConfigError`, and passes on 3.12. Configuration admission listed context
  artifacts with `rglob("SKILL.md")`, which drops a dangling `SKILL.md`
  symlink on 3.11 (see the [`lstat()` rule](../SKILL.md#test-writing-rules)).
  Check whether the base already uses `lstat()` to enumerate context
  artifacts before attributing the failure to the change under test.
