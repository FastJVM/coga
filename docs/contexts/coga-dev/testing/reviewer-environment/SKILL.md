---
name: coga-dev/testing/reviewer-environment
description: What a reviewer agent's own failed test attempt means and which run counts as review evidence.
---

# Reviewer test environment

- **`codex review`'s own test attempt is expected to fail collection** (for
  example `No module named 'tomlkit'`): it runs pytest under an ambient
  interpreter without Coga's dependencies. That is not a finding against the
  branch and does not void the review verdict. Run the suite yourself with a
  Coga-capable interpreter (`PYTHONPATH=$PWD/src .venv/bin/python -m pytest`)
  and record that command and count as the evidence.
