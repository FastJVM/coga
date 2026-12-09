"""Open a Git branch for the current ticket and record its base and remote."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from coga.blackboard import read_dev_fields, set_dev_fields
from coga.taskfile import TaskFileError, read_blackboard, replace_blackboard
from coga.paths import script_skill_library

sys.path.insert(0, str(script_skill_library("git/_lib")))
from git_workflow import fresh_branch_name


def output(*argv: str) -> str:
    return subprocess.check_output(argv, text=True).strip()


TICKET_BRANCH_PREFIX = "coga/"


def current_base() -> str | None:
    """The checked-out branch, unless it is another ticket's branch.

    A session that ends on its ticket branch leaves the checkout there, so
    basing a new ticket on the current `coga/*` branch would stack it on
    unrelated work. Those fall back to the default branch.
    """
    current = output("git", "branch", "--show-current")
    if not current or current.startswith(TICKET_BRANCH_PREFIX):
        return None
    return current


def default_branch() -> str:
    head = subprocess.run(
        ["git", "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"],
        text=True, capture_output=True,
    ).stdout.strip()
    if head.startswith("origin/"):
        return head.removeprefix("origin/")
    info = json.loads(output("gh", "repo", "view", "--json", "defaultBranchRef"))
    name = (info.get("defaultBranchRef") or {}).get("name")
    if not name:
        raise ValueError("Cannot determine the default branch. Supply --base.")
    return name


def start_point(base: str, remote: str) -> str:
    """Create the branch from its base, never from whatever HEAD is."""
    for ref in (f"refs/heads/{base}", f"refs/remotes/{remote}/{base}"):
        if subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
            capture_output=True,
        ).returncode == 0:
            return ref
    raise ValueError(f"Base branch {base!r} exists neither locally nor on {remote!r}")


def task_unit(ticket: Path) -> Path:
    """The ticket file, or its directory for a directory-form task."""
    return ticket.parent if ticket.name == "ticket.md" else ticket


def create_carrying_ticket(ticket: Path, branch: str, start: str) -> None:
    """Create `branch` at `start` and carry the live ticket onto it.

    The base may lack the ticket (it was committed only on the branch the
    checkout was on) or hold an older copy. Either way the ticket on disk is
    the live state: set it aside so the switch cannot refuse over it or
    replace it, then write it back on the new branch. A failed switch puts it
    back where it was.
    """
    unit = task_unit(ticket)
    rel = str(unit)
    staged = subprocess.run(["git", "diff", "--cached", "--quiet", "--", rel])
    if staged.returncode == 1:
        raise ValueError(f"Commit or unstage the ticket changes under {unit} before switching branches.")
    staged.check_returncode()
    tracked = output("git", "ls-files", "-z", "--", rel)

    # A rename on the same filesystem preserves modes, symlinks and directories.
    backup = Path(tempfile.mkdtemp(prefix=".coga-branch-", dir=unit.parent))
    saved = backup / unit.name
    try:
        unit.rename(saved)
    except OSError:
        backup.rmdir()
        raise
    try:
        if tracked:
            subprocess.run(
                ["git", "restore", "--source=HEAD", "--worktree", "--", rel], check=True,
            )
        subprocess.run(["git", "switch", "-c", branch, start], check=True)
    finally:
        try:
            if unit.is_dir() and not unit.is_symlink():
                shutil.rmtree(unit)
            else:
                unit.unlink(missing_ok=True)
            saved.rename(unit)
        except OSError as exc:
            raise OSError(f"Cannot restore {unit}. The live ticket is saved at {saved}: {exc}") from exc
        backup.rmdir()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base")
    parser.add_argument("--no-bump", action="store_true")
    args = parser.parse_args()
    try:
        path = Path(os.environ["COGA_TASK_TICKET"])
        slug = os.environ["COGA_TASK_SLUG"]
        fields = read_dev_fields(read_blackboard(path))
        branch = fields.get("branch")
        base = fields.get("base")
        if base and args.base and base != args.base:
            raise ValueError(f"--base {args.base!r} disagrees with the recorded base {base!r}")
        if not base:
            base = args.base or (None if branch else current_base())
            if not base:
                base = default_branch()
        remote = fields.get("remote")
        if not remote:
            remote = output("git", "for-each-ref", "--format=%(upstream:remotename)", f"refs/heads/{base}")
            remote = remote or "origin"
        if branch:
            subprocess.run(["git", "switch", "--", branch], check=True)
        else:
            branch = fresh_branch_name(slug, remote)
            create_carrying_ticket(path, branch, start_point(base, remote))
        region = read_blackboard(path)
        additions = {
            key: value for key, value in {"branch": branch, "base": base, "remote": remote}.items()
            if key not in fields
        }
        live = read_dev_fields(region)
        for key, value in {"branch": branch, "base": base, "remote": remote}.items():
            if key in live and live[key] != value:
                raise ValueError(f"Live ticket's {key}: {live[key]} disagrees with {value}")
            if key not in live:
                additions[key] = value
        if additions:
            replace_blackboard(path, set_dev_fields(region, **additions))
        if not args.no_bump:
            subprocess.run([sys.executable, "-m", "coga.cli", "bump", slug], check=True)
    except subprocess.CalledProcessError as exc:
        return exc.returncode if exc.returncode > 0 else 1
    except (OSError, ValueError, KeyError, TaskFileError) as exc:
        print(f"open-branch: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
