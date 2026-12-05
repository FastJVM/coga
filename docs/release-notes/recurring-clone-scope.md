# Recurring clone scope release notes

Recurring templates no longer take `scope:`. Every job is an ordinary repo
job: the recurring owner's host materializes its period task at
`recurring/<name>` and runs it in its checkout. The second execution path,
`scope: clone`, which ran a template's `ticket.py` directly in every clone with
a per-clone ledger, is gone, together with the `--clone-only` sweep flag and
the `COGA_RECURRING_SCOPE`, `COGA_RECURRING_TEMPLATE` and
`COGA_RECURRING_PERIOD` script variables.

A template that still says `scope: clone` is now a template error: the sweep
skips it and `coga validate` reports `bad-recurring-template`. Delete the key;
the job then runs once per period on the owner's host as a normal period task,
so its `ticket.py` must finish the period itself (for example with
`coga bump "$COGA_TASK_SLUG"`) and may rely on the owner host's
`coga.local.toml`. A leftover `scope: repo` is inert; `coga validate` reports
it as an `obsolete-key` warning.

Coga no longer reads or writes `coga/.coga/recurring-clone/`. Any such
directory left on an operator's machine holds only the old per-clone ledgers
and logs and can be deleted by hand.
