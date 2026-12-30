"""Workflow-declared `enter` / `exit` step scripts: parsing, freezing, call points."""

from __future__ import annotations

import os
import signal
from pathlib import Path

import pytest
from conftest import windows_skip
from typer.testing import CliRunner

import coga.launch as launch_module
from coga.cli import app
from coga.config import build_launch_env, load_config
from coga.create import create_task
from coga.launch import AgentSessionResult, launch
from coga.repl_supervisor import ReplOutcome
from coga.step_scripts import EXIT_FAILURE_HEADING
from coga.taskfile import read_blackboard, replace_blackboard
from coga.tasks import read_ticket, resolve_task
from coga.workflow import Workflow, WorkflowError, WorkflowNotFoundError, step_script

WORKFLOW = """---
name: ss
description: Step-script test workflow.
enter: test/enter
exit: test/exit
steps:
  - name: prepare
    assignee: agent
    run: test/advance
  - name: implement
    assignee: agent
  - name: review
    assignee: owner
---

## implement
Implement it.

## review
Review it.
"""

_RECORDER = """\
import os, re, sys
from pathlib import Path
text = Path(os.environ["COGA_TASK_TICKET"]).read_text()
step = re.search(r"^step: (.*)$", text, re.M)
Path(os.environ["STEP_SCRIPT_LOG"]).open("a").write(
    "{kind} " + (step.group(1).strip("'\\"") if step else "-") + " "
    + ("supervised" if os.environ.get("COGA_SUPERVISED") else "plain") + "\\n"
)
sys.exit(int(os.environ.get("{kind}_EXIT_CODE", "0")))
"""

_ADVANCE = """\
import os, subprocess, sys
subprocess.run([sys.executable, "-m", "coga.cli", "bump", os.environ["COGA_TASK_SLUG"]], check=True)
"""


