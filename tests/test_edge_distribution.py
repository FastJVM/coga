"""Packaged ticket and workflow-script code: placement guards, wheel upgrades, migration.

Code lives beside the ticket, recurring job or workflow step that runs it, under
`src/coga/resources/templates/coga/`, or in the microkernel. These tests guard
that boundary, exercise installed wheels, and execute the operator commands in
`coga/edge-code/edge-code-upgrades.md` against legacy copies.
"""

from __future__ import annotations

import ast
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import retired_log_text, windows_skip


ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "src/coga/resources/templates/coga"
GIT_LIB_MODULES = {"ticket_git", "git_workflow", "recurring_publication"}
# Packaged code that replaced `coga_edge`, plus every Git consumer of the
# shared Git script library.
MOVED = (
    "bootstrap/ticket/ticket.py",
    "bootstrap/workflows/_scripts/git/session-exit/session_publish.py",
    "bootstrap/megalaunch/ticket.py",
    "bootstrap/slack/ticket.py",
    "recurring/trim-log/ticket.py",
    "recurring/blocker-reminders/ticket.py",
    "recurring/blackboard-size/ticket.py",
    "recurring/dream/validate-drift/run.py",
    "recurring/dream/cleanup-orphan-markers/run.py",
    "bootstrap/migrate-in-progress/ticket.py",
    "bootstrap/migrate-removed-statuses/ticket.py",
    "bootstrap/migrate-recurring-state/ticket.py",
)
GIT_LIB_CONSUMERS = (
    "bootstrap/workflows/_scripts/git/ticket-enter/run.py",
    "bootstrap/workflows/_scripts/git/ticket-exit/run.py",
    "bootstrap/workflows/_scripts/git/recurring-enter/run.py",
    "bootstrap/workflows/_scripts/git/recurring-exit/run.py",
    "bootstrap/workflows/_scripts/git/recurring-publish/run.py",
    "bootstrap/workflows/_scripts/git/push-and-open-pr/run.py",
    "bootstrap/workflows/_scripts/git/open-branch/run.py",
    "bootstrap/workflows/_scripts/code/merge-pr/run.py",
    "bootstrap/migrate-step-scripts/ticket.py",
)
GIT_LIB = tuple(f"bootstrap/workflows/_scripts/git/_lib/{name}.py" for name in sorted(GIT_LIB_MODULES))
# Import names of the runtime dependencies in `pyproject.toml`.
RUNTIME_IMPORTS = {"typer", "rich", "yaml", "tomli_w", "tomlkit", "croniter", "requests"}


def _top_level_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path}: relative import"
            if node.module != "__future__":
                names.add((node.module or "").split(".")[0])
        elif isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
    return names


def test_coga_edge_is_gone():
    # Switching from an older branch can leave ignored bytecode here. Only
    # source files enter the package. The artifact check inspects the wheel.
    retired = ROOT / "src/coga_edge"
    assert not [path for path in retired.rglob("*")
                if path.is_file() and "__pycache__" not in path.relative_to(retired).parts]


@pytest.mark.parametrize("rel", MOVED + GIT_LIB_CONSUMERS + GIT_LIB)
def test_packaged_code_imports_only_stdlib_runtime_and_core(rel):
    path = TEMPLATES / rel
    allowed = set(sys.stdlib_module_names) | RUNTIME_IMPORTS | {"coga"}
    if rel in GIT_LIB_CONSUMERS or rel in GIT_LIB:
        allowed |= GIT_LIB_MODULES
    imports = _top_level_imports(path)
    assert imports <= allowed, (rel, imports - allowed)
    text = path.read_text(encoding="utf-8")
    assert "coga_edge" not in text, rel
    if rel in GIT_LIB_CONSUMERS and imports & GIT_LIB_MODULES:
        # The library is loaded only through the local-first resolver.
        assert 'sys.path.insert(0, str(script_library("git/_lib")))' in text, rel


