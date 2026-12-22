"""Publish bases: the remote version each carried Coga state file extends.

The session publisher (`git/session-exit`) publishes a changed non-log state
path only when the remote tip still holds the version the working file was
derived from: its publish base. By default that is `HEAD`'s entry. On a
ticket branch Coga state is never committed, so `HEAD`'s copy is frozen when
the branch is cut, while the live ticket is carried in from the base at every
step. So the step scripts that carry a file across a branch switch or a
rebase keep its base, and a session publish records what it pushed as the
path's new base.

Records live in `<git dir>/coga-publish-bases.json`, one file per worktree,
never shared. Scope them to the checkout (switching away and back can
restore a stale file at the same commit) and to each path's HEAD entry
(ordinary code commits leave it alone). See `coga/git` ("Session publish").
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Iterable, Mapping
from pathlib import Path

STORE = "coga-publish-bases.json"

Entry = tuple[str, str] | None
"""A tree entry `(mode, oid)`, or None when the path is absent."""


class PublishBaseError(ValueError):
    """The publish-base record cannot be read or written; the message says why."""


def _git(top: Path, *args: str) -> str:
    completed = subprocess.run(["git", *args], cwd=top, capture_output=True, check=False)
    if completed.returncode:
        raise PublishBaseError(
            f"`git {' '.join(args)}` failed: {os.fsdecode(completed.stderr).strip()}")
    return os.fsdecode(completed.stdout)


def _store(top: Path) -> Path:
    path = Path(_git(top, "rev-parse", "--git-path", STORE).strip())
    return path if path.is_absolute() else top / path


def _checkout(store: Path) -> list[int]:
    # Git replaces the worktree's HEAD file on switch, even when returning
    # to the same branch and commit. A commit on a branch updates its ref
    # without replacing HEAD.
    head = (store.parent / "HEAD").stat()
    return [head.st_ino, head.st_mtime_ns]


def _entry(value: object) -> Entry:
    if value is None:
        return None
    if isinstance(value, list) and len(value) == 2 and all(isinstance(v, str) for v in value):
        return value[0], value[1]
    raise PublishBaseError(f"invalid tree entry: {value!r}")


def _load(store: Path) -> dict[str, tuple[Entry, Entry]]:
    try:
        raw = json.loads(store.read_text(encoding="utf-8"))
        if raw["checkout"] != _checkout(store):
            return {}
        return {rel: (_entry(item["head"]), _entry(item["base"]))
                for rel, item in raw["paths"].items()}
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        raise PublishBaseError(
            f"{store} is not a publish-base record ({exc}); reconcile with the base before retrying"
        ) from exc


def _head_entries(top: Path, rels: Iterable[str]) -> dict[str, tuple[str, str]]:
    rels = sorted(set(rels))
    if not rels:
        return {}
    entries: dict[str, tuple[str, str]] = {}
    listed = _git(top, "--literal-pathspecs", "ls-tree", "-rz", "--full-tree", "HEAD", "--", *rels)
    for record in filter(None, listed.split("\0")):
        meta, _, rel = record.partition("\t")
        mode, _, oid = meta.split()
        entries[rel] = (mode, oid)
    return entries


def bases(
    top: Path, rels: Iterable[str],
    head: Mapping[str, tuple[str, str]] | None = None,
) -> dict[str, Entry]:
    """Each path's publish base in this checkout.

    `head`, when given, holds `HEAD`'s entries for at least `rels`; it saves
    listing them again.
    """
    rels = sorted(set(rels))
    records = _load(_store(top))
    if head is None:
        head = _head_entries(top, rels)
    found: dict[str, Entry] = {}
    for rel in rels:
        record = records.get(rel)
        found[rel] = record[1] if record is not None and record[0] == head.get(rel) else head.get(rel)
    return found


def record(
    top: Path, new: Mapping[str, Entry], head: Mapping[str, tuple[str, str]] | None = None,
) -> None:
    """Record `new` bases against the current `HEAD`, dropping stale records.

    A record whose `head` no longer matches `HEAD`, or whose base equals
    `HEAD`'s entry, says nothing the default does not, and is dropped.
    `head`, when given, holds the current `HEAD`'s entries for at least the
    recorded and new paths.
    """
    store = _store(top)
    records = _load(store)
    if head is None:
        head = _head_entries(top, [*records, *new])
    kept = {rel: item for rel, item in records.items() if item[0] == head.get(rel)}
    kept.update({rel: (head.get(rel), base) for rel, base in new.items()})
    kept = {rel: item for rel, item in kept.items() if item[1] != item[0]}
    if not kept:
        store.unlink(missing_ok=True)
        return
    text = json.dumps(
        {"checkout": _checkout(store),
         "paths": {rel: {"head": entry, "base": base} for rel, (entry, base) in sorted(kept.items())}},
        indent=1,
    )
    scratch = store.with_name(f"{store.name}.{os.getpid()}.tmp")
    scratch.write_text(text + "\n", encoding="utf-8")
    os.replace(scratch, store)


__all__ = ["Entry", "PublishBaseError", "bases", "record"]
