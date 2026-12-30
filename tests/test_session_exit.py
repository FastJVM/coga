"""Session-end publication (`git/session-exit`) against real repos and bare remotes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from dataclasses import replace
from pathlib import Path

import pytest

import coga.session as session
from coga import logfile
from coga.config import load_config
from coga.paths import logs_dir
from packaged import session_publish
from packaged.session_publish import PublishRefused, SessionPublishError, publish_session

SRC = Path(__file__).resolve().parents[1] / "src"
HINT = "run `coga sync` to retry"


# --- fixtures and helpers ------------------------------------------------------


@pytest.fixture
def sx(git_repo):
    repo = git_repo
    with (repo.root / ".gitignore").open("a", encoding="utf-8") as stream:
        stream.write("coga/.coga/\n")
    with (repo.coga_os / "coga.local.toml").open("a", encoding="utf-8") as stream:
        stream.write("\n[notification.slack]\nenabled = false\n")
    repo.git("add", "-A")
    repo.git("commit", "-qm", "Ignore run state")
    repo.git("push", "-q", "origin", "main")
    return repo


def _env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("COGA_") or k == "COGA_SYSTEM_TMPDIR"}
    env["PYTHONPATH"] = str(SRC)
    env.pop("SLACK_WEBHOOK_URL", None)
    env.update(extra)
    return env


def _coga(repo, *args: str, cwd: Path | None = None, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "coga.cli", *args], cwd=cwd or repo.coga_os,
        env=_env(**env), encoding="utf-8", capture_output=True,
    )


def _remote(repo, *args: str) -> str:
    return subprocess.run(["git", "--git-dir", str(repo.origin), *args], encoding="utf-8",
                          capture_output=True, check=True).stdout


def _remote_files(repo, prefix: str = "coga") -> set[str]:
    return set(_remote(repo, "ls-tree", "-r", "--name-only", "main", "--", prefix).split())


def _remote_show(repo, rel: str) -> str:
    return _remote(repo, "show", f"main:{rel}")


def _remote_head(repo) -> str:
    return _remote(repo, "rev-parse", "main").strip()


def _status(repo, path: str = "coga") -> str:
    return repo.git("status", "--porcelain", "--untracked-files=all", "--", path)


def _clone(repo, tmp_path: Path, name: str = "other") -> Path:
    other = tmp_path / name
    subprocess.run(["git", "clone", "-q", str(repo.origin), str(other)], check=True)
    for key, value in (("user.email", "o@example.com"), ("user.name", "Other"),
                       ("commit.gpgsign", "false")):
        subprocess.run(["git", "-C", str(other), "config", key, value], check=True)
    return other


def _commit_in(clone: Path, rel: str, text: str | None, message: str = "remote change") -> None:
    path = clone / rel
    if text is None:
        subprocess.run(["git", "-C", str(clone), "rm", "-rq", rel], check=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        subprocess.run(["git", "-C", str(clone), "add", rel], check=True)
    subprocess.run(["git", "-C", str(clone), "commit", "-qm", message], check=True)
    subprocess.run(["git", "-C", str(clone), "pull", "-q", "--rebase", "origin", "main"], check=True)
    subprocess.run(["git", "-C", str(clone), "push", "-q", "origin", "HEAD:main"], check=True)


def _ticket(repo, slug: str, *, log: str | None = "2026-01-01 00:00 v1 [x] [system] created\n",
            body: str = "Body.\n") -> Path:
    """Commit and push a minimal ticket directory; return its directory."""
    directory = repo.coga_os / "tasks" / slug
    directory.mkdir(parents=True)
    (directory / "ticket.md").write_text(
        f"---\ntitle: {slug}\nstatus: active\nowner: marc\n---\n\n## Description\n\n{body}"
        "\n<!-- coga:blackboard -->\n", encoding="utf-8")
    if log is not None:
        (directory / "events.log").write_text(log.replace("[x]", f"[{slug}]"), encoding="utf-8")
    repo.git("add", "-A", "--", str(directory))
    repo.git("commit", "-qm", f"add {slug}")
    repo.git("push", "-q", "origin", "main")
    return directory


def _rel(repo, path: Path) -> str:
    return path.resolve().relative_to(repo.root.resolve()).as_posix()


def _publish(repo) -> session_publish.PublishResult:
    return publish_session(repo.coga_os)


def _stub(repo, title: str = "A stub") -> subprocess.CompletedProcess[str]:
    return _coga(repo, "create", title, "--description", "Something to do.")


# --- 1, 5: new tickets -----------------------------------------------------------


def test_create_publishes_the_ticket_and_leaves_base_clean(sx):
    result = _stub(sx)
    assert result.returncode == 0, result.stderr
    assert any(p.endswith("/a-stub/ticket.md") for p in _remote_files(sx)), _remote_files(sx)
    assert _status(sx) == ""
    assert sx.git("rev-parse", "main").strip() == _remote_head(sx)
    assert _remote(sx, "log", "-1", "--format=%s", "main").strip() == "coga: session state"
    assert "git switch" not in result.stderr


def test_create_on_a_feature_branch_publishes_without_touching_the_branch(sx):
    sx.git("checkout", "-qb", "feature")
    (sx.root / "code.py").write_text("x = 1\n", encoding="utf-8")
    sx.git("add", "code.py")
    sx.git("commit", "-qm", "feature work")
    head = sx.git("rev-parse", "HEAD").strip()
    result = _stub(sx)
    assert result.returncode == 0, result.stderr
    assert sx.git("rev-parse", "HEAD").strip() == head
    assert sx.git("branch", "--show-current").strip() == "feature"
    assert any(p.endswith("/a-stub/ticket.md") for p in _remote_files(sx))
    assert "code.py" not in _remote(sx, "ls-tree", "--name-only", "main")
    # The local base follows with update-ref.
    assert sx.git("rev-parse", "main").strip() == _remote_head(sx)
    # The new ticket still blocks `git switch main`; the note says how to clear it.
    hint = next(line for line in result.stderr.splitlines() if "git switch main" in line)
    assert "`feature` still shows 2 published path(s)" in hint, hint
    assert "git clean -fx -- coga/tasks/" in hint and "/a-stub/ticket.md" in hint, hint
    assert "git restore" not in hint, hint
    command = hint.split("repository root: ", 1)[1].removesuffix(" (megalaunch does this itself)")
    subprocess.run(command, shell=True, cwd=sx.root, check=True, capture_output=True)
    assert sx.git("branch", "--show-current").strip() == "main"
    assert _status(sx) == ""


def test_nested_sync_on_a_feature_branch_repeats_the_switch_hint(sx):
    sx.git("checkout", "-qb", "feature")
    assert _stub(sx).returncode == 0
    remote_head = _remote_head(sx)
    # Nothing is left to push, but the published paths still block `git switch main`.
    result = _coga(sx, "sync", COGA_SESSION_ROOT=str(sx.coga_os.resolve()))
    assert result.returncode == 0, result.stderr
    assert _remote_head(sx) == remote_head
    assert "session-exit: published" not in result.stderr, result.stderr
    hint = next(line for line in result.stderr.splitlines() if "git switch main" in line)
    assert "`feature` still shows 2 published path(s)" in hint, hint
    assert sx.git("branch", "--show-current").strip() == "feature"


def test_sync_leaves_a_stranded_ticket_branch_for_the_base(sx, tmp_path):
    (sx.root / "context.md").write_text("v1\n", encoding="utf-8")
    sx.git("add", "context.md")
    sx.git("commit", "-qm", "context v1")
    sx.git("push", "-q", "origin", "main")
    sx.git("checkout", "-qb", "feature")
    (sx.root / "scratch.txt").write_text("mine\n", encoding="utf-8")
    assert _stub(sx).returncode == 0
    # The same context edit lands on the base from elsewhere, as when an
    # agent commits to the base without leaving the ticket branch.
    (sx.root / "context.md").write_text("v2\n", encoding="utf-8")
    _commit_in(_clone(sx, tmp_path), "context.md", "v2\n")
    sx.git("fetch", "-q", "origin")
    sx.git("branch", "-f", "main", "origin/main")
    result = _coga(sx, "sync")
    assert result.returncode == 0, result.stderr
    assert "switched from `feature` to `main`" in result.stderr, result.stderr
    assert "git switch main" not in result.stderr, result.stderr
    assert sx.git("branch", "--show-current").strip() == "main"
    assert (sx.root / "context.md").read_text(encoding="utf-8") == "v2\n"
    # The other changes stay on the branch, even one the base also holds.
    assert not (sx.root / "scratch.txt").exists()
    assert sx.git("show", "feature:scratch.txt") == "mine\n"
    assert sx.git("show", "feature:context.md") == "v2\n"
    assert _status(sx) == ""


# --- sync from a shell: every other change -----------------------------------------


def _seed(sx) -> str:
    """Track one file of each kind on the base; return the contexts directory."""
    contexts = sx.root / "docs" / "contexts"
    contexts.mkdir(parents=True, exist_ok=True)
    (contexts / "a.md").write_text("v1\n", encoding="utf-8")
    for name in ("code.py", "gone.py", "staged.py"):
        (sx.root / name).write_text("v1\n", encoding="utf-8")
    return _rel(sx, contexts)


def _push_all(sx) -> None:
    sx.git("add", "-A")
    sx.git("commit", "-qm", "seed")
    sx.git("push", "-q", "origin", "main")


def _edit_everything(sx, contexts: str) -> list[str]:
    (sx.root / contexts / "a.md").write_text("v2\n", encoding="utf-8")
    (sx.root / "code.py").write_text("v2\n", encoding="utf-8")
    (sx.root / "gone.py").unlink()
    (sx.root / "staged.py").write_text("v2\n", encoding="utf-8")
    sx.git("add", "staged.py")
    (sx.root / "new [1].txt").write_text("new\n", encoding="utf-8")
    (sx.root / "ignored.tmp").write_text("no\n", encoding="utf-8")
    return sorted([f"{contexts}/a.md", "code.py", "gone.py", "staged.py", "new [1].txt"])


def _pending_ticket(sx) -> Path:
    note = sx.coga_os / "tasks" / "note.md"
    note.write_text("n\n", encoding="utf-8")
    return note


def _committed(repo, rev: str) -> list[str]:
    return sorted(p for p in repo.git(
        "diff-tree", "--no-commit-id", "-r", "--name-only", "-z", rev).split("\0") if p)


def _branch(repo) -> str:
    return repo.git("branch", "--show-current").strip()


@pytest.mark.parametrize("state", [True, False])
@pytest.mark.parametrize("relocated", [True, False])
@pytest.mark.parametrize("branch", ["feature", "main"])
def test_sync_commits_every_other_change(sx, branch, relocated, state):
    contexts = _seed(sx)
    if relocated:
        toml = sx.coga_os / "coga.toml"
        toml.write_text(toml.read_text(encoding="utf-8")
                        + '\n[layout]\ncontexts = "docs/contexts"\n', encoding="utf-8")
    else:
        contexts = "coga/contexts"
        (sx.root / contexts).mkdir(exist_ok=True)
        (sx.root / contexts / "a.md").write_text("v1\n", encoding="utf-8")
    with (sx.root / ".gitignore").open("a", encoding="utf-8") as stream:
        stream.write("*.tmp\n")
    _push_all(sx)
    if branch != "main":
        sx.git("checkout", "-qb", branch)
    expected = _edit_everything(sx, contexts)
    if state:
        _pending_ticket(sx)
    result = _coga(sx, "sync")
    assert result.returncode == 0, result.stderr
    assert _branch(sx) == "main"
    assert _committed(sx, branch) == expected
    assert sx.git("log", "-1", "--format=%s", branch).strip() == "coga sync: uncommitted changes"
    assert (sx.root / "ignored.tmp").exists()
    assert sx.git("status", "--porcelain") == ""
    assert ("coga/tasks/note.md" in _remote_files(sx)) is state
    oid = sx.git("rev-parse", branch).strip()
    if branch == "main":
        assert _remote_head(sx) == oid
        assert "(pushed to `origin/main`)" in result.stderr
        assert "switched" not in result.stderr
    else:
        assert _remote_show(sx, "code.py") == "v1\n"
        assert _remote(sx, "branch", "--list", branch) == ""
        assert "(not pushed)" in result.stderr
        assert "switched from `feature` to `main`" in result.stderr
    # The report names every path, the commits and the final branch.
    assert f"committed 5 file(s) on `{branch}` as {oid[:12]}" in result.stderr
    for rel in expected:
        assert f"\n  {rel}\n" in result.stderr, result.stderr
    assert ("published 1 Coga state path(s) as" in result.stderr) is state
    assert ("\n  coga/tasks/note.md\n" in f"\n{result.stderr}") is state
    assert result.stderr.endswith("session-exit: the checkout is on `main`\n")


@pytest.mark.parametrize("branch", ["feature", "main"])
def test_sync_of_a_clean_checkout_makes_no_commit(sx, branch):
    if branch != "main":
        sx.git("checkout", "-qb", branch)
    before = sx.git("rev-parse", "main").strip()
    result = _coga(sx, "sync")
    assert result.returncode == 0, result.stderr
    assert sx.git("rev-parse", "main", branch).split() == [before, before]
    assert _remote_head(sx) == before and _branch(sx) == "main"
    assert ("nothing to do" in result.stderr) is (branch == "main"), result.stderr


def test_sync_commits_changes_that_match_the_base(sx, tmp_path):
    """A deletion, a revert and a mode change are still the branch's changes."""
    _seed(sx)
    _push_all(sx)
    sx.git("checkout", "-qb", "feature")
    (sx.root / "code.py").write_text("branch\n", encoding="utf-8")
    (sx.root / "extra.py").write_text("branch\n", encoding="utf-8")
    sx.git("add", "-A")
    sx.git("commit", "-qm", "branch work")
    (sx.root / "code.py").write_text("v1\n", encoding="utf-8")  # the base's version
    (sx.root / "extra.py").unlink()  # the base lacks it
    expected = ["code.py", "extra.py"]
    if os.name == "posix":
        (sx.root / "gone.py").chmod(0o755)
        expected.append("gone.py")
    result = _coga(sx, "sync")
    assert result.returncode == 0, result.stderr
    assert _committed(sx, "feature") == expected
    assert _branch(sx) == "main" and sx.git("status", "--porcelain") == ""


