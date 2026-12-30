"""File one draft `autofix/` ticket for a problem the autofix run found.

The agent half of `recurring/autofix` runs this once per distinct problem:

    python <task dir>/draft.py --title "<imperative title>" --description-file <file>

It does the parts an agent should not be trusted to repeat by hand:

- the workflow follows the peer rule: `code/with-review` when the default
  agent's peer resolves on this machine, else `code/with-self-review`;
- `[autofix] contexts` from `coga.toml` are attached;
- headings in the description are shifted so the shallowest is `###`, because
  a `#`/`##` line would end the ticket's `## Description` section.

The draft is created `active`, owned by the current user; the recurring
worktree's final push publishes it. Prints the new ticket's ref.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from coga.bump import OperatorResolutionError, resolve_other_agent
from coga.config import Config, load_config
from coga.create import create_task
from coga.taskfile import markdown_lines

AUTOFIX_DIRECTORY = "autofix"
AUTOFIX_WORKFLOW = "code/with-review"
AUTOFIX_NO_PEER_WORKFLOW = "code/with-self-review"

_ATX_HEADING_RE = re.compile(r"^( {0,3})(#{1,6})(?=[ \t]|\r?\n|$)")


def demote_headings(body: str) -> str:
    """Shift every heading so the shallowest is `###`, keeping relative depth.

    Fenced code is left alone; depth caps at six.
    """
    lines = list(markdown_lines(body))
    levels = [
        len(m.group(2))
        for line, fenced in lines
        if not fenced and (m := _ATX_HEADING_RE.match(line))
    ]
    shift = 3 - min(levels) if levels else 0
    if shift <= 0:
        return body
    out = []
    for line, fenced in lines:
        m = None if fenced else _ATX_HEADING_RE.match(line)
        if m:
            line = m.group(1) + "#" * min(6, len(m.group(2)) + shift) + line[m.end():]
        out.append(line)
    return "".join(out)


def autofix_workflow(cfg: Config) -> str:
    """`code/with-review` when the default agent's peer resolves, else
    `code/with-self-review`. Peers are machine config, so this is decided at
    creation."""
    try:
        resolve_other_agent(cfg, None, allow_prospective_default=True)
    except OperatorResolutionError:
        return AUTOFIX_NO_PEER_WORKFLOW
    return AUTOFIX_WORKFLOW


def file_draft(cfg: Config, title: str, description: str) -> str:
    """Create the draft and return its ref."""
    result = create_task(
        cfg=cfg,
        title=title,
        workflow_name=autofix_workflow(cfg),
        contexts=list(cfg.autofix_contexts),
        owner=cfg.current_user,
        status="active",
        directory=AUTOFIX_DIRECTORY,
        description=demote_headings(description.strip()),
        created_by="system",
    )
    return result["slug"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="draft.py", description=__doc__.splitlines()[0])
    parser.add_argument("--title", required=True, help="one imperative line naming the fix")
    parser.add_argument(
        "--description-file", required=True, type=Path,
        help="markdown file holding the ticket's description",
    )
    args = parser.parse_args(argv)
    description = args.description_file.read_text(encoding="utf-8")
    root = os.environ.get("COGA_COGA_OS_ROOT")
    cfg = load_config(Path(root) if root else None)
    print(file_draft(cfg, args.title.strip(), description))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
