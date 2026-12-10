"""The shipped recurring templates' `ticket.py` deterministic halves.

Each packaged recurring `ticket.py` is the job's full implementation. A period
copies the selected definition's `ticket.py` when it is created: the
installed packaged file for a package-backed job, the repo's own file for a
full local definition. Coga's own bundled scripts are covered from `tests/`,
never by collecting the live dogfooded `coga/` tree; end-to-end runs happen
against a copy of the seeded `tests/fixtures/seeded-repo/` fixture.
"""

from __future__ import annotations

import ast
import shutil
from pathlib import Path

import pytest
from conftest import retired_log_text
from typer.testing import CliRunner

import coga.recurring as recurring
from coga.cli import app
from coga.config import load_config
from coga.launch_script import SCRIPT_ENTRY_POINT
from coga.recurring import create_named, resolve_template_source
from coga.runner import RECIPES
from coga.taskfile import read_blackboard
from coga.tasks import read_ticket


REPO_ROOT = Path(__file__).resolve().parents[1]
SEEDED_REPO = REPO_ROOT / "tests" / "fixtures" / "seeded-repo"
PACKAGED = REPO_ROOT / "src" / "coga" / "resources" / "templates" / "coga"

# Packaged recurring jobs whose `ticket.py` is a full implementation:
# (template, worker function the scheduled `main` runs).
SCRIPTED_TEMPLATES = (
    ("autofix", "build"),
    ("blackboard-size", "run"),
    ("blocker-reminders", "run_blocker_reminders"),
    ("trim-log", "run_trim_log"),
)


def test_packaged_recurring_scripts_are_full_implementations() -> None:
    shipped = sorted(p.parent.name for p in (PACKAGED / "recurring").glob(f"*/{SCRIPT_ENTRY_POINT}"))
    assert shipped == sorted(t for t, _ in SCRIPTED_TEMPLATES)
    for template, worker in SCRIPTED_TEMPLATES:
        script = PACKAGED / "recurring" / template / SCRIPT_ENTRY_POINT
        source = script.read_text(encoding="utf-8")
        assert "coga_edge" not in source, template
        tree = ast.parse(source, filename=str(script))
        defined = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        assert {"main", worker} <= defined, template
        guards = [
            node for node in tree.body
            if isinstance(node, ast.If) and ast.unparse(node.test) == "__name__ == '__main__'"
        ]
        assert len(guards) == 1, template
        assert template not in RECIPES
        ticket = (PACKAGED / "recurring" / template / "ticket.md").read_text(encoding="utf-8")
        assert "\nrecipe:" not in ticket, template


@pytest.fixture
def seeded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A throwaway copy of the seeded fixture repo (see `test_smoke`)."""
    dest = tmp_path / "example"
    shutil.copytree(
        SEEDED_REPO,
        dest,
        ignore=shutil.ignore_patterns(".claude", ".codex", ".git", ".venv*", "venv"),
        ignore_dangling_symlinks=True,
    )
    monkeypatch.chdir(dest / "coga")
    return dest / "coga"


def _select(seeded: Path, name: str) -> None:
    """Enable a package-backed job: a selection and no local definition."""
    jobs = seeded / "recurring" / "jobs.toml"
    jobs.parent.mkdir(parents=True, exist_ok=True)
    text = jobs.read_text(encoding="utf-8") if jobs.exists() else "[jobs]\n"
    jobs.write_text(text + f"{name} = true\n", encoding="utf-8", newline="\n")
    assert not (seeded / "recurring" / name / SCRIPT_ENTRY_POINT).exists()


def _fork(seeded: Path, name: str) -> Path:
    """A full local definition copied from the package, with its workflow."""
    shutil.copytree(PACKAGED / "recurring" / name, seeded / "recurring" / name)
    shutil.copytree(PACKAGED / "bootstrap" / "workflows" / name, seeded / "workflows" / name)
    return seeded / "recurring" / name / SCRIPT_ENTRY_POINT


def _replace_worker(script: Path, worker: str, body: str) -> None:
    """Rebind the job's worker in a copied script, before its `__main__` guard."""
    source = script.read_text(encoding="utf-8")
    guard = '\nif __name__ == "__main__":'
    assert source.count(guard) == 1
    patch = f"\ndef {worker}(cfg, argv):\n" + "".join(f"    {line}\n" for line in body.splitlines()) + "\n"
    script.write_text(source.replace(guard, patch + guard), encoding="utf-8", newline="\n")


