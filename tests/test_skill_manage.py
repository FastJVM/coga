"""The `bootstrap/skill-manage` command ticket: entry routing and real aliases.

Manager and `--pr` flow behavior is covered against the moved modules in
`test_skill_manager.py`. Here: `ticket.main` argument routing, the
`coga skill` / `coga skill-status` aliases through a real CLI subprocess, and
the weekly job's `run_update_json` against that same public path.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from coga_edge import skill_update
from conftest import write_executable
from report_helpers import report_cli
from skill_manage_helpers import STOCK

ticket = STOCK.ticket
SRC = Path(__file__).resolve().parents[1] / "src"


# --- ticket.main routing (in process) -------------------------------------


def _forbid_config(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args, **kwargs):
        raise AssertionError("configuration must not load")

    monkeypatch.setattr(ticket, "load_config", fail)


@pytest.mark.parametrize(
    "argv",
    [
        ["status"],
        ["status", "--json"],
        ["--json", "status"],
    ],
)
def test_retired_status_spelling_refuses_before_config(
    argv: list[str], monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    _forbid_config(monkeypatch)
    assert ticket.main(argv) == 2
    assert "use `coga skill-status" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [
        ["--read-status", "update", "--all"],
        ["--read-status", "remove", "x"],
        ["--read-status", "--force"],
        ["--read-status", "--read-status"],
    ],
)
def test_reader_operand_refuses_writer_operands_before_config(
    argv: list[str], monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    _forbid_config(monkeypatch)
    assert ticket.main(argv) == 2
    assert "read-only" in capsys.readouterr().err


def test_reader_marker_is_not_a_writer_option(monkeypatch, capsys) -> None:
    _forbid_config(monkeypatch)
    assert ticket.main(["update", "--read-status"]) == 2
    assert "No such option: --read-status" in capsys.readouterr().err


def test_no_arguments_print_help_and_exit_2(monkeypatch, capsys) -> None:
    _forbid_config(monkeypatch)
    assert ticket.main([]) == 2
    out = capsys.readouterr().out
    assert "install-local" in out and "remove" in out
    assert "status" not in out.split("Commands", 1)[-1]


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["update", "--pr"], "--pr requires --all"),
        (["update", "--all", "--pr-title", "T"], "require --pr"),
        (["update", "--all", "--base", "main"], "require --pr"),
        (["update", "x", "--all", "--pr"], "drop the skill argument"),
    ],
)
def test_pr_option_combinations_refuse_before_config(
    argv: list[str], message: str, monkeypatch, capsys
) -> None:
    _forbid_config(monkeypatch)
    assert ticket.main(argv) == 2
    assert message in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [["remove", "x"], ["update", "--all", "--json"], ["--read-status", "--json"]],
)
def test_help_marker_exits_2_before_effects(argv, monkeypatch) -> None:
    _forbid_config(monkeypatch)
    monkeypatch.setenv("COGA_SCRIPT_HELP", "1")
    assert ticket.main(argv) == 2


@pytest.mark.parametrize(("title", "remote"), [("T", "up"), ("--read-status", ""), ("", "up")])
def test_pr_mode_passes_explicit_values_and_prints_summary_json(
    title: str, remote: str, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    seen: dict[str, object] = {}

    def fake_run_pr_update(cfg, **kwargs):
        seen.update(kwargs)
        return STOCK.manager.SkillUpdateSummary(pr_url="https://example.test/pr/1")

    monkeypatch.setattr(ticket, "load_config", lambda **kwargs: object())
    monkeypatch.setattr(ticket, "run_pr_update", fake_run_pr_update)
    code = ticket.main(
        ["update", "--all", "--json", "--pr", "--pr-title", title, "--base", "main",
         "--remote", remote]
    )
    assert code == 0
    assert seen == {"title": title, "base": "main", "remote": remote}
    assert json.loads(capsys.readouterr().out)["pr_url"] == "https://example.test/pr/1"


# --- real alias subprocesses ----------------------------------------------


# A `gh` that installs `--from-local` sources by their declared name and fakes
# the PR commands. Every argv is appended to `$FAKE_GH_LOG`.
FAKE_GH = r'''
import json, os, shutil, sys
from pathlib import Path
args = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\n")
if args == ["skill", "--help"]:
    print("gh skill help")
    raise SystemExit(0)
if args[:2] == ["skill", "install"] and "--from-local" in args:
    source = Path(args[2])
    dest = Path(args[args.index("--dir") + 1])
    name = None
    for line in (source / "SKILL.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("name:"):
            name = line.split(":", 1)[1].strip()
            break
    if len(args) > 3 and not args[3].startswith("-"):
        name = args[3]
    target = dest.joinpath(*name.split("/"))
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    raise SystemExit(0)
if args[:2] == ["skill", "update"]:
    # One `gh skill update --dir <dir> --all <ref>` call: replace the skill
    # with `$FAKE_GH_UPSTREAM/<ref>` when that differs, as gh would.
    ref = args[-1]
    target = Path(args[args.index("--dir") + 1]) / ref
    upstream = Path(os.environ["FAKE_GH_UPSTREAM"]) / ref
    if (upstream / "SKILL.md").read_bytes() == (target / "SKILL.md").read_bytes():
        print("All skills are up to date.", file=sys.stderr)
        raise SystemExit(0)
    shutil.rmtree(target)
    shutil.copytree(upstream, target)
    print("Updated " + ref)
    raise SystemExit(0)
if args[:2] == ["pr", "list"]:
    raise SystemExit(0)
if args[:2] == ["pr", "create"]:
    print("https://github.com/example/repo/pull/7")
    raise SystemExit(0)
print("unexpected gh call: " + " ".join(args), file=sys.stderr)
raise SystemExit(1)
'''


@pytest.fixture
def cli_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Subprocess env for the real CLI: this checkout's `src`, a fake `gh`."""
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir()
    write_executable(bin_dir / "gh", FAKE_GH)
    log = tmp_path / "gh.log"
    log.write_text("", encoding="utf-8")
    monkeypatch.setenv("FAKE_GH_LOG", str(log))
    monkeypatch.setenv("FAKE_GH_UPSTREAM", str(tmp_path / "upstream"))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("PYTHONPATH", str(SRC))
    monkeypatch.setenv("TERM", "dumb")
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    return log


