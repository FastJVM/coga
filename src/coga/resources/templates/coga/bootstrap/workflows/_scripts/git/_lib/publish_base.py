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
never shared: `{path: {"head": entry, "base": entry}}`, each entry
`[mode, oid]` or null. A record counts only while `HEAD`'s entry for its path
still equals its `head`. Any other move of `HEAD` (a manual switch, a pull)
falls back to `HEAD`'s entry, so a lost file only makes the publisher
stricter. `coga/git` ("Session publish") owns the contract.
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


def _entry(value: object) -> Entry:
    return None if value is None else (str(value[0]), str(value[1]))  # type: ignore[index]


def _load(store: Path) -> dict[str, tuple[Entry, Entry]]:
    try:
        raw = json.loads(store.read_text(encoding="utf-8"))
        return {rel: (_entry(item["head"]), _entry(item["base"])) for rel, item in raw.items()}
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        raise PublishBaseError(
            f"{store} is not a publish-base record ({exc}); delete it and run `coga sync`"
        ) from exc


def _head_entries(top: Path, rev: str, rels: Iterable[str]) -> dict[str, tuple[str, str]]:
    rels = sorted(set(rels))
    if not rels:
        return {}
    entries: dict[str, tuple[str, str]] = {}
    listed = _git(top, "ls-tree", "-r", "-z", "--full-tree", rev, "--", *rels)
    for record in filter(None, listed.split("\0")):
        meta, _, rel = record.partition("\t")
        mode, _, oid = meta.split()
        entries[rel] = (mode, oid)
    return entries


def bases(
    top: Path, rels: Iterable[str], rev: str = "HEAD",
    head: Mapping[str, tuple[str, str]] | None = None,
) -> dict[str, Entry]:
    """Each path's publish base while `rev` is checked out.

    `head`, when given, holds `rev`'s entries for at least `rels`; it saves
    listing them again.
    """
    rels = sorted(set(rels))
    records = _load(_store(top))
    if head is None:
        head = _head_entries(top, rev, rels)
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
        head = _head_entries(top, "HEAD", [*records, *new])
    kept = {rel: item for rel, item in records.items() if item[0] == head.get(rel)}
    kept.update({rel: (head.get(rel), base) for rel, base in new.items()})
    kept = {rel: item for rel, item in kept.items() if item[1] != item[0]}
    if not kept:
        store.unlink(missing_ok=True)
        return
    text = json.dumps(
        {rel: {"head": head_entry, "base": base} for rel, (head_entry, base) in sorted(kept.items())},
        indent=1,
    )
    scratch = store.with_name(f"{store.name}.{os.getpid()}.tmp")
    scratch.write_text(text + "\n", encoding="utf-8")
    os.replace(scratch, store)


__all__ = ["Entry", "PublishBaseError", "bases", "record"]
