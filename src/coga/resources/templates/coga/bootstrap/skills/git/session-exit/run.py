"""Session-end publisher: publish every unpublished Coga state path.

The outermost `coga` process runs this with no arguments when it finishes
(`[session] exit`, default `git/session-exit`), and `coga sync` with no
argument runs it on demand. It publishes, as one commit on `<remote>/<base>`,
the Coga state paths that differ from `HEAD`: ticket files and logs under
`<coga root>/tasks/` and session and retired logs under `<coga root>/log/`.
It never commits, pushes or switches code, and never moves `HEAD` or the
current branch. `coga/git` ("Session publish") owns the contract.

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

from coga_edge.session_publish import SessionPublishError, publish_session

PREFIX = "session-exit"
HINT = "state left unpublished — run `coga sync` to retry"


def main(argv: list[str]) -> int:
    if argv:
        print("usage: run.py", file=sys.stderr)
        return 2
    try:
        result = publish_session(Path(os.environ["COGA_COGA_OS_ROOT"]))
    except SessionPublishError as exc:
        print(f"{PREFIX}: {exc}; {HINT}", file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError) as exc:
        print(f"{PREFIX}: {exc}; {HINT}", file=sys.stderr)
        return 2
    for note in result.notes:
        print(f"{PREFIX}: {note}", file=sys.stderr)
    if result.commit:
        print(f"{PREFIX}: published {len(result.published)} Coga state path(s) "
              f"as {result.commit[:12]}", file=sys.stderr)
    for warning in result.warnings:
        print(f"{PREFIX}: warning: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
