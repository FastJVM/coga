"""Test isolation guards.

Some tests invoke `coga init`, which calls `_try_install_shim` — that walks
the real user's `$PATH` and may symlink into `~/.local/bin/` on the host. To
prevent test runs from contaminating the developer's home, redirect `HOME`
and `PATH` to disposable values for every test by default. Tests that need
the real env can override these with `monkeypatch.setenv` themselves.
"""

from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
import tempfile
from types import ModuleType
from dataclasses import dataclass
from pathlib import Path
from textwrap import dedent

import pytest

from coga.config import LAUNCH_SECRET_NAMES_ENV
from coga.repl_supervisor import (
    EXPECTED_AGENT_ENV,
    EXPECTED_STEP_ENV,
    EXPECTED_TASK_ENV,
    SENTINEL_ENV,
    ReplOutcome,
    run_with_done_marker,
)
from coga.task_env import TASK_ENV_KEYS


# Every variable a `coga launch` supervisor owns and exports into the agent's
# env — and therefore into anything the agent spawns, including this suite.
# `_clear_supervised_session_env` scrubs the whole set for every test; the
# regression proof lives in `test_env_isolation.py`.
LAUNCH_OWNED_ENV = (
    LAUNCH_SECRET_NAMES_ENV,
    SENTINEL_ENV,
    "COGA_SUPERVISED",
    EXPECTED_TASK_ENV,
    EXPECTED_STEP_ENV,
    EXPECTED_AGENT_ENV,
    *TASK_ENV_KEYS,
)


_REPO_ROOT = Path(__file__).resolve().parents[1]
_TEMPLATES_COGA_OS = _REPO_ROOT / "src" / "coga" / "resources" / "templates" / "coga"


def windows_skip(reason: str):
    """The single marker for Windows exclusions; each caller states why."""
    return pytest.mark.skipif(os.name == "nt", reason=reason)


def write_executable(path: Path, source: str) -> Path:
    """Install a Python CLI stub with the same argv on both native platforms."""
    source = dedent(source).lstrip()
    if source.startswith("#!"):
        source = source.split("\n", 1)[1]
    if os.name == "nt":
        script = path.with_suffix(".py")
        script.write_text(source, encoding="utf-8", newline="\n")
        launcher = path.with_suffix(".cmd")
        launcher.write_text(
            f'@echo off\n"{sys.executable}" "{script}" %*\n',
            encoding="utf-8", newline="\n",
        )
        return launcher
    path.write_text(f"#!{sys.executable}\n{source}", encoding="utf-8", newline="\n")
    path.chmod(0o755)
    return path


def remove_test_checkout(path: Path) -> None:
    """Remove a disposable Git fixture, including Windows read-only objects."""
    def retry_readonly(function, failed_path, exception):
        if os.name != "nt" or not isinstance(exception[1], PermissionError):
            raise exception[1]
        os.chmod(failed_path, 0o700)
        function(failed_path)

    shutil.rmtree(path, onerror=retry_readonly)


def seed_direct_body_workflow(coga_os: Path) -> None:
    """Copy the shipped `direct/body` workflow + skill into a test repo.

    The creator freezes `direct/body` onto workflow-less recurring/retire
    tasks (real repos get it from `coga init`), so any fixture that creates
    one needs the file present. Copying the shipped bytes keeps it identical to
    the test-side re-seed, so a committed copy stays diff-clean.
    """
    skill_dst = coga_os / "skills" / "direct" / "body"
    skill_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        _TEMPLATES_COGA_OS / "bootstrap" / "skills" / "direct" / "body",
        skill_dst,
        dirs_exist_ok=True,
    )
    wf_dst = coga_os / "workflows" / "direct" / "body.md"
    wf_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(_TEMPLATES_COGA_OS / "bootstrap" / "workflows" / "direct" / "body.md", wf_dst)


