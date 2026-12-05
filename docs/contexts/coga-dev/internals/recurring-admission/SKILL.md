---
name: coga-dev/internals/recurring-admission
description: How a recurring sweep selects due periods from local state (`recurring.scan_due`), routes them through `recurring_runner.run_recurring_scan`, applies the recurring owner, prepares the checkout, and fans `--all` out once per repository; periods no longer carry generation tokens.
---

# Recurring admission

`recurring.scan_due` selects work from local templates, tickets and serviced
periods. `recurring_runner.run_recurring_scan` routes due tasks in sequence
and records outcomes. Template and launch dispatch both recognize step
scripts. Stateless delegates start through the same local launch service.

The configured recurring owner applies across entry points. Work remains in
the invoking checkout, which `recurring_checkout.prepare_checkout` first
brings to the remote base (contract in `coga/git` "Recurring step scripts");
`recurring_runner._prepare_checkout` re-reads config and the owner gate when
that moved `HEAD`.

`--all` groups discovered checkouts by `recurring_checkout.repo_identity`
(behavior in `coga/recurring` "Checkout policy"). The parent runs every
check once per candidate: config, owner gate, `prepare_checkout`, then config
and the owner gate again if `HEAD` moved. Only then does it start the
repository's sweep as a child `coga run recurring-scan --checkout-prepared`,
which skips its own preparation and keeps only its owner check as a defense.
A child failure is that repository's failure and does not fall through to
another checkout. The identity set lives only in `run_recurring_all_repos`.

Periods carry no admission token: the earlier `period_generation` and
`launch_generation` frontmatter is gone, and `validate` reports either key as
`obsolete-key`.
