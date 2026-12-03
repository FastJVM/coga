"""Run stock guided authoring; replace this file with a full local fork."""

from __future__ import annotations

import sys

from coga_edge.authoring import main


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