@pytest.fixture
def ss(git_repo, monkeypatch, tmp_path):
    repo = git_repo
    with (repo.coga_os / "coga.local.toml").open("a", encoding="utf-8") as stream:
        stream.write("\n[notification.slack]\nenabled = false\n")
    (repo.coga_os / "workflows" / "ss.md").write_text(WORKFLOW, encoding="utf-8")
    for kind in ("enter", "exit"):
        script = repo.coga_os / "workflows" / "_scripts" / "test" / kind
        script.mkdir(parents=True)
        (script / "run.py").write_text(_RECORDER.replace("{kind}", kind), encoding="utf-8")
    advance = repo.coga_os / "workflows" / "_scripts" / "test" / "advance"
    advance.mkdir(parents=True)
    (advance / "run.py").write_text(_ADVANCE, encoding="utf-8")
    cfg = load_config(repo.coga_os)
    created = create_task(
        cfg=cfg, title="Step scripts", workflow_name="ss", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name, status="active",
        description="Exercise the step scripts.",
    )
    ref = resolve_task(cfg, created["slug"])
    for key in [k for k in os.environ if k.startswith("COGA_") and k != "COGA_SYSTEM_TMPDIR"]:
        monkeypatch.delenv(key)
    log = tmp_path / "step-scripts.log"
    monkeypatch.setenv("STEP_SCRIPT_LOG", str(log))
    monkeypatch.setattr(launch_module, "interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr(launch_module.shutil, "which", lambda name, **kwargs: f"/usr/bin/{name}")
    monkeypatch.setattr(launch_module.usage_tracking, "capture_session", lambda **kwargs: None)
    return repo, ref, log


def _calls(log: Path) -> list[str]:
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


# --- workflow fields -----------------------------------------------------------


def test_enter_exit_parse_and_freeze_after_name(tmp_path):
    path = tmp_path / "w.md"
    path.write_text(WORKFLOW, encoding="utf-8")
    wf = Workflow.load(path)
    assert (wf.enter, wf.exit) == ("test/enter", "test/exit")
    frozen = wf.freeze()
    assert list(frozen) == ["name", "enter", "exit", "steps"]

    path.write_text(WORKFLOW.replace("enter: test/enter\n", ""), encoding="utf-8")
    frozen = Workflow.load(path).freeze()
    assert list(frozen) == ["name", "exit", "steps"]


@pytest.mark.parametrize("bad", ["enter: ''", "enter: [a]", "enter: 3"])
def test_malformed_step_script_ref_is_refused(tmp_path, bad):
    path = tmp_path / "w.md"
    path.write_text(WORKFLOW.replace("enter: test/enter", bad), encoding="utf-8")
    with pytest.raises(WorkflowError, match="`enter`"):
        Workflow.load(path)


@pytest.mark.parametrize("mode", ["ticket-branch", "trunk"])
def test_removed_git_field_is_refused_with_the_migration(tmp_path, mode):
    path = tmp_path / "w.md"
    path.write_text(WORKFLOW.replace("enter:", f"git: {mode}\nenter:"), encoding="utf-8")
    with pytest.raises(WorkflowError, match="names the migration"):
        Workflow.load(path)


def test_git_main_is_still_accepted_and_not_frozen(tmp_path):
    path = tmp_path / "w.md"
    path.write_text(WORKFLOW.replace("enter:", "git: main\nenter:"), encoding="utf-8")
    assert "git" not in Workflow.load(path).freeze()


def _leftover_git_mode(ref) -> None:  # type: ignore[no-untyped-def]
    ticket = read_ticket(ref)
    ticket.frontmatter["workflow"] = {"name": "ss", "git": "ticket-branch",
                                      "steps": ticket.workflow["steps"]}
    ticket.write(ref.ticket_path)


def test_leftover_frozen_git_mode_is_reported_and_refused(ss):
    from coga.validate import run as validate_run
    from packaged.megalaunch import _candidate_result

    repo, ref, log = ss
    _leftover_git_mode(ref)
    cfg = load_config(repo.coga_os)
    assert any(
        issue.kind == "bad-shape" and "workflow.git 'ticket-branch'" in issue.message
        and "names the migration" in issue.message
        for issue in validate_run(cfg).issues
    )
    with pytest.raises(launch_module.LaunchBail, match="names the migration"):
        launch(ref.id_slug)
    result = _candidate_result(cfg, ref, read_ticket(ref))
    assert result is not None and result.outcome == "skipped-unlaunchable"
    assert "names the migration" in result.detail
    assert _calls(log) == []


def test_step_script_reads_frozen_and_bare_refs(ss):
    repo, _, _ = ss
    cfg = load_config(repo.coga_os)
    assert step_script(None, cfg, "exit") is None
    assert step_script({"name": "x", "steps": []}, cfg, "exit") is None
    assert step_script({"name": "x", "exit": "a/b", "steps": []}, cfg, "exit") == "a/b"
    assert step_script("ss", cfg, "enter") == "test/enter"
    with pytest.raises(WorkflowError):
        step_script({"name": "x", "exit": 5, "steps": []}, cfg, "exit")
    with pytest.raises(WorkflowNotFoundError, match="did you mean: code/with-review"):
        step_script("code/with-reveiw", cfg, "enter")


def test_validate_reports_unresolvable_frozen_step_script(ss):
    from coga.validate import run as validate_run

    repo, ref, _ = ss
    ticket = read_ticket(ref)
    ticket.frontmatter["workflow"]["exit"] = "test/missing"
    ticket.write(ref.ticket_path)
    issues = [
        issue for issue in validate_run(load_config(repo.coga_os)).issues
        if issue.kind == "bad-shape" and "workflow.exit" in issue.message
    ]
    assert issues and issues[0].severity == "error"


# --- exit on step changes --------------------------------------------------------


def _set_in_progress(ref, step: str | None = None) -> None:
    ticket = read_ticket(ref)
    ticket.frontmatter["status"] = "active"
    if step is not None:
        ticket.frontmatter["step"] = step
    ticket.write(ref.ticket_path)


def test_bump_runs_exit_once_after_the_write(ss):
    _, ref, log = ss
    _set_in_progress(ref, "2 (implement)")
    result = CliRunner().invoke(app, ["bump", ref.id_slug])
    assert result.exit_code == 0, result.output
    # The script saw the new step: it runs after the local write.
    assert _calls(log) == ["exit 3 (review) plain"]


def test_final_bump_runs_exit_once(ss):
    _, ref, log = ss
    _set_in_progress(ref, "3 (review)")
    result = CliRunner().invoke(app, ["bump", ref.id_slug])
    assert result.exit_code == 0, result.output
    assert read_ticket(ref).status == "done"
    assert _calls(log) == ["exit - plain"]


@pytest.mark.parametrize("argv", [
    ["mark", "done", "{slug}"],
    ["mark", "canceled", "{slug}", "--message", "no longer needed"],
    ["block", "--task", "{slug}", "--reason", "Need an answer"],
])
def test_mark_and_block_run_exit(ss, argv):
    _, ref, log = ss
    _set_in_progress(ref)
    result = CliRunner().invoke(app, [a.replace("{slug}", ref.id_slug) for a in argv])
    assert result.exit_code == 0, result.output
    assert len(_calls(log)) == 1 and _calls(log)[0].startswith("exit ")


def test_failed_exit_keeps_the_write_and_fails_the_command(ss, monkeypatch):
    _, ref, log = ss
    _set_in_progress(ref, "2 (implement)")
    monkeypatch.setenv("exit_EXIT_CODE", "7")
    result = CliRunner().invoke(app, ["bump", ref.id_slug])
    assert result.exit_code == 7
    assert "exit script 'test/exit' failed (exit 7)" in result.output
    assert f"run `coga sync {ref.id_slug}`" in result.output
    assert read_ticket(ref).step == "3 (review)"


@pytest.mark.parametrize("executor", ["agent", "script"])
def test_exit_failure_blocks_relaunch_until_manual_recovery(ss, monkeypatch, executor):
    from packaged.megalaunch import run_megalaunch

    repo, ref, log = ss
    _set_in_progress(ref)
    if executor == "script":
        ticket = read_ticket(ref)
        ticket.workflow["steps"][1]["run"] = "test/advance"
        ticket.write(ref.ticket_path)
    monkeypatch.setenv("exit_EXIT_CODE", "7")
    runner = CliRunner()
    result = runner.invoke(app, ["bump", ref.id_slug])
    assert result.exit_code == 7
    cfg = load_config(repo.coga_os)
    heading = f"## {EXIT_FAILURE_HEADING}"
    before = ref.ticket_path.read_bytes()
    monkeypatch.setattr("packaged.megalaunch.interactive_stdio_has_tty", lambda: True)

    result = runner.invoke(app, ["launch", ref.id_slug])
    assert result.exit_code == 1, result.output
    assert heading in result.output
    assert f"run `coga sync {ref.id_slug}`" in result.output
    run = run_megalaunch(cfg, selection=[ref.id_slug])
    assert run.counts["failed"] == 0, run.results
    assert run.counts["skipped-exit-failure"] == 1, run.results
    assert not run.results[0].stops_run and not run.results[0].launched
    assert heading in run.results[0].detail
    assert ref.ticket_path.read_bytes() == before
    assert _calls(log) == ["exit 2 (implement) plain"]

    # Simulate the operator finishing the handoff and clearing the marker.
    monkeypatch.delenv("exit_EXIT_CODE")
    replace_blackboard(ref.ticket_path, read_blackboard(ref.ticket_path).split(heading)[0])

    def advance(cmd, env, **kwargs):  # type: ignore[no-untyped-def]
        bump = runner.invoke(app, ["bump", ref.id_slug], env=dict(env))
        assert bump.exit_code == 0, bump.output
        return ReplOutcome(0, "natural")

    monkeypatch.setattr(launch_module, "run_with_done_marker", advance)
    assert launch(ref.id_slug).exit_code == 0
    assert read_ticket(ref).step == "3 (review)"


def test_exit_relays_partial_lines_before_redacting_the_complete_url(ss, monkeypatch):
    from coga.step_scripts import exit_failure

    repo, ref, _ = ss
    # Let the child finish the line only once the first part reaches fd 2.
    seen = repo.root / "relayed"
    write = os.write

    def observe(fd: int, data: bytes) -> int:
        count = write(fd, data)
        if fd == 2 and b"https://user:" in bytes(data):
            seen.touch()
        return count

    monkeypatch.setattr(os, "write", observe)
    script = repo.coga_os / "workflows" / "_scripts" / "test" / "exit" / "run.py"
    script.write_text(
        "import sys, time\n"
        "from pathlib import Path\n"
        "sys.stderr.buffer.write(b'https://user:')\n"
        "sys.stderr.flush()\n"
        "for _ in range(500):\n"
        "    if Path('relayed').exists(): break\n"
        "    time.sleep(0.01)\n"
        "else: sys.exit(2)\n"
        "sys.stderr.buffer.write(b'password@example.com/repo')\n"
        "sys.exit(3)\n", encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["sync", ref.id_slug])
    assert result.exit_code == 3, result.output
    failure = exit_failure(load_config(repo.coga_os), ref)
    assert "https://[redacted]@example.com/repo" in failure
    assert "password" not in failure


def test_exit_failure_record_is_redacted_capped_and_cannot_split_the_section(ss, capfd):
    from coga.logfile import parse_events
    from coga.step_scripts import exit_failure

    repo, ref, _ = ss
    _set_in_progress(ref)
    script = repo.coga_os / "workflows" / "_scripts" / "test" / "exit" / "run.py"
    script.write_text(
        "import sys\n"
        "print('dropped ' + 'x' * 5000, file=sys.stderr)\n"
        "print('\\x1b[31mfatal: https://me:hunter2@example.com/r.git\\x1b[0m\\n\\n"
        "## Not a heading\\n\\nlast line', file=sys.stderr)\n"
        "sys.exit(3)\n", encoding="utf-8",
    )

    result = CliRunner().invoke(app, ["bump", ref.id_slug])

    assert result.exit_code == 3
    assert "last line" in capfd.readouterr().err  # still relayed to the terminal
    failure = exit_failure(load_config(repo.coga_os), ref)
    message = [e.message for e in parse_events((ref.path / "events.log").read_bytes())
               if (e.message or "").startswith("checkout-failure: ")][-1]
    for text in (failure, message):
        assert "failed (exit 3)" in text
        assert "fatal: https://[redacted]@example.com/r.git" in text
        assert "## Not a heading" in text and "last line" in text
        assert "hunter2" not in text and "dropped" not in text and "\x1b" not in text
        assert len(text) < 5000
    assert f"coga sync {ref.id_slug}" in failure


@pytest.mark.parametrize("command", ["bump", "done", "canceled", "block"])
def test_lifecycle_refuses_invalid_exit_scratch_before_writing(ss, command):
    repo, ref, _ = ss
    _set_in_progress(ref)
    work = repo.root.parent / "not-a-directory"
    work.touch()
    with (repo.coga_os / "coga.local.toml").open("a", encoding="utf-8") as local:
        local.write(f"\n[launch]\nwork_dir = '{work}'\n")
    audit = ref.path / "events.log"
    before = ref.ticket_path.read_bytes(), audit.read_bytes()
    args = {
        "bump": ["bump", ref.id_slug],
        "done": ["mark", "done", ref.id_slug],
        "canceled": ["mark", "canceled", ref.id_slug, "--message", "Stop"],
        "block": ["block", "--task", ref.id_slug, "--reason", "Need input"],
    }

    result = CliRunner().invoke(app, args[command])

    assert result.exit_code == 2, result.output
    assert "Launch work directory" in result.output
    assert (ref.ticket_path.read_bytes(), audit.read_bytes()) == before


def test_exit_records_scratch_failure_if_directory_disappears_after_transition(ss, monkeypatch):
    from coga import run_state

    _, ref, _ = ss
    _set_in_progress(ref)

    def fail(cfg, *, sweep=True):
        raise run_state.RunStateError("scratch disappeared")

    monkeypatch.setattr(run_state, "launch_tmp_scope", fail)
    result = CliRunner().invoke(app, ["bump", ref.id_slug])
    assert result.exit_code == 2, result.output
    assert read_ticket(ref).step == "2 (implement)"
    region = read_blackboard(ref.ticket_path)
    assert "## Step exit failure" in region and "scratch disappeared" in region


def test_exit_scrubs_credentials_inherited_from_an_existing_launch(ss, monkeypatch):
    repo, ref, log = ss
    cfg = load_config(repo.coga_os)
    monkeypatch.setenv("OP_SERVICE_ACCOUNT_TOKEN", "fake-auth")
    monkeypatch.setenv("PROBE_SOURCE", "fake-secret")
    inherited = build_launch_env(cfg, [{"PREVIOUS_BINDING": "env:PROBE_SOURCE"}])
    # A session can edit the ticket after Coga minted its environment.
    ticket = read_ticket(ref)
    ticket.frontmatter["secrets"] = [{"CURRENT_BINDING": "env:CURRENT_SOURCE"}]
    ticket.write(ref.ticket_path)
    _set_in_progress(ref, "2 (implement)")
    exit_script = repo.coga_os / "workflows" / "_scripts" / "test" / "exit" / "run.py"
    exit_script.write_text(
        "import os\n"
        "from pathlib import Path\n"
        "Path(os.environ['STEP_SCRIPT_LOG']).write_text(','.join(sorted("
        "key for key in os.environ if key in "
        "{'OP_SERVICE_ACCOUNT_TOKEN', 'CURRENT_BINDING', 'CURRENT_SOURCE', 'PREVIOUS_BINDING', "
        "'COGA_LAUNCH_SECRET_NAMES', 'NORMAL_ENV'})))\n",
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["bump", ref.id_slug], env={
        **inherited, "CURRENT_SOURCE": "fake-source", "CURRENT_BINDING": "fake-binding",
        "NORMAL_ENV": "retained", "OP_SERVICE_ACCOUNT_TOKEN": "fake-auth",
    })
    assert result.exit_code == 0, result.output
    assert log.read_text(encoding="utf-8") == "NORMAL_ENV"


# --- enter at step start -------------------------------------------------------


def test_launch_runs_enter_before_each_step_and_exit_on_each_bump(ss, monkeypatch):
    _, ref, log = ss
    seen_steps: list[str] = []

    def fake(cmd, env, **kwargs):  # type: ignore[no-untyped-def]
        seen_steps.append(read_ticket(ref).step)
        result = CliRunner().invoke(app, ["bump", ref.id_slug], env=dict(env))
        assert result.exit_code == 0, result.output
        return ReplOutcome(0, "natural")

    monkeypatch.setattr(launch_module, "run_with_done_marker", fake)
    assert launch(ref.id_slug).exit_code == 0
    assert seen_steps == ["2 (implement)"]
    assert _calls(log) == [
        "enter 1 (prepare) plain",   # before the script step
        "exit 2 (implement) plain",  # the script's bump
        "enter 2 (implement) plain",  # before the agent step
        "exit 3 (review) plain",     # the agent's supervised bump
    ]
    # The owner step is not started by launch, so no further enter.
    assert read_ticket(ref).step == "3 (review)"


def test_failed_enter_refuses_the_step(ss, monkeypatch):
    _, ref, log = ss
    monkeypatch.setenv("enter_EXIT_CODE", "5")
    from coga.launch import LaunchBail

    with pytest.raises(LaunchBail) as exc:
        launch(ref.id_slug)
    assert exc.value.code == 5
    # The reason rides on the bail so the recurring run record can show it.
    assert "enter script 'test/enter' failed (exit 5)" in exc.value.reason
    assert "the step did not run" in exc.value.reason
    assert _calls(log) == ["enter 1 (prepare) plain"]
    assert read_ticket(ref).step == "1 (prepare)"


def test_launch_enters_once_for_a_step_with_script_and_agent_phases(ss, monkeypatch):
    repo, ref, log = ss
    advance = repo.coga_os / "workflows" / "_scripts" / "test" / "advance" / "run.py"
    advance.write_text("pass\n", encoding="utf-8")

    def fake_run(cmd, env, **kwargs):
        result = CliRunner().invoke(app, ["bump", ref.id_slug], env=dict(env))
        assert result.exit_code == 0, result.output
        return ReplOutcome(0, "natural")

    monkeypatch.setattr(launch_module, "run_with_done_marker", fake_run)
    assert launch(ref.id_slug).exit_code == 0
    assert _calls(log) == [
        "enter 1 (prepare) plain", "exit 2 (implement) plain",
        "enter 2 (implement) plain", "exit 3 (review) plain",
    ]


def test_megalaunch_stops_when_scripted_bump_fails_exit_without_enter(ss, monkeypatch):
    from packaged.megalaunch import run_megalaunch

    repo, ref, log = ss
    ticket = read_ticket(ref)
    del ticket.workflow["enter"]
    ticket.write(ref.ticket_path)
    monkeypatch.setenv("exit_EXIT_CODE", "7")
    monkeypatch.setattr("packaged.megalaunch.interactive_stdio_has_tty", lambda: True)

    run = run_megalaunch(load_config(repo.coga_os), selection=[ref.id_slug])

    assert _calls(log) == ["exit 2 (implement) plain"]
    (row,) = run.results
    assert row.outcome == "failed" and row.launched and row.stops_run
    assert "exit script 'test/exit' failed (exit 7)" in row.detail
    assert f"coga sync {ref.id_slug}" in row.detail


@pytest.mark.parametrize("first_step", ["script", "agent"])
def test_megalaunch_preserves_launch_preparation_after_enter(ss, monkeypatch, first_step):
    from packaged.megalaunch import run_megalaunch

    repo, ref, log = ss
    if first_step == "agent":
        workflow = repo.coga_os / "workflows" / "ss.md"
        workflow.write_text(
            WORKFLOW.replace("    run: test/advance\n", "") + "\n## prepare\nPrepare it.\n",
            encoding="utf-8",
        )
    stub = read_ticket(ref)
    stub.frontmatter.update(workflow="ss")
    stub.frontmatter.pop("step")
    stub.write(ref.ticket_path)
    monkeypatch.setattr("packaged.megalaunch.interactive_stdio_has_tty", lambda: True)

    def fake_spawn(cfg, agent_ref, ticket, agent, *, env, **kwargs):
        assert ticket.step is not None
        assert read_ticket(ref).status == "active"
        result = CliRunner().invoke(app, ["bump", agent_ref.id_slug], env=dict(env))
        assert result.exit_code == 0, result.output
        return AgentSessionResult(0, "natural", done_signalled=True)

    monkeypatch.setattr("packaged.megalaunch.spawn_agent_session", fake_spawn)
    run = run_megalaunch(load_config(repo.coga_os), selection=[ref.id_slug])
    assert run.counts["completed"] == 1, run.results
    assert read_ticket(ref).step == "3 (review)"
    assert _calls(log) == [
        "enter - plain", "exit 2 (implement) plain",
        "enter 2 (implement) plain", "exit 3 (review) plain",
    ]


def _template(name: str, workflow: str):
    from coga.recurring import Template

    template = Template.__new__(Template)
    object.__setattr__(template, "name", name)
    object.__setattr__(template, "frontmatter", {"workflow": workflow})
    return template


def test_recurring_template_with_branch_step_scripts_is_refused(ss):
    from coga.recurring import RecurringError, assert_template_step_scripts

    repo, _, _ = ss
    (repo.coga_os / "workflows" / "branchy.md").write_text(
        "---\nname: branchy\ndescription: d\nenter: git/ticket-enter\n"
        "exit: git/ticket-exit\nsteps:\n  - name: s\n    assignee: agent\n---\n\n## s\nDo.\n",
        encoding="utf-8",
    )
    cfg = load_config(repo.coga_os)
    with pytest.raises(RecurringError, match="git/ticket-enter.*git/ticket-exit.*git/recurring-enter"):
        assert_template_step_scripts(cfg, _template("nightly", "branchy"))


def test_recurring_template_with_other_step_scripts_is_allowed(ss):
    from coga.recurring import assert_template_step_scripts

    repo, _, _ = ss
    cfg = load_config(repo.coga_os)
    assert_template_step_scripts(cfg, _template("nightly", "ss"))
    assert_template_step_scripts(cfg, _template("nightly", "recurring/body"))


def test_first_agent_step_preflights_branch_only_context_after_enter(ss, monkeypatch):
    repo, ref, log = ss
    ticket = read_ticket(ref)
    ticket.frontmatter["step"] = "2 (implement)"
    ticket.frontmatter["contexts"] = ["branch-only"]
    ticket.write(ref.ticket_path)
    enter = repo.coga_os / "workflows" / "_scripts" / "test" / "enter" / "run.py"
    enter.write_text(
        "import subprocess\n"
        "subprocess.run(['git', 'switch', 'ticket-branch'], check=True)\n"
        + _RECORDER.replace("{kind}", "enter"),
        encoding="utf-8",
    )
    repo.git("switch", "-c", "ticket-branch")
    topic = load_config(repo.coga_os).contexts_root / "branch-only" / "SKILL.md"
    topic.parent.mkdir(parents=True)
    topic.write_text("# Branch-only context\n\nAvailable after switching.\n", encoding="utf-8")
    repo.git("add", str(topic))
    repo.git("commit", "-m", "Add a branch-only context")
    repo.git("switch", "main")
    assert not topic.exists()

    def fake(cmd, env, **kwargs):  # type: ignore[no-untyped-def]
        assert any("Available after switching." in arg for arg in cmd)
        result = CliRunner().invoke(app, ["bump", ref.id_slug], env=dict(env))
        assert result.exit_code == 0, result.output
        return ReplOutcome(0, "natural")

    monkeypatch.setattr(launch_module, "run_with_done_marker", fake)
    assert launch(ref.id_slug).exit_code == 0
    assert _calls(log) == ["enter 2 (implement) plain", "exit 3 (review) plain"]


# --- coga sync -----------------------------------------------------------------


def test_sync_runs_exit_without_writing_lifecycle_state(ss):
    _, ref, log = ss
    _set_in_progress(ref, "2 (implement)")
    before = ref.ticket_path.read_bytes()
    result = CliRunner().invoke(app, ["sync", ref.id_slug])
    assert result.exit_code == 0, result.output
    assert "running exit script 'test/exit'" in result.output
    assert _calls(log) == ["exit 2 (implement) plain"]
    assert ref.ticket_path.read_bytes() == before


def test_sync_records_a_failure_and_clears_it_on_success(ss, monkeypatch):
    repo, ref, log = ss
    _set_in_progress(ref, "2 (implement)")
    heading = f"## {EXIT_FAILURE_HEADING}"
    monkeypatch.setenv("exit_EXIT_CODE", "7")
    runner = CliRunner()
    result = runner.invoke(app, ["sync", ref.id_slug])
    assert result.exit_code == 7
    assert "exit script 'test/exit' failed (exit 7)" in result.output
    assert "transition was written" not in result.output
    assert heading in read_blackboard(ref.ticket_path)
    assert read_ticket(ref).step == "2 (implement)"

    monkeypatch.delenv("exit_EXIT_CODE")
    result = runner.invoke(app, ["sync", ref.id_slug])
    assert result.exit_code == 0, result.output
    assert heading not in read_blackboard(ref.ticket_path)


_INTERRUPTED_EXIT = """\
import os, signal, time
from pathlib import Path
ticket = Path(os.environ["COGA_TASK_TICKET"])
saved = ticket.read_bytes()
ticket.unlink()
try:
    # A terminal delivers Ctrl-C to both processes.
    os.kill(os.getppid(), signal.SIGINT)
    os.kill(os.getpid(), signal.SIGINT)
    time.sleep(60)
finally:
    time.sleep(0.6)
    ticket.write_bytes(saved)
"""


@windows_skip("POSIX signals to the parent")
def test_ctrl_c_during_exit_lets_the_script_put_the_ticket_back(ss, monkeypatch):
    repo, ref, _ = ss
    _set_in_progress(ref, "2 (implement)")
    (repo.coga_os / "workflows" / "_scripts" / "test" / "exit" / "run.py").write_text(
        _INTERRUPTED_EXIT, encoding="utf-8")

    def agent(cmd, env, **kwargs):  # type: ignore[no-untyped-def]
        with ref.ticket_path.open("a", encoding="utf-8") as stream:
            stream.write("\nUNPUBLISHED NOTE\n")
        return ReplOutcome(0, "natural")

    monkeypatch.setattr(launch_module, "run_with_done_marker", agent)
    previous = {n: signal.getsignal(n) for n in (signal.SIGINT, signal.SIGTERM)}
    try:
        with pytest.raises(launch_module.LaunchBail) as bail:
            launch_module.launch(ref.id_slug)
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)

    assert bail.value.code == 130
    board = read_blackboard(ref.ticket_path)
    assert "UNPUBLISHED NOTE" in board
    assert f"## {EXIT_FAILURE_HEADING}" in board and "exit script interrupted" in board
    assert read_ticket(ref).step == "2 (implement)"


def test_sync_refuses_a_workflow_without_exit(ss):
    _, ref, log = ss
    ticket = read_ticket(ref)
    del ticket.workflow["exit"]
    ticket.write(ref.ticket_path)
    result = CliRunner().invoke(app, ["sync", ref.id_slug])
    assert result.exit_code == 2
    assert "workflow 'ss' declares no `exit` step script" in result.output
    assert _calls(log) == []


def test_sync_refuses_an_unknown_task(ss):
    result = CliRunner().invoke(app, ["sync", "no-such-ticket"])
    assert result.exit_code == 2
