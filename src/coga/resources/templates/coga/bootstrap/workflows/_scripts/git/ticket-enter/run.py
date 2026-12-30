"""`enter` step script for branch workflows, plus `run.py rebase`.

With no argument, coga runs this before each step of a ticket whose workflow
declares `enter: git/ticket-enter`. It switches to the ticket's recorded
branch, or creates `coga/<slug-part>` from the current HEAD and records
`branch`/`base`/`remote` under `## Dev`. The live ticket bytes cross the
switch: the base's copy is the newest one.

It never switches onto a branch whose tree still holds file-form tickets (a
loose `<slug>.md`, cut before every ticket became a directory): the target is
checked before the switch, so a refusal leaves the checkout where it started.

`run.py rebase` rebases the ticket branch onto `<remote>/<base>` with an
exact backup in Git. `run.py restore <ref>` recovers that backup after a
failed rebase. Both stop at the first Git failure.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from coga.blackboard import read_dev_fields, set_dev_fields
from coga.tasks import loose_ticket_paths
from coga.taskfile import TaskFileError, read_blackboard, replace_blackboard
from coga.paths import script_library

sys.path.insert(0, str(script_library("git/_lib")))
from git_workflow import branch_slug_part, fresh_branch_name
from ticket_git import (
    TicketGitError,
    TicketPaths,
    carried_bases,
    clear_carried_changes,
    current_branch,
    dev_record,
    is_ancestor,
    keep_publish_bases,
    out,
    ref_tip,
    require_unstaged_carried_paths,
    restore_carried_files,
    run_op,
    switch_carrying,
    ticket_paths,
)

PREFIX = "ticket-enter"
RECOVERY_PREFIX = "refs/coga/rebase/"


def recorded_branch(fields: dict[str, str]) -> tuple[str, str, str] | None:
    branch = fields.get("branch")
    if not branch:
        return None
    missing = [key for key in ("base", "remote") if not fields.get(key)]
    if missing:
        raise TicketGitError(
            f"`## Dev` records branch: {branch} without "
            f"{' or '.join(f'{key}:' for key in missing)}; complete the record "
            "by hand, then launch again"
        )
    return branch, fields["base"], fields["remote"]


def refuse_diverged(branch: str, remote: str) -> None:
    local = ref_tip(f"refs/heads/{branch}")
    tracking = ref_tip(f"refs/remotes/{remote}/{branch}")
    if local and tracking and local != tracking and not (
        is_ancestor(local, tracking) or is_ancestor(tracking, local)
    ):
        raise TicketGitError(
            f"local `{branch}` and `{remote}/{branch}` have diverged; reconcile "
            "them by hand, then launch again"
        )


def refuse_stale_tree(
    paths: TicketPaths, rev: str, *, branch: str, base: str, remote: str, start: str,
) -> None:
    """Refuse a branch whose tree still holds file-form tickets.

    A ticket branch cut before every ticket became a directory tracks each one
    as a loose `<slug>.md`; on that tree every `coga` command refuses. Ticket
    state is never committed on the branch, so bringing the converted base in
    with a rebase (or a merge, once the PR is pushed) converts it cleanly.
    """
    listing = out(
        "ls-tree", "-r", "--full-tree", "--name-only", "-z", rev, "--",
        paths.tasks_rel,
    )
    prefix = f"{paths.tasks_rel}/"
    rels = [p[len(prefix):] for p in listing.split("\0") if p.startswith(prefix)]
    stray = loose_ticket_paths(rels, include_parked=False)
    if not stray:
        return
    shown = ", ".join(stray[:3]) + (f" and {len(stray) - 3} more" if len(stray) > 3 else "")
    if branch == base:
        raise TicketGitError(
            f"The tip of `{base}` still tracks loose tickets under "
            f"{paths.tasks_rel}/ ({shown}). Commit the ticket conversions on "
            f"`{base}` before creating the ticket branch, then launch again."
        )
    back = f"`git switch {start}`" if start != branch else f"`git switch {base}`"
    raise TicketGitError(
        f"`{branch}` still tracks {len(stray)} file-form ticket(s) under "
        f"{paths.tasks_rel}/ ({shown}): it was cut before every ticket became a "
        f"directory. Bring the converted base into it, then launch again from "
        f"the base: commit or stash the live ticket state, then "
        f"`git switch {branch} && git rebase {remote}/{base}` (or "
        f"`git merge {remote}/{base}` if the branch's PR is already pushed), "
        f"then {back}"
    )


def enter() -> int:
    paths = ticket_paths()
    slug = os.environ["COGA_TASK_SLUG"]
    start = current_branch()
    if not start:
        raise TicketGitError("HEAD is detached; switch to a branch, then launch again")

    record = recorded_branch(dev_record(paths.ticket))
    if record is not None:
        branch, base, remote = record
        if start == branch:
            # Resumed on the branch (a session ended without exit).
            refuse_stale_tree(
                paths, "HEAD", branch=branch, base=base, remote=remote, start=start,
            )
            return 0
        local = ref_tip(f"refs/heads/{branch}")
        tracking = ref_tip(f"refs/remotes/{remote}/{branch}")
        if not local and not tracking:
            raise TicketGitError(
                f"the recorded branch `{branch}` exists neither locally nor as "
                f"`{remote}/{branch}`; fetch it or fix `## Dev`, then launch again"
            )
        refuse_diverged(branch, remote)
        refuse_stale_tree(
            paths, local or tracking, branch=branch, base=base, remote=remote,
            start=start,
        )
        switch_args = (
            ("--", branch) if local
            else ("-c", branch, "--track", f"{remote}/{branch}")
        )
        try:
            switch_carrying(paths, branch, *switch_args)
        except TicketGitError as exc:
            raise TicketGitError(
                f"{exc}\nIf local changes block the switch, run `coga sync`, "
                "then launch again."
            ) from exc
        print(f"{PREFIX}: switched to `{branch}`", file=sys.stderr)
        return 0

    if start.startswith("coga/"):
        # The checkout becomes the recorded base: another ticket's branch
        # would stack this ticket on unrelated work.
        raise TicketGitError(
            f"HEAD is on the ticket branch `{start}`; switch to the base branch "
            "(usually `main`), then launch again"
        )
    remote = out(
        "for-each-ref", "--format=%(upstream:remotename)", f"refs/heads/{start}"
    ) or "origin"
    refuse_stale_tree(paths, "HEAD", branch=start, base=start, remote=remote, start=start)
    name = f"coga/{branch_slug_part(slug)}"
    taken = ref_tip(f"refs/heads/{name}") or ref_tip(f"refs/remotes/{remote}/{name}")
    branch = fresh_branch_name(slug, remote, str(paths.top)) if taken else name
    # Same commit, so no carried file can block the switch.
    run_op(f"git switch -c {branch}", "switch", "-c", branch)
    region = read_blackboard(paths.ticket)
    replace_blackboard(
        paths.ticket,
        set_dev_fields(region, branch=branch, base=start, remote=remote),
    )
    print(f"{PREFIX}: created `{branch}` from `{start}`", file=sys.stderr)
    return 0


def _git_bytes(*args: str, input: bytes | None = None, env: dict[str, str] | None = None) -> bytes:
    result = subprocess.run(["git", *args], input=input, env=env, capture_output=True)
    if result.returncode:
        detail = result.stderr.decode(errors="replace").strip()
        raise TicketGitError(f"`git {' '.join(args)}` failed: {detail}")
    return result.stdout


def _save_rebase_snapshot(paths: TicketPaths, carried: tuple[str, ...]) -> tuple[str, str]:
    entries = []
    for rel in carried:
        source = paths.top / rel
        try:
            mode = source.lstat().st_mode
        except (FileNotFoundError, NotADirectoryError):
            continue  # A missing file is absent from the snapshot tree.
        if stat.S_ISDIR(mode):
            # A tracked file replaced by a directory is absent; its selected
            # children are carried as their own paths.
            continue
        if stat.S_ISLNK(mode):
            blob = _git_bytes("hash-object", "-w", "--stdin", input=os.fsencode(os.readlink(source)))
            git_mode = b"120000"
        elif stat.S_ISREG(mode):
            blob = _git_bytes("hash-object", "-w", "--no-filters", "--", str(source))
            git_mode = b"100755" if mode & stat.S_IXUSR else b"100644"
        else:
            raise TicketGitError(f"cannot snapshot carried path {source}: expected a file or symlink")
        entries.append(git_mode + b" " + blob.strip() + b"\t" + os.fsencode(rel) + b"\0")

    with tempfile.TemporaryDirectory() as temporary:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temporary) / "index"))
        out("read-tree", "--empty", env=env)
        _git_bytes("update-index", "-z", "--index-info", input=b"".join(entries), env=env)
        tree = out("write-tree", env=env)
    slug = os.environ["COGA_TASK_SLUG"]
    # The recovery ref must carry the same bases even if the operator
    # finishes the rebase and runs restore in a separate process.
    bases = json.dumps(carried_bases(paths, carried))
    commit = out("commit-tree", tree, input=f"{slug}: live files before rebase\n\n{bases}\n")
    recovery_ref = f"{RECOVERY_PREFIX}{uuid.uuid4().hex}"
    out("update-ref", recovery_ref, commit, "")
    return recovery_ref, commit


def _restore_rebase_snapshot(paths: TicketPaths, commit: str) -> None:
    with tempfile.TemporaryDirectory() as temporary:
        scratch = Path(temporary)
        carried = []
        entries = _git_bytes("ls-tree", "-rz", commit).split(b"\0")
        for entry in filter(None, entries):
            metadata, _, path = entry.partition(b"\t")
            mode, _, blob = metadata.split()
            rel = os.fsdecode(path)
            if rel != paths.ticket_rel and not (
                rel.startswith((f"{paths.task_rel}/", f"{paths.logs_rel}/"))
            ):
                raise TicketGitError(f"snapshot contains a path outside the carried files: {rel}")
            carried.append(rel)
            destination = scratch / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            contents = _git_bytes("cat-file", "blob", blob.decode("ascii"))
            if mode == b"120000":
                destination.symlink_to(os.fsdecode(contents))
            else:
                destination.write_bytes(contents)
                if mode == b"100755":
                    destination.chmod(destination.stat().st_mode | stat.S_IXUSR)
        record = recorded_branch(dev_record(scratch / paths.ticket_rel))
        if record is None or current_branch() != record[0]:
            raise TicketGitError("finish or abort the rebase and return to the recorded ticket branch")
        body = out("show", "-s", "--format=%b", commit)
        restore_carried_files(paths, scratch, tuple(carried), switched=True, exact_paths=True)
        if body:  # Older snapshots had only a subject.
            bases = {rel: tuple(entry) if entry else None for rel, entry in json.loads(body).items()}
            keep_publish_bases(paths, bases)


def restore(recovery_ref: str) -> int:
    """Restore the carried state after the operator finishes or aborts Git's rebase."""
    token = recovery_ref.removeprefix(RECOVERY_PREFIX)
    if recovery_ref == token or not re.fullmatch(r"[0-9a-f]{32}", token):
        raise TicketGitError(f"expected the printed recovery ref under {RECOVERY_PREFIX}")
    commit = ref_tip(recovery_ref)
    if commit is None:
        raise TicketGitError(f"recovery ref {recovery_ref} does not exist")
    paths = ticket_paths()
    require_unstaged_carried_paths(paths)
    _restore_rebase_snapshot(paths, commit)
    out("update-ref", "-d", recovery_ref, commit)
    print(f"{PREFIX}: restored the live files from `{recovery_ref}`", file=sys.stderr)
    return 0


