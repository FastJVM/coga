"""Session-end publisher: publish every unpublished Coga state path.

The outermost `coga` process runs this with no arguments when it finishes
(`[session] exit`, default `git/session-exit`), and `coga sync` with no
argument runs it on demand. It publishes, as one commit on `<remote>/<base>`,
the Coga state paths that differ from `HEAD`: ticket files and logs under
`<coga root>/tasks/` and session and retired logs under `<coga root>/log/`.
Without arguments it never commits other files, moves `HEAD` or changes the
current branch.

With `--leave` (`coga sync` run from a shell passes it), the script checks
the branch and index before publishing. A clean publish is
followed by `sync_checkout`: every other uncommitted change goes into one
commit on the current branch. On a feature branch that commit is not pushed
and the checkout switches to the base. On the base it is pushed. A report
then lists what was done, and after a failure also what is left.
`coga/git/session-publish` owns the contract.

Exit 0 when everything is published, nothing needed publishing, or the
checkout cannot publish (not Git, no commit, no remote: one note on stderr
when state is left). Exit 1 on a refusal or Git failure, 2 on any other
error. A failed publish prints "session-exit: <cause>; state left unpublished
— run `coga sync` to retry". Every message goes to stderr.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from session_publish import (
    PublishResult,
    SessionPublishError,
    git_top,
    publish_session,
    _out,
)
from sync_checkout import (
    Checkout, SyncReport, left_uncommitted, prepare_sync, sync_checkout, unpushed_commits,
)

PREFIX = "session-exit"
HINT = "state left unpublished — run `coga sync` to retry"


def say(message: str, paths: list[str] | None = None) -> None:
    print(f"{PREFIX}: {message}{':' if paths else ''}", file=sys.stderr)
    for path in paths or ():
        print(f"  {path}", file=sys.stderr)


def main(argv: list[str]) -> int:
    if argv not in ([], ["--leave"]):
        print("usage: run.py [--leave]", file=sys.stderr)
        return 2
    leaving = bool(argv)
    try:
        root = Path(os.environ["COGA_COGA_OS_ROOT"])
        checkout = prepare_sync(root) if leaving else None
        if isinstance(checkout, str):
            say(f"state left unpublished, no other files committed: {checkout}")
            return _stopped(root, 0)
        result = publish_session(root, leaving=leaving)
    except SessionPublishError as exc:
        say(f"{exc}; {HINT}")
        return _stopped(root, 1) if leaving else 1
    except (OSError, KeyError, ValueError) as exc:
        say(f"{exc}; {HINT}")
        return 2
    if result.commit:
        say(f"published {len(result.published)} Coga state path(s) as {result.commit[:12]}",
            result.published if leaving else None)
    if result.merged:
        say(f"merged the remote's changes into {', '.join(result.merged)}")
    for note in result.notes:
        say(note)
    for warning in result.warnings:
        say(f"warning: {warning}")
    return _sync(root, checkout, result) if checkout else 0


def _sync(root: Path, checkout: Checkout, result: PublishResult) -> int:
    """Handle every other change, then report what was done and what is left."""
    if result.warnings:
        say("state is published, but the local checkout did not catch up; fix the "
            "warning above, then run `coga sync` again")
        if checkout.branch == checkout.base:
            commits = unpushed_commits(checkout.paths.top, checkout.remote, checkout.base)
            if commits:
                say(f"local `{checkout.base}` has commits not on "
                    f"`{checkout.remote}/{checkout.base}`", commits)
        return _stopped(root, 1)
    report = SyncReport(branch=checkout.branch)
    code = 0
    try:
        sync_checkout(checkout, report)
    except (SessionPublishError, OSError) as exc:
        code = 1
        failure = str(exc)
    if report.fast_forwarded_to:
        say(f"fast-forwarded `{report.branch}` to {report.fast_forwarded_to[:12]}")
    if report.commit:
        pushed = f"pushed to `{report.pushed_to}`" if report.pushed_to else "not pushed"
        say(f"committed {len(report.committed)} file(s) on `{report.branch}` as "
            f"{report.commit[:12]} ({pushed})", report.committed)
    if report.switched_to:
        say(f"switched from `{report.branch}` to `{report.switched_to}`; "
            "`coga launch` returns to the ticket branch")
    if code:
        say(f"stopped: {failure}")
        return _stopped(root, code)
    if not (result.commit or report.commit or report.switched_to or report.fast_forwarded_to):
        say("nothing to do")
    _where(root)
    return 0


def _stopped(root: Path, code: int) -> int:
    """Say what a failed sync leaves in the checkout."""
    left = left_uncommitted(root)
    if left:
        say("left uncommitted", left)
    _where(root)
    return code


def _where(root: Path) -> None:
    top = git_top(root)
    if top:
        branch = _out(top, "branch", "--show-current")
        say(f"the checkout is on `{branch}`" if branch else "the checkout has a detached `HEAD`")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
