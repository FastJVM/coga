"""Disposable launch scratch, isolated by the resolved checkout path.

    <work dir>/coga-<repo name>-<path hash>/
      checkout             absolute Coga root
      <token>/             one launch's TMPDIR, TMP and TEMP
      <token>.lock         liveness lock held by that launch
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import shutil
import stat
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from coga.config import Config
from coga.oscompat import SYSTEM_TMPDIR_ENV, lock_fd, system_tmpdir, unlock_fd
from coga.task_env import host_repo_root

TMP_ENV_NAMES = ("TMPDIR", "TMP", "TEMP")
SOCKET_WARN_BYTES = 64
ORPHAN_GRACE_SECONDS = 60.0

_TOKEN_RE = re.compile(r"^[0-9a-f]{8}$")


# --- layout -------------------------------------------------------------------


class RunStateError(OSError):
    """The configured work directory or checkout area cannot be used safely."""


def work_root(cfg: Config) -> Path:
    return cfg.launch_work_dir or Path(system_tmpdir())


def tmp_root(cfg: Config) -> Path:
    checkout = str(cfg.repo_root.resolve())
    digest = hashlib.sha256(checkout.encode("utf-8", errors="surrogateescape")).hexdigest()[:8]
    name = re.sub(r"[^A-Za-z0-9._-]", "_", host_repo_root(cfg).name)[:32]
    return work_root(cfg).resolve() / f"coga-{name}-{digest}"


def _inspect_area(cfg: Config, root: Path) -> bool:
    """Accept only a real, private directory with this checkout's record."""
    try:
        info = root.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(info.st_mode) or _is_reparse_point(info):
        raise RunStateError(f"Launch work area {root} must be a directory, without a link.")
    if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise RunStateError(f"Launch work area {root} must be private to its owner.")
    record = root / "checkout"
    try:
        info = record.lstat()
        if not stat.S_ISREG(info.st_mode) or _is_reparse_point(info):
            raise RunStateError(f"Checkout record {record} must be a regular file, without a link.")
        owner = record.read_bytes()
    except (OSError, UnicodeError) as exc:
        raise RunStateError(f"Cannot verify launch work area {root}: {exc}") from exc
    checkout = cfg.repo_root.resolve()
    if owner != _checkout_record(cfg):
        raise RunStateError(f"Checkout record {record} does not match {checkout}.")
    return True


def _is_reparse_point(info: os.stat_result) -> bool:
    return bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _checkout_record(cfg: Config) -> bytes:
    return f"{cfg.repo_root.resolve()}\n".encode("utf-8", errors="surrogateescape")


def _ensure_area(cfg: Config) -> Path:
    try:
        root = tmp_root(cfg)
        work = root.parent
        checkout = host_repo_root(cfg).resolve()
        if work.is_relative_to(checkout):
            raise RunStateError(f"Launch work directory {work} is inside checkout {checkout}.")
        if not work.is_dir() or not os.access(work, os.W_OK | os.X_OK):
            raise RunStateError(f"Launch work directory {work} must exist and be writable.")
        if not _inspect_area(cfg, root):
            # Publish a fully initialized private area in one operation. A
            # concurrent launcher can use the winner's directory immediately.
            staging = Path(tempfile.mkdtemp(prefix=f"{root.name}-setup-", dir=work))
            try:
                (staging / "checkout").write_bytes(_checkout_record(cfg))
                try:
                    if not _inspect_area(cfg, root):
                        staging.rename(root)
                except OSError:
                    if not _inspect_area(cfg, root):
                        raise
            finally:
                if staging.exists():
                    shutil.rmtree(staging)
        if not os.access(root, os.W_OK | os.X_OK):
            raise RunStateError(f"Launch work area {root} must be writable.")
        # Opening the directory checks actual list access, including on Windows.
        with os.scandir(root):
            pass
        return root
    except RunStateError:
        raise
    except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
        raise RunStateError(f"Cannot prepare launch work directory {work_root(cfg)}: {exc}") from exc


def preflight_work_dir(cfg: Config) -> None:
    """Check scratch is available before a caller writes ticket or audit state."""
    _ensure_area(cfg)


