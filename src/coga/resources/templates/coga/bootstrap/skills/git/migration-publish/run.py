"""Temporary format-migration publisher (simplify/13).

Removed by simplify/9 after 2027-03-09, together with `coga.format_bridge`.
See SKILL.md for the three subcommands and `coga/git` for the contract.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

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
    ignored = [path for code, path in _status(coga or ".", ignored=True) if code == "!!"]
    print(json.dumps({
        "mode": "git", "base": branch, "remote": remote, "oid": head,
        "coga": coga or ".", "ignored": ignored,
    }))
    return 0


def _changed(state: dict) -> list[str]:
    before = set(state["ignored"])
    return sorted(
        path for code, path in _status(state["coga"], ignored=True)
        if not (code == "!!" and path in before)
    )


def _restore(state: dict, paths: list[str]) -> None:
    oid = state["oid"]
    top = Path(_out("rev-parse", "--show-toplevel")).resolve()
    for path in paths:
        if _git("cat-file", "-e", f"{oid}:{path}").returncode == 0:
            _out("checkout", oid, "--", path)
            continue
        target = top / path
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif target.exists() or target.is_symlink():
            target.unlink()
        parent = target.parent
        while parent != top and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent


def restore(state: dict) -> int:
    if state["mode"] != "git":
        return 0
    paths = _changed(state)
    try:
        _restore(state, paths)
    except (MigrationGitError, OSError) as exc:
        raise MigrationGitError(
            f"could not restore {', '.join(paths)} to {state['oid'][:12]}: {exc}; "
            f"restore them with `git checkout {state['oid'][:12]} -- <path>` and "
            "delete the files it does not know"
        ) from exc
    if paths:
        print(f"{PREFIX}: restored {len(paths)} path(s) to {state['oid'][:12]}", file=sys.stderr)
    return 0


def publish(state: dict) -> int:
    if state["mode"] != "git":
        return 0
    oid, base, remote = state["oid"], state["base"], state["remote"]
    if _out("rev-parse", "HEAD") != oid or current_branch() != base:
        raise MigrationGitError(f"HEAD moved off `{base}` at {oid[:12]} during the migration")
    paths = _changed(state)
    if not paths:
        print(f"{PREFIX}: nothing changed; no migration commit")
        return 0
    try:
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
            _out("read-tree", oid, env=env)
            _out("add", "--all", "--force", "--", *paths, env=env)
            tree = _out("write-tree", env=env)
        commit = _out("commit-tree", tree, "-p", oid, "-m", MESSAGE)
    except (MigrationGitError, OSError):
        restore(state)
        raise
    if remote is not None:
        pushed = _git("push", "--quiet", remote, f"{commit}:refs/heads/{base}")
        if pushed.returncode != 0:
            _out("update-ref", PENDING_REF, commit)
            restore(state)
            print(
                f"{PREFIX}: pushing the migration commit {commit[:12]} to "
                f"`{remote}/{base}` was rejected: {pushed.stderr.strip()}\n"
                f"{PREFIX}: the commit is kept at {PENDING_REF} and the checkout "
                f"is back at {oid[:12]}. Fix the cause (for example pull "
                f"`{base}` if `{remote}/{base}` moved), then rerun the command; "
                "it migrates again and replaces the kept commit.",
                file=sys.stderr,
            )
            return 3
    try:
        _out("update-ref", f"refs/heads/{base}", commit, oid)
        _out("reset", "--quiet")
        _git("update-ref", "-d", PENDING_REF)
    except MigrationGitError as exc:
        where = f"`{remote}/{base}`" if remote else "nowhere (no remote)"
        raise MigrationGitError(
            f"published {commit} to {where}, but updating local `{base}` failed: "
            f"{exc}; run `git reset --soft {commit}` on `{base}`"
        ) from exc
    if remote is None:
        print(f"{PREFIX}: committed {commit[:12]} on `{base}`; there is no remote to publish to")
    else:
        print(f"{PREFIX}: published {commit[:12]} to `{remote}/{base}`")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in ("check", "publish", "restore"):
        print("usage: run.py check|publish|restore", file=sys.stderr)
        return 2
    try:
        if argv[0] == "check":
            return check()
        state = json.loads(sys.stdin.read())
        if state["mode"] == "git":
            os.chdir(_out("rev-parse", "--show-toplevel"))
        return publish(state) if argv[0] == "publish" else restore(state)
    except (MigrationGitError, RecurringCheckoutError, OSError) as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