def test_sync_keeps_leading_whitespace_in_paths(sx):
    name = " leading space.txt"
    (sx.root / name).write_text("mine\n", encoding="utf-8")
    result = _coga(sx, "sync")
    assert result.returncode == 0, result.stderr
    assert _remote_show(sx, name) == "mine\n"
    assert f"\n  {name}\n" in result.stderr


def test_sync_drops_an_untracked_file_the_base_holds(sx):
    sx.git("checkout", "-qb", "feature")
    sx.git("checkout", "-q", "main")
    (sx.root / "same.txt").write_text("same\n", encoding="utf-8")
    _push_all(sx)
    sx.git("checkout", "-q", "feature")
    (sx.root / "same.txt").write_text("same\n", encoding="utf-8")
    head = sx.git("rev-parse", "feature")
    result = _coga(sx, "sync")
    assert result.returncode == 0, result.stderr
    assert sx.git("rev-parse", "feature") == head
    assert _branch(sx) == "main" and (sx.root / "same.txt").read_text() == "same\n"


@pytest.mark.parametrize("case", ["partial", "untracked-again", "state", "nested", "no-base",
                                  "worktree"])
def test_sync_refuses_before_committing(sx, tmp_path, case):
    _seed(sx)
    _push_all(sx)
    sx.git("checkout", "-qb", "feature")
    _pending_ticket(sx)
    remote = _remote_head(sx)
    (sx.root / "code.py").write_text("edit\n", encoding="utf-8")
    named = ""
    if case == "partial":
        (sx.root / "staged.py").write_text("one\n", encoding="utf-8")
        sx.git("add", "staged.py")
        (sx.root / "staged.py").write_text("two\n", encoding="utf-8")
        named = "the staged version differs from the working file: staged.py"
    elif case == "untracked-again":
        sx.git("rm", "-q", "--cached", "staged.py")
        named = "the staged version differs from the working file: staged.py"
    elif case == "state":
        sx.git("add", "coga/tasks/note.md")
        named = "Coga state is staged: coga/tasks/note.md"
    elif case == "nested":
        _clone(sx, sx.root, "inner")
        named = "nested Git repositories: inner/"
    elif case == "no-base":
        sx.git("branch", "-D", "main")
        named = "`main` has no local branch"
    else:
        sx.git("worktree", "add", "-q", str(tmp_path / "wt"), "main")
        named = "`main` is checked out in another worktree"
    head, index = sx.git("rev-parse", "HEAD"), sx.git("ls-files", "-s")
    result = _coga(sx, "sync")
    assert result.returncode == 1, result.stderr
    assert named in result.stderr, result.stderr
    assert _remote_head(sx) == remote
    assert "left uncommitted" in result.stderr and "\n  code.py\n" in result.stderr
    assert result.stderr.endswith("the checkout is on `feature`\n")
    assert (sx.git("rev-parse", "HEAD"), sx.git("ls-files", "-s")) == (head, index)
    assert (sx.root / "code.py").read_text() == "edit\n"


@pytest.mark.parametrize("case", ["hook", "merge"])
def test_a_failed_sync_commit_loses_nothing(sx, case):
    if case == "hook" and os.name != "posix":
        pytest.skip("shell hook")
    _seed(sx)
    _push_all(sx)
    sx.git("checkout", "-qb", "feature")
    if case == "merge":
        sx.git("checkout", "-qb", "side")
        (sx.root / "side.py").write_text("s\n", encoding="utf-8")
        sx.git("add", "-A")
        sx.git("commit", "-qm", "side")
        sx.git("checkout", "-q", "feature")
        sx.git("merge", "-q", "--no-ff", "--no-commit", "side")
    else:
        hook = sx.root / ".git" / "hooks" / "pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho lint failed >&2\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
    (sx.root / "code.py").write_text("edit\n", encoding="utf-8")
    (sx.root / "new.py").write_text("new\n", encoding="utf-8")
    _pending_ticket(sx)
    before = sx.git("rev-parse", "HEAD"), sx.git("ls-files", "-s")
    result = _coga(sx, "sync")
    assert result.returncode == 1, result.stderr
    assert "published 1 Coga state path(s)" in result.stderr
    assert "`git commit` failed" in result.stderr
    assert ("lint failed" if case == "hook" else "merge") in result.stderr
    assert "\n  code.py\n" in result.stderr and "\n  new.py\n" in result.stderr
    assert (sx.git("rev-parse", "HEAD"), sx.git("ls-files", "-s")) == before
    assert (sx.root / "code.py").read_text() == "edit\n"
    assert (sx.root / "new.py").read_text() == "new\n"
    assert _branch(sx) == "feature"


@pytest.mark.skipif(os.name != "posix", reason="shell hook")
def test_sync_stops_if_a_hook_adds_ticket_state_to_the_commit(sx):
    before = _remote_head(sx)
    hook = sx.root / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho changed > coga/tasks/note.md\n"
                    "git add coga/tasks/note.md\n", encoding="utf-8")
    hook.chmod(0o755)
    (sx.root / "code.py").write_text("edit\n", encoding="utf-8")
    result = _coga(sx, "sync")
    assert result.returncode == 1, result.stderr
    assert "differs from the selected paths: coga/tasks/note.md" in result.stderr
    assert "(not pushed)" in result.stderr
    assert _remote_head(sx) == before
    assert sx.git("show", "HEAD:code.py") == "edit\n"


def test_a_failed_publish_stops_sync_before_the_commit(sx, tmp_path):
    ticket = _ticket(sx, "both") / "ticket.md"
    _commit_in(_clone(sx, tmp_path), _rel(sx, ticket), "remote\n")
    ticket.write_text("local\n", encoding="utf-8")
    (sx.root / "code.py").write_text("edit\n", encoding="utf-8")
    head = sx.git("rev-parse", "HEAD")
    result = _coga(sx, "sync")
    assert result.returncode == 1, result.stderr
    assert "nothing was pushed" in result.stderr
    assert "left uncommitted:\n  code.py\n" in result.stderr, result.stderr
    assert sx.git("rev-parse", "HEAD") == head


@pytest.mark.skipif(os.name != "posix", reason="shell hook")
def test_a_rejected_base_push_keeps_the_commit(sx):
    before = _remote_head(sx)
    _reject_pushes(sx)
    (sx.root / "code.py").write_text("edit\n", encoding="utf-8")
    result = _coga(sx, "sync")
    assert result.returncode == 1, result.stderr
    assert "denied" in result.stderr
    assert "run `git pull --rebase`, then `git push`" in result.stderr
    assert "committed 1 file(s) on `main`" in result.stderr and "(not pushed)" in result.stderr
    assert _remote_head(sx) == before
    assert sx.git("show", "HEAD:code.py") == "edit\n"


