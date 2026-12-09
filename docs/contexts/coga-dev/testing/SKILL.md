---
name: coga-dev/testing
description: How to run and trust Coga's test suite and validation from a checkout, the environment and fixture pitfalls, the agent-run verification tiers (no hosted CI), and the exact verification receipts reviewers expect.
---

# Testing Coga

To measure whether a prompt or composition change makes agents behave or
write better, run a paired, blinded trial as
[agent-behavior trials](agent-trials/SKILL.md) describes.

## Commands

```sh
python -m pip install -e ".[test]"   # editable, with pytest, hatchling and pip
coga --help                          # or: python -m coga.cli --help
python -m pytest
coga validate --json                 # or: python -m coga.validate --json
```

Coga needs Python 3.11+ (`tomllib`); an older interpreter fails loud. If pip's
hash-checking mode blocks the editable install, use `uv` or prefix the one
command with `PIP_REQUIRE_HASHES=0`. A venv made with `uv venv` (or
`python -m venv --without-pip`) initially has no `pip`; `uv sync --extra test`
or `uv pip install -e ".[test]"` installs all test tools, including pip. Run
`coga validate --json` after config, workflow, or task-model changes.

**Validate `tests/fixtures/seeded-repo/coga` with `env -u SLACK_WEBHOOK_URL coga validate --json`**
when your shell exports that variable. The fixture has notifications off, and
the config-load guard rejects a bare exported `SLACK_WEBHOOK_URL` with no
`webhook` key (the shipped `coga.toml` notification comments). Unset the
variable for the one command; do not edit the fixture's config to satisfy it.

**A repo-wide `coga validate` refuses a shebang script that is not
executable** (`non-executable-script`); the user-facing rule, remedy, and
mode sources live in [coga/first-task](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task/SKILL.md#0-check-readiness).
When adding a script under `src/coga/resources/templates/coga/bootstrap/skills/`,
commit it `100755` if it starts with `#!`; import-only modules carry no
shebang and stay `100644`. A packaged-tree finding in an adopting repo is
fixed here, upstream; Dream routes it as human-needed rather than a local PR.
The walk skips symlinks and prunes `.git`, `__pycache__`, `node_modules`, and
`.venv` (`validate._check_shebang_executables`).

For artifact-level reproduction, use the
[Linux clean-install harness](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/skills/coga/testing/clean-install/SKILL.md). It covers current PyPI
and a wheel from `main` in a fresh Python 3.11 container, with an attended
continuation for agent login, the first-run `coga build`, and the first
ticket. The
[macOS harness on AWS](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/skills/coga/testing/clean-install/macos-aws/SKILL.md) runs the same walk on
an EC2 Mac dedicated host, and the
[Windows harness on AWS](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/skills/coga/testing/clean-install/windows-aws/SKILL.md) on EC2 Windows
Server. The
[attended human walk](https://github.com/FastJVM/coga/blob/main/coga/skills/coga/testing/clean-install/human-walk/SKILL.md)
is their hand-run counterpart: a first-time user installs on a fresh
`cogatest` VM while an agent records findings.

## Which code you are actually testing

- **Package-owned definitions.** Tests and harnesses read shipped skills,
  workflows and recurring definitions from the package tree
  (`src/coga/resources/templates/coga/...`). The inverse inventory in
  `test_packaging` rejects unapproved live copies, including identical ones;
  required package resources are pinned independently of local state. The
  suite creates many temporary repos and can fill a small `/tmp` tmpfs, so
  on Linux and macOS point `TMPDIR` at a roomy volume for full runs, for
  example `mkdir -p ~/.cache/coga-pytest && TMPDIR=~/.cache/coga-pytest
  python -m pytest` (a missing `TMPDIR` silently falls back to `/tmp`), and
  do not pass `--basetemp`. pytest then numbers each run's directory, removes a passing
  run's directory under the `failed` retention policy in `pyproject.toml`,
  and keeps at most three runs. An explicit `--basetemp` is never removed, so
  each uniquely named one leaks its session fixtures (about 60 MB). Keep
  the temp root outside every checkout and outside any tree swept by
  `coga recurring --all`. An in-checkout root lets tests that expect no
  repository walk up and act on the real checkout: they stop testing the
  no-repo case (observed 2026-11-04), and `coga uninstall --yes` once
  deleted the live checkout's `coga/` and `docs/contexts/` files (observed
  2026-11-23). Launch scratch now lives outside its checkout.
  `tests/conftest.py::pytest_configure` still guards against a `TMPDIR` or
  work directory inside any fixture or real checkout. When the temp root
  is inside a directory holding a
  Git checkout marker (a `.git` file, or a `.git` directory with `HEAD`), a
  `coga.toml` or a `coga/coga.toml`, it moves the root to
  `$COGA_SYSTEM_TMPDIR` (else `/tmp`) and says so in the report header, and
  it refuses an explicit `--basetemp` inside a checkout or containing
  the checkout under test (`tests/test_suite_temproot.py`). Pytest deletes
  an existing `--basetemp` before creating its fixtures, so use a dedicated
  directory.
  Under `coga launch`, run plain `python -m pytest`; for a full run on a
  small `/tmp`, set `TMPDIR` to a roomy directory outside the checkout
  instead. A root beside checkouts (for example
  `~/Code/<name>`) fills the swept tree with fixture repos that `--all` then
  services (observed 2026-11-16). Copy anything you must keep out of the temp
  root before the run is pruned. On Windows, use `--basetemp` with a short
  root such as `C:\ct` so nested fixture paths fit within MAX_PATH.

- **Run the suite with an absolute `PYTHONPATH` whenever you are not in the
  primary checkout.** In-process imports are safe: `pyproject.toml` sets
  `[tool.pytest.ini_options] pythonpath = ["src"]`, so tests import the
  checkout's own `coga`. Subprocess children (`sys.executable -m coga.cli`,
  `coga`, `ticket.py`) inherit the environment instead, and a healthy editable
  install's `.pth` names one checkout's `src`, so without an exported absolute
  `PYTHONPATH` they run the primary checkout's package: a mixed run where
  in-process assertions exercise your branch and CLI-driven ones do not. Use
  `PYTHONPATH=$PWD/src python3.12 -m pytest`. The same spelling recovers when
  the `.pth` points at a deleted worktree.