def _coga(*argv: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", *argv],
        cwd=cwd, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


def _git_state(repo) -> tuple[str, str, str]:
    log = repo.coga_os / "log.md"
    return (
        repo.git("status", "--porcelain", "--untracked-files=all"),
        repo.git("rev-parse", "HEAD"),
        log.read_text(encoding="utf-8") if log.exists() else "",
    )


def _skill_bundle(root: Path, name: str, body: str = "Use the tool.\n") -> Path:
    bundle = root / "bundle"
    bundle.mkdir(parents=True)
    (bundle / "SKILL.md").write_text(
        f"---\nname: {name}\n---\n{body}", encoding="utf-8", newline="\n"
    )
    return bundle


def test_skill_status_alias_reads_without_user_agent_or_tty_and_writes_nothing(
    git_repo, cli_env: Path
) -> None:
    (git_repo.coga_os / "skills" / "tools" / "x").mkdir(parents=True)
    (git_repo.coga_os / "skills" / "tools" / "x" / "SKILL.md").write_text(
        "---\nname: tools/x\n---\n", encoding="utf-8", newline="\n"
    )
    (git_repo.coga_os / "coga.local.toml").unlink()  # no configured user
    (git_repo.coga_os / "dirty.md").write_text("dirty\n", encoding="utf-8")
    before = _git_state(git_repo)

    result = subprocess.run(
        [sys.executable, "-m", "coga.cli", "skill-status", "--json"],
        cwd=git_repo.coga_os, capture_output=True, text=True, encoding="utf-8",
        stdin=subprocess.DEVNULL, timeout=120,
    )

    assert result.returncode == 0, result.stderr
    rows = json.loads(result.stdout)  # stdout is only the JSON document
    assert [row["name"] for row in rows if row["name"] == "tools/x"] == ["tools/x"]
    assert _git_state(git_repo) == before


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["skill", "status"], "use `coga skill-status"),
        (["skill-status", "update", "--all"], "read-only"),
    ],
)
def test_refused_spellings_exit_2_and_write_nothing(
    git_repo, cli_env: Path, argv: list[str], message: str
) -> None:
    before = _git_state(git_repo)
    result = _coga(*argv, cwd=git_repo.coga_os)
    assert result.returncode == 2, result.stdout + result.stderr
    assert message in result.stderr
    assert result.stdout.strip() == "" or "Launch:" not in result.stdout
    assert _git_state(git_repo) == before
    assert Path(os.environ["FAKE_GH_LOG"]).read_text(encoding="utf-8") == ""


