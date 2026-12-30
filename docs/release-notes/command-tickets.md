# Command tickets — next release

`coga ticket` and `coga unblock` are no longer built-in commands. Each is a
default alias for a stateless command ticket that ships a `ticket.py` script:

| Command | Now runs |
| --- | --- |
| `coga ticket` | `coga launch bootstrap/ticket --` |
| `coga unblock` | `coga launch bootstrap/unblock --` |

The everyday spellings keep working. Two things change on upgrade.

## A local override must carry the script

A repo-local `coga/bootstrap/<name>/ticket.md` still overrides the packaged
ticket. When the package ships a `ticket.py` for that name, the override must
now ship a readable `ticket.py` beside it. Otherwise resolution fails with
`BootstrapOverrideError` ("Local bootstrap override … requires a readable
ticket.py"). This applies to every scripted bootstrap target: `megalaunch`,
`recurring-list`, `recurring-promote`, `retire`, `show`,
`slack`, `status`, `ticket`, `unblock` and `usage`.

The common case is a repo that set its default ticket interviewer by adding
only `coga/bootstrap/ticket/ticket.md`. `coga ticket` and megalaunch's
authoring pass now refuse in that repo. To fix it, copy the packaged
`ticket.py` named in the error next to the local `ticket.md`, or remove the
override.

## External skills

Coga has removed `coga skill`, `coga skill-status`, and the weekly
`coga skill-update` job. Install and maintain external skills yourself.
Coga no longer reads skill directories; see
[Skills folded into contexts](skills-to-contexts.md).

On upgrade, remove `skill-update` from `[jobs]` in
`coga/recurring/jobs.toml` and remove aliases in `coga.toml` that invoke
the retired commands or job. Review older local job definitions, outstanding
periods and external cron entries before their next scheduled run.

Aliases targeting a former built-in with a command ticket (`ticket`,
`megalaunch`, `slack`, or `unblock`) must use `launch bootstrap/<name> --`.
