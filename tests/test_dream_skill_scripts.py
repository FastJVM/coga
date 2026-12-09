from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest

from coga.config import load_config
from coga.create import create_task
from coga.taskfile import read_blackboard
from coga.tasks import list_tasks


TEMPLATES = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "coga"
    / "resources"
    / "templates"
    / "coga"
    / "bootstrap"
    / "skills"
    / "bootstrap"
    / "dream"
    / "tasks"
)


DREAM_TICKET = TEMPLATES.parents[4] / "recurring" / "dream" / "ticket.md"


def dream_worker_path(repo: Path, worker: str) -> Path:
    """Run the path lookup from Dream's command using the test interpreter."""
    prefix = '`python "$('
    suffix = ')"`.'
    (line,) = [line for line in DREAM_TICKET.read_text(encoding="utf-8").splitlines()
               if line.startswith(prefix) and f'bootstrap/dream/tasks/{worker}"' in line]
    assert line.endswith(suffix)
    python, flag, program = shlex.split(line[len(prefix):-len(suffix)])
    assert (python, flag) == ("python", "-c")
    output = subprocess.check_output([sys.executable, "-c", program], cwd=repo, text=True)
    return Path(output.strip())


def _source_pythonpath() -> str:
    src_path = str(Path(__file__).resolve().parents[1] / "src")
    existing_pythonpath = os.environ.get("PYTHONPATH")
    if not existing_pythonpath:
        return src_path
    return src_path + os.pathsep + existing_pythonpath


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("PYTHONPATH", _source_pythonpath())
    coga_os = tmp_path / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1
        default_status = "draft"

        [notification.slack]
        enabled = false

        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"

        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    (coga_os / "tasks").mkdir(parents=True)
    monkeypatch.chdir(coga_os)
    return coga_os


def _install_dream_skill(coga_os: Path, name: str) -> None:
    dst = coga_os / "skills" / "bootstrap" / "dream" / "tasks" / name
    shutil.copytree(TEMPLATES / name, dst)


def _write_workflow(coga_os: Path, name: str, skill: str) -> None:
    _write(
        coga_os / "workflows" / f"{name}.md",
        f"""
        ---
        name: {name}
        description: recipe contract.
        steps:
          - name: run
            skills:
              - {skill}
            assignee: agent
        ---
        """,
    )


