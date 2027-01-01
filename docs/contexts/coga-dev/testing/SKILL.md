---
name: coga-dev/testing
description: How to run Coga's test suite and validation from a checkout and the rules for writing tests; child topics own the test environment, verification receipts, known failures and reviewer runs.
---

# Testing Coga

To measure whether a prompt or composition change makes agents behave or
write better, run a paired, blinded trial as
[agent-behavior trials](agent-trials/SKILL.md) describes.

Child topics:

- [Which code you are actually testing](environment/SKILL.md): temp roots,
  absolute `PYTHONPATH`, the session publish hook and which `coga` runs.
- [Verification tiers and receipts](verification/SKILL.md): no hosted CI,
  per-change Linux runs, release-only native runs, the Python 3.11 floor
  and the receipt fields every change records.
- [Known suite failures](known-failures/SKILL.md): failures to rule out
  before blaming the change under test.
- [Reviewer test environment](reviewer-environment/SKILL.md): which test
  run counts as review evidence.
- [Clean-install harnesses](clean-install/SKILL.md),
  [fresh VMs](fresh-vm/SKILL.md) and
  [agent-behavior trials](agent-trials/SKILL.md).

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

**A repo-wide `coga validate` refuses a shebang script that is not
executable** (`non-executable-script`); the user-facing rule, remedy, and
mode sources live in [coga/first-task](../../../../src/coga/resources/templates/coga/bootstrap/contexts/coga/first-task/SKILL.md#0-check-readiness).
When adding a script under `src/coga/resources/templates/coga/bootstrap/`,
commit it `100755` if it starts with `#!`; import-only modules carry no
shebang and stay `100644`. A packaged-tree finding in an adopting repo is
fixed here, upstream; Dream routes it as human-needed rather than a local PR.
The walk skips symlinks and prunes `.git`, `__pycache__`, `node_modules`, and
`.venv` (`validate._check_shebang_executables`).

For artifact-level reproduction, use the
[Linux clean-install harness](clean-install/SKILL.md). It covers current PyPI
and a wheel from `main` in a fresh Python 3.11 container, with an attended
continuation for agent login, the first-run onboarding launch, and the first
ticket. The
[macOS harness on AWS](clean-install/macos-aws/SKILL.md) runs the same walk on
an EC2 Mac dedicated host, and the
[Windows harness on AWS](clean-install/windows-aws/SKILL.md) on EC2 Windows
Server. The
[attended human walk](clean-install/human-walk/SKILL.md)
is their hand-run counterpart: a first-time user installs on a fresh
`cogatest` VM while an agent records findings.

## Test-writing rules

- Name tests after the command or module (`tests/test_launch.py`). Coga's own
  bundled ticket scripts are exercised from `tests/` against `tests/fixtures/seeded-repo/`.
- **Launch metadata is scrubbed for you.** `tests/conftest.py`
  `_clear_supervised_session_env` clears `LAUNCH_OWNED_ENV`, derived from
  `coga.task_env.TASK_ENV_KEYS` and `SUPERVISOR_ENV_KEYS`, so a worker cannot
  write into the outer launched ticket. Add a new launch-owned variable to one
  of those two groups; do not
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
  exclusion with its reason in the PR. The native lock and
  Job Object tests in `tests/test_oscompat.py` must run on Windows, without
  externally enabling Python UTF-8 mode. They include
  `test_windows_supervisor_death_stops_a_grandchild`, which runs only there
  because a POSIX process group outlives its supervisor.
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