@pytest.mark.parametrize("state", [True, False])
def test_sync_never_pushes_commits_it_did_not_make(sx, state):
    (sx.root / "mine.py").write_text("mine\n", encoding="utf-8")
    sx.git("add", "mine.py")
    sx.git("commit", "-qm", "my own commit")
    head = sx.git("rev-parse", "HEAD")
    (sx.root / "code.py").write_text("edit\n", encoding="utf-8")
    if state:
        _pending_ticket(sx)
    result = _coga(sx, "sync")
    assert result.returncode == 1, result.stderr
    assert "my own commit" in result.stderr, result.stderr
    assert "left uncommitted:\n  code.py\n" in result.stderr
    assert ("published 1 Coga state path(s)" in result.stderr) is state
    assert sx.git("rev-parse", "HEAD") == head
    assert "mine.py" not in _remote_files(sx, "mine.py")


@pytest.mark.parametrize("blocked", [False, True])
def test_sync_on_a_base_behind_its_remote(sx, tmp_path, blocked):
    _seed(sx)
    _push_all(sx)
    _commit_in(_clone(sx, tmp_path), "code.py" if blocked else "upstream.py", "theirs\n")
    theirs, head = _remote_head(sx), sx.git("rev-parse", "HEAD").strip()
    (sx.root / "code.py").write_text("edit\n", encoding="utf-8")
    result = _coga(sx, "sync")
    assert (sx.root / "code.py").read_text() == "edit\n"
    if blocked:
        assert result.returncode == 1, result.stderr
        assert "could not fast-forward `main`" in result.stderr and "code.py" in result.stderr
        assert (sx.git("rev-parse", "HEAD").strip(), _remote_head(sx)) == (head, theirs)
    else:
        assert result.returncode == 0, result.stderr
        assert sx.git("rev-parse", "HEAD~").strip() == theirs
        assert _remote_head(sx) == sx.git("rev-parse", "HEAD").strip()


def test_sync_fast_forward_already_contains_the_staged_edit(sx, tmp_path):
    _seed(sx)
    _push_all(sx)
    _commit_in(_clone(sx, tmp_path), "code.py", "same\n")
    theirs = _remote_head(sx)
    (sx.root / "code.py").write_text("same\n", encoding="utf-8")
    sx.git("add", "code.py")
    result = _coga(sx, "sync")
    assert result.returncode == 0, result.stderr
    assert f"fast-forwarded `main` to {theirs[:12]}" in result.stderr
    assert sx.git("rev-parse", "HEAD").strip() == _remote_head(sx) == theirs
    assert sx.git("status", "--porcelain") == ""


@pytest.mark.parametrize("branch", ["main", "feature"])
@pytest.mark.parametrize("case", ["state", "partial"])
def test_sync_refuses_an_unsafe_index_before_publishing_state(sx, branch, case):
    _seed(sx)
    _push_all(sx)
    if branch != "main":
        sx.git("checkout", "-qb", branch)
    note = _pending_ticket(sx)
    code = sx.root / "code.py"
    code.write_text("edit\n", encoding="utf-8")
    if case == "state":
        sx.git("add", "coga/tasks/note.md")
        reason = "Coga state is staged: coga/tasks/note.md"
    else:
        sx.git("add", "code.py")
        code.write_text("another edit\n", encoding="utf-8")
        reason = "the staged version differs from the working file: code.py"
    remote, index = _remote_head(sx), sx.git("ls-files", "-s")
    working = code.read_bytes(), note.read_bytes()
    result = _coga(sx, "sync")
    assert result.returncode == 1, result.stderr
    assert reason in result.stderr and "state left unpublished" in result.stderr
    assert _remote_head(sx) == sx.git("rev-parse", "HEAD").strip() == remote
    assert _branch(sx) == branch and sx.git("ls-files", "-s") == index
    assert (code.read_bytes(), note.read_bytes()) == working


@pytest.mark.parametrize("case", ["detached", "no-remote", "unborn"])
def test_sync_commits_nothing_where_it_cannot_publish(sx, case):
    if case == "detached":
        sx.git("checkout", "-q", "--detach")
    elif case == "no-remote":
        sx.git("remote", "remove", "origin")
    else:
        sx.git("checkout", "-q", "--orphan", "fresh")
    note = _pending_ticket(sx)
    (sx.root / "code.py").write_text("edit\n", encoding="utf-8")
    remote = _remote_head(sx)
    result = _coga(sx, "sync")
    assert result.returncode == 0, result.stderr
    reason = {"detached": "detached", "no-remote": "no remote", "unborn": "no commit yet"}
    assert reason[case] in result.stderr and "unpublished" in result.stderr
    assert _remote_head(sx) == remote
    if case == "unborn":
        assert sx.git("branch", "--list", "fresh") == ""
    else:
        assert sx.git("rev-parse", "HEAD").strip() == remote
    assert note.exists() and (sx.root / "code.py").exists()


@pytest.mark.parametrize("nested", [True, False])
def test_session_end_and_nested_sync_commit_only_coga_state(sx, nested):
    sx.git("checkout", "-qb", "feature")
    pending = sx.coga_os / "tasks" / "README.md"
    pending.write_text("n\n", encoding="utf-8")
    sx.git("add", "coga/tasks/README.md")
    (sx.root / "code.py").write_text("edit\n", encoding="utf-8")
    head = sx.git("rev-parse", "HEAD")
    if nested:
        result = _coga(sx, "sync", COGA_SESSION_ROOT=str(sx.coga_os.resolve()))
    else:
        result = _stub(sx)
    assert result.returncode == 0, result.stderr
    assert "published" in result.stderr
    assert _remote_show(sx, "coga/tasks/README.md") == "n\n"
    assert sx.git("rev-parse", "HEAD") == head and _branch(sx) == "feature"
    assert "?? code.py" in sx.git("status", "--porcelain")
    assert "code.py" not in _remote_files(sx, "code.py")


def _merged_branch(sx, tmp_path) -> tuple[Path, Path, Path]:
    """A ticket branch whose PR merged; the base then moved on.

    Return the clone that moved the base and two tickets, which this branch
    and the base have both changed since the branch's last commit.
    """
    spec = _ticket(sx, "spec") / "ticket.md"
    log = _ticket(sx, "done") / "events.log"
    sx.git("checkout", "-qb", "coga/feature")
    (sx.root / "code.py").write_text("x = 1\n", encoding="utf-8")
    sx.git("add", "code.py")
    sx.git("commit", "-qm", "feature work")
    sx.git("push", "-q", "origin", "HEAD:main")  # the PR merged
    other = _clone(sx, tmp_path)
    _commit_in(other, _rel(sx, spec),
               _set_field(spec.read_text(encoding="utf-8"), "status: active",
                          "created: 2026-01-01 00:00"))
    _commit_in(other, _rel(sx, log), log.read_text(encoding="utf-8")
               + LINE.format(day=6, slug="done", text="task done"))
    _commit_in(other, "later.py", "y = 2\n", message="later code")
    with log.open("a", encoding="utf-8") as stream:
        stream.write(LINE.format(day=7, slug="done", text="slack: late"))
    return other, spec, log


def test_sync_carries_state_from_a_merged_branch_to_the_base(sx, tmp_path):
    _, spec, log = _merged_branch(sx, tmp_path)
    spec.write_text(spec.read_text(encoding="utf-8").replace("Body.", "Local spec."),
                    encoding="utf-8")
    result = _coga(sx, "sync")
    assert result.returncode == 0, result.stderr
    assert "merged the remote's changes into" in result.stderr, result.stderr
    assert "switched from `coga/feature` to `main`" in result.stderr, result.stderr
    assert sx.git("branch", "--show-current").strip() == "main"
    assert sx.git("rev-parse", "HEAD").strip() == _remote_head(sx)
    assert (sx.root / "later.py").exists()
    remote_spec = _remote_show(sx, _rel(sx, spec))
    assert "created: 2026-01-01 00:00" in remote_spec and "Local spec." in remote_spec
    assert _remote_show(sx, _rel(sx, log)).endswith("task done\n"
                                                     + LINE.format(day=7, slug="done",
                                                                   text="slack: late"))
    assert _status(sx) == ""


def test_sync_from_a_merged_branch_names_the_way_out_of_a_real_conflict(sx, tmp_path):
    other, spec, _ = _merged_branch(sx, tmp_path)
    _commit_in(other, _rel(sx, spec), (other / _rel(sx, spec)).read_text(encoding="utf-8")
               .replace("Body.", "Remote spec."))
    spec.write_text(spec.read_text(encoding="utf-8").replace("Body.", "Local spec."),
                    encoding="utf-8")
    before = _remote_head(sx)
    result = _coga(sx, "sync")
    assert result.returncode == 1, result.stderr
    assert _remote_head(sx) == before
    assert sx.git("branch", "--show-current").strip() == "coga/feature"
    rel = _rel(sx, spec)
    assert f"{rel} (changed on the remote since this checkout took it" in result.stderr
    assert "`coga/feature` is merged or stale" in result.stderr, result.stderr
    steps = f"git --literal-pathspecs restore --source=origin/main --worktree -- {rel}"
    assert f"run `{steps}` and `coga sync`" in result.stderr, result.stderr
    # The steps it names work as given.
    subprocess.run(steps, shell=True, cwd=sx.root, check=True)
    again = _coga(sx, "sync")
    assert again.returncode == 0, again.stderr
    assert sx.git("branch", "--show-current").strip() == "main"
    assert "Remote spec." in _remote_show(sx, rel)
    assert _status(sx) == ""


@pytest.mark.skipif(os.name != "posix", reason="POSIX shell quoting")
def test_stale_recovery_restores_only_the_named_attachment(sx, tmp_path):
    other, spec, _ = _merged_branch(sx, tmp_path)
    path = spec.parent / "spec [1].txt"
    rel = _rel(sx, path)
    _commit_in(other, rel, "remote\n")
    path.write_bytes(b"local\n")
    sibling = path.with_name("spec 1.txt")
    sibling.write_bytes(b"keep\n")
    result = _coga(sx, "sync")
    assert result.returncode == 1, result.stderr
    steps = result.stderr.split("then run `", 1)[1].split("`", 1)[0]
    subprocess.run(steps, shell=True, cwd=sx.root, check=True)
    assert path.read_bytes() == b"remote\n"
    assert sibling.read_bytes() == b"keep\n"
    assert _coga(sx, "sync").returncode == 0


