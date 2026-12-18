# `coga promote-recurring` removed

`coga promote-recurring` and its `bootstrap/recurring-promote` command ticket
are gone; the command now exits with "No such command". A repo alias that
still expands to `launch bootstrap/recurring-promote` fails because the
ticket no longer resolves. Delete that alias, and delete any local fork under
`coga/bootstrap/recurring-promote/`.

Write recurring templates by hand
([authoring](../../src/coga/resources/templates/coga/bootstrap/contexts/coga/recurring/templates/SKILL.md#authoring)):

1. Create `coga/recurring/<name>/ticket.md` with the template fields. Name the
   workflow; do not paste a frozen snapshot. Leave out `status`, `step`,
   `created` and `coga/period-task`.
2. Run `coga validate`, then commit the directory.
3. If the template came from a task, finish that task with `coga retire` or
   `coga delete`.

`coga validate` now reports two mistakes it used to miss. A template that
carries `status`, `step` or `created` is a `bad-recurring-template` error, and
the sweep skips it. A directory under `coga/recurring/` whose name cannot be a
job is an `invalid-recurring-name` error; the sweep still ignores that
directory.
