from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml
from typer.testing import CliRunner

from coga.blackboard import read_dev_fields, set_dev_fields
from coga.cli import app
from coga.config import load_config
from coga.create import create_task
from coga.task_env import build_task_env, SCRIPT_TASK_ENV
from coga.taskfile import read_blackboard, replace_blackboard
from coga.tasks import read_ticket, resolve_task


_SCRIPTS = Path(__file__).resolve().parents[1] / "src/coga/resources/templates/coga/bootstrap/workflows/_scripts"
_PR_URL = "https://github.com/example/repo/pull/7"


def _script(ref):
    spec = importlib.util.spec_from_file_location("workflow_script", _SCRIPTS / ref / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def git_ticket(git_repo, monkeypatch):
    with (git_repo.coga_os / "coga.local.toml").open("a", encoding="utf-8") as stream:
        stream.write("\n[notification.slack]\nenabled = false\n")
    cfg = load_config(git_repo.coga_os)
    created = create_task(
        cfg=cfg, title="Git workflow", workflow_name="direct/body", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name, status="active",
        description="Do the work.",
    )
    ref = resolve_task(cfg, created["slug"])
    ticket = read_ticket(ref)
    ticket.frontmatter["status"] = "active"
    ticket.write(ref.ticket_path)
    for key, value in build_task_env(cfg, ref, ticket).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv(SCRIPT_TASK_ENV, str(ref.path.resolve()))
    git_repo.git("add", "coga")
    git_repo.git("commit", "-m", "Seed workflow ticket")
    git_repo.git("push", "origin", "main")
    return git_repo, ref


def _dev(ref, **fields):
    replace_blackboard(ref.ticket_path, set_dev_fields(read_blackboard(ref.ticket_path), **fields))


def test_open_branch_creates_and_backfills_without_bumping(git_ticket, monkeypatch):
    repo, ref = git_ticket
    script = _script("git/open-branch")
    monkeypatch.setattr(sys, "argv", ["run.py", "--no-bump"])
    assert script.main() == 0
    first = read_dev_fields(read_blackboard(ref.ticket_path))
    assert first == {"branch": repo.git("branch", "--show-current").strip(), "base": "main", "remote": "origin"}
    assert read_ticket(ref).step == "1 (execute)"

    repo.git("switch", "main")
    replace_blackboard(ref.ticket_path, set_dev_fields("\n", branch=first["branch"]))
    monkeypatch.setattr(sys, "argv", ["run.py", "--no-bump", "--base", "main"])
    assert script.main() == 0
    assert read_dev_fields(read_blackboard(ref.ticket_path)) == first


def test_open_branch_does_not_stack_on_another_ticket_branch(git_ticket, monkeypatch):
    repo, ref = git_ticket
    main_tip = repo.git("rev-parse", "main").strip()
    repo.git("switch", "-c", "coga/other-ticket")
    (repo.root / "other.txt").write_text("other ticket's work", encoding="utf-8")
    repo.git("add", "other.txt")
    repo.git("commit", "-m", "Other ticket's work")
    repo.git("remote", "set-head", "origin", "main")

    monkeypatch.setattr(sys, "argv", ["run.py", "--no-bump"])
    assert _script("git/open-branch").main() == 0

    fields = read_dev_fields(read_blackboard(ref.ticket_path))
    assert fields["base"] == "main"
    assert fields["branch"] != "coga/other-ticket"
    assert repo.git("branch", "--show-current").strip() == fields["branch"]
    assert repo.git("rev-parse", "HEAD").strip() == main_tip
    assert not (repo.root / "other.txt").exists()


def _on_other_ticket_branch(repo):
    repo.git("switch", "-c", "coga/other-ticket")
    repo.git("remote", "set-head", "origin", "main")


def test_open_branch_carries_a_ticket_the_base_lacks(git_ticket, monkeypatch):
    repo, ref = git_ticket
    rel = ref.ticket_path.relative_to(repo.root).as_posix()
    _on_other_ticket_branch(repo)
    repo.git("switch", "main")
    repo.git("rm", "-q", rel)
    repo.git("commit", "-qm", "Ticket exists only on the other ticket's branch")
    main_tip = repo.git("rev-parse", "main").strip()
    repo.git("switch", "coga/other-ticket")
    source = ref.ticket_path.read_text(encoding="utf-8")

    monkeypatch.setattr(sys, "argv", ["run.py", "--no-bump"])
    assert _script("git/open-branch").main() == 0

    assert repo.git("rev-parse", "HEAD").strip() == main_tip
    fields = read_dev_fields(read_blackboard(ref.ticket_path))
    assert fields["base"] == "main"
    assert fields["branch"] == repo.git("branch", "--show-current").strip()
    assert ref.ticket_path.read_text(encoding="utf-8").startswith(source.split("<!-- coga:blackboard -->")[0])


def test_open_branch_keeps_live_ticket_over_an_older_base_copy(git_ticket, monkeypatch):
    repo, ref = git_ticket
    _on_other_ticket_branch(repo)
    replace_blackboard(
        ref.ticket_path, read_blackboard(ref.ticket_path) + "\nLive note from the other branch.\n",
    )
    repo.git("commit", "-qam", "Ticket state on the other ticket's branch")
    with ref.ticket_path.open("a", encoding="utf-8") as stream:
        stream.write("Uncommitted live note.\n")

    monkeypatch.setattr(sys, "argv", ["run.py", "--no-bump"])
    assert _script("git/open-branch").main() == 0

    text = ref.ticket_path.read_text(encoding="utf-8")
    assert "Live note from the other branch." in text
    assert "Uncommitted live note." in text
    assert read_dev_fields(read_blackboard(ref.ticket_path))["base"] == "main"


def test_open_branch_failed_switch_leaves_the_ticket_in_place(git_ticket, monkeypatch):
    repo, ref = git_ticket
    _on_other_ticket_branch(repo)
    with ref.ticket_path.open("a", encoding="utf-8") as stream:
        stream.write("Uncommitted live note.\n")
    before = ref.ticket_path.read_bytes()
    script = _script("git/open-branch")
    monkeypatch.setattr(script, "fresh_branch_name", lambda slug, remote: "bad..name")

    monkeypatch.setattr(sys, "argv", ["run.py", "--no-bump"])
    assert script.main() != 0

    assert repo.git("branch", "--show-current").strip() == "coga/other-ticket"
    assert ref.ticket_path.read_bytes() == before


def test_open_branch_refuses_to_overwrite_staged_ticket_changes(git_ticket, monkeypatch, capsys):
    repo, ref = git_ticket
    _on_other_ticket_branch(repo)
    rel = ref.ticket_path.relative_to(repo.root).as_posix()
    with ref.ticket_path.open("a", encoding="utf-8") as stream:
        stream.write("Staged ticket note.\n")
    repo.git("add", rel)
    with ref.ticket_path.open("a", encoding="utf-8") as stream:
        stream.write("Unstaged ticket note.\n")
    before = ref.ticket_path.read_bytes()
    staged = repo.git("show", f":{rel}")

    monkeypatch.setattr(sys, "argv", ["run.py", "--no-bump"])
    assert _script("git/open-branch").main() == 2

    assert "Commit or unstage the ticket changes" in capsys.readouterr().err
    assert repo.git("branch", "--show-current").strip() == "coga/other-ticket"
    assert ref.ticket_path.read_bytes() == before
    assert repo.git("show", f":{rel}") == staged


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes and symlinks")
def test_open_branch_preserves_directory_ticket_attachment_metadata(git_ticket, monkeypatch):
    repo, _ = git_ticket
    _on_other_ticket_branch(repo)
    cfg = load_config(repo.coga_os)
    created = create_task(
        cfg=cfg, title="Ticket with attachments", workflow_name="direct/body", contexts=[],
        owner=cfg.current_user, agent=cfg.default_agent().name, status="active",
        description="Do the work.",
    )
    ref = resolve_task(cfg, created["slug"])
    attachment = ref.ticket_path.parent / "helper"
    attachment.write_text("attachment\n", encoding="utf-8")
    attachment.chmod(0o755)
    link = ref.ticket_path.parent / "linked-helper"
    link.symlink_to(attachment.name)
    repo.git("add", str(ref.ticket_path.parent))
    repo.git("commit", "-m", "Record directory ticket and attachments")
    empty = ref.ticket_path.parent / "empty"
    empty.mkdir()
    monkeypatch.setenv("COGA_TASK_TICKET", str(ref.ticket_path))
    monkeypatch.setenv("COGA_TASK_SLUG", ref.id_slug)

    monkeypatch.setattr(sys, "argv", ["run.py", "--no-bump"])
    assert _script("git/open-branch").main() == 0

    assert attachment.stat().st_mode & 0o111 == 0o111
    assert link.is_symlink() and link.readlink() == Path(attachment.name)
    assert empty.is_dir()
    assert repo.git("rev-parse", "HEAD") == repo.git("rev-parse", "main")


def test_open_branch_git_error_does_not_bump(git_ticket, monkeypatch):
    repo, ref = git_ticket
    _dev(ref, branch="missing", base="main", remote="origin")
    monkeypatch.setattr(sys, "argv", ["run.py"])
    assert _script("git/open-branch").main() != 0
    assert repo.git("branch", "--show-current").strip() == "main"
    assert read_ticket(ref).step == "1 (execute)"


@pytest.mark.parametrize("mode", ["create", "reuse", "draft", "closed", "wrong-base", "retry", "retry-create", "stale"])
def test_push_and_open_pr(git_ticket, monkeypatch, mode):
    repo, ref = git_ticket
    repo.git("switch", "-c", "work")
    _dev(ref, branch="work", base="main", remote="origin")
    base = repo.git("rev-parse", "main").strip()
    source = repo.root / "change.txt"
    source.write_text("reviewed change", encoding="utf-8")
    repo.git("add", "change.txt")
    repo.git("commit", "-m", "Implement reviewed change")
    head = repo.git("rev-parse", "HEAD").strip()
    receipt = {"head": head, "base": base, "status": "passed", "detail": "Verified."}
    preparation = {
        "head": head, "base": base, "author": "codex", "author_evidence": "Implement session.",
        "title": "Add a change", "depth": "skim", "rationale": "Bounded change.",
        "implementation": "Add change.txt.", "deviations": "None.", "limitations": "None.",
        "files": {"change.txt": "The implementation."},
        "review": {**receipt, "kind": "independent", "reviewer": "claude"},
        "checks": [{**receipt, "command": "pytest"}],
    }
    replace_blackboard(
        ref.ticket_path, read_blackboard(ref.ticket_path).rstrip()
        + "\n\n## PR\n\n```yaml\n" + yaml.safe_dump(preparation) + "```\n",
    )
    if mode == "stale":
        source.write_text("unreviewed change", encoding="utf-8")
        repo.git("commit", "-m", "Change reviewed file", "--", "change.txt")
        source.write_text("reviewed change", encoding="utf-8")
        repo.git("commit", "-m", "Restore reviewed file", "--", "change.txt")
    other_ticket = repo.coga_os / "tasks" / "other-ticket" / "ticket.md"
    if mode == "create":
        # Another ticket's uncommitted edit in the shared checkout.
        other_ticket.parent.mkdir(parents=True)
        other_ticket.write_text("---\ntitle: Other\n---\n", encoding="utf-8")
    script = _script("git/push-and-open-pr")
    real_run = subprocess.run
    real_output = subprocess.check_output
    calls = []
    exists = mode not in {"create", "retry", "retry-create", "stale"}
    fail_push = mode == "retry"
    actual_pushes = 0

    def run(args, *positional, **kwargs):
        nonlocal actual_pushes, fail_push
        if args[:3] == ["gh", "pr", "view"]:
            calls.append("view")
            if not exists:
                return subprocess.CompletedProcess(args, 1, "", 'no pull requests found for branch "work"')
            data = dict(url=_PR_URL, state="CLOSED" if mode == "closed" else "OPEN",
                        baseRefName="other" if mode == "wrong-base" else "main",
                        isDraft=mode == "draft")
            return subprocess.CompletedProcess(args, 0, json.dumps(data), "")
        if args[:3] == ["gh", "pr", "ready"]:
            calls.append("ready")
            return subprocess.CompletedProcess(args, 0)
        if args[:2] == ["git", "push"]:
            actual_pushes += 1
            if fail_push and actual_pushes == 1:
                fail_push = False
                raise subprocess.CalledProcessError(1, args)
        return real_run(args, *positional, **kwargs)

    def output(args, *positional, **kwargs):
        nonlocal exists
        if args[:3] == ["gh", "pr", "create"]:
            calls.append("create")
            if mode == "retry-create" and calls.count("create") == 1:
                raise subprocess.CalledProcessError(1, args)
            exists = True
            body = Path(args[args.index("--body-file") + 1]).read_text(encoding="utf-8")
            assert "## Checks" in body
            # Ticket state never rides the code branch.
            assert ref.ticket_path.relative_to(repo.root).as_posix() not in body
            assert "Unexplained path:" not in body
            if mode == "stale":
                assert "Stale preparation:" in body
                assert "**stale**" in body
            else:
                assert "Publication evidence gaps:" not in body
                assert "**passed**" in body
            return _PR_URL + "\n"
        return real_output(args, *positional, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "check_output", output)
    if mode in {"closed", "wrong-base"}:
        assert script.main() != 0
        assert read_ticket(ref).step == "1 (execute)"
        return
    if mode == "retry":
        assert script.main() == 1
        assert read_ticket(ref).step == "1 (execute)"
    if mode == "retry-create":
        assert script.main() == 2
        assert read_ticket(ref).step == "1 (execute)"
    assert script.main() == 0
    assert read_dev_fields(read_blackboard(ref.ticket_path))["pr"] == _PR_URL
    assert read_ticket(ref).status == "done"
    assert calls.count("create") == (2 if mode == "retry-create" else int(mode in {"create", "retry", "stale"}))
    assert ("ready" in calls) == (mode == "draft")
    assert repo.git("rev-parse", "HEAD").strip() == repo.git("rev-parse", "work", cwd=repo.origin).strip()
    if mode == "create":
        # It neither blocked the PR nor rode along on the branch.
        assert other_ticket.is_file()
        assert "other-ticket.md" not in repo.git("ls-tree", "-r", "--name-only", "work", cwd=repo.origin)


@pytest.mark.parametrize("condition, message", [
    ("missing", "Missing ## Dev fields"),
    ("mismatch", "disagrees with recorded branch"),
    ("same-base", "ticket branch and base must be different"),
    ("dirty", "Commit your work first"),
])
def test_pr_script_refuses_before_mutating(git_ticket, condition, message, capsys):
    repo, ref = git_ticket
    if condition != "missing":
        _dev(ref, branch="other" if condition == "mismatch" else "main",
             base="main" if condition == "same-base" else "base", remote="origin")
    if condition == "dirty":
        (repo.root / "dirty.txt").write_text("local edit", encoding="utf-8")
    head = repo.git("rev-parse", "HEAD")
    assert _script("git/push-and-open-pr").main() == 2
    assert message in capsys.readouterr().err
    assert repo.git("rev-parse", "HEAD") == head


def _gh_calls(monkeypatch, *, create_fails=False, delete_fails=False):
    """Stub `gh` and a failing remote branch delete; record what ran."""
    real_run, real_output = subprocess.run, subprocess.check_output
    calls = []

    def run(args, *positional, **kwargs):
        if args[:3] == ["gh", "pr", "view"]:
            calls.append("view")
            return subprocess.CompletedProcess(args, 1, "", 'no pull requests found for branch "work"')
        if args[:2] == ["git", "push"] and "--delete" in args:
            calls.append("delete-remote")
            if delete_fails:
                return subprocess.CompletedProcess(args, 1)
        return real_run(args, *positional, **kwargs)

    def output(args, *positional, **kwargs):
        if args[:3] == ["gh", "pr", "create"]:
            calls.append("create")
            if create_fails:
                raise subprocess.CalledProcessError(1, args)
            return _PR_URL + "\n"
        return real_output(args, *positional, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "check_output", output)
    return calls


def test_pr_script_closes_a_state_only_branch_and_warns_on_failed_delete(git_ticket, monkeypatch, capsys):
    repo, ref = git_ticket
    repo.git("switch", "-c", "work")
    _dev(ref, branch="work", base="main", remote="origin")
    # The same state was published separately. Only the fetch sees it.
    other = repo.coga_os / "tasks" / "other-ticket" / "ticket.md"
    other.parent.mkdir(parents=True)
    other.write_text("---\ntitle: Other\n---\n", encoding="utf-8")
    repo.git("add", str(other))
    repo.git("commit", "-m", "Edit another ticket")
    repo.push_competing_commit(other.relative_to(repo.root).as_posix(), other.read_text(encoding="utf-8"))
    calls = _gh_calls(monkeypatch, delete_fails=True)
    assert _script("git/push-and-open-pr").main() == 0
    assert read_ticket(ref).status == "done"
    assert "pr: none (no diff; deliverables on main)" in read_blackboard(ref.ticket_path)
    assert "view" not in calls and "create" not in calls
    assert not repo.git("ls-remote", "--heads", "origin", "work").strip()
    # This workflow has no `exit` script, so the checkout stays on `work` and
    # the local delete fails too; both failures only warn.
    err = capsys.readouterr().err
    assert "warning: `git branch -D -- work` failed" in err
    assert "warning: `git push --quiet --delete -- origin refs/heads/work` failed" in err
    log = (ref.path / "events.log").read_text(encoding="utf-8")
    assert "no PR diff; deliverables already on main; see blackboard" in log


@pytest.mark.parametrize("create_fails", [False, True])
def test_pr_script_opens_a_pr_when_any_commit_leaves_ticket_state(git_ticket, monkeypatch, capsys, create_fails):
    repo, ref = git_ticket
    repo.git("switch", "-c", "work")
    _dev(ref, branch="work", base="main", remote="origin")
    # The net diff is empty, but a commit touched code: not closed.
    (repo.root / "change.txt").write_text("change", encoding="utf-8")
    repo.git("add", "change.txt")
    repo.git("commit", "-m", "Add change")
    repo.git("rm", "-q", "change.txt")
    repo.git("commit", "-m", "Revert change")
    calls = _gh_calls(monkeypatch, create_fails=create_fails)
    code = _script("git/push-and-open-pr").main()
    assert calls[:2] == ["view", "create"]
    assert "delete-remote" not in calls
    if create_fails:
        assert code == 2
        assert read_ticket(ref).status == "active"
        err = capsys.readouterr().err
        assert "`gh pr create` failed for `work` into `main`" in err
        assert f"coga mark done {ref.id_slug}" in err
    else:
        assert code == 0
        assert read_dev_fields(read_blackboard(ref.ticket_path))["pr"] == _PR_URL


def test_pr_script_preserves_a_leading_newline_in_a_non_state_path(git_ticket, monkeypatch):
    repo, ref = git_ticket
    repo.git("switch", "-c", "work")
    _dev(ref, branch="work", base="main", remote="origin")
    # Use the index so the host filesystem need not support this filename.
    path = "\ncoga/tasks/file"
    blob = repo.git("hash-object", "-w", str(ref.ticket_path)).strip()
    repo.git("update-index", "--add", "--cacheinfo", "100644", blob, path)
    repo.git("commit", "-m", "Add a path outside Coga")
    repo.git("update-index", "--force-remove", "--", path)
    repo.git("commit", "-m", "Remove that path")
    calls = _gh_calls(monkeypatch)
    assert _script("git/push-and-open-pr").main() == 0
    assert calls == ["view", "create"]


def test_merge_script_checks_every_post_review_commit(git_ticket):
    repo, ref = git_ticket
    repo.git("switch", "-c", "work")
    script = _script("code/merge-pr")
    reviewed = repo.git("rev-parse", "HEAD").strip()
    _dev(ref, reviewed=reviewed)
    ticket = ref.ticket_path.relative_to(repo.root).as_posix()
    repo.git("commit", "--only", "-m", "Record review", "--", ticket)
    script.verify_reviewed_tree(str(repo.root), reviewed, repo.git("rev-parse", "HEAD").strip(), (ticket, "coga/log.md"))
    path = repo.root / "extra.txt"
    path.write_text("change", encoding="utf-8")
    repo.git("add", "extra.txt")
    repo.git("commit", "-m", "Unreviewed change")
    repo.git("rm", "extra.txt")
    repo.git("commit", "-m", "Restore reviewed tree")
    with pytest.raises(ValueError, match="extra.txt"):
        script.verify_reviewed_tree(str(repo.root), reviewed, repo.git("rev-parse", "HEAD").strip(), (ticket, "coga/log.md"))


def test_bump_changes_local_ticket_and_log_without_committing(git_ticket):
    repo, ref = git_ticket
    original_head = repo.git("rev-parse", "HEAD")
    result = CliRunner().invoke(app, ["bump", ref.id_slug])
    assert result.exit_code == 0, result.output
    assert read_ticket(ref).status == "done"
    assert repo.git("rev-parse", "HEAD") == original_head
    changed = {line[3:] for line in repo.git("status", "--porcelain").splitlines()}
    events = (ref.path / "events.log").relative_to(repo.root).as_posix()
    assert changed == {ref.ticket_path.relative_to(repo.root).as_posix(), events}


def test_legacy_implement_dispatch_stays_on_its_step(git_ticket, monkeypatch):
    from coga import launch as launch_module
    from coga.repl_supervisor import ReplOutcome

    repo, ref = git_ticket
    ticket = read_ticket(ref)
    ticket.frontmatter["workflow"] = {
        "name": "code/with-review",
        "steps": [{
            "name": "implement", "contexts": ["coga/steps/code/implement"], "assignee": "agent",
            "checkout": "create-or-reuse", "requires": "branch",
        }],
    }
    ticket.frontmatter["step"] = "1 (implement)"
    ticket.write(ref.ticket_path)
    repo.git("add", "coga")
    repo.git("commit", "-m", "Seed legacy snapshot")
    monkeypatch.setattr(launch_module, "interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr(launch_module.shutil, "which", lambda name: name)

    def implement(cmd, env, **kwargs):
        subprocess.run(
            [sys.executable, str(_SCRIPTS / "git/open-branch/run.py"), "--no-bump"],
            env=env, check=True,
        )
        return ReplOutcome(0, "natural")

    monkeypatch.setattr(launch_module, "run_with_done_marker", implement)
    result = CliRunner().invoke(app, ["launch", ref.id_slug])
    assert result.exit_code == 0, result.output
    assert read_ticket(ref).step == "1 (implement)"
    branch = read_dev_fields(read_blackboard(ref.ticket_path))["branch"]
    assert repo.git("branch", "--show-current").strip() == branch


def test_merge_script_merges_the_reviewed_head_then_finishes(git_ticket, monkeypatch):
    repo, ref = git_ticket
    repo.git("switch", "-c", "work")
    reviewed = repo.git("rev-parse", "HEAD").strip()
    _dev(ref, branch="work", base="main", remote="origin", reviewed=reviewed, pr=_PR_URL)
    script = _script("code/merge-pr")
    run_command = subprocess.run
    output_command = subprocess.check_output
    calls = []

    def output(argv, *args, **kwargs):
        if argv[:3] == ["gh", "pr", "view"]:
            calls.append("view")
            head = repo.git("rev-parse", "work", cwd=repo.origin).strip()
            assert head == reviewed
            assert read_ticket(ref).status != "done"
            return json.dumps({
                "state": "OPEN", "isDraft": False, "baseRefName": "main",
                "headRefOid": head, "statusCheckRollup": [{}],
            })
        if argv[:3] == ["gh", "repo", "view"]:
            calls.append("method")
            return json.dumps({"viewerDefaultMergeMethod": "REBASE", "rebaseMergeAllowed": True})
        return output_command(argv, *args, **kwargs)

    def run(argv, *args, **kwargs):
        if argv[:3] == ["gh", "pr", "checks"]:
            calls.append("checks")
            assert argv[3:] == [_PR_URL, "--watch", "--fail-fast"]
            return subprocess.CompletedProcess(argv, 0)
        if argv[:3] == ["gh", "pr", "merge"]:
            calls.append("merge")
            head = repo.git("rev-parse", "work", cwd=repo.origin).strip()
            assert argv[3:] == [_PR_URL, "--rebase", "--match-head-commit", head]
            return subprocess.CompletedProcess(argv, 0)
        if "bump" in argv:
            calls.append("bump")
        return run_command(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "check_output", output)
    monkeypatch.setattr(subprocess, "run", run)
    assert script.main() == 0
    # The final bump (which runs the workflow's exit script) comes last.
    assert calls == ["view", "checks", "method", "merge", "bump"]
    assert read_ticket(ref).status == "done"


def test_pr_preparation_ignores_a_trailing_section_separator():
    """`coga block` appends `## Blockers` after `## PR` with a `---` rule."""
    from coga.blackboard import append_to_section_text

    region = "## PR\n\n```yaml\ntitle: Fix it\nauthor: claude\n```\n"
    region = append_to_section_text(region, "Blockers", "- [ ] ask")
    assert "```\n\n---\n\n## Blockers" in region

    data = _script("git/push-and-open-pr")._preparation(region, "")

    assert data == {"title": "Fix it", "author": "claude"}


@pytest.mark.parametrize("before, after", [
    ("Notes before the receipts.\n", ""),
    ("", "\nNotes after the receipts."),
    ("", "\n```yaml\ntitle: Second block\n```"),
])
def test_pr_preparation_refuses_mixed_receipts(before: str, after: str) -> None:
    script = _script("git/push-and-open-pr")
    region = f"## PR\n\n{before}```yaml\ntitle: Fix it\n```{after}\n"

    with pytest.raises(script.OpenPrError):
        script._preparation(region, "")


def test_pr_preparation_keeps_prose_only_as_legacy() -> None:
    script = _script("git/push-and-open-pr")
    prose = "Ran the suite. See the ```yaml example in the guide."

    assert script._preparation(f"## PR\n\n{prose}\n", "") == {"legacy": prose}


def _presentation(changes, description="Do the work.\n"):
    from types import SimpleNamespace

    files = {path: "Changed." for _, names in changes for path in names}
    blackboard = "## PR\n\n```yaml\n" + yaml.safe_dump({"title": "Change", "files": files}) + "```\n"
    above = f"## Description\n\n{description}"
    return _script("git/push-and-open-pr")._pr_presentation(
        SimpleNamespace(title="Ticket"), blackboard, above, "v1/ticket",
        head="h" * 40, base="b" * 40, changes=changes,
    )


def test_pr_file_table_lists_every_path_up_to_fifty():
    _, body = _presentation([("M", ["src/a.py"]), ("R100", ["old.md", "docs/new.md"])])

    assert "## Changed files\n\n| Path | Change |\n| --- | --- |\n" in body
    assert "| <code>src/a.py</code> | M |" in body
    assert "| <code>old.md</code> | R100 |\n| <code>docs/new.md</code> | R100 |" in body
    assert "lists every path" not in body


def test_pr_fifty_paths_keep_the_original_body_size_fallback():
    changes = [("A", [f"pkg/file{i}.txt"]) for i in range(50)]
    _, sample = _presentation(changes, "\n")
    description = "x" * (65536 - len(sample))

    _, full = _presentation(changes, description + "\n")
    assert len(full) == 65536
    assert "| Path | Change |" in full

    _, grouped = _presentation(changes, description + "x\n")
    assert len(grouped) <= 65536
    assert (
        "## Changed files\n\nGrouped by directory to fit GitHub's 65536-character body limit; "
        f"`git diff --name-status {'b' * 40}...{'h' * 40}` lists every path.\n\n"
        "| Directory | Paths (by change) |\n| --- | --- |\n| <code>pkg/</code> | 50 (A×50) |"
    ) in grouped


def test_pr_file_table_groups_long_diffs_by_directory():
    changes = [("A", [f"pkg{d}/f{i}.txt"]) for d in range(3) for i in range(20)]

    _, body = _presentation(changes + [("M", ["pkg0/z.txt"])])

    assert f"61 paths, grouped by directory; `git diff --name-status {'b' * 40}...{'h' * 40}`" in body
    assert "| <code>pkg0/</code> | 21 (A×20, M×1) |" in body
    assert "| <code>pkg2/</code> | 20 (A×20) |" in body
    assert "pkg0/f0.txt" not in body.partition("## Changed files")[2]


def test_pr_file_table_is_omitted_when_grouping_stays_long():
    """~2,000 paths under ~1,100 leaf directories plus a ~40 KB snapshot."""
    changes = [
        ("A", [f"results/campaign-{run % 7}/fork-{run:04d}/{name}"])
        for run in range(1100) for name in ("summary.json", "raw.log")[: 1 + (run < 900)]
    ]
    assert len(changes) == 2000

    _, body = _presentation(changes, "x" * 40_000 + "\n")

    assert len(body) <= 65536
    assert "2000 paths in 1100 directories; table omitted. `git diff --name-status" in body
    assert "fork-0001" not in body
    assert body.startswith("<!-- coga:pr:v1 title=") and body.endswith("<!-- /coga:pr -->\n")


def test_pr_body_over_the_limit_names_its_largest_part():
    with pytest.raises(ValueError) as raised:
        _presentation([("M", ["a.py"])], "x" * 70_000 + "\n")

    message = str(raised.value)
    assert "GitHub allows 65536. Largest part: the ticket snapshot (title, Description and Context)" in message
    assert "Sizes: ticket snapshot (title, Description and Context) " in message
    assert ", changed-files section " in message
    assert ", preparation prose and check receipts " in message
    assert "Shorten the ticket snapshot (title, Description and Context) and rerun." in message
