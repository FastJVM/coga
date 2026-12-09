# Context

This is Coga's own repository: the Python package in `src/coga/`, its tests
in `tests/`, and the canonical topic library in `docs/contexts/`. `AGENTS.md`
holds the repository guidelines. Attach `coga-dev/principles` to tickets that
change the README or Coga's design.

Fail loud on edge cases. Do not add code that detects, diagnoses or works
around a rare case; let it fail with an error that names the cause, and keep
the code simple ([principles](../docs/contexts/coga-dev/principles/SKILL.md)).
