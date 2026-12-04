# Command tickets — next release

`coga ticket`, `coga skill` and `coga unblock` are no longer built-in commands. Each is a
default alias for a stateless command ticket that ships a `ticket.py` script:

| Command | Now runs |
| --- | --- |
| `coga ticket` | `coga launch bootstrap/ticket --` |
| `coga skill` | `coga launch bootstrap/skill-manage --` |
| `coga unblock` | `coga launch bootstrap/unblock --` |

The everyday spellings keep working. Two things change on upgrade.

## A local override must carry the script

A repo-local `coga/bootstrap/<name>/ticket.md` still overrides the packaged
ticket. When the package ships a `ticket.py` for that name, the override must
now ship a readable `ticket.py` beside it. Otherwise resolution fails with
`BootstrapOverrideError` ("Local bootstrap override … requires a readable
ticket.py"). This applies to every scripted bootstrap target: `megalaunch`,
`recurring-list`, `recurring-promote`, `retire`, `show`, `skill-manage`,
`slack`, `status`, `ticket`, `unblock` and `usage`.

The common case is a repo that set its default ticket interviewer by adding
only `coga/bootstrap/ticket/ticket.md`. `coga ticket` and megalaunch's
authoring pass now refuse in that repo. To fix it, copy the packaged
`ticket.py` named in the error next to the local `ticket.md`, or remove the
override.

## `coga skill status` is retired

`coga skill status` now exits 2. Use the read-only `coga skill-status` alias.
The skill-update PR flow is `coga skill update --all --json --pr`.

An `[aliases]` entry that still targets a retired built-in (`ticket`, `skill`,
`megalaunch`, `slack`, `unblock`) is refused with the `launch bootstrap/<name> --`
expansion to use instead.
