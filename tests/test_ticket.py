from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from shutil import copyfile
from textwrap import dedent

import pytest
from typer.testing import CliRunner

from conftest import seed_direct_body_workflow, windows_skip, write_executable
from coga.blackboard import append_blocker
from packaged.authoring import app
from coga.config import load_config
from coga.create import create_task
from coga.logfile import task_log_lines
from coga.paths import packaged_template_path
from coga.ticket import Ticket


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


def _prompt_arg(cmd: list[str]) -> str:
    for arg in cmd:
        if isinstance(arg, str) and arg.startswith("# Coga task"):
            return arg
        if isinstance(arg, str) and arg.startswith("developer_instructions=# Coga task"):
            return arg.removeprefix("developer_instructions=")
    raise AssertionError(f"No Coga prompt in argv: {cmd!r}")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    coga_os = tmp_path / "coga"
    _write(
        coga_os / "coga.toml",
        """
        version = 1

        [notification.slack]
        webhook = "env:SLACK_WEBHOOK_URL"
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        mode = "local"

        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')
    _write(
        coga_os / "bootstrap" / "ticket" / "ticket.md",
        """
        ---
        title: Create a new ticket
        ---

        ## Description

        Persistent launch target.
        """,
    )
    _write(
        coga_os / "contexts" / "coga" / "tickets" / "authoring" / "interview" / "SKILL.md",
        """
        ---
        name: coga/tickets/authoring/interview
        description: Author a Coga task.
        ---

        Interview and fill the ticket.
        """,
    )
    copyfile(
        packaged_template_path("bootstrap", "ticket", "ticket.py"),
        coga_os / "bootstrap" / "ticket" / "ticket.py",
    )
    seed_direct_body_workflow(coga_os)
    monkeypatch.chdir(coga_os)
    return coga_os


def _allow_ticket_launch(
    monkeypatch: pytest.MonkeyPatch,
    prompts: list[str],
    *,
    on_run=None,  # type: ignore[no-untyped-def]
) -> None:
    class _Result:
        returncode = 0

    def fake_run(cmd, env=None, check=False, cwd=None):  # type: ignore[no-untyped-def]
        prompts.append(_prompt_arg(cmd))
        if on_run is not None:
            on_run()
        return _Result()

    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("packaged.authoring.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("coga.launch.subprocess.run", fake_run)


def test_ticket_title_creates_stub_and_launches_authoring(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prompts: list[str] = []
    ticket_path = repo / "tasks" / "investigate-retries" / "ticket.md"

    def author_workflow() -> None:
        # Simulate the authoring interview picking a workflow: guided
        # authoring of a new ticket must land on a workflow or `coga ticket`
        # hard-refuses the result.
        t = Ticket.read(ticket_path)
        t.frontmatter["workflow"] = "code/with-review"
        t.write(ticket_path)

    _allow_ticket_launch(monkeypatch, prompts, on_run=author_workflow)

    result = CliRunner().invoke(app, ["Investigate retries"])
    assert result.exit_code == 0, result.output

    ticket = Ticket.read(ticket_path)
    assert ticket.status == "active"
    assert ticket.title == "Investigate retries"
    log = "\n".join(task_log_lines(load_config(repo), "investigate-retries"))
    assert "ticket authoring launched" in log

    assert len(prompts) == 1
    assert "Coga task — investigate-retries" in prompts[0]
    assert "Status: active" in prompts[0]
    assert "Context — coga/tickets/authoring/interview" in prompts[0]


def test_ticket_path_title_creates_in_subdirectory(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`coga ticket "v2/<title>"` creates under tasks/v2/, same path syntax as create."""
    prompts: list[str] = []
    ticket_path = repo / "tasks" / "v2" / "build-the-flow" / "ticket.md"

    def author_workflow() -> None:
        t = Ticket.read(ticket_path)
        t.frontmatter["workflow"] = "code/with-review"
        t.write(ticket_path)

    _allow_ticket_launch(monkeypatch, prompts, on_run=author_workflow)

    result = CliRunner().invoke(app, ["v2/Build the flow"])
    assert result.exit_code == 0, result.output

    assert ticket_path.is_file()
    ticket = Ticket.read(ticket_path)
    assert ticket.status == "active"
    assert ticket.title == "Build the flow"
    assert "slug" not in ticket.frontmatter
    assert "Coga task — v2/build-the-flow" in prompts[0]


def test_ticket_refuses_a_parked_directory(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Discovery skips `_`-prefixed directories, so guided authoring cannot
    resolve a ticket there; it refuses before writing and names `coga create`."""
    prompts: list[str] = []
    _allow_ticket_launch(monkeypatch, prompts)

    result = CliRunner().invoke(app, ["_v2/Some wish"])
    assert result.exit_code != 0
    assert "parked directory" in result.output + (result.stderr or "")
    assert "coga create" in result.output + (result.stderr or "")
    assert not (repo / "tasks" / "_v2").exists()
    assert prompts == []


def test_ticket_authoring_does_not_inject_coga_secrets(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Secrets are now declared inline per-ticket and flow only through the
    # `coga launch` chokepoint. The authoring ticket runs no task work and
    # declares no `secrets:`, so it must never gain a scoped Coga secret alias
    # in its env — even when a source env var the operator exported is present.
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live")
    created = create_task(
        cfg=load_config(repo), title="Investigate retries", workflow_name="direct/body",
        contexts=[], owner="marc", agent="claude", status="active",
    )
    ticket_path = Path(created["path"]) / "ticket.md"
    ticket = Ticket.read(ticket_path)
    ticket.frontmatter["secrets"] = [
        {"STRIPE_KEY": "env:STRIPE_SECRET_KEY"},
        {"OP_KEY": "op://unavailable/demo/credential"},
    ]
    ticket.write(ticket_path)
    captured_env: dict[str, str] = {}

    class _Result:
        returncode = 0

    def fake_run(cmd, env=None, check=False, cwd=None):  # type: ignore[no-untyped-def]
        captured_env.update(env or {})
        return _Result()

    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("packaged.authoring.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("coga.launch.subprocess.run", fake_run)

    result = CliRunner().invoke(app, ["investigate-retries"])
    assert result.exit_code == 0, result.output
    assert captured_env["STRIPE_SECRET_KEY"] == "sk_live"
    assert {"STRIPE_KEY", "OP_KEY"}.isdisjoint(captured_env)


def test_ticket_authoring_scrubs_1password_auth(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    op_auth = {
        "OP_SERVICE_ACCOUNT_TOKEN": "ops_token",
        "OP_CONNECT_TOKEN": "connect_token",
        "OP_CONNECT_HOST": "https://connect.example",
        "OP_SESSION_my": "personal_session",
    }
    for key, value in op_auth.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("UNRELATED_VAR", "kept")
    ticket_path = repo / "tasks" / "investigate-retries" / "ticket.md"
    captured_env: dict[str, str] = {}

    class _Result:
        returncode = 0

    def fake_run(cmd, env=None, check=False, cwd=None):  # type: ignore[no-untyped-def]
        captured_env.update(env or {})
        t = Ticket.read(ticket_path)
        t.frontmatter["workflow"] = "code/with-review"
        t.write(ticket_path)
        return _Result()

    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("packaged.authoring.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("coga.launch.subprocess.run", fake_run)

    result = CliRunner().invoke(app, ["Investigate retries"])
    assert result.exit_code == 0, result.output
    assert captured_env.get("UNRELATED_VAR") == "kept"
    assert not [key for key in captured_env if key in op_auth]


@pytest.mark.parametrize("target", [None, "investigate-retries"])
@pytest.mark.parametrize("exit_code", [0, 17])
def test_ticket_authoring_purges_scratch(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    target: str | None,
    exit_code: int,
) -> None:
    from coga import run_state

    retired = {"COGA_" + prefix + "DATA_DIR" for prefix in ("", "TASK_")}
    for key in retired:
        monkeypatch.setenv(key, "retired")
    tmp_root = run_state.tmp_root(load_config(repo))
    args = []
    if target is not None:
        create_task(
            cfg=load_config(repo),
            title="Investigate retries",
            workflow_name="direct/body",
            contexts=[],
            owner="marc",
            agent="claude",
            status="active",
        )
        args.append(target)

    class Result:
        returncode = exit_code

    def fake_run(cmd, env=None, check=False, cwd=None):  # type: ignore[no-untyped-def]
        scratch = Path(env["TMPDIR"])
        assert scratch.parent == tmp_root
        assert env["TMP"] == env["TEMP"] == str(scratch)
        assert (tmp_root / f"{scratch.name}.lock").is_file()
        assert retired.isdisjoint(env)
        (scratch / "scratch.txt").touch()
        return Result()

    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("packaged.authoring.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("coga.launch.subprocess.run", fake_run)

    result = CliRunner().invoke(app, args)
    assert result.exit_code == exit_code, result.output
    assert {p.name for p in tmp_root.iterdir()} == {"checkout"}
    assert not (repo / ".coga").exists()


def test_bad_work_dir_refuses_guided_authoring_without_creating_a_ticket(repo):
    work = repo / "scratch"
    work.mkdir()
    with (repo / "coga.local.toml").open("a", encoding="utf-8") as local:
        local.write(f"\n[launch]\nwork_dir = '{work}'\n")
    before = {path.relative_to(repo): path.read_bytes()
              for path in repo.rglob("*") if path.is_file()}
    result = CliRunner().invoke(app, ["Draft that must not be created"])
    assert result.exit_code == 2 and "inside checkout" in result.output
    assert {path.relative_to(repo): path.read_bytes()
            for path in repo.rglob("*") if path.is_file()} == before


def test_ticket_uses_discussion_template_when_agent_configures_one(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write(
        repo / "coga.toml",
        """
        version = 1

        [notification.slack]
        webhook = "env:SLACK_WEBHOOK_URL"
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        mode = "local"
        discussion = "--append-system-prompt {prompt}"

        """,
    )
    ticket_path = repo / "tasks" / "investigate-retries" / "ticket.md"
    captured: dict[str, object] = {}

    class _Result:
        returncode = 0

    def fake_run(cmd, env=None, check=False, cwd=None):  # type: ignore[no-untyped-def]
        captured["cmd"] = cmd
        t = Ticket.read(ticket_path)
        t.frontmatter["workflow"] = "code/with-review"
        t.write(ticket_path)
        return _Result()

    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("packaged.authoring.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("coga.launch.subprocess.run", fake_run)

    result = CliRunner().invoke(app, ["Investigate retries"])
    assert result.exit_code == 0, result.output

    cmd = captured["cmd"]
    assert cmd[0] == "claude"
    assert cmd[1] == "--append-system-prompt"
    assert "Coga task — investigate-retries" in cmd[2]
    assert "Context — coga/tickets/authoring/interview" in cmd[2]
    # New-title launch → the create kickoff token, which the interview greets off of.
    assert cmd[3] == "Begin (new ticket)"


def test_ticket_agent_override_codex_gets_kickoff(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write(
        repo / "coga.toml",
        """
        version = 1

        [notification.slack]
        webhook = "env:SLACK_WEBHOOK_URL"
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        mode = "local"
        [agents.codex]
        cli = "codex"
        file = "AGENTS.md"
        mode = "local"

        """,
    )
    ticket_path = repo / "tasks" / "investigate-retries" / "ticket.md"
    captured: dict[str, object] = {}

    class _Result:
        returncode = 0

    def fake_run(cmd, env=None, check=False, cwd=None):  # type: ignore[no-untyped-def]
        captured["cmd"] = cmd
        t = Ticket.read(ticket_path)
        t.frontmatter["workflow"] = "code/with-review"
        t.write(ticket_path)
        return _Result()

    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("packaged.authoring.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("coga.launch.subprocess.run", fake_run)

    result = CliRunner().invoke(
        app, ["Investigate retries", "--agent", "codex"]
    )
    assert result.exit_code == 0, result.output

    cmd = captured["cmd"]
    assert cmd[0] == "codex"
    assert cmd[1] == "-c"
    assert "Context — coga/tickets/authoring/interview" in _prompt_arg(cmd)
    # New-title launch → the create kickoff token (appended last, after the
    # discussion-template prompt).
    assert cmd[-1] == "Begin (new ticket)"


def test_ticket_agent_with_prompt_flag_gets_one_message(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with (repo / "coga.local.toml").open("a", encoding="utf-8") as local:
        local.write(
            '\n[agents.third]\ncli = "third"\nfile = "AGENTS.md"\n'
            'prompt_flag = "--prompt"\n'
        )
    ticket_path = repo / "tasks" / "investigate-retries" / "ticket.md"
    captured: dict[str, list[str]] = {}

    class _Result:
        returncode = 0

    def fake_run(cmd, env=None, check=False, cwd=None):  # type: ignore[no-untyped-def]
        captured["cmd"] = cmd
        t = Ticket.read(ticket_path)
        t.frontmatter["workflow"] = "code/with-review"
        t.write(ticket_path)
        return _Result()

    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("packaged.authoring.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("coga.launch.subprocess.run", fake_run)

    result = CliRunner().invoke(app, ["Investigate retries", "--agent", "third"])
    assert result.exit_code == 0, result.output

    cli, flag, message = captured["cmd"]
    assert (cli, flag) == ("third", "--prompt")
    assert "Context — coga/tickets/authoring/interview" in message
    assert message.splitlines()[-1] == "Begin (new ticket)"
    assert message.splitlines()[-2].startswith("coga-launch: ")


@pytest.mark.parametrize("existing", [False, True])
def test_ticket_refuses_a_new_ticket_left_without_workflow(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    existing: bool,
) -> None:
    """A ticket this session created must come back with a workflow, or
    `coga ticket` hard-refuses. Editing an existing stub that stays
    workflow-less is allowed: launch refuses it until it has one."""
    prompts: list[str] = []
    # No `on_run`: the fake agent session leaves the ticket workflow-less.
    _allow_ticket_launch(monkeypatch, prompts)

    if existing:
        create_task(
            cfg=load_config(repo), title="Investigate retries", workflow_name=None,
            contexts=[], owner="marc", status="active",
        )
    result = CliRunner().invoke(app, ["investigate-retries" if existing else "Investigate retries"])
    if existing:
        assert result.exit_code == 0, result.output
    else:
        assert result.exit_code == 2, result.output
        assert "no workflow" in result.output

    ticket = Ticket.read(repo / "tasks" / "investigate-retries" / "ticket.md")
    assert ticket.workflow is None


def test_ticket_reports_post_exit_validation_errors(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Schema breakage authored by the interview fails before returning."""
    prompts: list[str] = []
    ticket_path = repo / "tasks" / "investigate-retries" / "ticket.md"

    def author_broken_ticket() -> None:
        t = Ticket.read(ticket_path)
        t.frontmatter["workflow"] = "direct/body"
        t.frontmatter["contexts"] = ["email/ghost"]
        t.write(ticket_path)

    _allow_ticket_launch(monkeypatch, prompts, on_run=author_broken_ticket)

    result = CliRunner().invoke(app, ["Investigate retries"])
    assert result.exit_code == 2, result.output
    combined = result.output + (result.stderr or "")
    assert "task validation failed after ticket authoring" in combined
    assert "email/ghost" in combined


def _ticket_cli(repo: Path, argv: list[str], *, env_updates=None):
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
    env.update(env_updates or {})
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", *argv], cwd=repo,
        env=env, capture_output=True, text=True, encoding="utf-8", timeout=30,
    )


@pytest.mark.parametrize(("mode", "exit_code"), [
    ("default", 0), ("explicit", 0), ("direct", 0), ("local-default", 0),
    ("direct-override", 0), ("failure", 75), ("overlapping-workspaces", 0),
])
def test_authoring_subprocess_dispatch_from_nested_directory(
    repo: Path, tmp_path: Path, mode: str, exit_code: int,
) -> None:
    # Observe the stock coordinator in the script process. The PTY test
    # separately exercises the real shared spawn and cancellation.
    config = _TWO_AGENT_TOML.replace('"claude"', json.dumps(sys.executable)).replace(
        '"codex"', json.dumps(sys.executable)
    )
    if mode == "explicit":
        committed = load_config(Path(__file__).resolve().parents[1] / "coga", require_user=False)
        assert committed.aliases["ticket"] == "launch bootstrap/ticket --"
        config += f'\n[aliases]\nticket = {json.dumps(committed.aliases["ticket"])}\n'
    _write(repo / "coga.toml", config)
    if mode == "overlapping-workspaces":
        _write(repo.parent / "coga.toml", config)
        _write(repo.parent / "coga.local.toml", 'user = "outer"\n')
    local = repo / "bootstrap/ticket"
    if mode == "local-default":
        ticket = Ticket.read(local / "ticket.md")
        ticket.frontmatter["agent"] = "codex"
        ticket.write(local / "ticket.md")
    else:
        (local / "ticket.md").unlink()
        (local / "ticket.py").unlink()
    observation = tmp_path / "observation.json"
    hooks = tmp_path / "hooks"
    _write(hooks / "sitecustomize.py", f"""
        import json
        from pathlib import Path
        import coga.launch
        from coga.launch import AgentSessionResult
        from coga.tasks import read_ticket

        # The command ticket runs as `__main__` and binds these names from
        # `coga.launch` when it imports, after this hook has patched them.
        coga.launch.interactive_stdio_has_tty = lambda: True

        def observe(cfg, ref, projected, agent, *, kickoff, stateless_identity, **kwargs):
            with Path({str(observation)!r}).open("a", encoding="utf-8") as stream:
                stream.write(json.dumps([
                    str(Path.cwd()), ref.id_slug, agent.name, kickoff, stateless_identity[0]
                ]) + "\\n")
            if ref.id_slug == "group/build-the-flow" and not {exit_code}:
                ticket = read_ticket(ref)
                ticket.frontmatter["workflow"] = "direct/body"
                ticket.write(ref.ticket_path)
            return AgentSessionResult({exit_code}, "natural")

        coga.launch.spawn_agent_session = observe
    """)

    nested = repo / "nested"
    nested.mkdir()
    if mode == "direct":
        argv = ["launch", "bootstrap/ticket", "--agent", "outer-option-is-ignored"]
    elif mode == "direct-override":
        argv = ["launch", "bootstrap/ticket", "--", "--agent", "codex"]
    elif mode == "local-default":
        argv = ["ticket"]
    elif mode == "overlapping-workspaces":
        argv = ["launch", "bootstrap/ticket", "--", "group/Build the flow"]
    else:
        argv = ["ticket", "group/Build the flow"]
    env = {"PYTHONPATH": os.pathsep.join((str(hooks), str(Path(__file__).resolve().parents[1] / "src")))}
    result = _ticket_cli(nested, argv, env_updates=env)
    assert result.returncode == exit_code, result.stdout + result.stderr
    agent = "codex" if mode in {"direct-override", "local-default"} else "claude"
    if mode in {"direct", "direct-override", "local-default"}:
        ref, kickoff = "bootstrap/ticket", "Begin"
        assert not (repo / "tasks").exists()
    else:
        ref, kickoff = "group/build-the-flow", "Begin (new ticket)"
        stub = Ticket.read(repo / "tasks" / ref / "ticket.md")
        assert stub.status == "active" and stub.agent is None
        assert stub.workflow == (None if exit_code else "direct/body")
        assert stub.owner == "marc"
        assert not (repo.parent / "tasks").exists()
    assert [json.loads(line) for line in observation.read_text().splitlines()] == [
        [str(repo.parent.resolve()), ref, agent, kickoff, "bootstrap/ticket"]
    ]
    if exit_code:
        assert "Agent exited with code 75" in result.stderr
        assert "no workflow" not in result.stderr


@pytest.mark.parametrize("operands", [[], ["--", "Draft under read-only"]])
def test_authoring_refuses_read_only_dispatch(repo: Path, operands: list[str]) -> None:
    result = _ticket_cli(repo, ["launch", "--read-only", "bootstrap/ticket", *operands])
    assert result.returncode == 2, result.stdout + result.stderr
    assert "Guided ticket authoring is unavailable under --read-only." in result.stderr
    assert not (repo / "tasks").exists()
    assert not (repo / "log.md").exists()


@pytest.mark.parametrize("argv", [
    ["ticket"], ["ticket", "--help"], ["launch", "bootstrap/ticket", "--", "--help"],
])
def test_authoring_legacy_override_reports_shim_remedy(repo: Path, argv: list[str]) -> None:
    (repo / "bootstrap/ticket/ticket.py").unlink()
    if "--help" in argv:
        (repo / "coga.local.toml").unlink()
    result = _ticket_cli(repo, argv)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "requires a readable ticket.py" in result.stderr
    assert "Restore the packaged script entry" in result.stderr
    assert "or remove the override" in result.stderr


def test_authoring_retired_alias_reports_replacement(repo: Path) -> None:
    path = repo / "coga.toml"
    with path.open("a", encoding="utf-8") as stream:
        stream.write('\n[aliases]\nauthor = "ticket --agent claude"\n')
    result = _ticket_cli(repo, ["author"])
    assert result.returncode == 2, result.stdout + result.stderr
    assert "targets retired built-in ticket" in result.stderr
    assert "use launch bootstrap/ticket -- followed by its arguments" in result.stderr


@windows_skip(
    "POSIX pty.fork and process-group SIGTERM; the Windows supervisor's "
    "sentinel teardown is covered in tests/test_repl_supervisor_nt.py"
)
@pytest.mark.parametrize("failure", [None, "validation"])
def test_ticket_cancellation_pty_finalizes_sibling_or_reports_retained_state(
    git_repo, monkeypatch, tmp_path, failure,
):
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    fixture = Path(__file__).parent / "fixtures" / "authoring_cancellation.py"
    state = tmp_path / "synchronization"
    state.mkdir()
    (state / "settings.json").write_text(json.dumps({
        "failure": failure,
    }), encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_executable(bin_dir / "stub-agent", f"""
        import runpy, sys
        sys.argv = [{str(fixture)!r}, 'agent', {str(state)!r}]
        runpy.run_path({str(fixture)!r}, run_name='__main__')
    """)
    config = git_repo.coga_os / "coga.toml"
    config.write_text(config.read_text(encoding="utf-8").replace(
        'cli = "claude"', 'cli = "stub-agent"'
    ).replace('webhook = "env:SLACK_WEBHOOK_URL"', 'enabled = false'), encoding="utf-8")
    cfg = load_config(git_repo.coga_os)
    for name in ("Duplicate", "Sibling"):
        create_task(cfg=cfg, title=name, workflow_name="direct/body", contexts=[],
                    owner="marc", agent="claude", status="active")
    target = git_repo.coga_os / "tasks/duplicate/ticket.md"
    sibling = git_repo.coga_os / "tasks/sibling/ticket.md"
    ticket = Ticket.read(sibling)
    ticket.frontmatter["workflow"] = {
        "name": "design", "steps": [{"name": "review-design", "assignee": "owner"}],
    }
    ticket.frontmatter["step"] = "1 (review-design)"
    ticket.body += "\n## review-design\n\nOwner reviews the design.\n"
    ticket.write(sibling)
    _write(git_repo.coga_os / "workflows/design.md", """
        ---
        name: design
        description: Owner design review.
        steps:
          - name: review-design
            assignee: owner
        ---
        ## review-design

        Owner reviews the design.
    """)
    sibling_frontmatter = dict(ticket.frontmatter)
    bootstrap = git_repo.coga_os / "bootstrap/ticket"
    bootstrap.mkdir(parents=True)
    copyfile(packaged_template_path("bootstrap", "ticket", "ticket.md"), bootstrap / "ticket.md")
    _write(bootstrap / "ticket.py", f"""
        import runpy, sys
        sys.argv = [{str(fixture)!r}, 'interview', {str(state)!r}, *sys.argv[1:]]
        runpy.run_path({str(fixture)!r}, run_name='__main__')
    """)
    git_repo.git("add", "coga")
    git_repo.git("commit", "-m", "seed authoring cancellation")
    git_repo.git("push", "origin", "main")
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
    env["PATH"] = str(bin_dir) + os.pathsep + env["PATH"]
    env.update({
        "COGA_SUPERVISED": "1", "COGA_EXPECTED_TASK": "outer",
        "COGA_DONE_SENTINEL": str(state / "outer.done"), "COGA_ASSIST_AGENT": "outer",
        "COGA_AUTHORING_EXISTING_TARGET": "1",
        # Inside the outer launch's session: the outer process publishes.
        "COGA_SESSION_ROOT": str(git_repo.coga_os.resolve()),
        "COGA_LAUNCH_SECRET_NAMES": json.dumps(["SCOPED_SECRET"]),
        "SCOPED_SECRET": "inherited", "OP_SERVICE_ACCOUNT_TOKEN": "inherited",
    })

    result = subprocess.run(
        [sys.executable, str(fixture), "outer", str(state)], cwd=git_repo.coga_os / "tasks",
        env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
        encoding="utf-8", timeout=40,
    )

    def receipt(name):
        return json.loads((state / name).read_text(encoding="utf-8"))

    output = result.stdout + result.stderr
    assert result.returncode == (2 if failure else 0), output
    assert receipt("outcome.json") == {"kind": "done", "exit_code": 0, "done_signalled": True}
    assert receipt("cancel-exit.json") == 0
    assert receipt("agent.json") == {
        "cwd": str(git_repo.coga_os.parent.resolve()), "slug": "duplicate", "outer_keys": [],
    }
    assert not (state / "outer.done").exists()
    assert receipt("usage.json") == {"slug": "bootstrap/ticket", "step": None}
    assert any("ticket authoring launched" in line
               for line in task_log_lines(cfg, "duplicate"))
    if failure:
        assert "Authoring edits are retained" in output
        assert "missing/context" in output
    else:
        assert "missing/context" not in output
    remote = git_repo.git("show", "main:coga/tasks/sibling/ticket.md", cwd=git_repo.origin)
    assert "Sibling handoff." not in remote
    assert Ticket.read(target).status == "canceled"
    assert "Sibling handoff." in sibling.read_text(encoding="utf-8")
    expected_frontmatter = dict(sibling_frontmatter)
    if failure == "validation":
        expected_frontmatter["contexts"] = ["missing/context"]
    assert Ticket.read(sibling).frontmatter == expected_frontmatter
    support = git_repo.coga_os / "contexts/team/SKILL.md"
    assert support.is_file()
    assert not git_repo.origin_tracks("coga/contexts/team/SKILL.md")
    assert "coga/tasks/sibling/ticket.md" in git_repo.git("status", "--porcelain")


def test_ticket_requires_tty_before_spawning(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False

    def fake_run(cmd, env=None, check=False, cwd=None):  # type: ignore[no-untyped-def]
        nonlocal called
        called = True

    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: False)
    monkeypatch.setattr("coga.launch.subprocess.run", fake_run)

    result = CliRunner().invoke(app, [])
    assert result.exit_code == 2
    assert "requires a TTY" in (result.output + (result.stderr or ""))
    assert called is False


def test_ticket_existing_active_task_is_editable_without_status_change(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title="Queued work",
        workflow_name="direct/body",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    prompts: list[str] = []
    _allow_ticket_launch(monkeypatch, prompts)

    result = CliRunner().invoke(app, ["queued-work"])
    assert result.exit_code == 0, result.output

    ticket = Ticket.read(Path(ref["path"]) / "ticket.md")
    assert ticket.status == "active"
    assert "Status: active" in prompts[0]
    assert "Context — coga/tickets/authoring/interview" in prompts[0]


def test_ticket_reports_compose_error_for_broken_editable_task(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title="Broken context",
        workflow_name="direct/body",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ticket_path = Path(ref["path"]) / "ticket.md"
    ticket = Ticket.read(ticket_path)
    ticket.frontmatter["contexts"] = ["email/ghost"]
    ticket.write(ticket_path)

    called = False

    def fake_run(cmd, env=None, check=False, cwd=None):  # type: ignore[no-untyped-def]
        nonlocal called
        called = True

    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("packaged.authoring.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("coga.launch.subprocess.run", fake_run)

    result = CliRunner().invoke(app, ["broken-context"])
    assert result.exit_code == 2
    combined = result.output + (result.stderr or "")
    assert "email/ghost" in combined
    assert "broken-context" in combined
    assert str(Path("email/ghost/SKILL.md")) in combined
    assert not called


def test_ticket_edits_active_task(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title="Running work",
        workflow_name="direct/body",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    prompts: list[str] = []
    _allow_ticket_launch(monkeypatch, prompts)

    result = CliRunner().invoke(app, ["running-work"])
    assert result.exit_code == 0, result.output
    assert Ticket.read(ref["path"] / "ticket.md").status == "active"
    assert len(prompts) == 1


def test_ticket_edits_blocked_task_without_unblocking(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title="Waiting work",
        workflow_name="direct/body",
        contexts=[],
        owner="marc",
        agent="claude",
        status="blocked",
    )
    original_step = Ticket.read(ref["path"] / "ticket.md").step
    assert original_step is not None
    append_blocker(
        Path(ref["path"]) / "ticket.md",
        "agent:claude",
        "Which retry ceiling should the ticket specify?",
    )
    prompts: list[str] = []
    _allow_ticket_launch(monkeypatch, prompts)

    result = CliRunner().invoke(app, ["waiting-work"])

    assert result.exit_code == 0, result.output
    authored = Ticket.read(ref["path"] / "ticket.md")
    assert authored.status == "blocked"
    assert authored.step == original_step
    assert len(prompts) == 1
    assert "Which retry ceiling should the ticket specify?" in prompts[0]
    assert "Resolve the open blocker first" not in prompts[0]
    assert "Current step: execute" not in prompts[0]
    assert "coga/steps/direct/body" not in prompts[0]


def test_ticket_repairs_invalid_status_with_terminal_shape(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title="Typoed lifecycle",
        workflow_name="direct/body",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    ticket = Ticket.read(ref["path"] / "ticket.md")
    assert ticket.step is not None
    ticket.frontmatter["status"] = "cancelld"
    ticket.write(ref["path"] / "ticket.md")

    def repair_lifecycle_shape() -> None:
        authored = Ticket.read(ref["path"] / "ticket.md")
        authored.frontmatter["status"] = "canceled"
        authored.frontmatter.pop("step", None)
        authored.write(ref["path"] / "ticket.md")

    prompts: list[str] = []
    _allow_ticket_launch(
        monkeypatch,
        prompts,
        on_run=repair_lifecycle_shape,
    )

    result = CliRunner().invoke(app, ["typoed-lifecycle"])

    assert result.exit_code == 0, result.output
    authored = Ticket.read(ref["path"] / "ticket.md")
    assert authored.status == "canceled"
    assert authored.step is None
    assert "Status: cancelld" in prompts[0]


def test_ticket_can_edit_canceled_task_without_reopening(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_config(repo)
    ref = create_task(
        cfg=cfg,
        title="Declined work",
        workflow_name="direct/body",
        contexts=[],
        owner="marc",
        agent="claude",
        status="canceled",
    )
    prompts: list[str] = []
    _allow_ticket_launch(monkeypatch, prompts)

    result = CliRunner().invoke(app, ["declined-work"])

    assert result.exit_code == 0, result.output
    assert Ticket.read(ref["path"] / "ticket.md").status == "canceled"
    assert len(prompts) == 1


def _capture_ticket_launch(
    monkeypatch: pytest.MonkeyPatch,
    captured: dict[str, object],
    *,
    on_run=None,  # type: ignore[no-untyped-def]
) -> None:
    """Like `_allow_ticket_launch`, but captures the spawned argv (`cmd`) so a
    test can assert the kickoff token — the last argv element — directly."""

    class _Result:
        returncode = 0

    def fake_run(cmd, env=None, check=False, cwd=None):  # type: ignore[no-untyped-def]
        captured["cmd"] = cmd
        if on_run is not None:
            on_run()
        return _Result()

    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("packaged.authoring.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("coga.launch.subprocess.run", fake_run)


def test_ticket_without_target_launches_bootstrap_interview(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(app, [])
    assert result.exit_code == 0, result.output

    prompt = _prompt_arg(captured["cmd"])
    assert "Coga task — bootstrap/ticket" in prompt
    assert "Context — coga/tickets/authoring/interview" in prompt
    # No-target empty interview keeps the bare kickoff — the interview detects this
    # shape structurally (bootstrap/ticket header, no Status line).
    assert captured["cmd"][-1] == "Begin"


def test_ticket_existing_ticket_greets_as_edit_not_create(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: an existing ticket opened for authoring greets as an *edit*,
    keyed off the CLI's resolve outcome — not misclassified as a new ticket
    because its body is empty (the `coga create` batch state). The kickoff token
    the CLI appends carries the create-vs-edit decision to the interview."""
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="Batch stub",
        workflow_name="direct/body",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
    )
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(app, ["batch-stub"])
    assert result.exit_code == 0, result.output
    assert captured["cmd"][-1] == "Begin (editing existing ticket)"


@pytest.mark.parametrize(
    ("title", "directory"), [("Retry followup", None), ("Retry", "marketing")]
)
def test_picked_ticket_requires_exact_slug(
    repo: Path, capsys: pytest.CaptureFixture[str], title: str, directory: str | None,
) -> None:
    from packaged.authoring import _resolve_or_create_target

    cfg = load_config(repo)
    created = create_task(
        cfg=cfg, title=title, workflow_name="direct/body", contexts=[],
        owner="marc", agent="claude", status="active", directory=directory,
    )

    with pytest.raises(SystemExit) as exc:
        _resolve_or_create_target(cfg, "retry", exact_pick=True)
    assert exc.value.code == 2
    assert "No exact match for picked ticket 'retry'" in capsys.readouterr().err

    ref, _, scaffolded = _resolve_or_create_target(cfg, created["slug"], exact_pick=True)
    assert ref.id_slug == created["slug"]
    assert not scaffolded


def test_ticket_nested_bare_leaf_edits_existing_not_duplicate(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`coga ticket <bare-leaf>` for a nested ticket edits the existing ticket
    rather than silently scaffolding a duplicate top-level stub — `resolve_task`
    only matches a nested task by its full `<dir>/<slug>`, so `coga ticket`
    falls back to a bare-leaf scan."""
    cfg = load_config(repo)
    create_task(
        cfg=cfg,
        title="Relaunch",
        workflow_name="direct/body",
        contexts=[],
        owner="marc",
        agent="claude",
        status="active",
        directory="marketing",
    )
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(app, ["relaunch"])
    assert result.exit_code == 0, result.output

    # Greeted as an edit of the existing nested ticket...
    assert captured["cmd"][-1] == "Begin (editing existing ticket)"
    assert "Coga task — marketing/relaunch" in _prompt_arg(captured["cmd"])
    # ...and did NOT scaffold a duplicate top-level stub.
    assert not (repo / "tasks" / "relaunch").exists()
    assert (repo / "tasks" / "marketing" / "relaunch" / "ticket.md").is_file()


def test_ticket_ambiguous_bare_leaf_bails_without_launching(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two nested tickets share a leaf: a bare-leaf `coga ticket` can't tell
    which is meant, so it bails listing both qualified slugs rather than guessing
    or scaffolding a duplicate."""
    cfg = load_config(repo)
    for directory in ("marketing", "growth"):
        create_task(
            cfg=cfg,
            title="Relaunch",
            workflow_name="direct/body",
            contexts=[],
            owner="marc",
            agent="claude",
            status="active",
            directory=directory,
        )
    called = False

    def fake_run(cmd, env=None, check=False, cwd=None):  # type: ignore[no-untyped-def]
        nonlocal called
        called = True

    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("packaged.authoring.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("coga.launch.subprocess.run", fake_run)

    result = CliRunner().invoke(app, ["relaunch"])
    assert result.exit_code == 2
    combined = result.output + (result.stderr or "")
    assert "growth/relaunch" in combined
    assert "marketing/relaunch" in combined
    assert not called
    # No duplicate top-level stub was scaffolded.
    assert not (repo / "tasks" / "relaunch").exists()


# --- authoring-agent resolution and `--pick-agent` -----------------------------


_TWO_AGENT_TOML = """
    version = 1

    [notification.slack]
    webhook = "env:SLACK_WEBHOOK_URL"
    [agents.claude]
    cli = "claude"
    file = "CLAUDE.md"
    mode = "local"
    [agents.codex]
    cli = "codex"
    file = "AGENTS.md"
    mode = "local"
    """


def _authoring_setup(
    repo: Path,
    *,
    bootstrap_agent: str | None = "claude",
    local_agent: str | None = None,
    agents_toml: str = _TWO_AGENT_TOML,
) -> None:
    """Configure agents, the bootstrap ticket's `agent:`, and `[authoring]`."""
    _write(repo / "coga.toml", agents_toml)
    local = 'user = "marc"\n'
    if local_agent is not None:
        local += f'\n[authoring]\nagent = "{local_agent}"\n'
    (repo / "coga.local.toml").write_text(local, encoding="utf-8", newline="\n")
    path = repo / "bootstrap" / "ticket" / "ticket.md"
    bootstrap = Ticket.read(path)
    if bootstrap_agent is None:
        bootstrap.frontmatter.pop("agent", None)
    else:
        bootstrap.frontmatter["agent"] = bootstrap_agent
    bootstrap.write(path)


def _stub_with_agent(repo: Path, agent: str) -> str:
    ref = create_task(
        cfg=load_config(repo),
        title="Authoring target",
        workflow_name="direct/body",
        contexts=[],
        owner="marc",
        agent=agent,
        status="active",
    )
    return str(ref["slug"])


def test_ticket_target_agent_beats_bootstrap_agent(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The target ticket's Codex choice takes precedence over a local
    `bootstrap/ticket` override that selects Claude."""
    _authoring_setup(repo, bootstrap_agent="claude")
    slug = _stub_with_agent(repo, "codex")
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(app, [slug])
    assert result.exit_code == 0, result.output
    assert captured["cmd"][0] == "codex"


def test_ticket_bare_interview_uses_bootstrap_agent(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With nothing else set, a bare `coga ticket` uses bootstrap/ticket's
    `agent:` — here codex, so the configured default (claude) cannot pass."""
    _authoring_setup(repo, bootstrap_agent="codex")
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(app, [])
    assert result.exit_code == 0, result.output
    assert captured["cmd"][0] == "codex"


def test_ticket_bare_interview_falls_back_to_the_default_agent_key(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With terms 1–5 absent, the last fallback is `Config.default_agent()`,
    which honours `default_agent` over declaration order (claude first)."""
    _authoring_setup(
        repo,
        bootstrap_agent=None,
        agents_toml=_TWO_AGENT_TOML.replace(
            "version = 1", 'version = 1\n    default_agent = "codex"', 1
        ),
    )
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(app, [])
    assert result.exit_code == 0, result.output
    assert captured["cmd"][0] == "codex"


@pytest.mark.parametrize(
    ("args", "env_agent", "local_agent", "expected"),
    [
        # `--agent` beats the env var and the local key.
        (["--agent", "claude"], "codex", "codex", "claude"),
        # The env var beats the local key.
        ([], "claude", "codex", "claude"),
        # The local key beats the ticket's own `agent:` (claude).
        ([], None, "codex", "codex"),
    ],
)
def test_ticket_authoring_agent_precedence(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    args: list[str],
    env_agent: str | None,
    local_agent: str | None,
    expected: str,
) -> None:
    _authoring_setup(repo, local_agent=local_agent)
    slug = _stub_with_agent(repo, "claude")
    if env_agent is not None:
        monkeypatch.setenv("COGA_AUTHORING_AGENT", env_agent)
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(app, [slug, *args])
    assert result.exit_code == 0, result.output
    assert captured["cmd"][0] == expected
    # The choice selects the interviewer only; the ticket keeps its agent.
    assert Ticket.read(repo / "tasks" / slug / "ticket.md").agent == "claude"


@pytest.mark.parametrize(
    ("env_agent", "local_agent", "source"),
    [
        ("ghost", None, "COGA_AUTHORING_AGENT"),
        (None, "ghost", "[authoring] agent in coga.local.toml"),
    ],
)
def test_ticket_unknown_authoring_agent_names_its_source(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    env_agent: str | None,
    local_agent: str | None,
    source: str,
) -> None:
    _authoring_setup(repo, local_agent=local_agent)
    if env_agent is not None:
        monkeypatch.setenv("COGA_AUTHORING_AGENT", env_agent)
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(app, [])
    assert result.exit_code == 2
    combined = result.output + (result.stderr or "")
    assert "'ghost' is not defined in [agents]" in combined
    assert f"from {source}" in combined
    assert "pass --agent" in combined
    assert "cmd" not in captured


def test_ticket_rejects_agent_with_pick_agent(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _authoring_setup(repo)
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(
        app, ["--agent", "codex", "--pick-agent"]
    )
    assert result.exit_code == 2
    assert "not both" in result.output + (result.stderr or "")
    assert "cmd" not in captured


def test_ticket_pick_agent_requires_tty_before_scaffolding(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _authoring_setup(repo)
    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: False)

    result = CliRunner().invoke(app, ["Picked title", "--pick-agent"])
    assert result.exit_code == 2
    assert "requires a TTY" in result.output + (result.stderr or "")
    assert not (repo / "tasks" / "picked-title").exists()


@pytest.mark.parametrize("args", [[], ["--pick-agent"]])
def test_ticket_preflights_new_interviewer_before_writing_ticket(repo, monkeypatch, args):
    from coga.launch import LaunchBail

    def refuse(*args, **kwargs):
        raise LaunchBail(2, "Windows cannot represent this agent command")

    monkeypatch.setattr("packaged.authoring.interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr("packaged.authoring.require_representable_agent_command", refuse)
    result = CliRunner().invoke(app, ["New stub", *args])
    assert result.exit_code == 2, result.output
    assert "Windows cannot represent this agent command" in result.output
    assert not (repo / "tasks" / "new-stub").exists()


def test_ticket_pick_agent_lists_marks_and_uses_answer(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _authoring_setup(repo)
    local_before = (repo / "coga.local.toml").read_bytes()
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    # An out-of-range number and an unknown name re-prompt; then "2" picks.
    result = CliRunner().invoke(
        app, ["--pick-agent"], input="9\nnope\n2\n"
    )
    assert result.exit_code == 0, result.output
    assert captured["cmd"][0] == "codex"
    out = result.output
    # Declaration order, with the would-be default marked.
    assert out.index("1. claude  (default)") < out.index("2. codex")
    assert "(default)" not in out.split("2. codex", 1)[1].splitlines()[0]
    assert out.count("Pick a number or name") == 3
    assert '[authoring] agent = "codex"' in out
    assert "export COGA_AUTHORING_AGENT=codex" in out
    # The picker writes no config.
    assert (repo / "coga.local.toml").read_bytes() == local_before


def test_ticket_pick_agent_enter_keeps_marked_default(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _authoring_setup(repo, local_agent="codex")
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(app, ["--pick-agent"], input="\n")
    assert result.exit_code == 0, result.output
    assert "2. codex  (default)" in result.output
    assert captured["cmd"][0] == "codex"


def test_ticket_pick_agent_without_valid_default_reprompts_on_enter(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _authoring_setup(repo)
    monkeypatch.setenv("COGA_AUTHORING_AGENT", "ghost")
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(app, ["--pick-agent"], input="\n1\n")
    assert result.exit_code == 0, result.output
    assert "(default)" not in result.output
    assert "No default agent" in result.output + (result.stderr or "")
    assert result.output.count("Pick a number or name") == 2
    assert captured["cmd"][0] == "claude"


def test_ticket_pick_agent_single_agent_skips_prompt(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One configured agent is selected without asking — even when the
    would-be default names an agent that no longer exists."""
    monkeypatch.setenv("COGA_AUTHORING_AGENT", "ghost")
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(app, ["--pick-agent"], input="")
    assert result.exit_code == 0, result.output
    assert "using claude" in result.output
    assert "Pick a number or name" not in result.output
    assert captured["cmd"][0] == "claude"


def test_ticket_pick_agent_with_no_agents_fails_loud(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _authoring_setup(
        repo,
        agents_toml="""
        version = 1
        """,
    )
    captured: dict[str, object] = {}
    _capture_ticket_launch(monkeypatch, captured)

    result = CliRunner().invoke(app, ["--pick-agent"], input="")
    assert result.exit_code == 2
    assert "No agent types are configured" in result.output + (result.stderr or "")
    assert "cmd" not in captured


# --- simplified format: rendering, rejection, and the raw-value contract ------


def test_render_omits_empty_optional_declarations() -> None:
    """Absence *is* empty, so an empty list is simply not written."""
    ticket = Ticket(
        frontmatter={
            "title": "Minimal",
            "status": "active",
            "owner": "marc",
            "contexts": [],
            "workflow": None,
            "secrets": None,
        },
        body="body\n",
    )

    rendered = ticket.render()

    assert "contexts:" not in rendered
    assert "secrets:" not in rendered
    # The required keys stay, including an explicit `workflow: null`.
    assert "title: Minimal" in rendered
    assert "workflow: null" in rendered


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("contexts", None),
        ("contexts", ""),
        ("secrets", ""),
        ("secrets", {}),
    ],
)
def test_render_keeps_malformed_falsy_declarations(key: str, value: object) -> None:
    """A typo must stay visible for validation, not vanish as "empty"."""
    ticket = Ticket(
        frontmatter={"title": "T", "status": "active", "owner": "marc", key: value},
        body="",
    )

    assert f"{key}:" in ticket.render()


def test_render_keeps_nonempty_declarations_in_order() -> None:
    ticket = Ticket(
        frontmatter={
            "title": "T",
            "status": "active",
            "owner": "marc",
            "contexts": ["b/two", "a/one"],
            "workflow": None,
            "secrets": [{"TOKEN": "env:TOKEN"}],
        },
        body="",
    )

    rendered = ticket.render()

    assert "- b/two\n" in rendered
    assert rendered.index("- b/two") < rendered.index("- a/one")
    assert "TOKEN: env:TOKEN" in rendered


def test_render_does_not_mutate_the_callers_frontmatter_or_body() -> None:
    frontmatter = {
        "title": "T",
        "status": "active",
        "owner": "marc",
        "contexts": [],
        "workflow": None,
    }
    body = "\n\n## Description\n\nkeep me\n"
    ticket = Ticket(frontmatter=frontmatter, body=body)

    ticket.render()

    assert frontmatter == {
        "title": "T",
        "status": "active",
        "owner": "marc",
        "contexts": [],
        "workflow": None,
    }
    assert ticket.body == body


def test_parse_no_longer_pops_a_legacy_script_key() -> None:
    """The obsolete `script: null` accommodation is gone.

    A leftover key is now an ordinary orphan extension — visible, warned about,
    and never a dispatch input.
    """
    ticket = Ticket.parse("---\ntitle: T\nscript: null\n---\n\nbody\n")

    assert "script" in ticket.frontmatter
    assert ticket.frontmatter["script"] is None
    assert "# --- extensions ---" in ticket.render()


def test_removed_metadata_has_no_accessor() -> None:
    ticket = Ticket.parse("---\ntitle: T\nowner: marc\n---\n\nbody\n")

    for name in ("slug", "human", "assignee", "watchers"):
        assert not hasattr(ticket, name)


def test_agent_accessor_is_raw() -> None:
    """`Ticket.agent` never loads config or resolves anything."""
    ticket = Ticket.parse("---\ntitle: T\nagent: not-configured\n---\n\nbody\n")

    assert ticket.agent == "not-configured"
