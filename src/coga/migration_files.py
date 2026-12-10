"""Raw file receipts for the temporary format bridge (simplify/9 removes them).

Each packaged worker records its own write set in invocation scratch. The
publisher reads the captured bytes, and recovery only undoes a worker write
while the checkout still matches that worker's result.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from coga.atomicio import atomic_write_bytes, atomic_write_text
from coga.config import Config
from coga.logfile import ticket_logs_under
from coga.paths import retired_log_path

JOURNAL_ENV = "COGA_MIGRATION_JOURNAL"
# [mode, SHA-256] for a file, [mode, null] for a directory, null for absence.
Image = tuple[int, str | None] | None


def _image(path: Path, blobs: Path | None = None) -> Image:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return None
    if stat.S_ISDIR(mode):
        return mode, None
    if not stat.S_ISREG(mode):
        raise OSError(f"migration target is linked or not a regular file: {path}")
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if blobs is not None and not (blobs / digest).exists():
        atomic_write_bytes(blobs / digest, data)
    return mode, digest


def checked_path(root: Path, path: Path) -> Path:
    for parent in (path, *path.parents):
        if parent == root:
            return path
        if parent.is_symlink():
            raise OSError(f"migration target traverses a symlink: {path}")
    raise OSError(f"migration target outside {root}: {path}")


def deletion_paths(cfg: Config, directory: Path) -> list[Path]:
    checked_path(cfg.repo_root, directory)
    contents = [checked_path(cfg.repo_root, path) for path in directory.rglob("*")]
    retired = [checked_path(cfg.repo_root, retired_log_path(cfg, tag))
               for tag, _ in ticket_logs_under(cfg, directory)]
    return [directory, *contents, *retired]


@contextmanager
def record_changes(cfg: Config, paths: Callable[[], Iterable[Path]]) -> Iterator[Config]:
    """Run one worker operation on private copies, then install its exact delta."""
    location = os.environ.get(JOURNAL_ENV)
    if not location:  # Manual bootstrap commands still run directly.
        yield cfg
        return
    root, journal = cfg.repo_root, Path(location)
    targets = {checked_path(root, path) for path in paths()}
    for path in tuple(targets):
        for parent in path.parents:
            if parent == root or parent.exists():
                break
            targets.add(parent)
    before = {path.relative_to(root).as_posix(): _image(path, journal) for path in targets}
    with TemporaryDirectory(dir=journal) as temp:
        scratch = Path(temp)
        for name, image in before.items():
            if image is not None:
                dest = scratch / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                _install(dest, image, journal)
        yield replace(cfg, repo_root=scratch)
        after = {name: _image(scratch / name, journal) for name in before}
    # Write-ahead receipt. Even a worker killed during installation can undo
    # every completed write using the same before/after comparison.
    receipt = journal / f"{len(list(journal.glob('*.json')))}.json"
    atomic_write_text(receipt, json.dumps({"before": before, "after": after}))
    changes = {name: (old, after[name]) for name, old in before.items() if old != after[name]}
    _apply_images(root, journal, changes)


def _install(path: Path, image: Image, journal: Path) -> None:
    if image is None:
        if path.is_dir():
            path.rmdir()
        else:
            path.unlink()
        return
    mode, digest = image
    if digest is None:
        path.mkdir(exist_ok=True)
    else:
        atomic_write_bytes(path, (journal / digest).read_bytes())
    path.chmod(stat.S_IMODE(mode))


def changed_files(journal: Path) -> dict[str, tuple[Image, Image]]:
    result: dict[str, tuple[Image, Image]] = {}
    for index in range(len(list(journal.glob("*.json")))):
        batch = json.loads((journal / f"{index}.json").read_text(encoding="utf-8"))
        for name, initial in batch["before"].items():
            before = tuple(initial) if initial else None
            final = batch["after"][name]
            after = tuple(final) if final else None
            if name in result:
                before = result[name][0]
            result[name] = before, after
    return {name: pair for name, pair in result.items() if pair[0] != pair[1]}


def _apply_images(
    root: Path, journal: Path, changes: dict[str, tuple[Image, Image]], *, restoring: bool = False,
) -> None:
    # Create parents first. Delete files before attempting to remove directories.
    def order(name: str) -> tuple[bool, int]:
        removing = changes[name][1] is None
        depth = len(Path(name).parts)
        return removing, -depth if removing else depth

    conflicts = []
    for name in sorted(changes, key=order):
        path = checked_path(root, root / name)
        expected, desired = changes[name]
        current = _image(path)
        if restoring and current == desired:
            continue  # The worker never reached this write, or it was already undone.
        if current != expected:
            conflicts.append(name)
            continue
        if restoring and desired is None and path.is_dir() and any(path.iterdir()):
            continue  # Another writer added content to this newly created directory.
        _install(path, desired, journal)
    if conflicts:
        raise OSError(f"concurrent changes in {', '.join(conflicts)}; "
                      f"reconcile these paths with the pre-apply bytes in {journal}")


def restore_files(root: Path, journal: Path) -> None:
    undo = {name: (after, before) for name, (before, after) in changed_files(journal).items()}
    _apply_images(root, journal, undo, restoring=True)


def verify_result(root: Path, changes: dict[str, tuple[Image, Image]]) -> None:
    for name, (_, after) in changes.items():
        if _image(checked_path(root, root / name)) != after:
            raise OSError(f"{name} changed since the worker finished")
