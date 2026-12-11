"""Temporary format-migration publisher (simplify/13).

Removed by simplify/9 after 2027-03-09, together with `coga.format_bridge`.
See README.md for the two subcommands and `coga/git` for the contract.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from coga.migration_files import Image, changed_files, verify_result
from coga.recurring_checkout import (
    RecurringCheckoutError,
    base_remote,
    current_branch,
    fetch_and_compare,
    inside_work_tree,
    require_base_branch,
)

PREFIX = "migration-publish"
PENDING_REF = "refs/coga/migration/pending"
MESSAGE = "coga: migrate legacy ticket and recurring state"


class MigrationGitError(Exception):
    """The migration cannot be checked or published; the message says why."""


def _git(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], text=True, capture_output=True, check=False, env=env)


def _out(*args: str, env: dict[str, str] | None = None) -> str:
    completed = _git(*args, env=env)
    if completed.returncode != 0:
        raise MigrationGitError(
            f"`git {' '.join(args)}` failed: {(completed.stderr or completed.stdout).strip()}"
        )
    return completed.stdout.strip()


def _status(*paths: str, ignored: bool = False) -> list[tuple[str, str]]:
    args = ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames"]
    if ignored:
        args.append("--ignored=matching")
    completed = _git(*args, "--", *paths) if paths else _git(*args)
    if completed.returncode != 0:
        raise MigrationGitError(f"`git status` failed: {completed.stderr.strip()}")
    raw = completed.stdout  # unstripped: the status column may start with a space
    return [(entry[:2], entry[3:]) for entry in raw.split("\0") if entry]


def _coga_rel(top: Path) -> str:
    rel = Path.cwd().resolve().relative_to(top).as_posix()
    return "" if rel == "." else rel


def _join(prefix: str, name: str) -> str:
    return f"{prefix}/{name}" if prefix else name


def check() -> int:
    if not inside_work_tree():
        print(json.dumps({"mode": "none"}))
        return 0
    branch = current_branch()
    remote = base_remote(branch) if branch else None
    try:
        require_base_branch(branch, remote)
    except RecurringCheckoutError as exc:
        raise MigrationGitError(f"{exc}, then retry") from exc
    head = _git("rev-parse", "--verify", "--quiet", "HEAD^{commit}").stdout.strip()
    if not head:
        raise MigrationGitError(
            f"`{branch}` has no commit yet, so there is no committed state to migrate"
        )
    top = Path(_out("rev-parse", "--show-toplevel")).resolve()
    coga = _coga_rel(top)
    # Porcelain paths are top-relative; so is every pathspec from here on.
    os.chdir(top)
    dirty = [path for _, path in _status()]
    if dirty:
        listed = ", ".join(dirty[:5]) + (" …" if len(dirty) > 5 else "")
        raise MigrationGitError(
            f"the checkout has uncommitted or untracked changes ({listed}); "
            "commit, publish (`coga sync`) or remove them, then retry"
        )
    state_paths = [_join(coga, "tasks"), _join(coga, "log"), _join(coga, "log.md")]
    ignored_state = [path for code, path in _status(*state_paths, ignored=True) if code == "!!"]
    if ignored_state:
        raise MigrationGitError(
            f"ignored files under the ticket state ({', '.join(ignored_state[:5])}) "
            "could be lost by the migration; move or commit them, then retry"
        )
    if remote is not None:
        ahead, behind = fetch_and_compare(branch, remote)
        if ahead or behind:
            raise MigrationGitError(
                f"local `{branch}` is {ahead} ahead and {behind} behind "
                f"`{remote}/{branch}`; pull or reconcile `{branch}` with "
                f"`{remote}/{branch}`, then retry"
            )
    print(json.dumps({
        "mode": "git", "base": branch, "remote": remote, "oid": head,
        "coga": coga or ".",
    }))
    return 0


def _entry(
    journal: Path, path: str, image: Image, *, write: bool = False, git_mode: str | None = None,
) -> tuple[str, str] | None:
    if image is None or image[1] is None:
        return None
    mode, digest = image
    args = ["hash-object"]
    if write:
        args.append("-w")
    oid = _out(*args, "--path", path, str(journal / digest))
    return git_mode or ("100755" if mode & stat.S_IXUSR else "100644"), oid


def _migration_tree(state: dict, journal: Path) -> str:
    root = Path(state["coga"])
    changes = changed_files(journal)
    verify_result(root.absolute(), changes)
    trust_mode = _git("config", "--bool", "core.filemode").stdout.strip() != "false"
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        _out("read-tree", state["oid"], env=env)
        for name, (before, after) in changes.items():
            if (before and before[1] is None) or (after and after[1] is None):
                continue  # Git tracks files, not directory entries.
            path = (root / name).as_posix()
            base = _out("--literal-pathspecs", "ls-files", "--stage", "--", path, env=env)
            base_entry = tuple(base.split()[:2]) if base else None
            # Without executable-bit support Git retains a tracked file's mode.
            git_mode = None if trust_mode else (base_entry[0] if base_entry else "100644")
            expected = _entry(journal, path, before, git_mode=git_mode)
            if base_entry != expected:
                raise MigrationGitError(f"{path} changed after checkout preflight; reconcile and retry")
            entry = _entry(journal, path, after, write=True, git_mode=git_mode)
            if entry is None:
                _out("update-index", "--force-remove", "--", path, env=env)
            else:
                mode, oid = entry
                _out("update-index", "--add", "--cacheinfo", mode, oid, path, env=env)
        return _out("write-tree", env=env)


def publish(state: dict) -> int:
    if state["mode"] != "git":
        return 0
    oid, base, remote = state["oid"], state["base"], state["remote"]
    if _out("rev-parse", "HEAD") != oid or current_branch() != base:
        raise MigrationGitError(f"HEAD moved off `{base}` at {oid[:12]} during the migration")
    tree = _migration_tree(state, Path(state["journal"]))
    if tree == _out("rev-parse", f"{oid}^{{tree}}"):
        print(f"{PREFIX}: nothing changed; no migration commit")
        return 0
    commit = _out("commit-tree", tree, "-p", oid, "-m", MESSAGE)
    if remote is not None:
        pushed = _git("push", "--quiet", remote, f"{commit}:refs/heads/{base}")
        if pushed.returncode != 0:
            _out("update-ref", PENDING_REF, commit)
            print(
                f"{PREFIX}: pushing the migration commit {commit[:12]} to "
                f"`{remote}/{base}` was rejected: {pushed.stderr.strip()}\n"
                f"{PREFIX}: the commit is kept at {PENDING_REF}. "
                f"Fix the cause (for example pull "
                f"`{base}` if `{remote}/{base}` moved), then rerun the command; "
                "it migrates again and replaces the kept commit.",
                file=sys.stderr,
            )
            return 3
    try:
        _out("update-ref", f"refs/heads/{base}", commit, oid)
        _out("read-tree", "-i", "-m", oid, commit)
        _out("update-ref", "-d", PENDING_REF)
    except MigrationGitError as exc:
        where = f"`{remote}/{base}`" if remote else "nowhere (no remote)"
        print(f"{PREFIX}: migration commit {commit} published to {where}, but updating "
              f"local `{base}` failed: {exc}. Reconcile the local ref and index with "
              f"{commit} before retrying.", file=sys.stderr)
        return 4  # The remote may already have the commit. Keep the worker output.
    if remote is None:
        print(f"{PREFIX}: committed {commit[:12]} on `{base}`; there is no remote to publish to")
    else:
        print(f"{PREFIX}: published {commit[:12]} to `{remote}/{base}`")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in ("check", "publish"):
        print("usage: run.py check|publish", file=sys.stderr)
        return 2
    try:
        if argv[0] == "check":
            return check()
        state = json.loads(sys.stdin.read())
        if state["mode"] == "git":
            os.chdir(_out("rev-parse", "--show-toplevel"))
        return publish(state)
    except (MigrationGitError, RecurringCheckoutError, OSError) as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
