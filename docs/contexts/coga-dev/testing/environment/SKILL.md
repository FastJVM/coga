---
name: coga-dev/testing/environment
description: Which checkout and package a test run actually exercises, where its temp root must live, and the PATH, PYTHONPATH and session-publish pitfalls when verifying a branch.
---

# Which code you are actually testing

- **Package-owned definitions.** Tests and harnesses read shipped contexts,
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
- **A `coga` command run outermost in this checkout publishes ticket
  state.** The session exit hook (`git/session-exit`) runs after any eligible
  command, including `coga validate --json`, and pushes every unpublished
  `coga/tasks/` and `coga/log/` change to the base, other tickets' edits
  included. When verifying a branch, export `COGA_SESSION_ROOT=<checkout>/coga`
  so the process is nested and skips it (`coga.session.is_outermost`), or set
  `[session] exit = ""` in a scratch clone. Accepted, not a bug: when
  `git/ticket-exit` switches an editable install's checkout to the base
  before the session exit runs, the hook fails with "Cannot read workflow
  script .../session-exit/run.py"; this recurs only in Coga's own repo.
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