- `PYTHONPATH` must be absolute (some subprocess tests change cwd). Name a
  3.11+ interpreter explicitly; the ambient `python3` on dev machines is often
  3.9.
- **The `coga` on PATH may be a uv tool editable install**, not a checkout
  venv. Its interpreter is the `python` beside the resolved entry point:

  ```sh
  python3 -c 'from pathlib import Path; from shutil import which; print(Path(which("coga")).resolve().parent / "python")'
  ```

  That environment's `coga-*.dist-info/direct_url.json` names the checkout it
  imports, regardless of your cwd. Scripts that must `import coga` against the
  active CLI run under that interpreter. Repoint it (`uv tool install --force
  -e <checkout>`; the tool env has no `pip`) only to the long-lived checkout;
  verify branches with `PYTHONPATH`. A checkout `.venv/` is the test
  environment, not what `coga` on PATH runs. If `src/coga/` edits do not show
  up, check which checkout the install imports.
- **Codex runs its commands in a login shell** (`bash -lc`), which re-reads
  `~/.profile`; one that prepends `~/.local/bin` puts the uv tool `coga` back
  in front of a checkout venv you put first on PATH before launching. To
  dogfood a branch's `coga` under codex (for example a Dream run in a scratch
  clone), set top-level `allow_login_shell = false` in that checkout's
  gitignored `.codex/config.toml` and confirm with `command -v coga` from a
  codex session.