def test_kernel_never_imports_or_path_loads_packaged_code():
    """Core may return packaged paths to subprocess them, never load them."""
    core = ROOT / "src/coga"
    for source in core.rglob("*.py"):
        if "resources" in source.relative_to(core).parts:
            continue
        text = source.read_text(encoding="utf-8")
        assert "coga_edge" not in text, source
        for loader in ("spec_from_file_location", "SourceFileLoader", "run_path", "exec_module"):
            assert loader not in text, (source, loader)
    # Importing every core module loads nothing from the template tree.
    probe = r"""
import pkgutil, importlib, sys
import coga
for info in pkgutil.walk_packages(coga.__path__, "coga."):
    if info.name.startswith("coga.resources") or info.name.endswith("_nt"):
        continue
    if info.name in {"coga._nt_session_wrapper", "coga.__main__"}:
        continue
    importlib.import_module(info.name)
bad = [m for m in list(sys.modules.values())
       if "resources/templates" in str(getattr(m, "__file__", "") or "").replace("\\", "/")]
assert not bad, bad
"""
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    result = subprocess.run([sys.executable, "-c", probe], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_git_lib_is_a_library_not_a_step_script():
    from coga.paths import resolve_script_library

    lib = resolve_script_library(None, "git/_lib")
    assert lib == TEMPLATES / "bootstrap/workflows/_scripts/git/_lib"
    assert {p.name for p in lib.glob("*.py")} == {f"{n}.py" for n in GIT_LIB_MODULES}
    assert not (lib / "run.py").exists() and not (lib / "README.md").exists()


def test_resolve_script_library_is_local_first_as_a_whole_directory(tmp_path, monkeypatch):
    from coga.paths import packaged_template_path, resolve_script_library, script_library

    packaged = packaged_template_path("bootstrap", "workflows", "_scripts", "git", "_lib")
    assert resolve_script_library(None, "git/_lib") == packaged
    assert resolve_script_library(tmp_path, "git/_lib") == packaged
    local = tmp_path / "workflows/_scripts/git/_lib"
    local.mkdir(parents=True)
    assert resolve_script_library(tmp_path, "git/_lib") == local
    # A local script directory replaces the packaged one as a whole.
    fork = tmp_path / "workflows/_scripts/git/ticket-exit"
    fork.mkdir()
    assert resolve_script_library(tmp_path, "git/ticket-exit") == fork
    local.rmdir()
    local.symlink_to(tmp_path / "missing", target_is_directory=True)
    with pytest.raises(FileNotFoundError):
        resolve_script_library(tmp_path, "git/_lib")
    with pytest.raises(FileNotFoundError):
        resolve_script_library(None, "git/no-such-script")
    for ref in ("../escape", "git//_lib", "git\\_lib"):
        with pytest.raises(ValueError):
            resolve_script_library(tmp_path, ref)
    monkeypatch.setenv("COGA_COGA_OS_ROOT", str(tmp_path))
    local.unlink()
    local.mkdir()
    assert script_library("git/_lib") == local


def _script_env(coga_os):
    env = {k: v for k, v in os.environ.items() if not k.startswith("COGA_")}
    env.update(PYTHONPATH=str(ROOT / "src"), COGA_COGA_OS_ROOT=str(coga_os))
    return env


def _sentinel_git_lib(lib):
    lib.mkdir(parents=True)
    for name in GIT_LIB_MODULES:
        (lib / f"{name}.py").write_text("raise SystemExit('local git lib loaded')\n", encoding="utf-8")


def test_local_git_lib_replaces_the_packaged_lib_for_packaged_scripts(tmp_path):
    coga_os = tmp_path / "coga"
    _sentinel_git_lib(coga_os / "workflows/_scripts/git/_lib")
    (coga_os / "coga.toml").write_text("version = 1\n", encoding="utf-8")
    env = _script_env(coga_os)
    for rel in GIT_LIB_CONSUMERS:
        result = subprocess.run([sys.executable, str(TEMPLATES / rel)], cwd=tmp_path,
                                env=env, capture_output=True, text=True, timeout=30)
        assert "local git lib loaded" in result.stderr, (rel, result.stderr)


@pytest.mark.parametrize("own_lib", [False, True])
def test_local_git_script_fork_loads_the_effective_git_lib(tmp_path, own_lib):
    """A forked step script loads a local `git/_lib` when one exists, else the packaged one."""
    coga_os = tmp_path / "coga"
    coga_os.mkdir()
    (coga_os / "coga.toml").write_text("version = 1\n", encoding="utf-8")
    fork = coga_os / "workflows/_scripts/git/ticket-exit"
    shutil.copytree(TEMPLATES / "bootstrap/workflows/_scripts/git/ticket-exit", fork,
                    ignore=shutil.ignore_patterns("__pycache__"))
    run = fork / "run.py"
    text = run.read_text(encoding="utf-8")
    marked = text.replace(
        "from __future__ import annotations\n",
        "from __future__ import annotations\nprint('local fork ran', flush=True)\n", 1,
    )
    assert marked != text
    run.write_text(marked, encoding="utf-8", newline="\n")
    if own_lib:
        _sentinel_git_lib(coga_os / "workflows/_scripts/git/_lib")
    result = subprocess.run([sys.executable, str(run)], cwd=tmp_path, env=_script_env(coga_os),
                            capture_output=True, text=True, timeout=30)
    assert "local fork ran" in result.stdout, result.stderr
    assert ("local git lib loaded" in result.stderr) is own_lib, result.stderr
    assert "ModuleNotFoundError" not in result.stderr and "ImportError" not in result.stderr


# Build two actual artifacts once. The report wording changes while metadata
# stays identical: a version-string assertion cannot accidentally prove this.
@pytest.fixture(scope="module")
def edge_wheels(tmp_path_factory):
    root = tmp_path_factory.mktemp("edge-wheels").resolve()
    wheels = {}
    for label in ("A", "B"):
        source = root / label
        source.mkdir()
        for name in ("pyproject.toml", "README.md"):
            shutil.copyfile(ROOT / name, source / name)
        shutil.copytree(ROOT / "src", source / "src", ignore=shutil.ignore_patterns(
            "__pycache__", ".venv", ".coga", ".agent-skills", ".claude", ".codex",
        ))
        templates = source / "src/coga/resources/templates/coga"
        module = templates / "recurring/blocker-reminders/ticket.py"
        text = module.read_text(encoding="utf-8")
        tagged = text.replace("no unresolved blockers to remind.", f"no unresolved blockers to remind (wheel {label}).")
        assert tagged != text
        module.write_text(tagged, encoding="utf-8", newline="\n")
        result = subprocess.run([
            sys.executable, "-m", "pip", "wheel", "--no-build-isolation", "--no-deps",
            str(source), "-w", str(source / "dist"),
        ], capture_output=True, text=True, encoding="utf-8")
        assert result.returncode == 0, result.stdout + result.stderr
        [wheels[label]] = (source / "dist").glob("*.whl")
    return wheels


def _install(wheel, installed):
    result = subprocess.run([
        sys.executable, "-m", "pip", "install", "--no-deps", "--upgrade",
        "--target", str(installed), str(wheel),
    ], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr


def _run(root, env, *args):
    # A native Windows launch with a real trim and Git publication takes over
    # 30 s on the reference box; the timeout only bounds a hang.
    result = subprocess.run([sys.executable, *args], cwd=root, env=env,
                            capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def _initialized_repo(tmp_path, wheel):
    installed = tmp_path / "installed"
    _install(wheel, installed)
    root = tmp_path / "company"
    root.mkdir()
    guard = tmp_path / "transport-guard"
    guard.mkdir()
    # Guard fresh CLI processes: any network attempt leaves evidence.
    (guard / "sitecustomize.py").write_text(
        "import http.client\nfrom pathlib import Path\n"
        "def forbidden(*a, **kw):\n"
        f"    Path({str(guard / 'called')!r}).touch()\n"
        "    raise AssertionError('production transport called')\n"
        "http.client.HTTPSConnection = forbidden\n",
        encoding="utf-8", newline="\n",
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("COGA_")}
    env.update(PYTHONPATH=os.pathsep.join((str(installed), str(guard))), CI="true")
    _run(root, env, "-c", '''
import subprocess
from pathlib import Path
from unittest.mock import patch
from typer.testing import CliRunner
from coga.cli import app
subprocess.run(["git", "init", "-b", "main"], check=True, capture_output=True)
subprocess.run(["git", "config", "user.name", "Test"], check=True)
subprocess.run(["git", "config", "user.email", "test@example.test"], check=True)
with patch("coga.commands.init._offer_optional_tools"):
    result = CliRunner().invoke(app, ["init", ".", "--user", "tester"])
assert result.exit_code == 0, result.output
local = Path("coga/coga.local.toml")
local.write_text(local.read_text() + "\\n[git]\\nenabled = false\\n")
''')
    return root, installed, env, guard


def _packaged(installed, *parts):
    return installed.joinpath("coga", "resources", "templates", "coga", *parts)


def _legacy_local_install(root, installed, name, *, workflow=None):
    """Model a pre-package-ownership repo: init copied a full definition.

    The repo's saved blackboard (a carrier, if one exists) is kept as the
    override's state, exactly as a full local override owns its state.
    """
    from coga.taskfile import BLACKBOARD_FENCE

    local = root / "coga/recurring" / name
    packaged = _packaged(installed, "recurring", name)
    state = (local / "ticket.md").read_text(encoding="utf-8") if (local / "ticket.md").is_file() else None
    local.mkdir(parents=True, exist_ok=True)
    for path in packaged.iterdir():
        if path.is_file():
            shutil.copyfile(path, local / path.name)
    if state is not None:
        definition = (local / "ticket.md").read_text(encoding="utf-8")
        above = definition.split(BLACKBOARD_FENCE, 1)[0]
        (local / "ticket.md").write_text(
            above + BLACKBOARD_FENCE + state.split(BLACKBOARD_FENCE, 1)[1],
            encoding="utf-8", newline="\n",
        )
    if workflow is not None:
        destination = root / "coga/workflows" / workflow
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_packaged(installed, "bootstrap", "workflows", workflow), destination)


FIXTURES = ROOT / "tests/fixtures/edge-migration"
RUNBOOK = ROOT / "src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/edge-code-upgrades.md"


def _passage(name):
    """An exact Dream instruction passage the runbook ships."""
    import re
    document = RUNBOOK.read_text(encoding="utf-8")
    match = re.search(rf"<!-- migration:{name} -->\n```text\n(.*?)\n```", document, re.S)
    assert match, name
    return match[1]


def _reconcile(root, env, tmp_path, candidate, old, new, *, success=True):
    """Apply the runbook's bounded passage edit with OLD/NEW passage files."""
    old_file = tmp_path / "old-passage.txt"
    new_file = tmp_path / "new-passage.txt"
    old_file.write_text(old, encoding="utf-8", newline="\n")
    new_file.write_text(new, encoding="utf-8", newline="\n")
    env.update(CANDIDATE=str(candidate), OLD_PASSAGE=str(old_file), NEW_PASSAGE=str(new_file))
    _operator_command("reconcile", root, env, success=success)


def _operator_command(name, root, env, *, success=True, runbook=RUNBOOK):
    import re
    document = runbook.read_text(encoding="utf-8")
    match = re.search(rf"<!-- migration:{name} -->\n```sh\n(.*?)\n```", document, re.S)
    assert match, name
    result = subprocess.run(["bash", "-c", match[1]], cwd=root, env=env,
                            capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert (result.returncode == 0) == success, result.stdout + result.stderr
    return result.stdout



def _period_report(root, env, name):
    """Launch a period headlessly and return its blackboard before deletion."""
    _run(root / "coga", env, "-m", "coga.cli", "launch", f"recurring/{name}")
    log = retired_log_text(root / "coga", f"recurring/{name}")
    assert f"[recurring/{name}] [system] task done" in log
    return log


def test_installed_upgrade_reaches_the_next_period_and_keeps_a_frozen_one(tmp_path, edge_wheels):
    root, installed, env, guard = _initialized_repo(tmp_path, edge_wheels["A"])
    coga_os = root / "coga"
    create = """
from coga.config import load_config
from coga.recurring import create_named
assert create_named(load_config(), "blocker-reminders").created
"""
    _run(coga_os, env, "-c", create)
    period = coga_os / "tasks/recurring/blocker-reminders/ticket.py"
    wheel_a = _packaged(installed, "recurring", "blocker-reminders", "ticket.py").read_bytes()
    assert period.read_bytes() == wheel_a and b"(wheel A)" in wheel_a
    _install(edge_wheels["B"], installed)
    # The live period keeps the copy it froze at creation.
    assert period.read_bytes() == wheel_a
    result = subprocess.run([sys.executable, "-m", "coga.cli", "launch", "recurring/blocker-reminders"],
                            cwd=coga_os, env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "(wheel A)" in result.stdout + result.stderr
    _run(coga_os, env, "-c", create)
    assert b"(wheel B)" in period.read_bytes()
    result = subprocess.run([sys.executable, "-m", "coga.cli", "launch", "recurring/blocker-reminders"],
                            cwd=coga_os, env=env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "(wheel B)" in result.stdout + result.stderr
    assert not (guard / "called").exists()


def _legacy_copies(root, installed):
    """Model a repo upgraded from a `coga_edge` wheel, with stock and edited copies."""
    coga_os = root / "coga"
    copies = {}
    # A full local recurring definition with the stock edge shim, and its period.
    _legacy_local_install(root, installed, "blocker-reminders", workflow="blocker-reminders/run.md")
    definition = coga_os / "recurring/blocker-reminders/ticket.py"
    shutil.copyfile(FIXTURES / "blocker-reminders-edge.py", definition)
    period = coga_os / "tasks/recurring/blocker-reminders"
    period.mkdir(parents=True)
    shutil.copyfile(definition, period / "ticket.py")
    copies["definition"] = (definition, "recurring/blocker-reminders/ticket.py", FIXTURES / "blocker-reminders-edge.py")
    copies["period"] = (period / "ticket.py", "recurring/blocker-reminders/ticket.py", FIXTURES / "blocker-reminders-edge.py")
    for generation in ("705", "827"):
        baseline = FIXTURES / f"blocker-reminders-old-{generation}.py"
        parked = coga_os / "tasks" / f"_legacy-{generation}" / "blocker-reminders" / "ticket.py"
        parked.parent.mkdir(parents=True)
        shutil.copyfile(baseline, parked)
        copies[generation] = (parked, "recurring/blocker-reminders/ticket.py", baseline)
    # An authoring override that changed only the interviewer.
    ticket_dir = coga_os / "bootstrap/ticket"
    ticket_dir.mkdir(parents=True)
    text = _packaged(installed, "bootstrap", "ticket", "ticket.md").read_text(encoding="utf-8")
    (ticket_dir / "ticket.md").write_text(text.replace("---\n", "---\nagent: codex\n", 1), encoding="utf-8", newline="\n")
    shutil.copyfile(FIXTURES / "ticket-edge.py", ticket_dir / "ticket.py")
    copies["authoring"] = (ticket_dir / "ticket.py", "bootstrap/ticket/ticket.py", FIXTURES / "ticket-edge.py")
    # A copied Git step script.
    hook = coga_os / "workflows/_scripts/git/ticket-exit"
    shutil.copytree(_packaged(installed, "bootstrap", "workflows", "_scripts", "git", "ticket-exit"), hook,
                    ignore=shutil.ignore_patterns("__pycache__"), copy_function=shutil.copyfile)
    shutil.copyfile(FIXTURES / "ticket-exit-edge.py", hook / "run.py")
    copies["hook"] = (hook / "run.py", "bootstrap/workflows/_scripts/git/ticket-exit/run.py", FIXTURES / "ticket-exit-edge.py")
    # An edited slack override must be refused and listed for porting.
    slack = coga_os / "bootstrap/slack"
    slack.mkdir(parents=True)
    shutil.copyfile(_packaged(installed, "bootstrap", "slack", "ticket.md"), slack / "ticket.md")
    (slack / "ticket.py").write_text(
        "# local edit\nimport sys\nfrom coga_edge.slack import main\n"
        "if __name__ == '__main__':\n    sys.exit(main(sys.argv[1:]))\n",
        encoding="utf-8", newline="\n",
    )
    copies["edited"] = (slack / "ticket.py", "bootstrap/slack/ticket.py", FIXTURES / "ticket-edge.py")
    return copies


@windows_skip("POSIX shell migration runbook; native installed-wheel behavior is tested separately")
def test_documented_dissolve_replaces_stock_shims_and_refuses_edited_copies(tmp_path, edge_wheels):
    root, installed, env, guard = _initialized_repo(tmp_path, edge_wheels["B"])
    coga_os = root / "coga"
    env["PATH"] = str(installed / "bin") + os.pathsep + env["PATH"]
    env["COGA_PY"] = sys.executable
    copies = _legacy_copies(root, installed)
    authoring_md = (coga_os / "bootstrap/ticket/ticket.md").read_bytes()
    before_state = {p: p.read_bytes() for p in coga_os.rglob("*.md") if p.is_file()}

    # Before reconciliation the copied hook cannot even import.
    hook = copies["hook"][0]
    stale = subprocess.run([sys.executable, str(hook)], cwd=root, env=env, capture_output=True, text=True)
    assert stale.returncode != 0
    assert stale.stderr.splitlines()[-1] in {
        "ModuleNotFoundError: No module named 'coga_edge'",
        "ModuleNotFoundError: No module named 'coga_edge.ticket_git'",
    }

    found = {Path(line) for line in _operator_command("dissolve-inventory", root, env).splitlines()}
    expected = {path.relative_to(coga_os) for path, _, _ in copies.values()}
    assert expected <= found

    for key, (candidate, rel, old_source) in copies.items():
        env.update(REL=rel)
        new_shim = _operator_command("dissolve-locate", root, env).strip()
        assert Path(new_shim) == _packaged(installed, *rel.split("/"))
        env.update(OLD_SOURCE=str(old_source), CANDIDATE=str(candidate), NEW_SHIM=new_shim)
        before = candidate.read_bytes()
        _operator_command("replace", root, env, success=key != "edited")
        if key == "edited":
            assert candidate.read_bytes() == before
        else:
            assert candidate.read_bytes() == Path(new_shim).read_bytes()

    remaining = {Path(line) for line in _operator_command("dissolve-inventory", root, env).splitlines()}
    assert remaining & expected == {copies["edited"][0].relative_to(coga_os)}
    # Only scripts changed: tickets, blackboards and the interviewer stay put.
    assert {p: p.read_bytes() for p in coga_os.rglob("*.md") if p.is_file()} == before_state
    assert (coga_os / "bootstrap/ticket/ticket.md").read_bytes() == authoring_md
    assert b"agent: codex" in authoring_md

    # The replaced copies run against the installed wheel.
    fresh = subprocess.run([sys.executable, str(hook)], cwd=root, env=env, capture_output=True, text=True)
    assert "coga_edge" not in fresh.stderr and "ModuleNotFoundError" not in fresh.stderr
    result = subprocess.run([sys.executable, "-m", "coga.cli", "ticket", "--help"], cwd=coga_os,
                            env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (guard / "called").exists()


@pytest.mark.parametrize("fixture,old_names", [
    ("dream-edge.md", ("dream-dispatch-new", "dream-phase-1-new", "dream-phase-5-new")),
    ("dream-old.md", ("dream-dispatch-old", "dream-phase-1-old", "dream-phase-5-old")),
])
@windows_skip("POSIX shell migration runbook; native installed-wheel behavior is tested separately")
def test_documented_dissolve_reconciles_dream_and_runs_installed_or_forked_workers(
    tmp_path, edge_wheels, fixture, old_names,
):
    root, installed, env, guard = _initialized_repo(tmp_path, edge_wheels["B"])
    coga_os = root / "coga"
    env["COGA_PY"] = sys.executable
    period = coga_os / "tasks/recurring/dream/ticket.md"
    period.parent.mkdir(parents=True)
    shutil.copyfile(FIXTURES / fixture, period)
    raw = period.read_bytes()
    new_names = ("dissolve-dream-dispatch", "dissolve-dream-phase-1", "dissolve-dream-phase-5")
    for old, new in zip(old_names, new_names):
        _reconcile(root, env, tmp_path, period, _passage(old), _passage(new))
    # A second application refuses: the old passage is gone.
    _reconcile(root, env, tmp_path, period, _passage(old_names[1]), _passage(new_names[1]), success=False)
    text = period.read_text(encoding="utf-8")
    assert "coga_edge" not in text and "coga run validate-drift" not in text
    assert "Known Skill Contract" not in text
    assert "Unrelated instructions must survive." in text
    fence = b"<!-- coga:blackboard -->"
    assert period.read_bytes().split(fence, 1)[1] == raw.split(fence, 1)[1]
    assert period.read_bytes().split(b"\n---\n", 1)[0] == raw.split(b"\n---\n", 1)[0]

    # The reconciled body names the installed Dream body's phase commands and
    # its definition-directory command.
    shipped = _packaged(installed, "recurring", "dream", "ticket.md").read_text(encoding="utf-8")
    for name in new_names[1:]:
        assert _passage(name) in shipped, name
    resolver = next(l for l in text.splitlines() if "resolve_template_source" in l).strip("`.")
    assert resolver in shipped.splitlines()
    python = shlex.quote(sys.executable)

    def resolved(worker):
        found = subprocess.run(["bash", "-c", resolver.replace("python", python, 1)], cwd=root,
                               env=env, capture_output=True, text=True, timeout=30)
        assert found.returncode == 0, found.stderr
        dream_dir = found.stdout.strip()
        line = next(l for l in text.splitlines() if l.startswith(f'`python "<dream-dir>/{worker}/run.py"`'))
        command = line.strip("`.").replace("python", python, 1).replace("<dream-dir>", dream_dir)
        env["COGA_COGA_OS_ROOT"] = str(coga_os)
        run = subprocess.run(["bash", "-c", command], cwd=root, env=env,
                             capture_output=True, text=True, timeout=30)
        assert run.returncode == 0, run.stderr
        assert f"## Dream Skill: {worker}" in run.stdout
        return Path(dream_dir) / worker / "run.py"

    for worker in ("validate-drift", "cleanup-orphan-markers"):
        assert resolved(worker) == _packaged(installed, "recurring", "dream", worker, "run.py")
    # A worker fork lives in a full local Dream definition, which the same
    # commands select; a state-only carrier's blackboard moves into it.
    local = coga_os / "recurring/dream"
    carrier = local / "ticket.md"
    saved = None
    if fixture == "dream-edge.md":
        from coga.recurring_state import render_carrier

        saved = b"\n\nKeep Dream's cursor.\n"
        local.mkdir(parents=True)
        carrier.write_bytes(render_carrier(saved.decode()).encode())
        assert resolved("validate-drift") == _packaged(installed, "recurring", "dream", "validate-drift", "run.py")
    _operator_command("dissolve-dream-fork-copy", root, env)
    for worker in ("validate-drift", "cleanup-orphan-markers"):
        assert (local / worker / "run.py").read_bytes() == _packaged(
            installed, "recurring", "dream", worker, "run.py").read_bytes()
    assert not list(local.rglob("__pycache__"))
    definition = carrier.read_bytes()
    assert definition.split(fence, 1)[0] == _packaged(
        installed, "recurring", "dream", "ticket.md").read_bytes().split(fence, 1)[0]
    if saved is not None:
        assert definition.split(fence, 1)[1] == saved
    for worker in ("validate-drift", "cleanup-orphan-markers"):
        assert resolved(worker) == local / worker / "run.py"
    _operator_command("dissolve-dream-fork-copy", root, env, success=False)
    assert carrier.read_bytes() == definition
    assert not (guard / "called").exists()


@pytest.mark.parametrize("failure", [None, "conversion"])
@windows_skip("POSIX shell migration runbook; native installed-wheel behavior is tested separately")
def test_documented_package_cutover_preserves_state_and_stops_on_failure(tmp_path, failure):
    import shlex

    root = tmp_path / "company"
    coga_os = root / "coga"
    parent = coga_os / "recurring/trim-log"
    parent.mkdir(parents=True)
    (coga_os / "coga.toml").write_text(
        'version = 1\n[git]\nenabled = false\n[notification.slack]\nenabled = false\n',
        encoding="utf-8", newline="\n",
    )
    (coga_os / "coga.local.toml").write_text('user = "tester"\n', encoding="utf-8", newline="\n")
    packaged = ROOT / "src/coga/resources/templates/coga/recurring/trim-log"
    for name in ("ticket.md", "ticket.py", "operations.md"):
        shutil.copyfile(packaged / name, parent / name)
    ticket = parent / "ticket.md"
    fence = b"<!-- coga:blackboard -->"
    definition, saved = ticket.read_bytes().split(fence, 1)
    saved = saved + b"\r\nKeep these operator notes.\r\n"
    ticket.write_bytes(definition + fence + saved)
    worklist = parent / "retires.md"
    worklist.write_bytes(b"Keep this worklist.\r\n")

    scripts = tmp_path / "bin"
    scripts.mkdir()
    (scripts / "python").write_text(
        f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n', encoding="utf-8", newline="\n",
    )
    (scripts / "coga").write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$MIGRATION_CALLS"\n'
        'if [ "$MIGRATION_FAILURE" = publication ] && [ "$*" = "run publish-state" ]; then\n'
        '  exit 23\nfi\nexit 0\n', encoding="utf-8", newline="\n",
    )
    for name in ("python", "coga"):
        (scripts / name).chmod(0o755)
    calls = tmp_path / "calls.txt"
    env = {
        **os.environ,
        "PATH": str(scripts) + os.pathsep + os.environ["PATH"],
        "PYTHONPATH": str(ROOT / "src"),
        "MIGRATION_CALLS": str(calls),
        "MIGRATION_FAILURE": failure or "",
    }
    if failure == "conversion":
        # Fail after writing the carrier and removing the first sibling.
        # The documented shell must not publish this partial local change.
        guard = tmp_path / "guard"
        guard.mkdir()
        (guard / "sitecustomize.py").write_text(
            "from pathlib import Path\noriginal_unlink = Path.unlink\n"
            "def fail_second_sibling(self, *args, **kwargs):\n"
            "    if self.name == 'operations.md':\n"
            "        raise PermissionError('injected sibling removal failure')\n"
            "    return original_unlink(self, *args, **kwargs)\n"
            "Path.unlink = fail_second_sibling\n", encoding="utf-8", newline="\n",
        )
        env["PYTHONPATH"] = str(guard) + os.pathsep + env["PYTHONPATH"]
    runbook = ROOT / "src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/package-definitions-migration.md"
    _operator_command("package-definitions", root, env, success=failure is None, runbook=runbook)
    assert ticket.read_bytes().split(fence, 1)[1] == saved
    assert worklist.read_bytes() == b"Keep this worklist.\r\n"
    assert not (parent / "ticket.py").exists()
    assert (parent / "operations.md").exists() == (failure == "conversion")
    expected = [] if failure == "conversion" else ["recurring list", "validate --json"]
    assert (calls.read_text().splitlines() if calls.exists() else []) == expected


@pytest.mark.parametrize("layout", ["user", "tool-link"])
@windows_skip("POSIX shell migration runbook; native installed-wheel behavior is tested separately")
def test_documented_interpreter_uses_console_script_shebang(tmp_path, layout):
    scripts = tmp_path / "bin"
    scripts.mkdir()
    # A separate venv proves that resolving the Python symlink would lose
    # the environment even though the base interpreter remains executable.
    venv = tmp_path / "tool"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    interpreter = venv / "bin/python"
    launcher = scripts / "coga" if layout == "user" else venv / "bin/coga"
    launcher.write_text(f"#!{interpreter}\nraise AssertionError('do not run coga')\n", encoding="utf-8", newline="\n")
    launcher.chmod(0o755)
    if layout == "tool-link":
        (scripts / "coga").symlink_to(launcher)
    assert not (scripts / "python").exists()
    env = {**os.environ, "PATH": str(scripts) + os.pathsep + os.environ["PATH"]}
    assert _operator_command("interpreter", tmp_path, env).strip() == str(interpreter)


@pytest.mark.parametrize("shebang", ["#!/bin/sh", "#!/usr/bin/env python3", "#!/missing/python3"])
@windows_skip("POSIX shell migration runbook; native installed-wheel behavior is tested separately")
def test_documented_interpreter_refuses_unknown_launcher(tmp_path, shebang):
    launcher = tmp_path / "coga"
    launcher.write_text(f"{shebang}\nexit 0\n", encoding="utf-8", newline="\n")
    launcher.chmod(0o755)
    env = {**os.environ, "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"]}
    _operator_command("interpreter", tmp_path, env, success=False)


@pytest.mark.parametrize("adopt", [False, True])
@pytest.mark.parametrize("retention_days", [0, 30])
def test_installed_trim_log_adoption_and_headless_period(tmp_path, edge_wheels, adopt, retention_days):
    root, installed, env, guard = _initialized_repo(tmp_path, edge_wheels["B"])
    coga_os = root / "coga"
    jobs = coga_os / "recurring/jobs.toml"
    paths = [jobs]
    if adopt:
        # A repo initialized before trim-log: no selection, stock union rule.
        jobs.write_bytes(jobs.read_bytes().replace(b"trim-log = true\n", b""))
        attrs = coga_os / ".gitattributes"
        attrs.write_bytes(attrs.read_bytes().replace(b"/log.md -merge", b"**/log.md merge=union"))
    if retention_days == 0:
        shared = coga_os / "coga.toml"
        shared.write_bytes(shared.read_bytes() + b"\n[log]\nretention_days = 0\n")
    env["TEST_RETENTION_DAYS"] = str(retention_days)
    before = {p: p.read_bytes() for p in coga_os.rglob("*") if p.is_file()}
    script = str(_packaged(installed, "recurring", "trim-log", "ticket.py"))
    _run(coga_os, env, script, "--install")
    after = {p: p.read_bytes() for p in coga_os.rglob("*") if p.is_file()}
    # Adoption selects the packaged job; it copies no definitions.
    assert {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)} <= set(paths) | {coga_os / ".gitattributes"}
    assert not (coga_os / "recurring/trim-log").exists()
    assert b"trim-log = true" in jobs.read_bytes()
    assert "already installed" in _run(coga_os, env, script, "--install")
    # Run real Git publication and the reserved script with no agent available.
    _run(coga_os, env, "-c", '''
from pathlib import Path
import os
import subprocess
from coga.config import load_config
from coga.recurring import create_named
local=Path("coga.local.toml")
local.write_text(local.read_text().replace("enabled = false", "enabled = true"))
log=Path("log.md")
log.write_bytes(b"2000-01-01 00:00 v1 [removed] [human:test] archived old event\\n")
subprocess.run(["git","add","--all"],check=True)
subprocess.run(["git","commit","-m","seed installed retention fixture"],check=True,capture_output=True)
cfg=load_config()
assert cfg.log_retention_days == int(os.environ["TEST_RETENTION_DAYS"])
assert create_named(cfg,"trim-log").created
''')
    if os.name == "nt":
        env["PATH"] = str(Path(shutil.which("git")).parent)
    else:
        (installed / "bin/git").symlink_to(shutil.which("git"))
        env["PATH"] = str(installed / "bin")
    # The real script/CLI still run; only the injected maintenance clock is
    # fixed so the installed-wheel assertion never depends on today's date.
    with (guard / "sitecustomize.py").open("a") as stream:
        stream.write(
            "from datetime import date\nimport datetime as _datetime\n"
            "class _Fixed(date):\n"
            "    @classmethod\n"
            "    def today(cls):\n"
            "        return cls(2026, 10, 27)\n"
            "_datetime.date = _Fixed\n"
        )
    _run(coga_os, env, "-m", "coga.cli", "launch", "recurring/trim-log")
    period = coga_os / "tasks/recurring/trim-log/ticket.md"
    assert not period.exists()  # finished runs are deleted at completion
    assert ("archived old event" in (coga_os / "log.md").read_text()) is (retention_days == 0)
    subjects = subprocess.run(["git", "log", "--format=%s"], cwd=root, capture_output=True, text=True,
                              encoding="utf-8", check=True).stdout
    assert "Log: recurring/trim-log — retained" not in subjects
    assert not (guard / "called").exists()


@pytest.mark.parametrize("obstacle", ["fork", "parked", "attribute"])
def test_installed_trim_adoption_preserves_custom_or_parked_files(tmp_path, edge_wheels, obstacle):
    root, installed, env, guard = _initialized_repo(tmp_path, edge_wheels["B"])
    coga_os = root / "coga"
    if obstacle == "fork":
        (coga_os / "recurring/trim-log").mkdir(parents=True)
        # A complete local fork: ticket.md plus its script. A lone ticket.py
        # is an incomplete override, refused with a different message.
        (coga_os / "recurring/trim-log/ticket.md").write_bytes(b"---\ntitle: local trim-log\n---\n")
        (coga_os / "recurring/trim-log/ticket.py").write_bytes(b"# local implementation\n")
    elif obstacle == "parked":
        _legacy_local_install(root, installed, "trim-log")
        (coga_os / "recurring/trim-log").rename(coga_os / "recurring/_trim-log")
    else:
        (coga_os / ".gitattributes").write_bytes(b"/log.md merge=custom\n")
    before = {p: p.read_bytes() for p in coga_os.rglob("*") if p.is_file()}
    script = str(_packaged(installed, "recurring", "trim-log", "ticket.py"))
    result = subprocess.run([sys.executable, script, "--install"], cwd=coga_os,
                            env=env, capture_output=True, text=True, timeout=30)
    if obstacle == "attribute":
        assert result.returncode == 0, result.stderr
        attrs = coga_os / ".gitattributes"
        assert attrs.read_bytes() == before[attrs]
    else:
        assert result.returncode == 2 and "review" in result.stderr
        assert before == {p: p.read_bytes() for p in coga_os.rglob("*") if p.is_file()}
    assert not (guard / "called").exists()


@windows_skip("POSIX documented interpreter/adoption shell; native installed-wheel adoption is tested separately")
def test_documented_trim_adoption_uses_resolved_interpreter(tmp_path, edge_wheels):
    root, installed, env, guard = _initialized_repo(tmp_path, edge_wheels["B"])
    env["PATH"] = str(installed / "bin") + os.pathsep + env["PATH"]
    env["COGA_PY"] = _operator_command("interpreter", root, env).strip()
    # Execute the exact adoption command from the trim-log operations guide.
    import re
    ops = _packaged(installed, "recurring", "trim-log", "operations.md").read_text(encoding="utf-8")
    command = re.search(r"```sh\n(.*?--install)\n```", ops, re.S)[1]
    result = subprocess.run(["bash", "-c", command], cwd=root / "coga", env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "already installed" in result.stdout
    assert not (guard / "called").exists()


@windows_skip("POSIX shell migration runbook")
def test_callers_inventory_finds_removed_autofix_analyze_recipe(tmp_path):
    """Stock, customized, parked and alias callers of the deleted replay are inventoried."""
    root = tmp_path / "company"
    stock = root / "coga/recurring/nightly/ticket.md"
    custom = root / "coga/recurring/_custom-nightly/ticket.py"
    parked = root / "coga/tasks/_parked/nightly/ticket.md"
    migrated = root / "coga/tasks/recurring/nightly/ticket.md"
    for path, text in (
        (stock, "Run `coga run autofix-analyze --dry-run` after the sweep.\n"),
        (custom, 'run_recipe(cfg, "autofix-analyze", ["--agent", "codex"])\n'),
        (parked, "Then `coga run autofix-analyze`.\n"),
        (migrated, "Then `coga autofix-analyze --dry-run`.\n"),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

    found = _operator_command("callers", root, dict(os.environ)).splitlines()

    assert sorted(line.split(":", 1)[0] for line in found) == sorted(
        str(p.relative_to(root)) for p in (stock, custom, parked, migrated)
    )
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