def rebase() -> int:
    """Rebase the ticket branch onto its base, keeping the live ticket."""
    paths = ticket_paths()
    record = recorded_branch(dev_record(paths.ticket))
    if record is None:
        raise TicketGitError("`## Dev` records no branch; nothing to rebase")
    branch, base, remote = record
    if current_branch() != branch:
        raise TicketGitError(f"HEAD is not on the ticket branch `{branch}`")
    require_unstaged_carried_paths(paths)
    run_op(f"git fetch {remote} {base}", "fetch", "--quiet", remote, base)
    carried = paths.carried
    recovery_ref, commit = _save_rebase_snapshot(paths, carried)
    try:
        clear_carried_changes(paths, carried)
        run_op(f"git rebase {remote}/{base}", "rebase", f"{remote}/{base}")
        _restore_rebase_snapshot(paths, commit)
        out("update-ref", "-d", recovery_ref, commit)
    except (OSError, ValueError, TicketGitError, KeyboardInterrupt) as exc:
        detail = str(exc) or "rebase interrupted"
        raise TicketGitError(
            f"{detail}. Live files are saved in Git at `{recovery_ref}`. "
            f"Finish or abort the rebase, then run `run.py restore {recovery_ref}` "
            "with the ticket environment."
        ) from exc
    print(f"{PREFIX}: rebased `{branch}` onto `{remote}/{base}`", file=sys.stderr)
    return 0


def main(argv: list[str]) -> int:
    recovering = len(argv) == 2 and argv[0] == "restore"
    if argv not in ([], ["rebase"]) and not recovering:
        print("usage: run.py [rebase | restore <ref>]", file=sys.stderr)
        return 2
    try:
        if recovering:
            return restore(argv[1])
        return rebase() if argv else enter()
    except TicketGitError as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError, TaskFileError) as exc:
        print(f"{PREFIX}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