def _existing_area(cfg: Config) -> Path | None:
    try:
        root = tmp_root(cfg)
        if root.parent.is_relative_to(host_repo_root(cfg).resolve()) and os.path.lexists(root):
            raise RunStateError(f"Launch work area {root} is inside the checkout.")
        return root if _inspect_area(cfg, root) else None
    except RunStateError:
        raise
    except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
        raise RunStateError(f"Cannot inspect launch work directory {work_root(cfg)}: {exc}") from exc


# --- tmp scope ----------------------------------------------------------------


@dataclass(frozen=True)
class TmpScope:
    path: Path
    env_overrides: Mapping[str, str]


def apply_tmp_env(env: Mapping[str, str], scope: TmpScope | None) -> dict[str, str]:
    """Return a copy of `env` with the scope's temp redirection applied."""
    updated = dict(env)
    # An older supervising launch can still export these retired paths.
    updated.pop("COGA_DATA_DIR", None)
    updated.pop("COGA_TASK_DATA_DIR", None)
    if scope is not None:
        updated.update(scope.env_overrides)
    return updated


@contextmanager
def launch_tmp_scope(cfg: Config, *, sweep: bool = True) -> Iterator[TmpScope]:
    """Own one `<token>/` for the duration of a launch.

    The original system temp is captured before any override so Coga's own
    temp users keep resolving to it in nested processes. On exit, normal or
    not, the directory is removed while the lock is still held, then the lock
    file is retired; removal problems warn and never fail the launch.
    `sweep=False` (read-only dispatch) never removes another launch's state.
    """
    system_tmp = system_tmpdir()
    root = _ensure_area(cfg)
    if sweep:
        for failure in sweep_orphans(cfg).failures:
            _warn(failure)
    try:
        fd, token = _create_locked_token(root)
    except OSError as exc:
        raise RunStateError(f"Cannot lock launch scratch in {root}: {exc}") from exc
    path = root / token
    lock_path = root / f"{token}.lock"
    created = False
    try:
        try:
            path.mkdir()
        except OSError as exc:
            raise RunStateError(f"Cannot create launch scratch {path}: {exc}") from exc
        created = True
        absolute = str(path.resolve())
        if len(absolute.encode()) > SOCKET_WARN_BYTES:
            _warn(
                f"run-state tmp path is {len(absolute.encode())} bytes ({absolute}); "
                "Unix socket paths are limited to about 108 bytes, so tools that "
                "create sockets under $TMPDIR may fail"
            )
        overrides = {name: absolute for name in TMP_ENV_NAMES}
        overrides[SYSTEM_TMPDIR_ENV] = system_tmp
        yield TmpScope(path=Path(absolute), env_overrides=overrides)
    finally:
        try:
            problems = _remove_tree(path) if created else []
        finally:
            lock_problems = _retire_lock(fd, lock_path)
        problems.extend(lock_problems)
        if problems:
            _warn(f"could not fully remove launch tmp {path}: {_summarize(problems)}")


def _create_locked_token(root: Path) -> tuple[int, str]:
    while True:
        token = secrets.token_hex(4)
        lock_path = root / f"{token}.lock"
        if os.path.lexists(root / token):
            continue
        fd = _try_lock(lock_path, create=True)
        if fd is not None:
            return fd, token


def _retire_lock(fd: int, lock_path: Path) -> list[str]:
    """Remove a held lock file and release it, in the order each OS allows."""
    problems: list[str] = []
    if os.name == "posix":
        # Unlink while held: a sweeper that opened the old inode re-checks
        # identity after locking and finds the path gone.
        try:
            lock_path.unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            problems.append(f"{lock_path}: {exc}")
        os.close(fd)
        return problems
    # Windows cannot delete an open file: release, close, then unlink. A lock
    # file left by a racing opener is retired by a later sweep.
    try:
        unlock_fd(fd)
    except OSError:
        pass
    os.close(fd)
    try:
        lock_path.unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        problems.append(f"{lock_path}: {exc}")
    return problems