# --- 2, 18: session logs -----------------------------------------------------------


def test_refless_events_and_sweep_lines_share_one_session_log(sx, monkeypatch):
    cfg = load_config(sx.coga_os)
    first = logfile.append_log(cfg, "bootstrap/ticket", "system", "one")
    second = logfile.append_session_log(cfg, "recurring/daily", "system:recurring", "two")
    files = list(logs_dir(cfg).glob("*.log"))
    assert len(files) == 1
    assert session.valid_session_id(files[0].stem)
    assert files[0].read_bytes() == first + second
    assert not (sx.coga_os / "log.md").exists()
    # The lazy id is exported (id only), so a child shares the file.
    assert os.environ[session.SESSION_ID_ENV] == files[0].stem
    assert session.SESSION_ROOT_ENV not in os.environ
    code = (
        "from pathlib import Path; from coga.config import load_config; from coga import logfile; "
        f"logfile.append_log(load_config(Path({str(sx.coga_os)!r})), 'system', 'system', 'child')"
    )
    subprocess.run([sys.executable, "-c", code], env=dict(os.environ, PYTHONPATH=str(SRC)),
                   check=True)
    assert files[0].read_text(encoding="utf-8").count("\n") == 3
    # The session exit publishes it.
    assert _publish(sx).commit
    assert _rel(sx, files[0]) in _remote_files(sx)


def test_nested_processes_share_the_session_and_bad_ids_are_replaced(sx, monkeypatch):
    cfg = load_config(sx.coga_os)
    assert session.begin_session(cfg) is True
    sid = os.environ[session.SESSION_ID_ENV]
    assert session.begin_session(cfg) is False  # nested: unchanged
    assert os.environ[session.SESSION_ID_ENV] == sid
    assert session.session_id(cfg) == sid
    monkeypatch.setenv(session.SESSION_ID_ENV, "../../evil")
    assert session.begin_session(cfg) is False
    repaired = os.environ[session.SESSION_ID_ENV]
    assert session.valid_session_id(repaired) and repaired != sid
    # Logging through another root in this process preserves the owner's id.
    other = replace(cfg, repo_root=sx.root)
    assert session.session_id(other) != repaired
    assert os.environ[session.SESSION_ID_ENV] == repaired
    assert session.session_id(cfg) == repaired
    # A different root starts its own session.
    monkeypatch.setenv(session.SESSION_ROOT_ENV, str(sx.root))
    assert session.begin_session(cfg) is True


def test_a_malformed_inherited_id_never_names_a_log_outside_log_dir(sx, monkeypatch):
    cfg = load_config(sx.coga_os)
    monkeypatch.setenv(session.SESSION_ROOT_ENV, str(sx.coga_os.resolve()))
    monkeypatch.setenv(session.SESSION_ID_ENV, "../escape")
    logfile.append_log(cfg, "system", "system", "x")
    logfile.append_log(cfg, "system", "system", "y")
    files = list(logs_dir(cfg).glob("*.log"))
    assert len(files) == 1 and session.valid_session_id(files[0].stem)
    assert not (sx.coga_os / "escape.log").exists()


# --- 6, 7: the remote is the truth --------------------------------------------------


LINE = "2026-01-0{day} 00:00 v1 [{slug}] [system] {text}\n"


def _diverged_logs(sx, tmp_path, slug: str) -> tuple[Path, str]:
    """A ticket log that both the remote and this old branch extended.

    Return the log and the line both copies share after `HEAD`'s copy.
    """
    d = _ticket(sx, slug)
    sx.git("checkout", "-qb", "old")
    shared = LINE.format(day=2, slug=slug, text="shared")
    _commit_in(_clone(sx, tmp_path), f"coga/tasks/{slug}/events.log",
               (d / "events.log").read_text() + shared
               + LINE.format(day=3, slug=slug, text="remote"))
    with (d / "events.log").open("a", encoding="utf-8") as stream:
        stream.write(shared + LINE.format(day=4, slug=slug, text="late"))
    return d / "events.log", shared


def test_diverged_ticket_logs_merge_theirs_then_ours(sx, tmp_path):
    log, shared = _diverged_logs(sx, tmp_path, "stale")
    result = _publish(sx)
    assert result.published == result.merged == ["coga/tasks/stale/events.log"]
    remote = _remote_show(sx, "coga/tasks/stale/events.log")
    assert remote.endswith(shared + LINE.format(day=3, slug="stale", text="remote")
                           + LINE.format(day=4, slug="stale", text="late")), remote
    assert log.read_text(encoding="utf-8") == remote


def test_diverged_logs_keep_only_local_additions_in_order(sx, tmp_path):
    log, _ = _diverged_logs(sx, tmp_path, "stale")
    rel = _rel(sx, log)
    before = _remote_show(sx, rel)
    late = LINE.format(day=4, slug="stale", text="late")
    with log.open("a", encoding="utf-8") as stream:
        stream.write(LINE.format(day=3, slug="stale", text="remote") + late)
    assert _publish(sx).merged == [rel]
    assert _remote_show(sx, rel) == before + late + late
    assert log.read_text(encoding="utf-8") == before + late + late


def test_write_back_failure_reports_the_successful_push(sx, tmp_path, monkeypatch):
    log, _ = _diverged_logs(sx, tmp_path, "stale")
    mine = log.read_bytes()

    def fail(path: Path, data: bytes) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(session_publish, "atomic_write_bytes", fail)
    result = _publish(sx)
    assert result.commit == _remote_head(sx)
    assert not result.merged and "disk full" in result.warnings[0]
    assert log.read_bytes() == mine


def test_merged_log_keeps_an_append_during_the_push(sx, tmp_path, monkeypatch):
    log, _ = _diverged_logs(sx, tmp_path, "stale")
    push = session_publish._push
    tail = LINE.format(day=5, slug="stale", text="after snapshot")

    def append_then_push(*args: str) -> bool:
        with log.open("a", encoding="utf-8") as stream:
            stream.write(tail)
        return push(*args)

    monkeypatch.setattr(session_publish, "_push", append_then_push)
    rel = _rel(sx, log)
    assert _publish(sx).merged == [rel]
    remote = _remote_show(sx, rel)
    assert tail not in remote
    assert log.read_text(encoding="utf-8") == remote + tail


def test_write_back_keeps_an_append_racing_the_replacement(sx, tmp_path, monkeypatch):
    """An append that starts after the read waits, then lands on the new file."""
    log, _ = _diverged_logs(sx, tmp_path, "stale")
    replace = session_publish.atomic_write_bytes
    tail = LINE.format(day=5, slug="stale", text="racing")
    script = ("import sys; from pathlib import Path; from coga.logfile import _append_line; "
              "print('ready', flush=True); "
              "_append_line(Path(sys.argv[1]), sys.argv[2].encode()); print('done', flush=True)")
    writers: list[subprocess.Popen] = []

    def race(path: Path, data: bytes) -> None:
        writer = subprocess.Popen([sys.executable, "-c", script, str(path), tail],
                                  stdout=subprocess.PIPE, text=True)
        writers.append(writer)
        assert writer.stdout.readline() == "ready\n"
        with pytest.raises(subprocess.TimeoutExpired):
            writer.wait(timeout=0.5)  # blocked on the lock
        replace(path, data)

    monkeypatch.setattr(session_publish, "atomic_write_bytes", race)
    rel = _rel(sx, log)
    assert _publish(sx).merged == [rel]
    writer, = writers
    assert writer.communicate(timeout=10)[0] == "done\n" and writer.returncode == 0
    remote = _remote_show(sx, rel)
    assert tail not in remote
    assert log.read_text(encoding="utf-8") == remote + tail


LEGACY = "2026-01-0{day} 00:00 [stale] [system] {text}\nsame detail\n"


def test_diverged_legacy_events_keep_their_continuation_lines() -> None:
    base = LINE.format(day=1, slug="stale", text="created").encode()
    theirs = base + LEGACY.format(day=2, text="remote").encode()
    mine = LEGACY.format(day=3, text="local").encode()
    assert session_publish._merge_log(base, base + mine, theirs) == theirs + mine
    # An event both sides added still counts once, whole.
    assert session_publish._merge_log(base, theirs + mine, theirs) == theirs + mine


@pytest.mark.parametrize("base, ours, theirs", [
    # A continuation of an event the base already holds.
    (LEGACY.format(day=1, text="base"), "more\n", LEGACY.format(day=2, text="remote")),
    # Opaque text that would become the remote event's continuation.
    (LINE.format(day=1, slug="stale", text="base"), "loose\n",
     LEGACY.format(day=2, text="remote")),
])
def test_log_additions_with_ambiguous_event_boundaries_refuse(base, ours, theirs) -> None:
    assert session_publish._merge_log(
        base.encode(), (base + ours).encode(), (base + theirs).encode()) is None


def test_a_log_that_rewrites_a_remote_line_still_refuses(sx, tmp_path):
    log, _ = _diverged_logs(sx, tmp_path, "stale")
    log.write_text(log.read_text(encoding="utf-8").replace("created", "rewritten"),
                   encoding="utf-8")
    before, mine = _remote_head(sx), log.read_text(encoding="utf-8")
    with pytest.raises(PublishRefused, match=r"coga/tasks/stale/events\.log \(the remote "
                       r"log has lines this checkout lacks, and this checkout's copy drops"):
        _publish(sx)
    assert _remote_head(sx) == before
    assert log.read_text(encoding="utf-8") == mine


def _set_field(text: str, after: str, line: str) -> str:
    return text.replace(f"{after}\n", f"{after}\n{line}\n", 1)


def test_ticket_frontmatter_merges_by_field_and_the_body_as_text(sx, tmp_path):
    ticket = _ticket(sx, "spec") / "ticket.md"
    sx.git("checkout", "-qb", "old")
    original = ticket.read_text(encoding="utf-8")
    # The base adds `created:` (a migration); this branch rewrites the
    # adjacent `status:` field and the body. Text merge would conflict.
    _commit_in(_clone(sx, tmp_path), "coga/tasks/spec/ticket.md",
               _set_field(original, "status: active", "created: 2026-01-01 00:00")
               .replace("<!-- coga:blackboard -->\n", "<!-- coga:blackboard -->\n\nRemote note.\n"))
    ticket.write_text(original.replace("status: active", "status: blocked")
                      .replace("Body.", "Rewritten spec."), encoding="utf-8")
    result = _publish(sx)
    assert result.merged == ["coga/tasks/spec/ticket.md"]
    remote = _remote_show(sx, "coga/tasks/spec/ticket.md")
    assert remote.startswith("---\ntitle: spec\nstatus: blocked\ncreated: 2026-01-01 00:00\n"
                             "owner: marc\n---\n"), remote
    assert "Rewritten spec." in remote and remote.endswith("Remote note.\n"), remote
    assert ticket.read_text(encoding="utf-8") == remote