def append_test_usage(**kwargs) -> None:
    """One fixed usage line through the real writer, without vendor transcripts."""
    from coga.usage import UsageRecord, append_record

    append_record(kwargs["cfg"], UsageRecord(
        ts="2026-10-27T00:00:00Z", title=kwargs["title"], slug=kwargs["slug"],
        step=kwargs["step"], agent=kwargs["agent"], cli=kwargs["cli"], provider="test",
        model="fixture", session_id="startup-usage", input_tokens=1,
        cache_creation_input_tokens=0, cache_read_input_tokens=0, output_tokens=1,
        usage_status="ok",
    ))


def _text_or_empty(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def shared_log_text(coga_os: Path) -> str:
    """Events outside any ticket log: the frozen legacy `coga/log.md`, then
    the session logs (no-ticket refs, sweep lines); "" when neither exists."""
    sessions = sorted((coga_os / "log").glob("*.log"))
    return _text_or_empty(coga_os / "log.md") + "".join(_text_or_empty(p) for p in sessions)


def ticket_log_text(task_dir: Path) -> str:
    """A live ticket's own `events.log`, or "" when it has none."""
    return _text_or_empty(task_dir / "events.log")


def retired_log_text(coga_os: Path, ref: str) -> str:
    """A deleted ticket's retired log, `coga/log/retired/<ref>.log`, or ""."""
    return _text_or_empty(coga_os / "log" / "retired" / f"{ref}.log")


def event_log_text(coga_os: Path) -> str:
    """Every event log (`logfile.log_files`) concatenated, in its fixed order.

    For assertions that only care that an event was recorded somewhere; order
    across files means nothing about time.
    """
    from coga.config import load_config
    from coga.logfile import log_files

    return "".join(_text_or_empty(p) for p in log_files(load_config(coga_os)))


def enclosing_checkout(path: Path) -> Path | None:
    """The nearest directory at or above `path` that a test could mistake for
    its own repository, or None.

    Git discovery stops at a `.git` file or a `.git` directory holding `HEAD`
    (the probe `coga.config.find_checkout_root` uses; an empty `.git` is no
    repository); `coga.config.find_repo_root` stops at a `coga.toml` or a
    `coga/coga.toml`. A fixture that forgets its own `git init` or
    `coga.toml` walks up to whichever of these sits above its tmp tree and
    acts on that repository instead.
    """
    resolved = path.resolve()
    for candidate in (resolved, *resolved.parents):
        git = candidate / ".git"
        if (
            git.is_file()
            or (git / "HEAD").is_file()
            or (candidate / "coga.toml").is_file()
            or (candidate / "coga" / "coga.toml").is_file()
        ):
            return candidate
    return None


_TEMPROOT_ENV = "PYTEST_DEBUG_TEMPROOT"
_REDIRECTED_TEMPROOT: tuple[Path, Path] | None = None


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Keep every tmp tree of this session outside any checkout.

    Launch scratch is outside its checkout. Guard against an inherited
    `TMPDIR` or work directory inside any checkout. Under such a root a
    test that expects no repository can find the real one. On 2026-11-23,
    `test_uninstall_outside_repo_errors` ran `coga uninstall --yes` against
    the live checkout and deleted its `coga/` and `docs/contexts/` files. So
    an in-checkout temp root is moved to the system temp
    (`COGA_SYSTEM_TMPDIR`, else `/tmp`) through pytest's lazily read
    `PYTEST_DEBUG_TEMPROOT`, which keeps pytest's numbered runs and the
    `failed` retention policy. Refuse an explicit `--basetemp` inside a
    checkout or containing the checkout under test. Pytest removes an
    existing basetemp before creating fixtures. `coga-dev/testing` owns the
    rule.
    """
    global _REDIRECTED_TEMPROOT
    given = config.option.basetemp
    if given:
        basetemp = Path(given).resolve()
        if _REPO_ROOT.is_relative_to(basetemp):
            raise pytest.UsageError(
                f"--basetemp {given} contains the checkout under test "
                f"({_REPO_ROOT}); pytest would delete the checkout. "
                "Use a dedicated basetemp directory outside the checkout."
            )
        checkout = enclosing_checkout(basetemp)
        if checkout is not None:
            raise pytest.UsageError(
                f"--basetemp {given} is inside the checkout {checkout}; tests "
                "that look for no repository would find and modify it. Use a "
                "basetemp outside every checkout."
            )
        return

    temproot = Path(os.environ.get(_TEMPROOT_ENV) or tempfile.gettempdir())
    if enclosing_checkout(temproot) is None:
        return
    candidates = [os.environ.get("COGA_SYSTEM_TMPDIR")]
    if os.name != "nt":
        candidates.append("/tmp")
    for candidate in candidates:
        if not candidate or not Path(candidate).is_dir():
            continue
        if enclosing_checkout(Path(candidate)) is None:
            os.environ[_TEMPROOT_ENV] = str(Path(candidate).resolve())
            _REDIRECTED_TEMPROOT = (temproot, Path(candidate).resolve())
            return
    raise pytest.UsageError(
        f"The pytest temp root {temproot} is inside the checkout "
        f"{enclosing_checkout(temproot)}, and no system temp directory outside "
        "a checkout was found. Set TMPDIR or COGA_SYSTEM_TMPDIR to a directory "
        "outside every checkout."
    )


def pytest_report_header(config: pytest.Config) -> str | None:
    if _REDIRECTED_TEMPROOT is None:
        return None
    original, redirected = _REDIRECTED_TEMPROOT
    return (
        f"temp root {original} is inside a checkout; "
        f"using {redirected} instead"
    )


@pytest.fixture
def tmp_path(tmp_path: Path) -> Path:
    # Windows may reuse pytest-of-Administrator as pytest-of-administrator.
    # Compare fixture paths using the same canonical spelling Git reports.
    return tmp_path.resolve()


_REAL_WHICH = shutil.which
_REAL_SUBPROCESS_RUN = subprocess.run
_REAL_RUN_WITH_DONE_MARKER = run_with_done_marker


@pytest.fixture(autouse=True)
def _windows_agent_spawn_follows_test_fakes(monkeypatch, request):
    """On Windows, let a test's agent fakes reach the Windows spawn path.

    Orchestration tests model an installed agent by faking `shutil.which`, and
    model the agent run by faking `subprocess.run`, which POSIX's no-TTY
    supervisor branch calls, or by faking `launch.run_with_done_marker`
    outright. The Windows planner resolves against the child's
    PATH/PATHEXT and the Windows backend spawns through `ProcessTree`, so
    neither fake would apply: a real installed `claude.exe` would run instead.
    While `shutil.which` (or, with no `which` fake, `subprocess.run`) is
    faked, resolution keeps the bare name exactly as POSIX passes it, as it
    does while `launch.run_with_done_marker` is faked; while `subprocess.run` is faked, the no-console,
    ungated Windows spawn goes through it, as POSIX's does. Both are looked up
    per call, so a test's own fake (or its absence) still decides.
    `test_repl_supervisor_nt.py` owns the real Windows spawn contract.
    """
    if os.name != "nt" or request.module.__name__.endswith("test_repl_supervisor_nt"):
        return
    from coga import launch, repl_supervisor_nt

    real_resolve = repl_supervisor_nt.resolve_executable
    real_run = repl_supervisor_nt.run

    def resolve(name, env):  # type: ignore[no-untyped-def]
        if shutil.which is not _REAL_WHICH:
            return name if shutil.which(name) else None
        if subprocess.run is not _REAL_SUBPROCESS_RUN:
            # POSIX resolves nothing before the faked run receives the argv.
            return name
        if launch.run_with_done_marker is not _REAL_RUN_WITH_DONE_MARKER:
            # The faked run never spawns, so nothing resolves on POSIX either.
            return name
        return real_resolve(name, env)

    def run(cmd, env, **kwargs):  # type: ignore[no-untyped-def]
        if (
            subprocess.run is not _REAL_SUBPROCESS_RUN
            and kwargs.get("after_spawn") is None
            and not repl_supervisor_nt._console_attached()
        ):
            if kwargs.get("idle_timeout") is not None:
                sys.stderr.write(
                    f"\n[coga watcher] {repl_supervisor_nt.IDLE_TIMEOUT_WARNING}\n"
                )
            code = subprocess.run(
                list(cmd), env={**env, SENTINEL_ENV: ""}, check=False
            ).returncode
            return ReplOutcome(code & 0xFFFFFFFF, "natural")
        return real_run(cmd, env, **kwargs)

    monkeypatch.setattr(repl_supervisor_nt, "resolve_executable", resolve)
    monkeypatch.setattr(repl_supervisor_nt, "run", run)


@pytest.fixture(autouse=True)
def _isolate_home(tmp_path_factory, monkeypatch):
    # Pointing HOME at a tmp dir is enough — `_try_install_shim` resolves
    # `Path.home() / ".local" / "bin"` against entries on $PATH, and the fake
    # home dir won't be on the host's real PATH. We deliberately leave PATH
    # alone so subprocess calls (git, etc.) still work in tests.
    fake_home = tmp_path_factory.mktemp("home").resolve()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    monkeypatch.setenv("APPDATA", str(fake_home / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(fake_home / "AppData" / "Local"))


@pytest.fixture(autouse=True)
def _isolate_tmpdir(tmp_path_factory, monkeypatch):
    # `git.state_lock` keeps one never-deleted lock file per checkout under
    # `gettempdir()`, and nearly every test builds a fresh checkout, so a run
    # would otherwise leave thousands of empty files in the host's /tmp.
    # A per-test dir under pytest's basetemp (pruned to recent runs) holds
    # them instead; `TMPDIR` carries it to `coga` subprocesses so they lock
    # in the same place. It stays apart from the tests' own repos so a temp
    # scan cannot rediscover them.
    # `coga launch` exports `COGA_SYSTEM_TMPDIR` (`/tmp`), which would win
    # over this per-test dir in `oscompat.system_tmpdir`; the session's
    # temp-root guard has already read it in `pytest_configure`.
    monkeypatch.delenv("COGA_SYSTEM_TMPDIR", raising=False)
    tmp = tmp_path_factory.mktemp("tmp").resolve()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp))
    monkeypatch.setenv("TMPDIR", str(tmp))
    monkeypatch.setenv("TMP", str(tmp))
    monkeypatch.setenv("TEMP", str(tmp))


@pytest.fixture(autouse=True)
def _quiet_run_state_socket_warning(monkeypatch):
    # pytest's basetemp paths exceed the 64-byte socket warning threshold, so
    # every in-process launch would add a stderr line that output-parsing tests
    # do not expect. `tests/test_run_state.py` exercises the warning itself.
    from coga import run_state

    monkeypatch.setattr(run_state, "SOCKET_WARN_BYTES", 1 << 20)


@pytest.fixture(autouse=True)
def _stub_init_dep_check(monkeypatch):
    """No-op `coga init`'s external-CLI dependency checks by default.

    `coga init` hard-fails when `git` is not on PATH and warns about (or, in a
    terminal, offers to install) `gh`/`op`, which CI and dev machines may
    legitimately lack. Default both phases to no-ops so init-invoking tests
    run anywhere; the dedicated dependency tests call the real
    `_require_init_tools` / `_offer_optional_tools` / `_offer_agent_cli`
    with `shutil.which` mocked."""
    for name in ("_require_init_tools", "_offer_optional_tools", "_offer_agent_cli"):
        monkeypatch.setattr(
            f"coga.commands.init.{name}", lambda *args: None, raising=False
        )


@pytest.fixture(autouse=True)
def _stub_slack(monkeypatch):
    """Resolve declared test webhooks without exporting the retired bare key.

    Config fixtures use the canonical
    `webhook = "env:SLACK_WEBHOOK_URL"` spelling. Supply a fake value only
    through that explicit resolver path so configs without the key do not
    accidentally exercise the removed bare-environment fallback. Tests that
    set `SLACK_WEBHOOK_URL` still resolve their own value. Slack HTTP is stubbed
    to a no-op; focused notification/validation tests replace it locally.
    """
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)

    from coga import config as config_module

    resolve_secret_value = config_module._resolve_secret_value

    def _resolve_test_secret(value: str) -> str:
        if (
            value == "env:SLACK_WEBHOOK_URL"
            and "SLACK_WEBHOOK_URL" not in os.environ
        ):
            return "https://hooks.slack.com/services/test-stub"
        return resolve_secret_value(value)

    monkeypatch.setattr(config_module, "_resolve_secret_value", _resolve_test_secret)

    def _noop_post(*args, **kwargs):
        class R:
            status_code = 200
            text = "ok"

        return R()

    monkeypatch.setattr("requests.post", _noop_post, raising=False)


@pytest.fixture(autouse=True)
def _clear_supervised_session_env(monkeypatch):
    """Detach the test run from any supervising `coga launch`.

    A supervisor exports `COGA_DONE_SENTINEL` (the "session done" sentinel
    file it polls) and `COGA_SUPERVISED` into the agent's env, and those leak
    into anything the agent spawns — including this test suite. Many tests
    invoke `coga bump` / `mark done` / `block` (which call
    `emit_done_marker`) or call `emit_done_marker` directly; left unscrubbed,
    each one writes the *live* inherited sentinel and the supervisor SIGTERMs
    the whole process group, killing the test run mid-flight. Clearing both
    here makes the suite hermetic regardless of how it was launched. Tests
    that exercise the supervisor set `COGA_DONE_SENTINEL` themselves
    (autouse runs first, so their `monkeypatch.setenv` wins).

    The task metadata namespace (`TASK_ENV_KEYS`) leaks the same way and does
    the same kind of damage in the other direction: a recipe under test reads
    the inherited `COGA_TASK_BLACKBOARD` and appends its *fixture* report to
    the live outer ticket. That really happened — twenty-plus bogus
    `## Dream Skill: validate-drift` sections across four tickets. The set is
    derived from `coga.task_env` rather than spelled out here, so a new
    launch-owned variable is scrubbed without a second edit."""
    for key in LAUNCH_OWNED_ENV:
        monkeypatch.delenv(key, raising=False)
    # A session id leaks the same way: each test starts outside any session,
    # and a lazily created id never outlives its test.
    import coga.session

    for key in (coga.session.SESSION_ROOT_ENV, coga.session.SESSION_ID_ENV, coga.session.NESTED_ENV):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(coga.session, "_lazy_id", None)


@pytest.fixture(autouse=True)
def _clear_authoring_agent_env(monkeypatch):
    """Ignore an operator's `COGA_AUTHORING_AGENT` quota-fallback export.

    Run from a shell that set it, the suite would author every `coga ticket`
    and megalaunch fixture as that agent. Tests of the override set it
    themselves (autouse runs first, so their `monkeypatch.setenv` wins)."""
    monkeypatch.delenv("COGA_AUTHORING_AGENT", raising=False)


@pytest.fixture(autouse=True)
def _disable_autofix(monkeypatch, request):
    """Default-off the recurring autofix loop so no test spawns an agent.

    `coga recurring` ends every sweep with a one-shot analysis call to the
    configured agent CLI. That CLI is really installed on a developer machine,
    so without this the recurring tests shell out to `claude` for real —
    slow, non-hermetic, and billed. Tests that exercise the loop request the
    `autofix_enabled` fixture (autouse runs first, so its `setenv` wins)."""
    if "autofix_enabled" in request.fixturenames:
        return
    monkeypatch.setenv("COGA_AUTOFIX", "0")


@pytest.fixture
def autofix_enabled(monkeypatch):
    """Opt back into the autofix loop for tests that cover it."""
    monkeypatch.setenv("COGA_AUTOFIX", "1")


@pytest.fixture
def real_git():
    """Opt a test out of the `_stub_git` no-op without a full repo harness."""
    return None


# --- real-git harness ----------------------------------------------------------
#
# Ticket A builds the first real-git test fixture (today git is fully mocked).
# B and C reuse it: B extends with feature-branch assertions, C reuses it for
# its bespoke call sites. The shape mirrors the live repo — a git worktree
# whose `.git` is at the toplevel and whose `coga.toml` lives in a nested
# `coga/`, with a **bare** `origin` so `push` works without a network.


@dataclass
class GitRepo:
    """A real git working tree with a bare `origin`, laid out like the live repo.

    `root` is the git toplevel (holds `.git`); `coga_os` is the nested
    `coga/` that holds `coga.toml` (and is the cwd commands run from);
    `origin` is the bare remote that pushes land in.
    """

    root: Path
    coga_os: Path
    origin: Path

    def git(self, *args: str, cwd: Path | None = None) -> str:
        out = subprocess.run(
            ["git", "-C", str(cwd or self.root), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        return out.stdout

    def checkout_branch(self, name: str) -> None:
        """Switch the working tree onto a new feature branch (for B's tests)."""
        self.git("checkout", "-b", name)

    def origin_subjects(self) -> list[str]:
        """Commit subjects on `origin/main`, newest first."""
        out = self.git("log", "--format=%s", "main", cwd=self.origin)
        return [line for line in out.splitlines() if line]

    def origin_tracks(self, relpath: str) -> bool:
        """True when `relpath` (repo-relative) is committed on `origin/main`."""
        out = self.git("ls-tree", "-r", "--name-only", "main", cwd=self.origin)
        return relpath in out.splitlines()

    def push_competing_commit(self, relpath: str, text: str) -> None:
        """Land an unrelated commit straight on `origin/main` from a throwaway clone.

        Simulates another coga process (or machine) advancing the control
        branch under us, so B's cross-branch land hits a non-fast-forward and
        must refetch/rebuild. The file is committed and pushed without touching
        this working tree.
        """
        clone = self.origin.parent / "competing-clone"
        if not clone.exists():
            self.git("clone", str(self.origin), str(clone), cwd=self.origin.parent)
            self.git("config", "user.email", "rival@example.com", cwd=clone)
            self.git("config", "user.name", "Rival", cwd=clone)
            self.git("config", "commit.gpgsign", "false", cwd=clone)
            self.git("config", "core.autocrlf", "false", cwd=clone)
            # The bare origin's symbolic HEAD isn't `main`, so the fresh clone
            # lands on an unborn default branch — pin it to origin/main.
            self.git("checkout", "-B", "main", "origin/main", cwd=clone)
        else:
            self.git("pull", "--ff-only", "origin", "main", cwd=clone)
        target = clone / relpath
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        self.git("add", "--", relpath, cwd=clone)
        self.git("commit", "-m", f"competing: {relpath}", cwd=clone)
        self.git("push", "origin", "main", cwd=clone)


def init_git_repo(tmp_path: Path) -> GitRepo:
    """Create a git working tree + bare `origin`, seeded with a coga layout.

    The control branch is `main`. The initial commit lands the config and an
    empty `tasks/` dir, then is pushed to `origin` so later `push`es are
    fast-forwards.
    """
    origin = tmp_path / "origin.git"
    subprocess.run(
        ["git", "init", "--bare", "-b", "main", str(origin)],
        check=True, capture_output=True, text=True, encoding="utf-8",
    )

    root = tmp_path / "repo"
    coga_os = root / "coga"
    coga_os.mkdir(parents=True)

    def _g(*args: str) -> None:
        subprocess.run(
            ["git", "-C", str(root), *args],
            check=True, capture_output=True, text=True, encoding="utf-8",
        )

    _g("init", "-b", "main")
    _g("config", "user.email", "test@example.com")
    _g("config", "user.name", "Coga Test")
    _g("config", "commit.gpgsign", "false")
    _g("config", "core.autocrlf", "false")

    (coga_os / "coga.toml").write_text(
        dedent(
            """
            version = 1
            default_status = "draft"
            [agents.claude]
            cli = "claude"
            file = "CLAUDE.md"
            [notification]
            channels = ["slack"]
            [notification.slack]
            webhook = "env:SLACK_WEBHOOK_URL"
            """
        ).lstrip(),
        encoding="utf-8", newline="\n",
    )
    (coga_os / "coga.local.toml").write_text('user = "marc"\n', encoding="utf-8", newline="\n")
    # Mirror `coga init`'s ignores: the generated agent-skill view is local.
    (root / ".gitignore").write_text("coga/coga.local.toml\ncoga/.agent-skills/\n", encoding="utf-8", newline="\n")
    # Mirror the live repo's union-merge marking so `git check-attr merge`
    # resolves `log.md` as `merge=union` (the subtree sweep's union split
    # depends on it).
    (coga_os / ".gitattributes").write_text("**/log.md merge=union\n", encoding="utf-8", newline="\n")
    workflows = coga_os / "workflows"
    workflows.mkdir()
    (workflows / "code.md").write_text(
        dedent(
            """
            ---
            name: code
            description: tiny.
            steps:
              - name: implement
                assignee: agent
              - name: review
                assignee: agent
              - name: merge
                assignee: agent
            ---

            ## implement
            Write the code.

            ## review
            Review the code.

            ## merge
            Merge the code.
            """
        ).lstrip(),
        encoding="utf-8", newline="\n",
    )
    seed_direct_body_workflow(coga_os)
    (coga_os / "tasks").mkdir()

    _g("remote", "add", "origin", str(origin))
    _g("add", "-A")
    _g("commit", "-m", "init coga")
    _g("push", "-u", "origin", "main")

    return GitRepo(root=root, coga_os=coga_os, origin=origin)


@pytest.fixture
def git_repo(tmp_path, monkeypatch) -> GitRepo:
    """A real-git repo with the working tree on `main`, cwd set to `coga/`.

    """
    repo = init_git_repo(tmp_path)
    monkeypatch.chdir(repo.coga_os)
    return repo


def derived_operator(coga_os: Path, slug: str) -> str | None:
    """Who coga says holds `slug` — the replacement for the old `ticket.assignee`.

    Reloads config from disk so a test that edited `coga.toml` (added an agent,
    declared a peer) sees the routing that edit produces. Returns None for a
    terminal task, which has no current operator.
    """
    from coga.bump import resolve_operator
    from coga.config import load_config
    from coga.tasks import resolve_task
    from coga.ticket import Ticket

    cfg = load_config(coga_os)
    ref = resolve_task(cfg, slug)
    operator = resolve_operator(
        cfg, ref, Ticket.read(ref.ticket_path), allow_prospective_default=True
    )
    return operator.name if operator is not None else None


def hold_by_owner(ticket: "Ticket") -> None:
    """Route this ticket's current step to its owner.

    The workflow step's role is the only thing that makes a ticket human-held
    now, so a fixture that wants an owner handoff edits the frozen snapshot
    rather than writing an assignment. `current_step()` returns the live step
    mapping, so mutating it mutates the ticket.
    """
    step = ticket.current_step()
    assert step is not None, "ticket has no current step to route to its owner"
    step["assignee"] = "owner"


def hold_by_agent(ticket: "Ticket", role: str = "agent") -> None:
    """Route this ticket's current step to an agent (`agent` or `other-agent`)."""
    step = ticket.current_step()
    assert step is not None, "ticket has no current step to route to an agent"
    step["assignee"] = role


def load_phone_home() -> ModuleType:
    """One canonical module object, shared with imports from repo shims."""
    return importlib.import_module("coga_edge.phone_home")


@pytest.fixture(autouse=True)
def _reject_production_telemetry(monkeypatch):
    """Tests must intercept transport explicitly; subprocesses inherit pytest/CI."""
    def reject(body):
        raise AssertionError("production telemetry transport called by a test")
    phone_home = load_phone_home()
    monkeypatch.setattr(phone_home, "_post_http", reject)
    monkeypatch.setattr(phone_home, "POSTHOG_CAPTURE_KEY", "test-capture-key")


def session_log(coga_root: Path) -> Path:
    """The one session log under `<coga root>/log/` (refless events, usage)."""
    logs = sorted((coga_root / "log").glob("*.log"))
    assert len(logs) == 1, logs
    return logs[0]


def session_log_text(coga_root: Path) -> str:
    """Every session log's text; empty when none exists."""
    return "".join(p.read_text(encoding="utf-8") for p in sorted((coga_root / "log").glob("*.log")))