def test_package_backed_period_copies_the_installed_script_and_closes_its_own_step(
    seeded: Path, capfd: pytest.CaptureFixture[str],
) -> None:
    """Selection only: the period's `ticket.py` is the installed packaged file.

    The run proves the chain: `_create_at_slug` copies `ticket.py`, `coga
    launch` classifies it, the job runs with no agent and no TTY (CliRunner
    supplies neither), and the script's own `coga bump` (`runner.run_entry`)
    finishes the one-step workflow.
    """
    _select(seeded, "blocker-reminders")
    cfg = load_config(seeded)
    assert resolve_template_source(cfg, "blocker-reminders").origin == "package"
    outcome = create_named(cfg, "blocker-reminders")
    ref = outcome.ref
    assert outcome.created is True
    script = ref.task_dir / SCRIPT_ENTRY_POINT
    assert script.read_bytes() == (PACKAGED / "recurring/blocker-reminders" / SCRIPT_ENTRY_POINT).read_bytes()
    # Only the reserved name travels; other template siblings stay put.
    assert sorted(path.name for path in ref.task_dir.iterdir()) == sorted(("events.log", "ticket.md", SCRIPT_ENTRY_POINT))

    result = CliRunner().invoke(app, ["launch", ref.id_slug])

    assert result.exit_code == 0, result.output
    # Finished: the exit script deletes the run (no Git here to publish to).
    assert not ref.path.exists()
    audit = retired_log_text(seeded, ref.id_slug)
    assert audit.count("[system] task done") == 1
    assert "[human:marc] task done" not in audit
    assert f"system finished *{ref.id_slug}*" in capfd.readouterr().err


def test_upgrade_reaches_the_next_period_and_a_live_period_keeps_its_copy(
    seeded: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A wheel upgrade changes what the next period copies, never a frozen one."""
    _select(seeded, "blocker-reminders")
    cfg = load_config(seeded)
    old = create_named(cfg, "blocker-reminders").ref
    frozen = (old.task_dir / SCRIPT_ENTRY_POINT).read_bytes()

    upgraded = tmp_path / "wheel-b" / "recurring"
    shutil.copytree(PACKAGED / "recurring", upgraded)
    new_script = upgraded / "blocker-reminders" / SCRIPT_ENTRY_POINT
    new_script.write_bytes(new_script.read_bytes() + b"\n# wheel B\n")
    monkeypatch.setattr(recurring, "packaged_recurring_dir", lambda: upgraded)

    assert (old.task_dir / SCRIPT_ENTRY_POINT).read_bytes() == frozen
    shutil.rmtree(old.task_dir)
    new = create_named(load_config(seeded), "blocker-reminders").ref
    assert (new.task_dir / SCRIPT_ENTRY_POINT).read_bytes() == new_script.read_bytes()


def test_full_local_fork_period_runs_the_fork(seeded: Path) -> None:
    script = _fork(seeded, "blocker-reminders")
    _replace_worker(script, "run_blocker_reminders",
                    f"from pathlib import Path\nPath({str(seeded / 'fork-ran')!r}).write_text('yes')\nreturn 0")
    cfg = load_config(seeded)
    assert resolve_template_source(cfg, "blocker-reminders").origin != "package"
    ref = create_named(cfg, "blocker-reminders").ref
    assert (ref.task_dir / SCRIPT_ENTRY_POINT).read_bytes() == script.read_bytes()

    result = CliRunner().invoke(app, ["launch", ref.id_slug])

    assert result.exit_code == 0, result.output
    assert (seeded / "fork-ran").read_text() == "yes"
    assert not ref.path.exists()


def test_script_beside_a_carrier_is_an_incomplete_fork(seeded: Path) -> None:
    from coga.recurring_state import render_carrier

    _select(seeded, "blocker-reminders")
    parent = seeded / "recurring" / "blocker-reminders"
    parent.mkdir(parents=True)
    (parent / "ticket.md").write_text(render_carrier("\n"), encoding="utf-8", newline="\n")
    (parent / SCRIPT_ENTRY_POINT).write_text("raise SystemExit(0)\n", encoding="utf-8")
    source = resolve_template_source(load_config(seeded), "blocker-reminders")
    assert source.error is not None and "incomplete fork" in source.error


def test_period_task_left_unfinished_when_its_script_fails(seeded: Path) -> None:
    """A non-zero deterministic phase halts the launch before any agent work."""
    _select(seeded, "blocker-reminders")
    ref = create_named(load_config(seeded), "blocker-reminders").ref
    (ref.task_dir / SCRIPT_ENTRY_POINT).write_text("raise SystemExit(17)\n", encoding="utf-8", newline="\n")

    result = CliRunner().invoke(app, ["launch", ref.id_slug])

    assert result.exit_code == 17, result.output
    # The launcher never advances the workflow on the script's behalf.
    assert read_ticket(ref).status == "active"


def test_failing_job_leaves_its_reason_on_the_period_blackboard(seeded: Path) -> None:
    """The shared failure surface, through the stock script.

    The launcher hands `ticket.py` the period task's `COGA_TASK_BLACKBOARD`;
    a job run through `runner.run_entry` (`run_reported`) that exits non-zero
    has its stderr appended there as `## Recipe Failure`, which is what the
    sweep's run record reads.
    """
    _select(seeded, "blocker-reminders")
    ref = create_named(load_config(seeded), "blocker-reminders").ref
    _replace_worker(ref.task_dir / SCRIPT_ENTRY_POINT, "run_blocker_reminders",
                    "import sys\nsys.stderr.write('[blockers] webhook refused the reminder\\n')\nreturn 2")

    result = CliRunner().invoke(app, ["launch", ref.id_slug])

    assert result.exit_code == 2, result.output
    assert read_ticket(ref).status == "active"
    blackboard = read_blackboard(ref.ticket_path)
    assert "## Recipe Failure" in blackboard
    assert "Recipe: `blocker-reminders`" in blackboard
    assert f"Task: `{ref.id_slug}`" in blackboard
    assert "[blockers] webhook refused the reminder" in blackboard