def test_a_merged_ticket_is_the_base_of_the_next_edit(sx, tmp_path):
    """The branch's `HEAD` stays old after a merge. The next edit extends the
    merged copy, so re-editing the same field is not a second conflict."""
    ticket = _ticket(sx, "again") / "ticket.md"
    rel = _rel(sx, ticket)
    sx.git("checkout", "-qb", "old")
    original = ticket.read_text(encoding="utf-8")
    _commit_in(_clone(sx, tmp_path), rel, original.replace("title: again", "title: Renamed"))
    _replace(ticket, "status: active", "status: blocked")
    assert _publish(sx).merged == [rel]
    _replace(ticket, "title: Renamed", "title: Renamed twice")
    result = _publish(sx)
    assert result.published == [rel] and not result.merged
    remote = _remote_show(sx, rel)
    assert "title: Renamed twice" in remote and "status: blocked" in remote
    assert ticket.read_text(encoding="utf-8") == remote


def test_a_local_superset_of_the_remote_edit_publishes_as_is(sx, tmp_path):
    ticket = _ticket(sx, "superset") / "ticket.md"
    sx.git("checkout", "-qb", "old")
    original = ticket.read_text(encoding="utf-8")
    added = _set_field(original, "status: active", "created: 2026-01-01 00:00")
    _commit_in(_clone(sx, tmp_path), "coga/tasks/superset/ticket.md", added)
    mine = added.replace("status: active", "status: done").replace("Body.", "New spec.")
    ticket.write_text(mine, encoding="utf-8")
    assert _publish(sx).published == ["coga/tasks/superset/ticket.md"]
    assert _remote_show(sx, "coga/tasks/superset/ticket.md") == mine


def test_a_merge_on_a_base_behind_the_remote_fast_forwards_it_clean(sx, tmp_path):
    ticket = _ticket(sx, "behind") / "ticket.md"
    original = ticket.read_text(encoding="utf-8")
    _commit_in(_clone(sx, tmp_path), "coga/tasks/behind/ticket.md",
               _set_field(original, "status: active", "created: 2026-01-01 00:00"))
    ticket.write_text(original.replace("Body.", "Local body."), encoding="utf-8")
    result = _publish(sx)
    assert result.merged == ["coga/tasks/behind/ticket.md"] and not result.warnings
    assert sx.git("rev-parse", "HEAD").strip() == _remote_head(sx)
    assert "created: 2026-01-01" in ticket.read_text(encoding="utf-8")
    assert _status(sx) == ""


def test_both_sides_changing_one_ticket_field_still_refuses(sx, tmp_path):
    ticket = _ticket(sx, "clash") / "ticket.md"
    sx.git("checkout", "-qb", "old")
    original = ticket.read_text(encoding="utf-8")
    _commit_in(_clone(sx, tmp_path), "coga/tasks/clash/ticket.md",
               original.replace("status: active", "status: done"))
    mine = original.replace("status: active", "status: blocked")
    ticket.write_text(mine, encoding="utf-8")
    before = _remote_head(sx)
    with pytest.raises(PublishRefused, match=r"coga/tasks/clash/ticket\.md \(changed on the "
                       r"remote since this checkout took it, and the changes do not merge\)"):
        _publish(sx)
    assert _remote_head(sx) == before
    assert ticket.read_text(encoding="utf-8") == mine


def test_ambiguous_ticket_fields_cannot_fall_back_to_a_text_merge(sx, tmp_path):
    ticket = _ticket(sx, "clash") / "ticket.md"
    original = ticket.read_text(encoding="utf-8")
    _commit_in(_clone(sx, tmp_path), _rel(sx, ticket),
               _set_field(original, "title: clash", "agent: claude"))
    mine = _set_field(original, "owner: marc", '"agent": codex')
    ticket.write_text(mine, encoding="utf-8")
    before = _remote_head(sx)
    with pytest.raises(PublishRefused, match="changes do not merge"):
        _publish(sx)
    assert _remote_head(sx) == before
    assert ticket.read_text(encoding="utf-8") == mine


def _retire_upstream(sx, tmp_path, slug: str) -> None:
    other = _clone(sx, tmp_path)
    log = (other / "coga/tasks" / slug / "events.log").read_text(encoding="utf-8")
    subprocess.run(["git", "-C", str(other), "rm", "-rq", f"coga/tasks/{slug}"], check=True)
    _commit_in(other, f"coga/log/retired/{slug}.log", log, message="retire")


def test_retired_log_protects_a_ticket_the_branch_predates(sx, tmp_path):
    sx.git("checkout", "-qb", "old")
    _commit_in(_clone(sx, tmp_path), "coga/log/retired/group/gone.log", "history\n")
    path = sx.coga_os / "tasks/group/gone/events.log"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"late\n")
    before = _remote_head(sx)
    with pytest.raises(PublishRefused, match="group/gone/events.log .*was retired"):
        _publish(sx)
    assert _remote_head(sx) == before
    assert path.read_bytes() == b"late\n"


def test_a_late_line_for_a_ticket_retired_upstream_refuses_by_name(sx, tmp_path):
    log = _ticket(sx, "retired") / "events.log"
    sx.git("checkout", "-qb", "old")
    _retire_upstream(sx, tmp_path, "retired")
    with log.open("a", encoding="utf-8") as stream:
        stream.write(LINE.format(day=5, slug="retired", text="slack: late"))
    before = _remote_head(sx)
    with pytest.raises(PublishRefused, match=r"coga/tasks/retired/events\.log \(ticket retired "
                       r"was retired on the remote and its log is at "
                       r"coga/log/retired/retired\.log; the local change can be discarded: "
                       r"`rm -f -- coga/tasks/retired/events\.log`\)"):
        _publish(sx)
    assert _remote_head(sx) == before
    assert not any(p.startswith("coga/tasks/retired/") for p in _remote_files(sx))
    # Discarding as told leaves nothing to publish for it.
    (log).unlink()
    assert _publish(sx).commit is None


def test_late_append_on_an_old_branch_keeps_the_owners_newer_body(sx, tmp_path):
    d = _ticket(sx, "owned")
    sx.git("checkout", "-qb", "old")
    other = _clone(sx, tmp_path)
    _commit_in(other, "coga/tasks/owned/ticket.md",
               (d / "ticket.md").read_text().replace("Body.", "Owner's newer body."))
    _commit_in(other, "coga/tasks/owned/notes.md", "tip only\n")
    with (d / "events.log").open("a", encoding="utf-8") as stream:
        stream.write("2026-01-03 00:00 v1 [owned] [system] usage\n")
    result = _publish(sx)
    assert result.published == ["coga/tasks/owned/events.log"]
    assert "Owner's newer body." in _remote_show(sx, "coga/tasks/owned/ticket.md")
    assert _remote_show(sx, "coga/tasks/owned/notes.md") == "tip only\n"
    assert _remote_show(sx, "coga/tasks/owned/events.log").endswith("usage\n")


def test_an_edit_the_remote_also_changed_refuses_by_name(sx, tmp_path):
    readme = sx.coga_os / "tasks" / "group" / "README.md"
    readme.parent.mkdir(parents=True)
    readme.write_text("v1\n", encoding="utf-8")
    sx.git("add", "-A")
    sx.git("commit", "-qm", "group")
    sx.git("push", "-q", "origin", "main")
    other = _clone(sx, tmp_path)
    _commit_in(other, "coga/tasks/group/README.md", "v2 remote\n")
    readme.write_text("v2 local\n", encoding="utf-8")
    with pytest.raises(PublishRefused, match="coga/tasks/group/README.md"):
        _publish(sx)
    assert _remote_show(sx, "coga/tasks/group/README.md") == "v2 remote\n"


def test_an_unpushed_local_commit_on_the_base_is_named_as_the_cause(sx):
    d = _ticket(sx, "retired")
    ticket = d / "ticket.md"
    ticket.write_text(ticket.read_text().replace("Body.", "Disposition."), encoding="utf-8")
    sx.git("commit", "-qam", "Record disposition")
    ticket.write_text(ticket.read_text().replace("status: active", "status: done"),
                      encoding="utf-8")
    before = _remote_head(sx)
    with pytest.raises(PublishRefused, match=r"coga/tasks/retired/ticket\.md.*"
                       r"Local `main` has 1 commit\(s\) not on `origin/main`.*"
                       r"Record disposition"):
        _publish(sx)
    assert _remote_head(sx) == before


@pytest.mark.skipif(os.name != "posix", reason="POSIX modes and symlinks")
def test_mode_and_symlink_changes_publish_as_such(sx):
    d = _ticket(sx, "modes")
    script = d / "tool.sh"
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    sx.git("add", "-A")
    sx.git("commit", "-qm", "tool")
    sx.git("push", "-q", "origin", "main")
    script.chmod(0o755)
    (d / "link.md").symlink_to("ticket.md")
    _publish(sx)
    listed = _remote(sx, "ls-tree", "main", "--", "coga/tasks/modes/")
    assert "100755 blob" in next(l for l in listed.splitlines() if l.endswith("tool.sh"))
    assert "120000 blob" in next(l for l in listed.splitlines() if l.endswith("link.md"))


@pytest.mark.skipif(os.name != "posix", reason="POSIX modes")
def test_disabled_filemode_keeps_the_tracked_mode(sx):
    d = _ticket(sx, "filemode")
    plain = d / "notes.md"
    script = d / "tool.sh"
    plain.write_text("v1\n", encoding="utf-8")
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    script.chmod(0o755)
    sx.git("add", "-A")
    sx.git("commit", "-qm", "files")
    sx.git("push", "-q", "origin", "main")
    sx.git("config", "core.filemode", "false")
    plain.write_text("v2\n", encoding="utf-8")
    plain.chmod(0o755)
    script.write_text("#!/bin/sh\necho\n", encoding="utf-8")
    script.chmod(0o644)
    _publish(sx)
    listed = _remote(sx, "ls-tree", "main", "--", "coga/tasks/filemode/")
    assert "100644 blob" in next(l for l in listed.splitlines() if l.endswith("notes.md"))
    assert "100755 blob" in next(l for l in listed.splitlines() if l.endswith("tool.sh"))
    assert _remote_show(sx, "coga/tasks/filemode/notes.md") == "v2\n"