def test_install_local_resolves_relative_path_against_repo_root_then_remove(
    git_repo, cli_env: Path
) -> None:
    _skill_bundle(git_repo.root, "local-tool")
    caller = git_repo.coga_os / "tasks"
    caller.mkdir(exist_ok=True)

    installed = _coga("skill", "install-local", "bundle", cwd=caller)

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert "→ coga launch bootstrap/skill-manage -- install-local bundle" in installed.stderr
    skill = git_repo.coga_os / "skills" / "local-tool" / "SKILL.md"
    assert skill.is_file()
    calls = [json.loads(line) for line in cli_env.read_text(encoding="utf-8").splitlines()]
    assert calls[-1][:3] == ["skill", "install", str((git_repo.root / "bundle").resolve())]

    git_repo.git("add", "-A")
    git_repo.git("commit", "-q", "-m", "install local-tool")
    log_before = (git_repo.coga_os / "log.md").read_text(encoding="utf-8") if (
        git_repo.coga_os / "log.md").exists() else ""
    removed = _coga("skill", "remove", "local-tool", cwd=git_repo.coga_os)

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert "Removed local-tool" in removed.stdout
    assert not skill.exists()
    assert "D  coga/skills/local-tool/SKILL.md" in git_repo.git("status", "--porcelain") or \
        " D coga/skills/local-tool/SKILL.md" in git_repo.git("status", "--porcelain")
    log_after = (git_repo.coga_os / "log.md").read_text(encoding="utf-8") if (
        git_repo.coga_os / "log.md").exists() else ""
    assert log_after == log_before  # stateless script launches write no audit


def _gh_skill_md(name: str, body: str) -> str:
    return (
        f"---\nname: {name}\nmetadata:\n  github-repo: https://github.com/example/{name}\n"
        f"---\n{body}"
    )


def _gh_skill_repo(git_repo, tmp_path: Path) -> Path:
    """Commit a GitHub-backed skill; return its fake upstream's SKILL.md."""
    skill = git_repo.coga_os / "skills" / "gh-tool" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text(_gh_skill_md("gh-tool", "v1\n"), encoding="utf-8", newline="\n")
    upstream = tmp_path / "upstream" / "gh-tool" / "SKILL.md"
    upstream.parent.mkdir(parents=True)
    upstream.write_text(_gh_skill_md("gh-tool", "v1\n"), encoding="utf-8", newline="\n")
    git_repo.git("add", "-A")
    git_repo.git("commit", "-q", "-m", "install gh-tool")
    git_repo.git("push", "-q", "origin", "main")
    return upstream