- **Live-test a launch-path branch from a non-editable install.** To exercise
  a branch's launch, supervisor, or capture code in a real `coga launch` or
  `coga chat` session, install the branch commit non-editable into a scratch
  venv and run that venv's `coga` by absolute path (`<venv>/bin/coga launch
  ...`) without activating the venv. The agent inherits the supervisor's `PATH` unchanged (`build_launch_env`
  copies the parent environment), so commands it runs inside the session (for
  example `coga mark done`) resolve the `coga` on that `PATH`. Without
  activation only the supervisor/capture side runs the branch; activating the
  venv or prepending its `bin/` would put the branch install on both sides.
  Confirm with `command -v coga` from the session, and read the results with
  that split in mind (seen in the 2026-10-15 Codex SIGINT reproduction).

## Test-writing rules

- Name tests after the command or module (`tests/test_launch.py`). Coga's own
  bundled ticket scripts are exercised from `tests/` against `tests/fixtures/seeded-repo/`.
- **Launch metadata is scrubbed for you.** `tests/conftest.py`
  `_clear_supervised_session_env` clears `LAUNCH_OWNED_ENV`, derived from
  `coga.task_env.TASK_ENV_KEYS`, so a worker cannot write into the outer
  launched ticket. Add new launch-owned variables to `TASK_ENV_KEYS`; do not
  add per-test `delenv` opt-outs. `tests/test_env_isolation.py` proves it.
- **Do not pin to live dogfooded state.** Files under `coga/` mutate as the
  repo is used. Strip runtime fields or freeze the period; assert structure.
- **Fixture shell scripts must be portable.** Avoid GNU-only `sed -i`,
  `readlink -f`, `date -d`; prefer Python or `sed ... > tmp && mv tmp file`.
- **Stand in for a tool interpreter with an `exec` wrapper, not a symlink.**
  Python finds `pyvenv.cfg` beside the path it was invoked by, so a symlink
  to `sys.executable` placed elsewhere runs the base interpreter without the
  venv's packages; globally installed packages then hide the loss.
  `tests/test_clean_install_harness.py` `_tool_python` writes a `/bin/sh`
  wrapper that `exec`s the quoted interpreter, and its regression test
  imports a module present only in a throwaway venv so no global package can
  stand in.
- **Native Windows fixtures use UTF-8 and LF explicitly.** `conftest` isolates
  HOME, USERPROFILE, APPDATA, LOCALAPPDATA and the temp variables. Fixture
  paths are resolved to their canonical spelling, including HOME and TEMP,
  so a reused directory with different username casing matches Git's path
  reports on Windows. `init_git_repo` disables `core.autocrlf` for ordinary
  fixtures. Dedicated Git tests still exercise CRLF clean filters.
  A fresh child interpreter does not inherit pytest's monkeypatches. Launch
  fixtures that fake the supervisor inside that child must also fake the
  Windows CLI resolver there, so command planning can reach the simulated
  agent without requiring an installed agent CLI.
  `write_executable` supplies a
  Python shebang on POSIX and a `.cmd` launcher on Windows. Use
  `remove_test_checkout` when a fixture deliberately removes a Git clone;
  Git for Windows marks object files read-only.
- **All Windows exclusions use `conftest.windows_skip(reason)`.** A POSIX
  PTY-mechanics test (`pty.fork`, `TIOCSWINSZ`, SIGWINCH, fork gates) may skip
  only when its reason names the Windows-run equivalent of the same contract,
  usually in `tests/test_repl_supervisor_nt.py`. Keep
  mocked orchestration tests running; skip only actual PTY/agent behavior,
  POSIX modes or Unix host/runbook scripts, and list every non-interactive
  exclusion with its reason in the PR. Native locks and Job Object recovery
  tests must run on Windows, without externally enabling Python UTF-8 mode.
  This repository keeps `.gitignore` LF because Git for Windows can interpret
  CR-only blank ignore lines as matches; this does not change init's policy
  for adopting repositories.
- **A test that models an agent must fake one of the agent seams.** Fake
  `shutil.which` (installed agent), `subprocess.run` (the agent run), or
  `coga.launch.run_with_done_marker`. The Windows planner resolves the agent
  against the child's PATH/PATHEXT and spawns it through `ProcessTree`, so
  without a fake a native run starts the real installed `claude.exe`; native
  runs once found about 126 orchestration tests doing so. The autouse
  `tests/conftest.py` `_windows_agent_spawn_follows_test_fakes` keeps the
  bare CLI name while one of those seams is faked and routes the no-console,
  ungated Windows spawn through a faked `subprocess.run`, matching POSIX. Only
  `tests/test_repl_supervisor_nt.py`, which owns the real Windows spawn
  contract, is exempt.
- **`coga.config` and `coga.launch` share one `subprocess` module
  object.** Use one argv-dispatching mock on `coga.config.subprocess.run`.
- **Scope standard-library mocks to the operation under test.** For example,
  restore `shutil.get_terminal_size` with `monkeypatch.context()` before
  pytest reports the result; pytest also calls it with `fallback=`.
- **Symlink-loop rejection has interpreter-dependent diagnostics.** Python
  3.12 raises while resolving the cyclic contexts root; Python 3.14 leaves
  it unresolved with `strict=False`, so configuration rejects it at the
  subsequent symlink traversal check. Tests must require rejection while
  accepting either diagnostic, as `test_layout_contexts_cyclic_root_rejected`
  does.
- **Use `lstat()` for artifact admission.** On Python 3.11, `rglob` with a
  literal final segment filters with `exists()`, so it drops dangling
  symlinks. Configuration admission walks the contexts tree without
  following directory symlinks and uses `lstat()` on each `SKILL.md` path.
  This finds dangling links and uses the filesystem's casing rules for
  the filename, just as context resolution does.
- `hatchling` is a tracked test extra, not a runtime dependency, because
  `tests/test_packaging.py::test_wheel_includes_bootstrap_batteries` builds
  with `--no-build-isolation` and fails (not skips) without it; see
  [coga-dev/packaging](../packaging/SKILL.md). The wheel tests shell out to
  `python -m pip`, so `pip` is also an explicit test extra for uv-created
  environments that otherwise omit it.

## Known suite failures

Rule these out before blaming the change under test.

- **The full suite can exhaust `/tmp` inodes.** Each run creates thousands of
  fixture repositories. On a `/tmp` with free bytes but few free inodes, one
  run ended with 1,413 passed, 10 skipped and 2,708 errors, with 36 inodes
  left. Check `df -i /tmp`, remove only that run's fixtures, and rerun with
  `TMPDIR` on the main disk.
- **A Windows checkout and temp directory on different drives** break
  `os.path.relpath`, which raises `ValueError` across drives. A path computed
  between package resources and a fixture repo must fall back to an absolute
  target, as `agent_skills` does for skill links. The retired hosted Windows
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
  exists. Rerun it in isolation before blaming an unrelated change; a
  repeatable failure is a real backstop regression.
- **`tests/test_config.py::test_layout_context_artifact_symlink_rejected`
  fails on Python 3.11 on bases before its fix** with `DID NOT RAISE
  ConfigError`, and passes on 3.12. Configuration admission listed context
  artifacts with `rglob("SKILL.md")`, which drops a dangling `SKILL.md`
  symlink on 3.11 (see the `lstat()` rule above). Check whether the base
  already uses `lstat()` to enumerate context artifacts before attributing
  the failure to the change under test.

## Verification tiers and receipts

**Coga has no hosted test CI** (owner decision, 2026-11-05). Agents and the
release operator run every check on real machines. The only workflow is the
publish-only `.github/workflows/release.yml`
([coga/releasing](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/skills/coga/releasing/SKILL.md)).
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
   [Windows AWS harness](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/skills/coga/testing/clean-install/windows-aws/SKILL.md#long-native-runs),
   and natively on macOS through the
   [macOS AWS harness](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/skills/coga/testing/clean-install/macos-aws/SKILL.md#full-suite-at-a-commit),
   plus the build, `twine check` and clean-install checks. Record the receipts
   with the release ticket. [coga/releasing](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/bootstrap/skills/coga/releasing/SKILL.md)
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
into plain-text assertions. The suite does not run `coga validate`,
interactive launch (checked on EC2), or anything needing a real agent CLI,
network or AWS; such tests must skip cleanly rather than be excluded.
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

## Reviewer test environment

- **`codex review`'s own test attempt is expected to fail collection** (for
  example `No module named 'tomlkit'`): it runs pytest under an ambient
  interpreter without Coga's dependencies. That is not a finding against the
  branch and does not void the review verdict. Run the suite yourself with a
  Coga-capable interpreter (`PYTHONPATH=$PWD/src .venv/bin/python -m pytest`)
  and record that command and count as the evidence.