# --- 8: deletion --------------------------------------------------------------------


def test_delete_publishes_the_removal_and_retired_log(sx):
    _ticket(sx, "gone")
    _ticket(sx, "silent", log=None)
    for slug in ("gone", "silent"):
        result = _coga(sx, "delete", slug)
        assert result.returncode == 0, result.stdout + result.stderr
    files = _remote_files(sx)
    assert not any("/gone/" in p or "/silent/" in p for p in files)
    assert "coga/log/retired/gone.log" in files
    assert _status(sx) == ""


def test_a_ticket_missing_on_an_old_branch_is_not_deleted(sx):
    sx.git("checkout", "-qb", "old")
    sx.git("checkout", "-q", "main")
    _ticket(sx, "newer")
    sx.git("checkout", "-q", "old")
    assert not (sx.coga_os / "tasks" / "newer").exists()
    _stub(sx)
    assert "coga/tasks/newer/ticket.md" in _remote_files(sx)


# --- 9: concurrency and retries -----------------------------------------------------------


def _competing_fetch(sx, tmp_path, monkeypatch, times: int):
    other = _clone(sx, tmp_path)
    real = session_publish.fetch_base
    calls = {"n": 0}

    def fetch(base, remote, cwd=None):  # type: ignore[no-untyped-def]
        tracking = real(base, remote, cwd)
        calls["n"] += 1
        if calls["n"] <= times:
            _commit_in(other, f"elsewhere-{calls['n']}.txt", "x\n", "competing push")
        return tracking

    monkeypatch.setattr(session_publish, "fetch_base", fetch)
    return calls


def test_a_competing_push_is_rebuilt(sx, tmp_path, monkeypatch):
    calls = _competing_fetch(sx, tmp_path, monkeypatch, times=1)
    _ticket(sx, "base-ticket")
    (sx.coga_os / "tasks" / "base-ticket" / "notes.md").write_text("n\n", encoding="utf-8")
    result = _publish(sx)
    assert result.commit and calls["n"] == 2
    assert "elsewhere-1.txt" in _remote(sx, "ls-tree", "--name-only", "main")


def test_a_persistently_moving_remote_fails_after_three_attempts(sx, tmp_path, monkeypatch):
    calls = _competing_fetch(sx, tmp_path, monkeypatch, times=99)
    _ticket(sx, "t")
    (sx.coga_os / "tasks" / "t" / "notes.md").write_text("n\n", encoding="utf-8")
    with pytest.raises(SessionPublishError, match="3 times"):
        _publish(sx)
    assert calls["n"] == 3


def _reject_pushes(repo) -> Path:
    hook = repo.origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho denied >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    return hook