def test_weekly_job_plain_mode_parses_the_public_cli_json(
    git_repo, cli_env: Path, tmp_path: Path
) -> None:
    upstream = _gh_skill_repo(git_repo, tmp_path)
    upstream.write_text(_gh_skill_md("gh-tool", "v2\n"), encoding="utf-8", newline="\n")

    payload, cmd = skill_update.run_update_json(cwd=git_repo.coga_os, pr=False, pr_title="T")

    assert cmd[1:] == ["-m", "coga.cli", "skill", "update", "--all", "--json"]
    results = skill_update.parse_results(payload)
    assert [(r.name, r.status, r.changed) for r in results] == [("gh-tool", "updated", True)]
    assert "v2" in (git_repo.coga_os / "skills" / "gh-tool" / "SKILL.md").read_text(
        encoding="utf-8"
    )


def test_weekly_job_pr_mode_opens_a_draft_pr_through_the_public_cli(
    git_repo, cli_env: Path, tmp_path: Path
) -> None:
    upstream = _gh_skill_repo(git_repo, tmp_path)
    upstream.write_text(_gh_skill_md("gh-tool", "v2\n"), encoding="utf-8", newline="\n")

    payload, cmd = skill_update.run_update_json(cwd=git_repo.coga_os, pr=True, pr_title="T")

    assert cmd[-3:] == ["--pr", "--pr-title", "T"]
    assert payload["pr_url"] == "https://github.com/example/repo/pull/7"
    assert [r.status for r in skill_update.parse_results(payload)] == ["updated"]
    assert [v["command"] for v in payload["verification"]] == ["coga validate --json"]
    # Only the skills tree was committed on the shared branch, which was
    # pushed; the caller is back on its branch with the old skill.
    assert git_repo.git("branch", "--show-current").strip() == "main"
    files = git_repo.git(
        "diff", "--name-only", "main", "coga/skill-update", cwd=git_repo.origin
    ).split()
    assert files and all(path.startswith("coga/skills/gh-tool/") for path in files)
    calls = [json.loads(line) for line in cli_env.read_text(encoding="utf-8").splitlines()]
    assert any(call[:3] == ["pr", "create", "--draft"] for call in calls)


def test_weekly_job_pr_mode_maps_an_inner_refusal_to_failure(
    git_repo, cli_env: Path, tmp_path: Path
) -> None:
    upstream = _gh_skill_repo(git_repo, tmp_path)
    skill = git_repo.coga_os / "skills" / "gh-tool" / "SKILL.md"
    skill.write_text(skill.read_text(encoding="utf-8") + "local edit\n", encoding="utf-8")
    upstream.write_text(_gh_skill_md("gh-tool", "v2\n"), encoding="utf-8", newline="\n")

    with pytest.raises(RuntimeError) as caught:
        skill_update.run_update_json(cwd=git_repo.coga_os, pr=True, pr_title="T")

    assert "failed with exit 2" in str(caught.value)
    assert "coga/skills/gh-tool/SKILL.md" in str(caught.value)
    assert "local edit" in skill.read_text(encoding="utf-8")
    assert git_repo.git("branch", "--list", "coga/skill-update").strip() == ""


def test_fork_modules_load_a_copied_directory_then_restore_stock(tmp_path: Path) -> None:
    import shutil
    import sys as _sys

    from skill_manage_helpers import SKILL_MANAGE_DIR, fork_modules

    fork = tmp_path / "skill-manage"
    shutil.copytree(SKILL_MANAGE_DIR, fork, ignore=shutil.ignore_patterns("__pycache__"))
    manager = fork / "skill_manager.py"
    manager.write_text(
        manager.read_text(encoding="utf-8") + "\nFORK_MARK = 'forked'\n", encoding="utf-8"
    )

    with fork_modules(fork) as loaded:
        assert loaded.manager.FORK_MARK == "forked"
        assert loaded.pr.update_skills is loaded.manager.update_skills
        assert loaded.ticket.update_skills is loaded.manager.update_skills
        assert loaded.manager is not STOCK.manager
    assert _sys.modules["skill_manager"] is STOCK.manager
    assert _sys.modules["skill_update_pr"] is STOCK.pr
    assert not hasattr(STOCK.manager, "FORK_MARK")
