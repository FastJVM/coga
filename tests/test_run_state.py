"""Launch scratch layout, cleanup, and temp routing."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from textwrap import dedent

import pytest

from conftest import windows_skip

from coga import oscompat, run_state
from coga.compose import write_prompt_file
from coga.config import load_config
from coga.tasks import TaskRef
from coga.validate import emit_report, run as validate_run, validate_task

_SRC = Path(__file__).resolve().parents[1] / "src"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


def _ticket(path: Path, status: str = "active") -> None:
    _write(
        path,
        f"""
        ---
        title: {path.stem}
        status: {status}
        owner: marc
        contexts: []
        ---

        ## Description

        Something to do.

        <!-- coga:blackboard -->
        """,
    )


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    coga_os = tmp_path / "repo" / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        [notification]
        channels = []
        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    monkeypatch.chdir(coga_os)
    return coga_os


def _ref(repo: Path, slug: str) -> TaskRef:
    directory, _, leaf = slug.rpartition("/")
    return TaskRef(leaf, repo / "tasks" / f"{slug}.md", directory or None, file_form=True)


def _age(path: Path, seconds: float) -> None:
    past = time.time() - seconds
    os.utime(path, (past, past))


# --- scope --------------------------------------------------------------------


def test_scope_redirects_temp_keeps_system_tmp_and_purges(repo: Path) -> None:
    cfg = load_config(repo)
    system = tempfile.gettempdir()
    digest = hashlib.sha256(str(repo.resolve()).encode()).hexdigest()[:8]
    with run_state.launch_tmp_scope(cfg) as scope:
        assert scope.path.parent == Path(system).resolve() / f"coga-repo-{digest}"
        assert (scope.path.parent / "checkout").read_text(encoding="utf-8") == f"{repo.resolve()}\n"
        if os.name == "posix":
            assert scope.path.parent.stat().st_mode & 0o777 == 0o700
        assert len(scope.path.name) == 8
        assert (scope.path.parent / f"{scope.path.name}.lock").is_file()
        for name in run_state.TMP_ENV_NAMES:
            assert scope.env_overrides[name] == str(scope.path)
        assert scope.env_overrides["COGA_SYSTEM_TMPDIR"] == system
        (scope.path / "junk").write_text("x")
    assert not scope.path.exists()
    assert {path.name for path in run_state.tmp_root(load_config(repo)).iterdir()} == {"checkout"}


def test_scope_preserves_an_inherited_system_tmpdir(
    repo: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "outer-system").mkdir()
    monkeypatch.setenv("COGA_SYSTEM_TMPDIR", str(tmp_path / "outer-system"))
    with run_state.launch_tmp_scope(load_config(repo)) as scope:
        assert scope.env_overrides["COGA_SYSTEM_TMPDIR"] == str(tmp_path / "outer-system")
        assert scope.path.parent.parent == (tmp_path / "outer-system").resolve()


@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_scope_purges_on_exception(repo: Path, error: type[BaseException]) -> None:
    with pytest.raises(error):
        with run_state.launch_tmp_scope(load_config(repo)) as scope:
            (scope.path / "f").write_text("x")
            raise error()
    assert {path.name for path in run_state.tmp_root(load_config(repo)).iterdir()} == {"checkout"}


def test_nested_scope_never_removes_the_parent(repo: Path, monkeypatch) -> None:
    cfg = load_config(repo)
    with run_state.launch_tmp_scope(cfg) as outer:
        (outer.path / "keep").write_text("x")
        for name, value in outer.env_overrides.items():
            monkeypatch.setenv(name, value)
        monkeypatch.setattr(tempfile, "tempdir", str(outer.path))
        with run_state.launch_tmp_scope(cfg) as inner:
            assert inner.path != outer.path
            assert inner.path.parent == outer.path.parent
            assert (outer.path / "keep").is_file()
        assert not inner.path.exists()
        assert (outer.path / "keep").is_file()


@windows_skip("Windows cannot unlink an open lock; nested-scope tests cover its lock lifetime.")
def test_launch_retries_if_sweep_retires_new_lock_before_acquisition(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_config(repo)
    tokens = iter(("aaaaaaaa", "bbbbbbbb"))
    monkeypatch.setattr(run_state.secrets, "token_hex", lambda _: next(tokens))
    real_lock = run_state.lock_fd

    def preempt(fd: int, *, blocking: bool) -> None:
        monkeypatch.setattr(run_state, "lock_fd", real_lock)
        assert [item.token for item in run_state.sweep_orphans(cfg).removed] == ["aaaaaaaa"]
        real_lock(fd, blocking=blocking)

    monkeypatch.setattr(run_state, "lock_fd", preempt)
    with run_state.launch_tmp_scope(cfg) as scope:
        assert scope.path.name == "bbbbbbbb"
        assert scope.path.with_suffix(".lock").is_file()
        assert not run_state.sweep_orphans(cfg).removed


def test_launch_keeps_directory_when_mkdir_fails(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_config(repo)
    path = run_state.tmp_root(cfg) / "aaaaaaaa"
    real_mkdir = Path.mkdir

    def already_created(directory: Path, *args, **kwargs) -> None:
        if directory == path:
            real_mkdir(path)
            (path / "keep").write_text("someone else's file")
        real_mkdir(directory, *args, **kwargs)

    monkeypatch.setattr(run_state.secrets, "token_hex", lambda _: "aaaaaaaa")
    monkeypatch.setattr(Path, "mkdir", already_created)
    with pytest.raises(run_state.RunStateError, match="Cannot create launch scratch"):
        with run_state.launch_tmp_scope(cfg):
            pytest.fail("launch should not have started")
    assert (path / "keep").is_file()
    assert not path.with_suffix(".lock").exists()


@pytest.mark.parametrize("limit, warns", [(8, True), (4096, False)])
def test_scope_warns_about_long_socket_paths(
    repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
    limit: int, warns: bool,
) -> None:
    monkeypatch.setattr(run_state, "SOCKET_WARN_BYTES", limit)
    with run_state.launch_tmp_scope(load_config(repo)) as scope:
        assert scope.path.is_dir()  # the long path is still used
    err = capsys.readouterr().err
    assert ("Unix socket paths" in err and str(scope.path) in err) is warns


def _read_only_tree(base: Path) -> Path:
    """A tree a tool left read-only, like a copytree of an installed package."""
    nested = base / "pkg" / "sub"
    nested.mkdir(parents=True)
    (nested / "file.py").write_text("x")
    (base / "pkg" / "top.txt").write_text("x")
    for path in (nested / "file.py", base / "pkg" / "top.txt", nested, base / "pkg"):
        path.chmod(0o444 if path.is_file() else 0o555)
    return base / "pkg"


def test_launch_purge_removes_read_only_trees(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with run_state.launch_tmp_scope(load_config(repo)) as scope:
        _read_only_tree(scope.path)
    assert "could not" not in capsys.readouterr().err
    assert not scope.path.exists()


def test_sweep_removes_read_only_orphans_without_touching_link_targets(
    repo: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "kept").write_text("x")
    outside.chmod(0o555)
    root = _area(load_config(repo))
    orphan = _orphan(root, "aaaaaaaa")
    pkg = _read_only_tree(orphan)
    pkg.chmod(0o755)
    (pkg / "link").symlink_to(outside, target_is_directory=True)
    pkg.chmod(0o555)
    try:
        result = run_state.sweep_orphans(load_config(repo))
        assert not result.failures
        assert [o.token for o in result.removed] == ["aaaaaaaa"]
        assert not orphan.exists()
        assert (outside / "kept").is_file()
        assert outside.stat().st_mode & 0o777 == 0o555
    finally:
        outside.chmod(0o755)


@windows_skip("POSIX read-only directories must prevent unlinking their contents")
@pytest.mark.skipif(os.name == "posix" and os.geteuid() == 0, reason="root can unlink")
def test_unremovable_orphan_warns_once_per_area(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _area(load_config(repo))
    pkg = _read_only_tree(_orphan(root, "aaaaaaaa"))
    _read_only_tree(_orphan(root, "bbbbbbbb"))
    monkeypatch.setattr(run_state, "_make_owner_writable", lambda _root: None)
    cfg = load_config(repo)
    try:
        result = run_state.sweep_orphans(cfg)
        assert len(result.failures) == 2
        for token, failure in zip(("aaaaaaaa", "bbbbbbbb"), sorted(result.failures)):
            assert failure.startswith(f"could not remove orphan tmp {root / token}: ")
            assert "more)" in failure and "\n" not in failure
        # The sweep retired both locks; past the grace period a launch retries.
        for token in ("aaaaaaaa", "bbbbbbbb"):
            _age(root / token, 3600)
        with run_state.launch_tmp_scope(cfg):
            pass
        assert capsys.readouterr().err.count("could not remove orphan tmp") == 2
        fixed = validate_run(cfg, fix=True)
        assert [issue.message for issue in fixed.issues if issue.kind == "orphan-tmp"] == (
            result.failures
        )
        assert not any(f.kind == "orphan-tmp" for f in fixed.fixes)
    finally:
        for token in ("aaaaaaaa", "bbbbbbbb"):
            for path in [root / token, *(root / token).rglob("*")]:
                path.chmod(0o755)
    assert pkg.exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX inode permissions")
def test_purge_keeps_modes_of_hard_linked_files_outside_the_area(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("x")
    outside.chmod(0o444)
    with run_state.launch_tmp_scope(load_config(repo)) as scope:
        pkg = _read_only_tree(scope.path)
        pkg.chmod(0o755)
        os.link(outside, pkg / "linked.txt")
        pkg.chmod(0o555)
    assert "could not" not in capsys.readouterr().err
    assert not scope.path.exists()
    assert outside.stat().st_mode & 0o777 == 0o444


def test_failed_purge_warns_and_leaves_the_rest_for_the_sweep(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(run_state, "_remove_tree", lambda path: [f"{path}/busy: in use"])
    with run_state.launch_tmp_scope(load_config(repo)) as scope:
        pass
    assert "could not fully remove launch tmp" in capsys.readouterr().err
    assert scope.path.is_dir()
    assert not (scope.path.parent / f"{scope.path.name}.lock").exists()


# --- sweep --------------------------------------------------------------------


def _area(cfg) -> Path:
    run_state.preflight_work_dir(cfg)
    return run_state.tmp_root(cfg)


def _orphan(root: Path, token: str, *, lock: bool = True, age: float = 0) -> Path:
    path = root / token
    path.mkdir(parents=True)
    (path / "left").write_text("orphan")
    if lock:
        (root / f"{token}.lock").write_text("")
    if age:
        _age(path, age)
    return path


def test_sweep_removes_unlocked_orphans_and_spares_live_and_young(repo: Path) -> None:
    cfg = load_config(repo)
    root = _area(load_config(repo))
    unlocked = _orphan(root, "aaaaaaaa")
    lockless_old = _orphan(root, "bbbbbbbb", lock=False, age=3600)
    lockless_young = _orphan(root, "cccccccc", lock=False)
    (root / "dddddddd.lock").write_text("")  # creation interrupted before mkdir
    (root / "not-a-token").mkdir()
    live = _orphan(root, "eeeeeeee")
    fd = os.open(root / "eeeeeeee.lock", os.O_RDWR)
    oscompat.lock_fd(fd, blocking=False)
    try:
        assert {o.token for o in run_state.find_orphans(cfg)} == {
            "aaaaaaaa", "bbbbbbbb", "dddddddd",
        }
        # Reporting removes and creates nothing.
        assert unlocked.is_dir() and (root / "dddddddd.lock").is_file()
        assert not (root / "bbbbbbbb.lock").exists()

        result = run_state.sweep_orphans(cfg)
    finally:
        os.close(fd)
    assert {o.token for o in result.removed} == {"aaaaaaaa", "bbbbbbbb", "dddddddd"}
    assert not result.failures
    assert not unlocked.exists() and not (root / "aaaaaaaa.lock").exists()
    assert not lockless_old.exists()
    assert not (root / "dddddddd.lock").exists()
    assert lockless_young.is_dir()
    assert live.is_dir() and (root / "eeeeeeee.lock").is_file()
    assert (root / "not-a-token").is_dir()


def test_launch_scope_sweeps_crashed_siblings(repo: Path) -> None:
    root = _area(load_config(repo))
    crashed = _orphan(root, "aaaaaaaa")
    with run_state.launch_tmp_scope(load_config(repo)):
        assert not crashed.exists()


def test_sweep_claims_old_lockless_directory_through_removal(
    repo: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_config(repo)
    orphan = _orphan(_area(cfg), "aaaaaaaa", lock=False, age=3600)
    real_remove = run_state._remove_tree

    def check_exclusive(path: Path) -> list[str]:
        assert path.with_suffix(".lock").is_file()
        assert not run_state.sweep_orphans(cfg).removed
        return real_remove(path)

    monkeypatch.setattr(run_state, "_remove_tree", check_exclusive)
    assert [item.path for item in run_state.sweep_orphans(cfg).removed] == [orphan]
    assert not orphan.exists()
    assert not orphan.with_suffix(".lock").exists()


def test_read_only_scope_never_sweeps(repo: Path) -> None:
    root = _area(load_config(repo))
    crashed = _orphan(root, "aaaaaaaa")
    with run_state.launch_tmp_scope(load_config(repo), sweep=False):
        pass
    assert crashed.is_dir()
    assert not (repo / ".coga" / "data").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX lock retirement order")
def test_sweeper_holding_a_retired_lock_inode_does_not_delete(repo: Path) -> None:
    root = _area(load_config(repo))
    _orphan(root, "aaaaaaaa")
    # A sweeper opened the old lock inode, then the owner retired it and a new
    # lock file appeared at the path: the stale handle must not count.
    stale = os.open(root / "aaaaaaaa.lock", os.O_RDWR)
    (root / "aaaaaaaa.lock").unlink()
    fresh = os.open(root / "aaaaaaaa.lock", os.O_RDWR | os.O_CREAT, 0o600)
    oscompat.lock_fd(fresh, blocking=False)
    try:
        os.close(stale)
        assert run_state.find_orphans(load_config(repo)) == []
    finally:
        os.close(fresh)


def test_configured_area_sanitizes_name_and_keeps_system_temp(
    repo: Path, tmp_path: Path,
) -> None:
    named_repo = tmp_path / "repo $ with spaces and a name that is too long" / "coga"
    _write(named_repo / "coga.toml", (repo / "coga.toml").read_text(encoding="utf-8"))
    repo = named_repo
    work = tmp_path / "scratch"
    work.mkdir()
    _write(repo / "coga.local.toml",
           f'user = "marc"\n[launch]\nwork_dir = {json.dumps(str(work))}\n')
    cfg = load_config(repo)
    digest = hashlib.sha256(str(repo.resolve()).encode()).hexdigest()[:8]
    with run_state.launch_tmp_scope(cfg) as scope:
        assert scope.path.parent == work.resolve() / f"coga-repo___with_spaces_and_a_name_th-{digest}"
        assert scope.env_overrides["COGA_SYSTEM_TMPDIR"] == tempfile.gettempdir()
    assert not scope.path.exists()


@pytest.mark.parametrize("form", ["missing", "file", "inside"])
def test_scope_refuses_invalid_work_dir(repo: Path, tmp_path: Path, form: str) -> None:
    work = repo / "scratch" if form == "inside" else tmp_path / "scratch"
    if form == "inside":
        work.mkdir()
    elif form == "file":
        work.touch()
    _write(repo / "coga.local.toml",
           f'user = "marc"\n[launch]\nwork_dir = {json.dumps(str(work))}\n')
    cfg = load_config(repo)
    with pytest.raises(run_state.RunStateError, match="Launch work directory"):
        with run_state.launch_tmp_scope(cfg):
            pytest.fail("invalid work directory was used")
    assert not run_state.tmp_root(cfg).exists()


def test_missing_area_is_inspected_without_creating_it(repo: Path) -> None:
    cfg = load_config(repo)
    assert run_state.find_orphans(cfg) == []
    assert not run_state.sweep_orphans(cfg).removed
    assert not run_state.tmp_root(cfg).exists()


@windows_skip("POSIX directory modes allow write and search without listing")
@pytest.mark.skipif(os.name == "posix" and os.geteuid() == 0, reason="root can list the directory")
def test_unreadable_area_refuses_launch_and_is_reported_by_validation(repo: Path) -> None:
    cfg = load_config(repo)
    root = _area(cfg)
    orphan = _orphan(root, "aaaaaaaa")
    root.chmod(0o300)
    try:
        with pytest.raises(run_state.RunStateError, match="Cannot prepare launch work directory"):
            run_state.preflight_work_dir(cfg)
        for fix in (False, True):
            report = validate_run(cfg, fix=fix)
            issue, = [issue for issue in report.issues if issue.kind == "launch-work-dir"]
            assert f"Cannot list launch work area {root}" in issue.message
            assert not report.fixes
        assert (orphan / "left").is_file()
    finally:
        root.chmod(0o700)


def test_linked_worktrees_have_separate_areas_and_sweeps(tmp_path: Path) -> None:
    primary = tmp_path / "primary"
    _write(primary / "coga" / "coga.toml", "version = 1\n[notification]\nchannels = []\n")
    _write(primary / "coga" / "coga.local.toml", 'user = "marc"\n')

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(primary), *args], check=True, capture_output=True)

    git("init", "-b", "main")
    git("add", "coga/coga.toml")
    git("-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-m", "seed")
    linked = tmp_path / "other" / primary.name
    linked.parent.mkdir()
    git("worktree", "add", str(linked), "-b", "side")
    cfg = load_config(primary / "coga")
    linked_cfg = load_config(linked / "coga", require_user=False)
    primary_orphan = _orphan(_area(cfg), "aaaaaaaa")
    linked_orphan = _orphan(_area(linked_cfg), "aaaaaaaa")
    assert primary_orphan.parent != linked_orphan.parent
    assert [item.path for item in run_state.sweep_orphans(cfg).removed] == [primary_orphan]
    assert linked_orphan.exists()
    marker = primary / "coga/.coga/data/tasks/example/step-exit-failed"
    _write(marker, "failure")
    assert run_state.legacy_exit_marker(linked_cfg, "example") == marker


@pytest.mark.parametrize("kind", ["mismatch", "area link", "record link", "unowned"])
def test_validate_fix_refuses_unverified_area(repo: Path, tmp_path: Path, kind: str) -> None:
    cfg = load_config(repo)
    root = run_state.tmp_root(cfg)
    if kind == "area link":
        other = tmp_path / "other-area"
        other.mkdir()
        root.symlink_to(other, target_is_directory=True)
    else:
        root.mkdir(mode=0o700)
    if kind == "mismatch":
        (root / "checkout").write_text(str(tmp_path / "other"))
    elif kind == "record link":
        record = tmp_path / "other-record"
        record.write_text(f"{repo.resolve()}\n", encoding="utf-8")
        (root / "checkout").symlink_to(record)
    orphan = _orphan(root, "aaaaaaaa")
    for fix in (False, True):
        report = validate_run(cfg, fix=fix)
        assert any(i.kind == "launch-work-dir" for i in report.issues)
        assert not any(f.kind == "orphan-tmp" for f in report.fixes)
        assert orphan.is_dir()
    with pytest.raises(run_state.RunStateError):
        run_state.preflight_work_dir(cfg)


def test_validate_reports_retired_areas_and_only_repairs_new_orphans(
    repo: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    cfg = load_config(repo)
    _ticket(repo / "tasks" / "live.md")
    marker = repo / ".coga/data/tasks/live/step-exit-failed"
    _write(marker, "failure")
    legacy_tmp = repo / ".coga/tmp"
    _orphan(legacy_tmp, "aaaaaaaa")
    orphan = _orphan(_area(cfg), "aaaaaaaa")

    emit_report(validate_run(cfg), json_output=True)
    payload = json.loads(capsys.readouterr().out)
    assert "state" not in payload
    legacy = [i for i in payload["issues"] if i["kind"] == "legacy-state"]
    assert len(legacy) == 2
    assert all(i["severity"] == "warn" for i in legacy)
    assert str(marker) in legacy[0]["message"] and "7 bytes" in legacy[0]["message"]
    assert str(legacy_tmp) in legacy[1]["message"] and "6 bytes" in legacy[1]["message"]
    assert any(i["kind"] == "orphan-tmp" for i in payload["issues"])

    scoped = validate_task(cfg, "live", fix=True)
    assert orphan.is_dir()
    assert not any(i.kind in {"orphan-tmp", "legacy-state"} for i in scoped.issues)

    fixed = validate_run(cfg, fix=True)
    assert not orphan.exists()
    assert any(f.kind == "orphan-tmp" for f in fixed.fixes)
    with run_state.launch_tmp_scope(cfg):
        assert marker.is_file() and (legacy_tmp / "aaaaaaaa").is_dir()


def test_validate_fix_removes_read_only_orphans(repo: Path) -> None:
    cfg = load_config(repo)
    orphan = _orphan(_area(cfg), "aaaaaaaa")
    _read_only_tree(orphan)
    fixed = validate_run(cfg, fix=True)
    assert not orphan.exists()
    assert [f.path for f in fixed.fixes if f.kind == "orphan-tmp"] == [str(orphan)]
    assert not any(i.kind == "orphan-tmp" for i in fixed.issues)


# --- Coga's own temp users ----------------------------------------------------


def test_coga_temp_users_resolve_to_system_tmpdir(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    managed = tmp_path / "managed"
    system = tmp_path / "system"
    managed.mkdir()
    system.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", None)
    monkeypatch.setenv("TMPDIR", str(managed))
    monkeypatch.setenv("COGA_SYSTEM_TMPDIR", str(system))
    assert oscompat.system_tmpdir() == str(system)
    assert oscompat.lock_dir("coga-test").parent == system
    ref = _ref(repo, "x")
    prompt = write_prompt_file("hi", ref)
    try:
        assert prompt.parent == system
    finally:
        prompt.unlink()

    monkeypatch.delenv("COGA_SYSTEM_TMPDIR")
    assert oscompat.system_tmpdir() == tempfile.gettempdir()


_ROUTED_TEMP_USERS = {
    "coga/repl_supervisor.py": 1,
    "coga/repl_supervisor_nt.py": 1,
    "coga/resources/templates/coga/bootstrap/skill-manage/skill_manager.py": 3,
    "coga/resources/templates/coga/bootstrap/skill-manage/skill_update_pr.py": 1,
    "coga/compose.py": 1,
}


@pytest.mark.parametrize("module", sorted(_ROUTED_TEMP_USERS))
def test_every_coga_temp_call_names_the_system_tmpdir(module: str) -> None:
    """Coga's own temp files must pass `dir=` from `system_tmpdir()`."""
    tree = ast.parse((_SRC / module).read_text(encoding="utf-8"))
    calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "tempfile"
        and node.func.attr in {"mkdtemp", "mkstemp", "TemporaryDirectory", "NamedTemporaryFile"}
    ]
    assert len(calls) == _ROUTED_TEMP_USERS[module]
    for call in calls:
        dirs = [k.value for k in call.keywords if k.arg == "dir"]
        assert dirs, f"{module}:{call.lineno} has no dir="
        assert "system_tmpdir" in ast.unparse(dirs[0]), f"{module}:{call.lineno}"


def test_windows_prompt_placeholder_uses_system_tmpdir() -> None:
    source = (_SRC / "coga" / "launch.py").read_text(encoding="utf-8")
    assert "placeholder = Path(oscompat.system_tmpdir())" in source
    assert "tempfile.gettempdir" not in source