@pytest.mark.skipif(os.name != "posix", reason="shell hook")
def test_a_server_hook_rejection_is_not_retried(sx, monkeypatch):
    real = session_publish.fetch_base
    calls = {"n": 0}

    def fetch(*args, **kwargs):  # type: ignore[no-untyped-def]
        calls["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(session_publish, "fetch_base", fetch)
    _reject_pushes(sx)
    (sx.coga_os / "tasks" / "x.md").write_text("x\n", encoding="utf-8")
    with pytest.raises(SessionPublishError, match="denied"):
        _publish(sx)
    assert calls["n"] == 1


def test_two_concurrent_publishers_both_land(sx, tmp_path):
    other_root = _clone(sx, tmp_path)
    (sx.coga_os / "tasks" / "mine.md").write_text("mine\n", encoding="utf-8")
    (other_root / "coga" / "tasks").mkdir(parents=True, exist_ok=True)
    (other_root / "coga" / "tasks" / "theirs.md").write_text("theirs\n", encoding="utf-8")
    results: dict[str, subprocess.CompletedProcess[str]] = {}

    def run(name: str, cwd: Path) -> None:
        results[name] = subprocess.run(
            [sys.executable, "-m", "coga.cli", "sync"], cwd=cwd, env=_env(),
            text=True, capture_output=True,
        )

    threads = [threading.Thread(target=run, args=("a", sx.coga_os)),
               threading.Thread(target=run, args=("b", other_root / "coga"))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for result in results.values():
        assert result.returncode == 0, result.stderr
    assert {"coga/tasks/mine.md", "coga/tasks/theirs.md"} <= _remote_files(sx)


# --- 10: fail loud, retry with `coga sync` ----------------------------------------------


@pytest.mark.skipif(os.name != "posix", reason="shell hook")
def test_a_rejected_automatic_publish_preserves_command_status_and_sync_retries(sx):
    hook = _reject_pushes(sx)
    result = _stub(sx)
    assert result.returncode == 0
    assert "session-exit:" in result.stderr and HINT in result.stderr
    assert _coga(sx, "sync").returncode != 0
    hook.unlink()
    retry = _coga(sx, "sync")
    assert retry.returncode == 0, retry.stderr
    assert any(p.endswith("/a-stub/ticket.md") for p in _remote_files(sx))


@pytest.mark.skipif(os.name != "posix", reason="shell hook")
def test_a_failed_command_keeps_its_own_exit_code(sx):
    _reject_pushes(sx)
    pending = sx.coga_os / "tasks" / "x.md"
    pending.write_text("x\n", encoding="utf-8")
    failing = _coga(sx, "owner", "no-such-ticket", "someone")
    assert "session-exit:" in failing.stderr
    pending.unlink()
    clean = _coga(sx, "owner", "no-such-ticket", "someone")
    assert "session-exit:" not in clean.stderr
    assert failing.returncode == clean.returncode != 0


# --- 11, 12: catch-up ------------------------------------------------------------------


def test_catch_up_keeps_an_append_made_after_the_snapshot(sx, monkeypatch):
    d = _ticket(sx, "late")
    with (d / "events.log").open("a", encoding="utf-8") as stream:
        stream.write("2026-01-02 00:00 v1 [late] [system] published\n")
    real = session_publish._git

    def git(top, *args, **kwargs):  # type: ignore[no-untyped-def]
        if args and args[0] == "merge":
            with (d / "events.log").open("a", encoding="utf-8") as stream:
                stream.write("2026-01-02 00:01 v1 [late] [system] after snapshot\n")
        return real(top, *args, **kwargs)

    monkeypatch.setattr(session_publish, "_git", git)
    result = _publish(sx)
    assert result.commit and not result.warnings
    assert sx.git("rev-parse", "main").strip() == result.commit
    assert (d / "events.log").read_text().endswith("after snapshot\n")
    assert _status(sx).strip() == "M coga/tasks/late/events.log"


def test_a_staged_published_path_blocks_catch_up_untouched(sx):
    _ticket(sx, "staged")
    notes = sx.coga_os / "tasks" / "staged" / "notes.md"
    notes.write_text("n\n", encoding="utf-8")
    sx.git("add", str(notes))
    index_before = sx.git("ls-files", "-s")
    main_before = sx.git("rev-parse", "main").strip()
    result = _publish(sx)
    assert result.commit and any("staged change" in w for w in result.warnings)
    assert sx.git("rev-parse", "main").strip() == main_before
    assert sx.git("ls-files", "-s") == index_before


def test_failed_catch_up_is_finished_by_the_next_session_without_a_commit(sx, tmp_path):
    other = _clone(sx, tmp_path)
    _commit_in(other, "scratch.txt", "tracked upstream\n")
    exclude = sx.root / ".git" / "info" / "exclude"
    with exclude.open("a", encoding="utf-8") as stream:
        stream.write("scratch.txt\n")
    (sx.root / "scratch.txt").write_text("local ignored bytes\n", encoding="utf-8")
    (sx.coga_os / "tasks" / "note.md").write_text("n\n", encoding="utf-8")
    first = _publish(sx)
    assert first.commit and first.warnings
    assert (sx.root / "scratch.txt").read_text() == "local ignored bytes\n"
    assert sx.git("rev-parse", "main").strip() != first.commit
    assert sx.git("ls-files", "-s", "--", "coga/tasks/note.md") == ""
    (sx.root / "scratch.txt").unlink()
    second = _publish(sx)
    assert second.commit is None and not second.warnings
    assert _remote_head(sx) == first.commit
    assert sx.git("rev-parse", "main").strip() == first.commit
    assert _status(sx) == ""


# --- 13, 14: who publishes ----------------------------------------------------------------


def _recording_hook(sx, tmp_path) -> Path:
    record = tmp_path / "hook-record.txt"
    script = sx.coga_os / "workflows" / "_scripts" / "rec" / "hook"
    script.mkdir(parents=True)
    (script / "run.py").write_text(
        "import os, sys\n"
        f"with open({str(record)!r}, 'a') as f:\n"
        "    keys = sorted(k for k in os.environ if k.startswith('COGA_TASK') or k == 'SECRET_X')\n"
        "    args = ''.join('|' + a for a in sys.argv[1:])\n"
        "    f.write(','.join(keys) + '|' + os.environ.get('COGA_COGA_OS_ROOT', '') + args + '\\n')\n",
        encoding="utf-8")
    with (sx.coga_os / "coga.toml").open("a", encoding="utf-8") as stream:
        stream.write('\n[session]\nexit = "rec/hook"\n')
    return record


def test_nested_calls_skip_and_explicit_sync_runs(sx, tmp_path):
    record = _recording_hook(sx, tmp_path)
    root = str(sx.coga_os.resolve())
    nested = _coga(sx, "create", "Nested", "--description", "d", COGA_SESSION_ROOT=root)
    assert nested.returncode == 0, nested.stderr
    assert not record.exists()
    other = _coga(sx, "create", "Other root", "--description", "d",
                  COGA_SESSION_ROOT=str(tmp_path), COGA_TASK_SLUG="leak")
    assert other.returncode == 0, other.stderr
    sync = _coga(sx, "sync", COGA_SESSION_ROOT=root)
    assert sync.returncode == 0, sync.stderr
    lines = record.read_text().splitlines()
    assert lines == [f"|{root}", f"|{root}"]
    # Only a sync run from a shell asks the script to leave the branch.
    assert _coga(sx, "sync").returncode == 0
    assert record.read_text().splitlines()[-1] == f"|{root}|--leave"


def test_read_only_and_clean_commands_make_no_network_call(sx, tmp_path):
    trace = tmp_path / "trace.txt"
    for args in (("status",), ("--help",), ("recurring", "list"), ("validate",)):
        result = _coga(sx, *args, GIT_TRACE=str(trace))
        assert "session-exit" not in result.stderr, (args, result.stderr)
    text = trace.read_text() if trace.exists() else ""
    assert "fetch" not in text and "ls-remote" not in text and "push" not in text


def test_init_is_excluded_from_the_hook(sx):
    from coga.cli import _session_exit_wanted

    cfg = object()
    assert not _session_exit_wanted(["coga", "init"], cfg)
    assert not _session_exit_wanted(["coga", "launch", "x", "--read-only"], cfg)
    assert not _session_exit_wanted(["coga", "recurring", "list"], cfg)
    assert not _session_exit_wanted(["coga", "sync"], cfg)
    assert not _session_exit_wanted(["coga", "create", "--help"], cfg)
    assert not _session_exit_wanted(["coga", "create", "x"], None)
    assert _session_exit_wanted(["coga", "sync", "ticket"], cfg)
    assert _session_exit_wanted(["coga", "create", "x"], cfg)


# --- 15: local-only repositories -------------------------------------------------------


def test_no_remote_warns_once_and_succeeds(sx):
    sx.git("remote", "remove", "origin")
    result = _stub(sx)
    assert result.returncode == 0, result.stderr
    lines = [l for l in result.stderr.splitlines() if l.startswith("session-exit:")]
    assert len(lines) == 1 and "no remote" in lines[0]


def test_unborn_branch_warns_once_and_succeeds(tmp_path):
    from conftest import init_git_repo

    repo = init_git_repo(tmp_path)
    subprocess.run(["git", "-C", str(repo.root), "checkout", "-q", "--orphan", "fresh"], check=True)
    subprocess.run(["git", "-C", str(repo.root), "rm", "-rq", "--cached", "."], check=True)
    (repo.coga_os / "tasks" / "x.md").write_text("x\n", encoding="utf-8")
    result = publish_session(repo.coga_os)
    assert result.commit is None
    assert any("no commit yet" in note for note in result.notes)


def test_outside_git_is_silent(tmp_path, sx):
    plain = tmp_path / "plain" / "coga"
    (plain / "tasks").mkdir(parents=True)
    (plain / "tasks" / "x.md").write_text("x\n", encoding="utf-8")
    result = publish_session(plain)
    assert result == session_publish.PublishResult()


# --- 16: megalaunch ----------------------------------------------------------------------


def test_megalaunch_notes_a_failed_publish_and_keeps_going(sx, monkeypatch):
    from packaged import megalaunch

    from coga.create import create_task

    cfg = load_config(sx.coga_os)
    for slug in ("first", "second"):
        create_task(cfg=cfg, title=slug, workflow_name="direct/body", contexts=[],
                    owner=cfg.current_user, status="active",
        description="Do the work.", agent="claude")
    sx.git("add", "-A")
    sx.git("commit", "-qm", "Seed queue")
    sx.git("push", "-q", "origin", "main")
    codes = iter([3, 0])

    def launched(cfg, ref, ticket, **kwargs):
        return megalaunch.MegalaunchResult(slug=ref.id_slug, outcome="done", detail="finished",
                                            launched=True)

    monkeypatch.setattr(megalaunch, "interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr(megalaunch, "_launch_chain", launched)
    monkeypatch.setattr(session, "run_session_exit", lambda cfg: next(codes))
    session.begin_session(cfg)
    run = megalaunch.run_megalaunch(cfg, selection=["first", "second"])
    assert [(row.slug, row.detail) for row in run.results] == [
        ("first", "finished; session publish failed (exit 3), run `coga sync`"),
        ("second", "finished"),
    ]
    assert not session.begin_session(cfg)
    nested = megalaunch.run_megalaunch(cfg, selection=["first", "second"])
    assert [row.detail for row in nested.results] == ["finished", "finished"]


def test_session_exit_preparation_failure_is_reported(sx, capsys):
    cfg = replace(load_config(sx.coga_os), session_exit="no/such-script")
    assert session.run_session_exit(cfg) == 1
    assert "session-exit:" in capsys.readouterr().err


# --- 17: narrow refspec ---------------------------------------------------------------------


def test_a_narrow_fetch_refspec_still_publishes(sx):
    sx.git("config", "remote.origin.fetch", "+refs/heads/other:refs/remotes/origin/other")
    (sx.coga_os / "tasks" / "n.md").write_text("n\n", encoding="utf-8")
    result = _publish(sx)
    assert result.commit == _remote_head(sx)
    assert sx.git("rev-parse", "refs/remotes/origin/main").strip() == result.commit


# --- the clean no-op ---------------------------------------------------------------------


def test_nothing_to_publish_is_a_quiet_no_op(sx, monkeypatch):
    def boom(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("no fetch expected")

    monkeypatch.setattr(session_publish, "fetch_base", boom)
    assert _publish(sx) == session_publish.PublishResult()


# --- 3, 4: a launch through `cli.main` -------------------------------------------------

LAUNCH_WORKFLOW = """---
name: te
description: Enter/exit test workflow.
enter: git/ticket-enter
exit: git/ticket-exit
steps:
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


def _main(monkeypatch, *argv: str) -> int:
    import coga.cli

    monkeypatch.setattr(sys, "argv", ["coga", *argv])
    try:
        coga.cli.main()
    except SystemExit as exc:
        return int(exc.code or 0)
    return 0


def test_a_launch_publishes_its_late_usage_line_in_one_session_commit(sx, monkeypatch):
    import coga.launch as launch_module
    from coga.create import create_task
    from coga.repl_supervisor import ReplOutcome
    from coga.tasks import resolve_task

    (sx.coga_os / "workflows" / "te.md").write_text(LAUNCH_WORKFLOW, encoding="utf-8")
    cfg = load_config(sx.coga_os)
    created = create_task(cfg=cfg, title="Branch work", workflow_name="te", contexts=[],
                          owner=cfg.current_user, agent=cfg.default_agent().name,
                          status="active", description="Do the work.")
    ref = resolve_task(cfg, created["slug"])
    sx.git("add", "-A")
    sx.git("commit", "-qm", "Seed ticket")
    sx.git("push", "-q", "origin", "main")
    start = _remote_head(sx)

    def agent(cmd, env, **kwargs):  # type: ignore[no-untyped-def]
        (sx.root / "feature.txt").write_text("feature\n", encoding="utf-8")
        result = subprocess.run([sys.executable, "-m", "coga.cli", "bump", ref.id_slug],
                                cwd=sx.coga_os, env=env, encoding="utf-8", capture_output=True)
        assert result.returncode == 0, result.stdout + result.stderr
        return ReplOutcome(0, "natural")

    def usage(**kwargs):  # type: ignore[no-untyped-def]
        logfile.append_log(kwargs["cfg"], kwargs["slug"], "system", "usage line")

    calls: list[int] = []
    real_exit = session.run_session_exit

    def counting(cfg):  # type: ignore[no-untyped-def]
        calls.append(1)
        return real_exit(cfg)

    monkeypatch.setattr(launch_module, "run_with_done_marker", agent)
    monkeypatch.setattr(launch_module, "interactive_stdio_has_tty", lambda: True)
    monkeypatch.setattr(launch_module.shutil, "which", lambda name, **kw: f"/usr/bin/{name}")
    monkeypatch.setattr(launch_module.usage_tracking, "capture_session", usage)
    monkeypatch.setattr(session, "run_session_exit", counting)

    assert _main(monkeypatch, "launch", ref.id_slug) == 0
    assert calls == [1]
    subjects = _remote(sx, "log", "--format=%s", f"{start}..main").splitlines()
    assert subjects.count("coga: session state") == 1, subjects
    log_rel = _rel(sx, ref.task_dir / "events.log")
    assert _remote_show(sx, log_rel).rstrip().endswith("usage line")
    assert sx.git("branch", "--show-current").strip() == "main"
    assert _status(sx) == ""


def test_late_lines_on_a_done_ticket_are_published(sx, tmp_path):
    from coga.create import create_task

    cfg = load_config(sx.coga_os)
    task = create_task(cfg=cfg, title="Finished", workflow_name="direct/body", contexts=[],
                       owner=cfg.current_user, status="active",
        description="Do the work.", agent="claude")
    script = Path(task["path"]) / "ticket.py"
    script.write_text(
        "import os, subprocess, sys\n"
        "sys.exit(subprocess.call([sys.executable, '-m', 'coga.cli', 'bump', 'finished'],"
        " cwd=os.environ['COGA_COGA_OS_ROOT']))\n", encoding="utf-8")
    sx.git("add", "-A")
    sx.git("commit", "-qm", "Seed script")
    sx.git("push", "-q", "origin", "main")
    assert _coga(sx, "owner", "finished", "sam").returncode == 0
    launch = _coga(sx, "launch", "finished")
    assert launch.returncode == 0, launch.stderr
    local = sx.coga_os / "coga.local.toml"
    local.write_text(local.read_text(encoding="utf-8").replace("enabled = false", "enabled = true"),
                     encoding="utf-8")
    (tmp_path / "sitecustomize.py").write_text(
        "from types import SimpleNamespace\nimport requests\n"
        "requests.post = lambda *a, **kw: SimpleNamespace(status_code=200, text='ok')\n",
        encoding="utf-8")
    slack = _coga(sx, "slack", "--task", "finished", "--message", "reviewed",
                  SLACK_WEBHOOK_URL="https://example.invalid/slack",
                  PYTHONPATH=os.pathsep.join([str(tmp_path), str(SRC)]))
    assert slack.returncode == 0, slack.stderr
    log = _remote_show(sx, "coga/tasks/finished/events.log")
    assert "owner 'marc' → 'sam'" in log
    assert log.index("task done") < log.index("script exited with code 0") < log.index("slack: reviewed")
    assert _status(sx) == ""


def test_authoring_and_chat_publish_distinct_session_logs(sx, tmp_path):
    config = sx.coga_os / "coga.toml"
    config.write_text(config.read_text(encoding="utf-8").replace(
        'cli = "claude"', f"cli = {json.dumps(sys.executable)}"), encoding="utf-8")
    (tmp_path / "sitecustomize.py").write_text(
        "from coga import launch\n"
        "from coga.repl_supervisor import ReplOutcome\n"
        "launch.interactive_stdio_has_tty = lambda: True\n"
        "launch.run_with_done_marker = lambda *a, **kw: ReplOutcome(0, 'natural')\n",
        encoding="utf-8")
    seen = set()
    for command, ref in [("ticket", "bootstrap/ticket"), ("chat", "bootstrap/orient")]:
        result = _coga(sx, command, PYTHONPATH=os.pathsep.join([str(tmp_path), str(SRC)]))
        assert result.returncode == 0, result.stderr
        logs = _remote_files(sx, "coga/log")
        [new] = logs - seen
        lines = _remote_show(sx, new).splitlines()
        assert any(f"[{ref}]" in line and '"schema":' in line for line in lines)
        assert _status(sx, "coga/log") == ""
        seen = logs


@pytest.mark.parametrize("local_is_directory", [False, True])
def test_attachment_collision_keeps_remote_only_entries(sx, tmp_path, local_is_directory):
    other = _clone(sx, tmp_path)
    attachment = "coga/tasks/group/attachment"
    local = attachment + "/local.md" if local_is_directory else attachment
    upstream = attachment if local_is_directory else attachment + "/remote.md"
    _commit_in(other, upstream, "remote content\n")
    before = _remote_head(sx)
    file = sx.root / local
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("local content\n", encoding="utf-8")

    with pytest.raises(PublishRefused, match=upstream):
        _publish(sx)

    assert _remote_head(sx) == before
    assert file.read_text(encoding="utf-8") == "local content\n"


def test_unrelated_edit_does_not_republish_a_log_removed_upstream(sx, tmp_path):
    sx.git("checkout", "-qb", "feature")
    log = sx.coga_os / "log" / "session.log"
    log.parent.mkdir(exist_ok=True)
    log.write_text("session\n", encoding="utf-8")
    assert _publish(sx).commit
    other = _clone(sx, tmp_path)
    _commit_in(other, "coga/log/session.log", None)
    (sx.coga_os / "tasks/notes.md").write_text("new work\n", encoding="utf-8")

    assert _publish(sx).published == ["coga/tasks/notes.md"]
    assert "coga/log/session.log" not in _remote_files(sx)


def test_local_ref_lock_after_push_warns_and_allows_catch_up_on_retry(sx):
    sx.git("checkout", "-qb", "feature")
    (sx.coga_os / "tasks/notes.md").write_text("session\n", encoding="utf-8")
    old = sx.git("rev-parse", "main").strip()
    lock = sx.root / ".git/refs/heads/main.lock"
    lock.touch()
    try:
        result = _coga(sx, "sync", COGA_SESSION_ROOT=str(sx.coga_os.resolve()))
        assert result.returncode == 0, result.stderr
        assert "published" in result.stderr and "local catch-up failed" in result.stderr
        assert "state left unpublished" not in result.stderr
        landed = _remote_head(sx)
        assert landed != old and sx.git("rev-parse", "main").strip() == old
        # From a shell, sync will not switch onto a base that missed the publish.
        refused = _coga(sx, "sync")
        assert refused.returncode == 1, refused.stderr
        assert "the local checkout did not catch up" in refused.stderr
        assert sx.git("branch", "--show-current").strip() == "feature"
    finally:
        lock.unlink()
    assert _publish(sx).commit is None
    assert sx.git("rev-parse", "main").strip() == landed == _remote_head(sx)


def test_staged_state_on_unborn_branch_reports_unpublished(sx):
    sx.git("checkout", "-q", "--orphan", "fresh")
    sx.git("rm", "-rq", "--cached", ".")
    pending = sx.coga_os / "tasks/staged.md"
    pending.write_text("pending\n", encoding="utf-8")
    sx.git("add", str(pending))
    assert any("no commit yet" in note for note in _publish(sx).notes)


def test_broken_worktree_pointer_reports_git_failure(tmp_path):
    root = tmp_path / "broken"
    (root / "tasks").mkdir(parents=True)
    (root / ".git").write_text("gitdir: missing-git-dir\n", encoding="utf-8")
    with pytest.raises(SessionPublishError, match="missing-git-dir"):
        publish_session(root)


# --- carried tickets on a ticket branch -------------------------------------------


def _carry_to(repo, directory: Path, branch: str) -> None:
    """Switch to `branch` as `git/ticket-enter` does, carrying the live ticket."""
    import ticket_git

    top = repo.root.resolve()
    paths = ticket_git.TicketPaths(
        top=top, ticket=(directory / "ticket.md").resolve(),
        ticket_rel=_rel(repo, directory / "ticket.md"), task_rel=_rel(repo, directory),
        tasks_rel=_rel(repo, repo.coga_os / "tasks"), logs_rel=_rel(repo, repo.coga_os / "log"),
    )
    ticket_git.switch_carrying(paths, branch, "--", branch)


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, (old, text)
    path.write_text(text.replace(old, new), encoding="utf-8")


def _stale_ticket_branch(sx) -> Path:
    """A ticket whose branch HEAD holds an older copy than the base, carried onto it.

    The base's later step edits the same section the session then edits,
    so a merge with the branch HEAD's copy as its base would conflict.
    """
    d = _ticket(sx, "carried", body="Progress: none.\n")
    sx.git("branch", "coga/carried")
    _replace(d / "ticket.md", "Progress: none.", "Progress: step 2 started.")
    assert _publish(sx).published == ["coga/tasks/carried/ticket.md"]
    assert sx.git("rev-parse", "main").strip() == _remote_head(sx)
    _carry_to(sx, d, "coga/carried")
    assert sx.git("branch", "--show-current").strip() == "coga/carried"
    assert "Progress: none." in sx.git("show", "HEAD:coga/tasks/carried/ticket.md")
    return d


def test_a_carried_ticket_publishes_from_its_branch_when_the_base_kept_it(sx):
    d = _stale_ticket_branch(sx)
    _replace(d / "ticket.md", "Progress: step 2 started.", "Progress: step 2 half done.")
    result = _publish(sx)
    assert result.published == ["coga/tasks/carried/ticket.md"]
    assert "step 2 half done" in _remote_show(sx, "coga/tasks/carried/ticket.md")
    # The record must survive code commits on the same branch.
    sx.git("commit", "--allow-empty", "-qm", "Feature work")
    _replace(d / "ticket.md", "step 2 half done", "step 2 done")
    assert _publish(sx).published == ["coga/tasks/carried/ticket.md"]
    assert "Progress: step 2 done." in _remote_show(sx, "coga/tasks/carried/ticket.md")
    assert sx.git("branch", "--show-current").strip() == "coga/carried"


@pytest.mark.parametrize("own_commit", [False, True])
def test_a_carried_ticket_the_base_changed_after_the_carry_refuses(sx, tmp_path, own_commit):
    d = _stale_ticket_branch(sx)
    if own_commit:
        (sx.root / "feature.txt").write_text("feature\n", encoding="utf-8")
        sx.git("add", "feature.txt")
        sx.git("commit", "-qm", "Feature")
    other = _clone(sx, tmp_path)
    _commit_in(other, "coga/tasks/carried/ticket.md",
               (other / "coga/tasks/carried/ticket.md").read_text(encoding="utf-8")
               .replace("step 2 started", "step 2 started; remote note"))
    before = _remote_head(sx)
    _replace(d / "ticket.md", "Progress: step 2 started.", "Progress: step 2 half done.")
    with pytest.raises(PublishRefused) as refused:
        _publish(sx)
    message = str(refused.value)
    assert "coga/tasks/carried/ticket.md (changed on the remote since this checkout took it, and the changes do not merge)" \
        in message, message
    if own_commit:
        assert "git switch main && git merge --ff-only origin/main" in message, message
        assert "Save a copy" in message and "run `coga sync`" in message, message
    else:  # nothing on the branch to keep: the exact recovery commands apply
        assert "`coga/carried` is merged or stale" in message, message
    assert _remote_head(sx) == before
    assert "half done" in (d / "ticket.md").read_text(encoding="utf-8")


def test_a_ticket_created_on_a_feature_branch_can_be_edited_and_published_again(sx):
    sx.git("checkout", "-qb", "feature")
    assert _stub(sx).returncode == 0
    ticket = next((sx.coga_os / "tasks").glob("*/a-stub/ticket.md"), None) or next(
        (sx.coga_os / "tasks").rglob("a-stub/ticket.md"))
    _replace(ticket, "Something to do.", "Something to do, refined.")
    result = _coga(sx, "sync", COGA_SESSION_ROOT=str(sx.coga_os.resolve()))
    assert result.returncode == 0, result.stderr
    assert "Something to do, refined." in _remote_show(sx, _rel(sx, ticket))
    assert sx.git("branch", "--show-current").strip() == "feature"


def test_a_head_move_drops_the_carried_base(sx):
    d = _stale_ticket_branch(sx)
    # Committing another copy moves HEAD's entry, and the working file now
    # extends that copy: the carried record no longer applies, so HEAD's
    # entry is the base again and the base's newer copy is protected.
    _replace(d / "ticket.md", "Progress: step 2 started.", "Progress: rewritten by hand.")
    sx.git("add", "coga/tasks/carried/ticket.md")
    sx.git("commit", "-qm", "commit another ticket copy by hand")
    _replace(d / "ticket.md", "rewritten by hand", "rewritten by hand, then edited")
    with pytest.raises(PublishRefused, match="changed on the remote since this checkout took it"):
        _publish(sx)


def test_returning_without_a_carry_cannot_publish_a_stale_copy(sx):
    d = _stale_ticket_branch(sx)
    result = _coga(sx, "sync")
    assert result.returncode == 0, result.stderr
    assert sx.git("branch", "--show-current").strip() == "main"
    before = _remote_head(sx)
    sx.git("switch", "coga/carried")
    _replace(d / "ticket.md", "Progress: none.", "Progress: stale edit.")
    with pytest.raises(PublishRefused, match="carried/ticket.md"):
        _publish(sx)
    assert _remote_head(sx) == before


def test_carried_executable_keeps_its_mode_when_git_ignores_filemode(sx):
    d = _ticket(sx, "mode")
    sx.git("branch", "coga/mode")
    tool = d / "tool.sh"
    tool.write_text("echo first\n", encoding="utf-8")
    sx.git("add", "--chmod=+x", _rel(sx, tool))
    sx.git("commit", "-qm", "new executable on the base")
    sx.git("push", "-q", "origin", "main")
    sx.git("config", "core.filemode", "false")
    _carry_to(sx, d, "coga/mode")
    tool.write_text("echo second\n", encoding="utf-8")
    _publish(sx)
    assert _remote(sx, "ls-tree", "main", "--", _rel(sx, tool)).startswith("100755 blob")
