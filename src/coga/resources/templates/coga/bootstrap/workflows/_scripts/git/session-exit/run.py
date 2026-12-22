"""Session-end publisher: publish every unpublished Coga state path.

The outermost `coga` process runs this with no arguments when it finishes
(`[session] exit`, default `git/session-exit`), and `coga sync` with no
argument runs it on demand. It publishes, as one commit on `<remote>/<base>`,
the Coga state paths that differ from `HEAD`: ticket files and logs under
`<coga root>/tasks/` and session and retired logs under `<coga root>/log/`.
It never commits or pushes code. Without arguments it never moves `HEAD` or
the current branch. With `--leave` (`coga sync` run from a shell passes it),
a successful publish on a feature branch is followed by a switch to the
base: blocking files the local base already holds are dropped, anything
else refuses with exit 1. `coga/git` ("Session publish") owns the contract.

Exit 0 when everything is published, nothing needed publishing, or the
checkout cannot publish (not Git, no commit, no remote: one note on stderr
when state is left). Exit 1 on a refusal or Git failure, 2 on any other
error; each prints "session-exit: <cause>; state left unpublished — run
`coga sync` to retry". Every message goes to stderr.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from session_publish import LeaveRefused, SessionPublishError, leave_branch, publish_session

PREFIX = "session-exit"
HINT = "state left unpublished — run `coga sync` to retry"


def main(argv: list[str]) -> int:
    if argv not in ([], ["--leave"]):
        print("usage: run.py [--leave]", file=sys.stderr)
        return 2
    try:
        root = Path(os.environ["COGA_COGA_OS_ROOT"])
        result = publish_session(root, leaving=bool(argv))
    except SessionPublishError as exc:
        print(f"{PREFIX}: {exc}; {HINT}", file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError) as exc:
        print(f"{PREFIX}: {exc}; {HINT}", file=sys.stderr)
        return 2
    if result.commit:
        print(f"{PREFIX}: published {len(result.published)} Coga state path(s) "
              f"as {result.commit[:12]}", file=sys.stderr)
    if result.merged:
        print(f"{PREFIX}: merged the remote's changes into {', '.join(result.merged)}",
              file=sys.stderr)
    for note in result.notes:
        print(f"{PREFIX}: {note}", file=sys.stderr)
    for warning in result.warnings:
        print(f"{PREFIX}: warning: {warning}", file=sys.stderr)
    if argv and result.warnings:
        print(f"{PREFIX}: state is published; not switching: the local base did not "
              f"catch up; fix the warning above, then run `coga sync` again", file=sys.stderr)
        return 1
    if argv:
        try:
            note = leave_branch(root)
        except LeaveRefused as exc:
            print(f"{PREFIX}: state is published; not switching: {exc}", file=sys.stderr)
            return 1
        except (SessionPublishError, OSError) as exc:
            print(f"{PREFIX}: state is published; switching failed: {exc}", file=sys.stderr)
            return 1
        if note:
            print(f"{PREFIX}: {note}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
