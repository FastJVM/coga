"""Carry selected working files across Git checkout operations."""

from __future__ import annotations

import shutil
import subprocess
from collections import Counter
from pathlib import Path


class GitCarryError(Exception):
    """Git could not clear the selected changes."""


def save_carried_files(top: Path, carried: tuple[str, ...], backup: Path) -> None:
    for rel in carried:
        source = top / rel
        if source.is_symlink() or source.is_file():
            dest = backup / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest, follow_symlinks=False)


def clear_carried_changes(top: Path, carried: tuple[str, ...], *, staged: bool = False) -> None:
    tracked = []
    for rel in carried:
        file = top / rel
        if subprocess.run(["git", "cat-file", "-e", f"HEAD:{rel}"], cwd=top,
                          capture_output=True).returncode == 0:
            tracked.append(f":(top,literal){rel}")
        elif file.is_symlink() or file.is_file():
            file.unlink()
    if tracked:
        flags = ["--staged"] if staged else []
        result = subprocess.run(
            ["git", "restore", "--source=HEAD", "--worktree", *flags, "--", *tracked],
            cwd=top, text=True, capture_output=True,
        )
        if result.returncode:
            raise GitCarryError(f"git restore failed: {result.stderr.strip()}")
        # With `core.autocrlf`, a restored file can keep a stale index stat and
        # still read as modified, so a fast-forward refuses to overwrite it.
        # Re-add the restored paths: their content now equals the index blob.
        result = subprocess.run(
            ["git", "add", "--", *tracked], cwd=top, text=True, capture_output=True,
        )
        if result.returncode:
            raise GitCarryError(f"git add failed: {result.stderr.strip()}")


def restore_carried_files(top: Path, carried: tuple[str, ...], backup: Path) -> None:
    for rel in carried:
        target = top / rel
        if target.is_symlink() or target.is_file():
            target.unlink()
    save_carried_files(backup, carried, top)


def carry_log_appends(before: str, working: str, published: str) -> str:
    """Append pending audit lines missing from the incoming log."""
    if not working.startswith(before):
        raise GitCarryError("local edits to existing audit lines")
    # Each identical event is a separate append. Compare only occurrences
    # added since the common local base.
    added = Counter(published.splitlines()) - Counter(before.splitlines())
    pending = []
    for line in working[len(before):].splitlines():
        if added[line]:
            added[line] -= 1
        elif line:
            pending.append(line)
    if pending and published and not published.endswith("\n"):
        published += "\n"
    return published + "".join(f"{line}\n" for line in pending)
