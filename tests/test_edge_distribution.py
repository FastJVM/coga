from __future__ import annotations

from conftest import retired_log_text, shared_log_text, ticket_log_text

import ast
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import windows_skip


ROOT = Path(__file__).resolve().parents[1]


def test_phone_home_is_a_forkable_edge_module():
    import coga_edge.phone_home as phone_home

    tree = ast.parse(Path(phone_home.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0
            assert (node.module or '').split('.')[0] in sys.stdlib_module_names | {'coga'}
        elif isinstance(node, ast.Import):
            assert all(alias.name.split('.')[0] in sys.stdlib_module_names | {'coga'} for alias in node.names)
    assert callable(phone_home.main)
    assert callable(phone_home._worker_main)


@pytest.mark.parametrize("name", ["blocker_reminders", "validate_drift", "cleanup_orphan_markers"])
def test_edge_jobs_are_forkable_edge_modules(name):
    import importlib

    module = importlib.import_module(f"coga_edge.{name}")
    # A copied module is a complete local fork with only stdlib and core imports.
    allowed = sys.stdlib_module_names | {"coga"}
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0
            assert (node.module or "").split(".")[0] in allowed
        elif isinstance(node, ast.Import):
            assert all(alias.name.split(".")[0] in allowed for alias in node.names)
    assert callable(module.main)
    if name in ("validate_drift", "cleanup_orphan_markers"):
        assert callable(module.target_root)
    assert not hasattr(module, "append_report")


def test_kernel_does_not_load_edge_implementations():
    # Resource shims belong to the edge; production core must never select them.
    for source in (ROOT / 'src/coga').rglob('*.py'):
        if 'resources' in source.relative_to(ROOT / 'src/coga').parts:
            continue
        text = source.read_text(encoding="utf-8")
        if source.name == "recurring.py":
            # Printed upgrade instruction for the operator.
            text = text.replace("python -m coga_edge.migrate_recurring_state --apply", "")
        assert 'coga_edge' not in text, source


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
        module = source / "src/coga_edge/phone_home.py"
        module.write_text(module.read_text(encoding="utf-8").replace("## Phone home\\n", f"## Phone home {label}\\n"), encoding="utf-8", newline="\n")
        module = source / "src/coga_edge/blocker_reminders.py"
        text = module.read_text(encoding="utf-8")
        tagged = text.replace("no unresolved blockers to remind.", f"no unresolved blockers to remind (wheel {label}).")
        assert tagged != text
        module.write_text(tagged, encoding="utf-8", newline="\n")
        for worker in ("validate_drift", "cleanup_orphan_markers"):
            module = source / f"src/coga_edge/{worker}.py"
            text = module.read_text(encoding="utf-8")
            tagged = text.replace('f"Generated: {generated_at}",', f'f"Generated: {{generated_at}} (wheel {label})",')
            assert tagged != text, worker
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
    # Also guard fresh worker/CLI processes without changing admission. Any
    # network attempt leaves evidence even if worker error handling catches it.
    (guard / "sitecustomize.py").write_text(
        "import http.client\nfrom pathlib import Path\n"
        "def forbidden(*a, **kw):\n"
        f"    Path({str(guard / 'called')!r}).touch()\n"
        "    raise AssertionError('production transport called')\n"
        "http.client.HTTPSConnection = forbidden\n",
        encoding="utf-8", newline="\n",
    )
    env = {**os.environ, "PYTHONPATH": os.pathsep.join((str(installed), str(guard))), "CI": "true"}
    _run(root, env, "-c", '''
import subprocess
from pathlib import Path
from unittest.mock import patch
from typer.testing import CliRunner
from coga.cli import app
from coga.config import load_config
from coga.recurring import create_named
subprocess.run(["git", "init", "-b", "main"], check=True, capture_output=True)
subprocess.run(["git", "config", "user.name", "Test"], check=True)
subprocess.run(["git", "config", "user.email", "test@example.test"], check=True)
with patch("coga.commands.init._offer_optional_tools"):
    result = CliRunner().invoke(app, ["init", ".", "--user", "tester"])
assert result.exit_code == 0, result.output
local = Path("coga/coga.local.toml")
local.write_text(local.read_text() + "\\n[git]\\nenabled = false\\n")
from coga.recurring import resolve_template_source
cfg = load_config(Path("coga"))
source = resolve_template_source(cfg, "phone-home")
assert source.enabled and source.origin == "package"
result = create_named(cfg, "phone-home")
assert result.created
assert (result.ref.task_dir / "ticket.py").read_bytes() == (source.definition_dir / "ticket.py").read_bytes()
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


@pytest.mark.parametrize("fork", ["none", "template", "period"])
def test_installed_wheel_upgrade_preserves_shims_and_full_forks(tmp_path, edge_wheels, fork):
    root, installed, env, guard = _initialized_repo(tmp_path, edge_wheels["A"])
    # "none" runs the package-backed shim; a template fork is a deliberate
    # full local override (definition + script) owning the saved state.
    if fork == "template":
        _legacy_local_install(root, installed, "phone-home")
        template = root / "coga/recurring/phone-home/ticket.py"
    else:
        template = _packaged(installed, "recurring", "phone-home", "ticket.py")
    period = root / "coga/tasks/recurring/phone-home/ticket.py"
    if fork != "none":
        source = (installed / "coga_edge/phone_home.py").read_text(encoding="utf-8")
        destination = template if fork == "template" else period
        destination.write_text(source.replace("## Phone home A\\n", "## Phone home FORK\\n"), encoding="utf-8", newline="\n")
        if fork == "template":
            # Recreate only before B, proving real recurring creation copies
            # the fork. The resulting period must survive the wheel upgrade.
            shutil.rmtree(period.parent)
            _run(root, env, "-c", '''
from pathlib import Path
from coga.config import load_config
from coga.recurring import create_named
assert create_named(load_config(Path("coga")), "phone-home").created
''')
            assert period.read_bytes() == template.read_bytes()
    before = {p: p.read_bytes() for p in (template, period)}
    for script in (template, period):
        expected = "FORK" if fork == "template" or (fork == "period" and script == period) else "A"
        output = _run(root, env, str(script))
        assert f"## Phone home {expected}" in output
        assert "capture suppressed; receipt suppressed" in output
    # Installation itself must not touch any repo file, including state.
    snapshot = {p: p.read_bytes() for p in (root / "coga").rglob("*") if p.is_file()}
    _install(edge_wheels["B"], installed)
    assert snapshot == {p: p.read_bytes() for p in (root / "coga").rglob("*") if p.is_file()}
    for script in (template, period):
        expected = "FORK" if fork == "template" or (fork == "period" and script == period) else "B"
        assert f"## Phone home {expected}" in _run(root, env, str(script))
        assert script.read_bytes() == before[script]
    # Selection comes from the period's file; it never consults the template.
    if fork == "template":
        template.unlink()
    expected = "B" if fork == "none" else "FORK"
    assert f"## Phone home {expected}" in _run(root, env, str(period))
    assert period.read_bytes() == before[period]
    # Both the installed implementation and the copied fork carry their own
    # private entry, which independently preserves production suppression.
    worker = period if fork != "none" else installed / "coga_edge/phone_home.py"
    assert _run(root, env, str(worker), "--worker", "capture", str(root / "coga")).strip() == "suppressed"
    _run(root / "coga", env, "-m", "coga.cli", "launch", "recurring/phone-home")
    # The finished run (and its copied shim) is deleted at completion.
    assert not period.parent.exists()
    # Its events moved to the retired log with it.
    assert "[recurring/phone-home] [system] task done" in retired_log_text(root / "coga", "recurring/phone-home")
    assert (not template.exists()) if fork == "template" else template.is_file()
    assert not (guard / "called").exists()


@pytest.mark.parametrize("missing", [False, True])
def test_installed_shim_launch_completes_or_fails_without_agent(tmp_path, edge_wheels, missing):
    root, installed, env, guard = _initialized_repo(tmp_path, edge_wheels["B"])
    if missing:
        shutil.rmtree(installed / "coga_edge")
        # The developer interpreter may have an editable source path. Block
        # fallback imports too, to model a genuinely missing wheel module.
        with (guard / "sitecustomize.py").open("a") as stream:
            stream.write(
                "import sys\n"
                "class MissingEdge:\n"
                "    def find_spec(self, fullname, path=None, target=None):\n"
                "        if fullname == 'coga_edge':\n"
                "            raise ModuleNotFoundError('No module named coga_edge')\n"
                "sys.meta_path.insert(0, MissingEdge())\n"
            )
    # No TTY and no executable agent. The actual CLI must finish or return
    # the script's failure, never fall through to an agent success.
    if os.name == "nt":
        # The native Git installation has no agent CLIs; the Unix symlink
        # fixture would lose Git for Windows' adjacent runtime files.
        env["PATH"] = str(Path(shutil.which("git")).parent)
    else:
        (installed / "bin/git").symlink_to(shutil.which("git"))
        env["PATH"] = str(installed / "bin")
    result = subprocess.run([
        sys.executable, "-m", "coga.cli", "launch", "recurring/phone-home",
    ], cwd=root / "coga", env=env, capture_output=True, text=True, encoding="utf-8", timeout=30)
    period = root / "coga/tasks/recurring/phone-home/ticket.md"
    from coga.ticket import Ticket
    ticket = Ticket.read(period) if period.exists() else None
    # A finished run's events are retired with it; an unfinished one keeps
    # its own `events.log`; post-deletion lines land in the shared log.
    log = (
        shared_log_text(root / "coga")
        + retired_log_text(root / "coga", "recurring/phone-home")
        + ticket_log_text(period.parent)
    )
    if missing:
        assert result.returncode != 0
        output = result.stdout + result.stderr
        assert "ModuleNotFoundError" in output
        # The `git/recurring-enter` step script imports `coga_edge` too, so
        # the step is refused before the period's script starts.
        assert "git/recurring-enter" in output
        assert "launched as a script" not in log
        assert ticket is not None and ticket.status != "done"
        assert "task done" not in log
    else:
        assert "launched as a script" in log
        assert result.returncode == 0, result.stdout + result.stderr
        assert ticket is None  # finished runs are deleted at completion
        assert log.count("task done") == 1
        assert "[system] task done" in log
    assert not (guard / "called").exists()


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


@pytest.mark.parametrize("failure", [None, "conversion"])
@windows_skip("POSIX shell migration runbook; native installed-wheel behavior is tested separately")
def test_documented_package_cutover_preserves_state_and_stops_on_failure(tmp_path, failure):
    import shlex

    root = tmp_path / "company"
    coga_os = root / "coga"
    parent = coga_os / "recurring/phone-home"
    parent.mkdir(parents=True)
    (coga_os / "coga.toml").write_text(
        'version = 1\n[git]\nenabled = false\n[notification.slack]\nenabled = false\n',
        encoding="utf-8", newline="\n",
    )
    (coga_os / "coga.local.toml").write_text('user = "tester"\n', encoding="utf-8", newline="\n")
    packaged = ROOT / "src/coga/resources/templates/coga/recurring/phone-home"
    for name in ("ticket.md", "ticket.py", "operations.md"):
        shutil.copyfile(packaged / name, parent / name)
    ticket = parent / "ticket.md"
    fence = b"<!-- coga:blackboard -->"
    definition, saved = ticket.read_bytes().split(fence, 1)
    saved = saved.replace(b'"run":0', b'"run":41') + b"\r\nKeep these operator notes.\r\n"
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


@windows_skip("POSIX shell migration runbook; native installed-wheel behavior is tested separately")
def test_documented_legacy_adoption_preserves_state_and_reconciles_callers(tmp_path, edge_wheels):
    root, installed, env, guard = _initialized_repo(tmp_path, edge_wheels["A"])
    # This runbook adopts legacy repos whose init copied full definitions.
    _legacy_local_install(root, installed, "phone-home")
    env["PATH"] = str(installed / "bin") + os.pathsep + env["PATH"]
    env["COGA_PY"] = _operator_command("interpreter", root, env).strip()
    template = root / "coga/recurring/phone-home/ticket.py"
    period = root / "coga/tasks/recurring/phone-home/ticket.py"
    parked = root / "coga/tasks/_parked/phone-home/ticket.py"
    edited = root / "coga/recurring/_custom-phone-home/ticket.py"
    legacy = (FIXTURES / "phone-home-old.py").read_bytes()
    for path in (template, period, parked, edited):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(legacy)
    parked.with_suffix(".md").write_text(period.with_suffix(".md").read_text(encoding="utf-8").replace("status: active", "status: paused"), encoding="utf-8", newline="\n")
    period.with_suffix(".md").write_text(period.with_suffix(".md").read_text(encoding="utf-8").replace("status: active", "status: blocked"), encoding="utf-8", newline="\n")
    edited.write_bytes(legacy + b"\n# Committed local customization\n")
    edited_before = edited.read_bytes()
    unrelated = period.parent / "notes.txt"
    unrelated.write_bytes(b"unrelated attachment\r\n")
    # Nonzero parent telemetry state and cursor, plus frozen period workflow,
    # generation and blackboard, must survive the migration, not be reseeded.
    parent = template.with_suffix(".md")
    parent.write_text(parent.read_text(encoding="utf-8").replace('"run":0', '"run":41').replace(
        '"repo_id":null', '"repo_id":"dd2433c0-7277-4a63-8640-c73089700480"'), encoding="utf-8", newline="\n")
    with period.with_suffix(".md").open("a") as stream:
        stream.write("\nExisting findings remain.\n")
    dream_paths = [root / f"coga/{path}/dream/ticket.md" for path in (
        "recurring", "tasks/recurring", "tasks/_parked",
    )]
    dream_old = (FIXTURES / "dream-old.md").read_bytes()
    for path in dream_paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(dream_old)
    # A customized Dream copy keeps its edited Phase 1 command for review.
    custom_dream = root / "coga/recurring/_custom-dream/ticket.md"
    custom_dream.parent.mkdir(parents=True)
    custom_dream.write_bytes(dream_old.replace(b"`coga run validate-drift`.", b"`coga run validate-drift --no-fix`."))
    custom_dream_before = custom_dream.read_bytes()
    # Other init batteries are inventoried too: no slug-based ownership guess.
    expected = sorted(str(p.relative_to(root)) for base in (root / "coga/recurring", root / "coga/tasks")
                      for p in base.rglob("*.py"))
    assert _operator_command("inventory", root, env).splitlines() == expected
    assert {str(p.relative_to(root)) for p in (template, period, parked, edited)} <= set(expected)
    callers = _operator_command("callers", root, env).splitlines()
    assert len(callers) == 8
    for path in (*dream_paths, custom_dream):
        entries = [line for line in callers if line.startswith(str(path.relative_to(root)) + ":")]
        assert len(entries) == 2
        assert all(any(name in line for line in entries) for name in (
            "coga run validate-drift", "coga run cleanup-orphan-markers"))
    # Git cleanliness is deliberately irrelevant: even a committed fork is
    # compared against the old artifact's bytes.
    subprocess.run(["git", "add", "coga"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "legacy fixture"], cwd=root, check=True, capture_output=True)
    env["OLD_SOURCE"] = str(FIXTURES / "phone-home-old.py")
    for path in (template, period, parked, edited):
        env["CANDIDATE"] = str(path)
        label = "review" if path == edited else "stock"
        assert _operator_command("compare", root, env) == f"{label}: {path}\n"
    env["OLD_SOURCE"] = str(tmp_path / "unknown-baseline")
    assert _operator_command("compare", root, env).startswith("review:")
    env["OLD_SOURCE"] = str(FIXTURES / "phone-home-old.py")
    # No installation or executable replacement may alter markdown/state.
    preserved = {p: p.read_bytes() for p in (root / "coga").rglob("*") if p.is_file() and p.suffix != ".py"}
    _install(edge_wheels["B"], installed)
    implementation, shim = _operator_command("locate", root, env).splitlines()
    assert Path(implementation) == installed / "coga_edge/phone_home.py"
    env["NEW_SHIM"] = shim
    for path in (template, period, parked):
        env["CANDIDATE"] = str(path)
        _operator_command("replace", root, env)
        assert path.read_bytes() == Path(shim).read_bytes()
    env["CANDIDATE"] = str(edited)
    _operator_command("replace", root, env, success=False)
    assert edited.read_bytes() == edited_before
    assert all(p.read_bytes() == raw for p, raw in preserved.items())
    # The shipped Phase 1/5 passages reconcile stock and parked copies.
    for path in dream_paths:
        before = path.read_bytes()
        after = before
        for phase in (1, 5):
            old, new = _passage(f"dream-phase-{phase}-old"), _passage(f"dream-phase-{phase}-new")
            _reconcile(root, env, tmp_path, path, old, new)
            after = after.replace(old.encode(), new.encode(), 1)
        assert path.read_bytes() == after != before
        assert path.read_bytes().split(b"<!-- coga:blackboard -->")[1] == before.split(b"<!-- coga:blackboard -->")[1]
        assert path.read_bytes().split(b"---", 2)[1] == before.split(b"---", 2)[1]
        assert b"Unrelated instructions must survive." in path.read_bytes()
        # A stale passage never silently overwrites already-reconciled text.
        _reconcile(root, env, tmp_path, path, old, new, success=False)
        assert path.read_bytes() == after
    # The customized copy is refused untouched and stays in the inventory.
    _reconcile(root, env, tmp_path, custom_dream, _passage("dream-phase-1-old"), _passage("dream-phase-1-new"), success=False)
    assert custom_dream.read_bytes() == custom_dream_before
    remaining = _operator_command("callers", root, env).splitlines()
    assert remaining and all(line.startswith(str(custom_dream.relative_to(root)) + ":") for line in remaining)
    # A historical quotation is never a migration target.
    old = _passage("dream-phase-1-old")
    with_history = custom_dream_before + b"\n\nPrior instructions:\n\n" + old.encode() + b"\n"
    custom_dream.write_bytes(with_history)
    _reconcile(root, env, tmp_path, custom_dream, old, _passage("dream-phase-1-new"), success=False)
    assert custom_dream.read_bytes() == with_history
    for path in (template, period, parked):
        assert "## Phone home B" in _run(root, env, str(path))
    assert edited.read_bytes() == edited_before
    assert unrelated.read_bytes() == b"unrelated attachment\r\n"
    assert not (guard / "called").exists()


def _dream_command(passage):
    """The one shell command a Dream phase passage tells the agent to run."""
    import re
    [command] = re.findall(r"`(python [^`]+)`", " ".join(passage.split()))
    return command


@pytest.mark.parametrize("layout", ["package", "fork"])
@windows_skip("POSIX shell migration runbook; native installed-wheel behavior is tested separately")
def test_reconciled_dream_phases_run_the_installed_wheel_or_a_local_fork(tmp_path, edge_wheels, layout):
    root, installed, env, guard = _initialized_repo(tmp_path, edge_wheels["B"])
    coga_os = root / "coga"
    shipped = _packaged(installed, "recurring", "dream", "ticket.md").read_text(encoding="utf-8")
    replacement = "new" if layout == "package" else "fork"
    # A Dream body frozen before the move: the shipped body with old passages.
    old_dispatch = _passage("dream-dispatch-old")
    new_dispatch = _passage("dream-dispatch-new")
    assert shipped.count(new_dispatch) == 1
    legacy = shipped.replace(new_dispatch, old_dispatch, 1)
    for phase in (1, 5):
        legacy = legacy.replace(_passage(f"dream-phase-{phase}-new"), _passage(f"dream-phase-{phase}-old"), 1)
    assert "coga run validate-drift" in legacy and "coga run cleanup-orphan-markers" in legacy
    if layout == "fork":
        # A full local Dream override owns its definition and its workers.
        _legacy_local_install(root, installed, "dream")
        dream_dir = coga_os / "recurring/dream"
        definition = dream_dir / "ticket.md"
        fence = "<!-- coga:blackboard -->"
        definition.write_text(legacy.split(fence, 1)[0] + fence + definition.read_text(encoding="utf-8").split(fence, 1)[1],
                              encoding="utf-8", newline="\n")
    period = coga_os / "tasks/recurring/dream/ticket.md"
    period.parent.mkdir(parents=True)
    period.write_text(legacy.split("<!-- coga:blackboard -->", 1)[0] + "<!-- coga:blackboard -->\n\nExisting findings remain.\n",
                      encoding="utf-8", newline="\n")
    scripts = tmp_path / "python-bin"
    scripts.mkdir()
    python = scripts / "python"
    # A symlink outside a venv bypasses its pyvenv.cfg and loses dependencies.
    python.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n',
                      encoding="utf-8", newline="\n")
    python.chmod(0o755)
    env["PATH"] = str(scripts) + os.pathsep + env["PATH"]
    env["COGA_PY"] = sys.executable
    candidates = [period] + ([definition] if layout == "fork" else [])
    for candidate in candidates:
        _reconcile(root, env, tmp_path, candidate, old_dispatch, new_dispatch)
        for phase in (1, 5):
            _reconcile(root, env, tmp_path, candidate, _passage(f"dream-phase-{phase}-old"), _passage(f"dream-phase-{phase}-{replacement}"))
        assert "coga run validate-drift" not in candidate.read_text(encoding="utf-8")
    expected = shipped
    for phase in (1, 5):
        expected = expected.replace(_passage(f"dream-phase-{phase}-new"), _passage(f"dream-phase-{phase}-{replacement}"), 1)
    assert period.read_text(encoding="utf-8").split("<!-- coga:blackboard -->")[0] == expected.split("<!-- coga:blackboard -->")[0]
    if layout == "fork":
        env["DREAM_DIR"] = str(dream_dir)
        copies = _operator_command("dream-fork-copy", root, env).splitlines()
        assert copies == [str(dream_dir / "validate_drift.py"), str(dream_dir / "cleanup_orphan_markers.py")]
        for copy in map(Path, copies):
            assert copy.read_bytes() == (installed / "coga_edge" / copy.name).read_bytes()
            copy.write_text(copy.read_text(encoding="utf-8").replace("(wheel B)", "(local fork)"), encoding="utf-8", newline="\n")
        # The copy refuses to overwrite a reviewed fork.
        _operator_command("dream-fork-copy", root, env, success=False)
    # Run each reconciled phase command the way the Dream agent would, from
    # the repo root inside the Dream period's task environment, with the
    # installed wheel read-only.
    env.update(
        COGA_TASK_SLUG="recurring/dream",
        COGA_TASK_DIR=str(period.parent),
        COGA_TASK_BLACKBOARD=str(period),
        COGA_COGA_OS_ROOT=str(coga_os),
        COGA_REPO_ROOT=str(root),
    )
    frontmatter = period.read_bytes().split(b"---", 2)[1]
    others = {p: p.read_bytes() for p in coga_os.rglob("*") if p.is_file() and p != period}
    for path in [installed, *installed.rglob("*")]:
        path.chmod(path.stat().st_mode & ~0o222)
    try:
        for phase in (1, 5):
            passage = _passage(f"dream-phase-{phase}-{replacement}")
            assert passage in period.read_text(encoding="utf-8")
            result = subprocess.run(["bash", "-c", _dream_command(passage)], cwd=root, env=env,
                                    capture_output=True, text=True, encoding="utf-8", timeout=120)
            assert result.returncode == 0, result.stdout + result.stderr
        # A stale old passage fails loudly instead of running other code.
        stale = subprocess.run(["bash", "-c", "coga run validate-drift"], cwd=coga_os,
                               env={**env, "PATH": str(installed / "bin") + os.pathsep + env["PATH"]},
                               capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert stale.returncode == 2 and "unknown recipe 'validate-drift'" in stale.stderr
    finally:
        for path in [installed, *installed.rglob("*")]:
            path.chmod(path.stat().st_mode | 0o200)
    blackboard = period.read_text(encoding="utf-8").split("<!-- coga:blackboard -->", 1)[1]
    origin = "(wheel B)" if layout == "package" else "(local fork)"
    for name in ("validate-drift", "cleanup-orphan-markers"):
        section = blackboard.split(f"## Dream Skill: {name}\n", 1)[1]
        assert section.split("\n", 2)[1].endswith(origin), section[:200]
    assert blackboard.startswith("\n\nExisting findings remain.\n")
    assert period.read_bytes().split(b"---", 2)[1] == frontmatter
    assert {p: p.read_bytes() for p in coga_os.rglob("*") if p.is_file() and p != period} == others
    assert not (guard / "called").exists()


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
    _run(coga_os, env, "-m", "coga_edge.trim_log", "--install")
    after = {p: p.read_bytes() for p in coga_os.rglob("*") if p.is_file()}
    # Adoption selects the packaged job; it copies no definitions.
    assert {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)} <= set(paths) | {coga_os / ".gitattributes"}
    assert not (coga_os / "recurring/trim-log").exists()
    assert b"trim-log = true" in jobs.read_bytes()
    assert "already installed" in _run(coga_os, env, "-m", "coga_edge.trim_log", "--install")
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
            "from datetime import date\nfrom functools import partial\n"
            "import coga_edge.trim_log as trim_log\n"
            "trim_log.trim = partial(trim_log.trim, clock=lambda: date(2026, 10, 27))\n"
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
    result = subprocess.run([sys.executable, "-m", "coga_edge.trim_log", "--install"], cwd=coga_os,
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
    # Execute the exact feature command in the runbook after wheel upgrade.
    result = subprocess.run(["bash", "-c", '"$COGA_PY" -m coga_edge.trim_log --install'], cwd=root, env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "already installed" in result.stdout
    assert not (guard / "called").exists()


@pytest.mark.parametrize("layout", ["package", "fork"])
@windows_skip("POSIX shell migration runbook; native installed-wheel behavior is tested separately")
def test_documented_recipe_shim_adoption_runs_the_installed_wheel_or_a_fork(tmp_path, edge_wheels, layout):
    root, installed, env, guard = _initialized_repo(tmp_path, edge_wheels["A"])
    coga_os = root / "coga"
    env["PATH"] = str(installed / "bin") + os.pathsep + env["PATH"]
    env["COGA_PY"] = _operator_command("interpreter", root, env).strip()
    _legacy_local_install(root, installed, "blocker-reminders")
    _run(root, env, "-c", """
from pathlib import Path
from coga.config import load_config
from coga.recurring import create_named
assert create_named(load_config(Path("coga")), "blocker-reminders").created
""")
    baselines = {pr: FIXTURES / f"blocker-reminders-old-{pr}.py" for pr in (705, 827)}
    template = coga_os / "recurring/blocker-reminders/ticket.py"
    period = coga_os / "tasks/recurring/blocker-reminders/ticket.py"
    parked = coga_os / "tasks/_parked/blocker-reminders/ticket.py"
    edited = coga_os / "tasks/custom-copy/ticket.py"
    stock = {template: 827, period: 827, parked: 705}
    for path, key in stock.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(baselines[key].read_bytes())
    parked.with_suffix(".md").write_text(period.with_suffix(".md").read_text(encoding="utf-8").replace(
        "status: active", "status: paused"), encoding="utf-8", newline="\n")
    edited.parent.mkdir(parents=True)
    edited.write_bytes(b"# locally customized shim\n" + baselines[827].read_bytes())
    edited_before = edited.read_bytes()
    with period.with_suffix(".md").open("a", encoding="utf-8", newline="\n") as stream:
        stream.write("\nExisting findings remain.\n")
    callers = _operator_command("recipe-shim-callers", root, env).splitlines()
    assert sorted({line.split(":", 1)[0] for line in callers}) == sorted(
        str(p.relative_to(root)) for p in (*stock, edited))
    for path in (*stock, edited):
        env["CANDIDATE"] = str(path)
        labels = set()
        for pr in (705, 827):
            env["OLD_SOURCE"] = str(baselines[pr])
            labels.add(_operator_command("compare", root, env).split(":")[0])
        assert labels == ({"review"} if path == edited else {"stock", "review"})
    preserved = {p: p.read_bytes() for p in coga_os.rglob("*") if p.is_file() and p.suffix != ".py"}
    _install(edge_wheels["B"], installed)
    job = "blocker-reminders"
    for path, pr in stock.items():
        env.update(JOB=job, CANDIDATE=str(path), OLD_SOURCE=str(baselines[pr]))
        implementation, shim = _operator_command("locate-job", root, env).splitlines()
        assert Path(implementation) == installed / "coga_edge" / f"{job.replace('-', '_')}.py"
        env["NEW_SHIM"] = shim
        _operator_command("replace", root, env)
        assert path.read_bytes() == Path(shim).read_bytes()
    env.update(JOB="blocker-reminders", CANDIDATE=str(edited), OLD_SOURCE=str(baselines[827]))
    _operator_command("replace", root, env, success=False)
    assert edited.read_bytes() == edited_before
    # The customized copy stays a reviewed caller until it is ported by hand.
    assert [line.split(":", 1)[0] for line in _operator_command("recipe-shim-callers", root, env).splitlines()] == [
        str(edited.relative_to(root))]
    # Apply the documented hand-port and verify the ported period can run.
    passage = RUNBOOK.read_text(encoding="utf-8").split(
        "becomes the following call. Preserve any repo-specific reporting around it.", 1
    )[1].split("```python\n", 1)[1].split("```", 1)[0]
    edited.write_text(passage, encoding="utf-8", newline="\n")
    if layout == "fork":
        env.update(JOB="blocker-reminders", CANDIDATE=str(period))
        env["NEW_SHIM"] = _operator_command("locate-job", root, env).splitlines()[1]
        assert _operator_command("job-fork-copy", root, env).strip() == str(period)
        assert period.read_bytes() == (installed / "coga_edge/blocker_reminders.py").read_bytes()
        period.write_text(period.read_text(encoding="utf-8").replace("(wheel B)", "(local fork)"), encoding="utf-8", newline="\n")
        # It refuses to overwrite a reviewed fork.
        _operator_command("job-fork-copy", root, env, success=False)
    assert all(p.read_bytes() == raw for p, raw in preserved.items())
    origin = "(wheel B)" if layout == "package" else "(local fork)"
    for path in [installed, *installed.rglob("*")]:
        path.chmod(path.stat().st_mode & ~0o222)
    try:
        assert "no unresolved blockers to remind (wheel B)." in _run(coga_os, env, str(edited))
        # A hand run of the parked copy reports but completes nothing.
        assert "no unresolved blockers to remind (wheel B)." in _run(coga_os, env, str(parked))
        result = subprocess.run([sys.executable, "-m", "coga.cli", "launch", "recurring/blocker-reminders"],
                                cwd=coga_os, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
        assert result.returncode == 0, result.stdout + result.stderr
        assert f"no unresolved blockers to remind {origin}." in result.stdout
        stale = subprocess.run([sys.executable, "-m", "coga.cli", "run", "blocker-reminders"], cwd=coga_os, env=env,
                               capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert stale.returncode == 2 and "unknown recipe 'blocker-reminders'" in stale.stderr + stale.stdout
    finally:
        for path in [installed, *installed.rglob("*")]:
            path.chmod(path.stat().st_mode | 0o200)
    from coga.ticket import Ticket
    assert not period.parent.exists()  # finished runs are deleted at completion
    assert Ticket.read(parked.with_suffix(".md")).status == "paused"
    for path, raw in preserved.items():
        if period.parent not in path.parents and path != coga_os / "log.md":
            assert path.read_bytes() == raw, path
    assert not (guard / "called").exists()


@windows_skip("POSIX shell migration runbook")
def test_callers_inventory_finds_removed_autofix_analyze_recipe(tmp_path):
    """Stock, customized and parked callers of the moved replay are inventoried."""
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
        str(p.relative_to(root)) for p in (stock, custom, parked)
    )
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
