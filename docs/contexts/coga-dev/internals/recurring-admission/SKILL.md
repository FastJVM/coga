---
name: coga-dev/internals/recurring-admission
description: How a recurring sweep selects due periods from local state (`recurring.scan_due`), routes them through `recurring_runner.run_recurring_scan`, applies the recurring owner, and fans `--all` out per checkout; periods no longer carry generation tokens.
---

# Recurring admission

`recurring.scan_due` selects work from local templates, tickets and serviced
periods. `recurring_runner.run_recurring_scan` routes due tasks in sequence
and records outcomes. Template and launch dispatch both recognize step
scripts. Stateless delegates start through the same local launch service.

The configured recurring owner applies across entry points. Work remains in
the invoking checkout. `--all` starts each discovered checkout as its own
process.

Periods carry no admission token: the earlier `period_generation` and
`launch_generation` frontmatter is gone, and `validate` reports either key as
`obsolete-key`.