def _remove_tree(path: Path) -> list[str]:
    """Remove a Coga-owned tmp tree, including read-only parts tools left in it.

    A first pass that hits a permission error makes the remaining tree
    owner-writable (never following symlinks out of it) and retries once.
    """
    if not os.path.lexists(path):
        return []
    problems: list[str] = []
    denied = False

    def record(_func, failed, exc_info) -> None:
        nonlocal denied
        exc = exc_info[1] if isinstance(exc_info, tuple) else exc_info
        denied = denied or isinstance(exc, PermissionError)
        problems.append(f"{failed}: {exc}")

    def rmtree() -> None:
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=record)
        else:  # pragma: no cover - exercised on 3.11 only
            shutil.rmtree(path, onerror=record)

    rmtree()
    if denied and os.path.lexists(path):
        problems.clear()
        _make_owner_writable(path)
        rmtree()
    return problems


def _summarize(problems: list[str]) -> str:
    """Keep one warning per tmp area, even when several operations fail.

    rmtree can report both a failed deletion and its ancestors as not empty.
    """
    if len(problems) == 1:
        return problems[0]
    return f"{problems[0]} (and {len(problems) - 1} more)"


def _make_owner_writable(root: Path) -> None:
    """Grant the owner rwx on directories under ``root``.

    POSIX unlinks a file through its directory's write bit, so files keep their
    modes: chmod would change a shared inode, including a hard-linked file
    outside the area. Windows refuses to delete a read-only file, so there the
    owner also gets w on files.
    """
    pending = [str(root)]
    while pending:
        current = pending.pop()
        try:
            mode = os.lstat(current).st_mode
            if stat.S_ISLNK(mode):
                continue
            if stat.S_ISDIR(mode):
                os.chmod(current, stat.S_IMODE(mode) | stat.S_IRWXU)
                with os.scandir(current) as entries:
                    pending.extend(entry.path for entry in entries)
            elif os.name == "nt":
                os.chmod(current, stat.S_IMODE(mode) | stat.S_IWUSR)
        except OSError:
            continue  # the retry reports whatever still cannot be removed


def _warn(message: str) -> None:
    sys.stderr.write(f"Warning: {message}\n")


# --- orphans ------------------------------------------------------------------


@dataclass(frozen=True)
class Orphan:
    token: str
    path: Path
    lock_path: Path

    @property
    def dir_exists(self) -> bool:
        return self.path.is_dir()


@dataclass
class SweepResult:
    removed: list[Orphan] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)


def _tokens(root: Path) -> list[str]:
    try:
        names = os.listdir(root)
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise RunStateError(f"Cannot list launch work area {root}: {exc}") from exc
    tokens: set[str] = set()
    for name in names:
        stem = name[: -len(".lock")] if name.endswith(".lock") else name
        if _TOKEN_RE.match(stem):
            tokens.add(stem)
    return sorted(tokens)


def _grace_expired(path: Path, now: float) -> bool:
    try:
        return now - path.lstat().st_mtime >= ORPHAN_GRACE_SECONDS
    except FileNotFoundError:
        return False


def _try_lock(lock_path: Path, *, create: bool = False) -> int | None:
    """Take the named lock without waiting, optionally creating it exclusively."""
    flags = os.O_RDWR | (os.O_CREAT | os.O_EXCL if create else 0)
    try:
        fd = os.open(lock_path, flags, 0o600)
    except FileExistsError:
        return None
    except FileNotFoundError:
        if create:
            raise
        return None
    keep = False
    try:
        lock_fd(fd, blocking=False)
        # A sweeper may have retired the inode before even its creator locked it.
        # Windows prevents unlink while our descriptor is open.
        keep = os.name != "posix" or os.path.samestat(lock_path.stat(), os.fstat(fd))
        return fd if keep else None
    except (BlockingIOError, PermissionError, FileNotFoundError):
        return None
    finally:
        if not keep:
            os.close(fd)


def _classify(root: Path, token: str, now: float) -> tuple[str, int | None]:
    """Return ("live" | "orphan" | "grace", held lock fd for an orphan with a lock)."""
    path, lock_path = root / token, root / f"{token}.lock"
    if os.path.lexists(lock_path):
        fd = _try_lock(lock_path)
        if fd is None:
            return ("live" if os.path.lexists(lock_path) else "grace"), None
        return "orphan", fd
    return ("orphan" if _grace_expired(path, now) else "grace"), None