def _run_worker_in_task(
    repo: Path,
    worker: str,
    monkeypatch: pytest.MonkeyPatch,
) -> subprocess.CompletedProcess[str]:
    """Run a Dream edge worker the way Dream's phase text does, from the task."""
    cfg = load_config(repo)
    ref = next(ref for ref in list_tasks(cfg) if ref.slug == worker)
    monkeypatch.setenv("COGA_TASK_SLUG", ref.id_slug)
    monkeypatch.setenv("COGA_TASK_DIR", str(ref.path.resolve()))
    monkeypatch.setenv("COGA_TASK_TICKET", str(ref.ticket_path.resolve()))
    monkeypatch.setenv("COGA_TASK_BLACKBOARD", str(ref.ticket_path.resolve()))
    monkeypatch.setenv("COGA_COGA_OS_ROOT", str(repo.resolve()))
    monkeypatch.setenv("COGA_REPO_ROOT", str(repo.parent.resolve()))
    return subprocess.run(
        [sys.executable, str(dream_worker_path(repo, worker))],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_validate_drift_runs_as_edge_worker(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_dream_skill(repo, "validate-drift")
    _write_workflow(repo, "validate-drift", "bootstrap/dream/tasks/validate-drift")
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="Validate Drift",
        workflow_name="validate-drift",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )

    result = _run_worker_in_task(repo, "validate-drift", monkeypatch)

    assert result.returncode == 0, result.stdout + result.stderr
    ref = list_tasks(cfg)[0]
    # The worker inherits the parent task's single-file blackboard path.
    blackboard = read_blackboard(ref.ticket_path)
    assert "## Dream Skill: validate-drift" in blackboard
    assert "Task: `validate-drift`" in blackboard


def test_cleanup_orphan_markers_runs_as_edge_worker_and_gates_delete(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_dream_skill(repo, "cleanup-orphan-markers")
    _write_workflow(
        repo,
        "cleanup-orphan-markers",
        "bootstrap/dream/tasks/cleanup-orphan-markers",
    )
    # A genuine cleanup-eligible orphan: a `status: done` ticket whose blackboard
    # region (below the `<!-- coga:blackboard -->` fence in ticket.md) carries a
    # `## Retro` marker recording a knowledge-PR processing pass (NOT
    # `no-new-durable-knowledge`). Single-file v2: the cleanup worker reads the
    # marker from the ticket.md blackboard region, not a sibling blackboard.md.
    _write(
        repo / "tasks" / "processed-ticket" / "ticket.md",
        """
        ---
        title: Processed Ticket
        status: done
        owner: marc
        ---

        ## Description

        Already processed.

        <!-- coga:blackboard -->

        Notes.

        ## Retro

        status: processed
        skill: retro/done-ticket
        result: knowledge-pr
        """,
    )

    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="Cleanup Orphan Markers",
        workflow_name="cleanup-orphan-markers",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )

    result = _run_worker_in_task(
        repo, "cleanup-orphan-markers", monkeypatch
    )

    assert result.returncode == 0, result.stdout + result.stderr
    refs = {ref.slug: ref for ref in list_tasks(cfg)}
    blackboard = read_blackboard(refs["cleanup-orphan-markers"].ticket_path)
    assert "## Dream Skill: cleanup-orphan-markers" in blackboard
    assert "Result: human-needed." in blackboard
    assert "Required delete skill is missing" not in blackboard
    assert "`processed-ticket`: processed marker present; deletion skipped." in blackboard
    assert (repo / "tasks" / "processed-ticket").is_dir()


def test_cleanup_orphan_markers_skips_no_new_knowledge_markers(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_dream_skill(repo, "cleanup-orphan-markers")
    _write_workflow(
        repo,
        "cleanup-orphan-markers",
        "bootstrap/dream/tasks/cleanup-orphan-markers",
    )
    _write(
        repo / "tasks" / "processed-ticket" / "ticket.md",
        """
        ---
        title: Processed Ticket
        status: done
        owner: marc
        ---

        ## Description

        Already processed.

        <!-- coga:blackboard -->

        Notes.

        ## Retro

        status: processed
        skill: retro/done-ticket
        result: no-new-durable-knowledge
        """,
    )

    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="Cleanup Orphan Markers",
        workflow_name="cleanup-orphan-markers",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )

    result = _run_worker_in_task(
        repo, "cleanup-orphan-markers", monkeypatch
    )

    assert result.returncode == 0, result.stdout + result.stderr
    refs = {ref.slug: ref for ref in list_tasks(cfg)}
    blackboard = read_blackboard(refs["cleanup-orphan-markers"].ticket_path)
    assert "## Dream Skill: cleanup-orphan-markers" in blackboard
    assert "Result: no-op." in blackboard
    assert "cleanup-eligible processed done tickets" in blackboard
    assert "Required delete skill is missing" not in blackboard
    assert "`processed-ticket`: processed marker present" not in blackboard
    assert (repo / "tasks" / "processed-ticket").is_dir()


def test_cleanup_orphan_markers_ignores_inline_retro_mentions(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A blackboard that only mentions the marker strings in prose — e.g. a
    ticket documenting the marker format — must not be detected as a candidate.
    `## Retro` counts only as a line-start heading."""
    _install_dream_skill(repo, "cleanup-orphan-markers")
    _write_workflow(
        repo,
        "cleanup-orphan-markers",
        "bootstrap/dream/tasks/cleanup-orphan-markers",
    )
    _write(
        repo / "tasks" / "documents-the-marker" / "ticket.md",
        """
        ---
        title: Documents The Marker
        status: done
        owner: marc
        ---

        ## Description

        Built the marker-detection skill.

        <!-- coga:blackboard -->

        Notes on the design.

        It scans exact `status: done` task directories for a `## Retro` block
        with `skill: retro/done-ticket` and `status: processed`; if candidates
        exist it gates deletion through the public delete skill.
        """,
    )

    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="Cleanup Orphan Markers",
        workflow_name="cleanup-orphan-markers",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )

    result = _run_worker_in_task(
        repo, "cleanup-orphan-markers", monkeypatch
    )

    assert result.returncode == 0, result.stdout + result.stderr
    refs = {ref.slug: ref for ref in list_tasks(cfg)}
    blackboard = read_blackboard(refs["cleanup-orphan-markers"].ticket_path)
    assert "## Dream Skill: cleanup-orphan-markers" in blackboard
    assert "Result: no-op." in blackboard
    assert "`documents-the-marker`" not in blackboard
    assert (repo / "tasks" / "documents-the-marker").is_dir()


@pytest.mark.parametrize("worker", ["validate-drift", "cleanup-orphan-markers"])
def test_dream_command_resolves_the_effective_worker_without_a_skill_view(
    repo: Path, monkeypatch: pytest.MonkeyPatch, worker: str,
) -> None:
    """Dream's command needs no `.agent-skills` link: it resolves local-first."""
    monkeypatch.setenv("COGA_COGA_OS_ROOT", str(repo.resolve()))
    assert not (repo / ".agent-skills").exists()
    assert dream_worker_path(repo, worker) == TEMPLATES / worker / "run.py"

    local = repo / "skills" / "bootstrap" / "dream" / "tasks" / worker
    local.mkdir(parents=True)
    (local / "SKILL.md").write_text("---\nname: x\ndescription: x\n---\n", encoding="utf-8")
    (local / "run.py").write_text("print('local worker ran')\n", encoding="utf-8")
    overridden = subprocess.run([sys.executable, str(dream_worker_path(repo, worker))], cwd=repo,
                                capture_output=True, text=True)
    assert overridden.returncode == 0, overridden.stderr
    assert overridden.stdout.strip() == "local worker ran"

    (local / "run.py").unlink()
    missing = subprocess.run([sys.executable, str(dream_worker_path(repo, worker))], cwd=repo,
                             capture_output=True, text=True)
    assert missing.returncode != 0