def find_orphans(cfg: Config) -> list[Orphan]:
    """Report unowned tmp areas without removing or creating anything."""
    root = _existing_area(cfg)
    if root is None:
        return []
    now = time.time()
    orphans: list[Orphan] = []
    for token in _tokens(root):
        verdict, fd = _classify(root, token, now)
        if fd is not None:
            try:
                unlock_fd(fd)
            except OSError:
                pass
            os.close(fd)
        if verdict == "orphan":
            orphans.append(Orphan(token, root / token, root / f"{token}.lock"))
    return orphans


def sweep_orphans(cfg: Config) -> SweepResult:
    """Remove every tmp area whose launch is gone, holding its lock throughout."""
    result = SweepResult()
    root = _existing_area(cfg)
    if root is None:
        return result
    now = time.time()
    for token in _tokens(root):
        verdict, fd = _classify(root, token, now)
        if verdict != "orphan":
            continue
        orphan = Orphan(token, root / token, root / f"{token}.lock")
        if fd is None:
            fd = _try_lock(orphan.lock_path, create=True)
            if fd is None:
                continue
            # The original directory may have been replaced before we claimed it.
            if not _grace_expired(orphan.path, now):
                for problem in _retire_lock(fd, orphan.lock_path):
                    result.failures.append(f"could not retire orphan lock: {problem}")
                continue
        try:
            problems = _remove_tree(orphan.path)
        finally:
            lock_problems = _retire_lock(fd, orphan.lock_path)
        problems.extend(lock_problems)
        if problems:
            result.failures.append(
                f"could not remove orphan tmp {orphan.path}: {_summarize(problems)}"
            )
        else:
            result.removed.append(orphan)
    return result


# --- retired in-checkout state -------------------------------------------------


LEGACY_EXIT_MARKER = "step-exit-failed"


@dataclass(frozen=True)
class LegacyArea:
    path: Path
    size: int
    exit_markers: tuple[Path, ...]


def legacy_state(cfg: Config) -> list[LegacyArea]:
    """Inventory the retired areas without following links or altering files."""
    areas = []
    for name in ("data", "tmp"):
        root = cfg.repo_root / ".coga" / name
        if not os.path.lexists(root):
            continue
        size = 0
        markers = []
        pending = [root]
        while pending:
            path = pending.pop()
            try:
                info = path.lstat()
                if stat.S_ISDIR(info.st_mode) and not _is_reparse_point(info):
                    pending.extend(path.iterdir())
                else:
                    size += info.st_size
                    if path.name == LEGACY_EXIT_MARKER:
                        markers.append(path)
            except OSError:
                continue
        areas.append(LegacyArea(root, size, tuple(sorted(markers))))
    return areas


def legacy_exit_marker(cfg: Config, slug: str) -> Path:
    """Locate the pre-upgrade gate without creating or changing legacy state."""
    root = _legacy_primary_root(cfg.repo_root.resolve())
    return root / ".coga" / "data" / "tasks" / slug / LEGACY_EXIT_MARKER


def _legacy_primary_root(repo_root: Path) -> Path:
    """Find the former marker location for a linked checkout."""
    for toplevel in (repo_root, *repo_root.parents):
        marker = toplevel / ".git"
        if marker.is_dir():
            return repo_root
        if marker.is_file():
            break
    else:
        return repo_root
    try:
        line = marker.read_text(encoding="utf-8").strip()
        if not line.startswith("gitdir:"):
            return repo_root
        gitdir = Path(line[len("gitdir:"):].strip())
        if not gitdir.is_absolute():
            gitdir = toplevel / gitdir
        common = (gitdir / "commondir").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return repo_root
    common_dir = Path(common) if Path(common).is_absolute() else gitdir / common
    common_dir = common_dir.resolve()
    if common_dir.name != ".git":
        return repo_root
    candidate = common_dir.parent / repo_root.relative_to(toplevel)
    return candidate if candidate.is_dir() else repo_root
