# Retired shared audit log release notes

Coga no longer uses `coga/log.md`. Events live in each ticket's
`events.log`, session logs under `coga/log/` and retired logs under
`coga/log/retired/` ([coga/git](../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/SKILL.md#logs)).
No command appends to the shared file, and `coga init` no longer creates it.

## What is removed and what is kept

The migration deletes `coga/log.md`. Its committed history stays in Git
history; lines never committed or pushed are lost. Before the delete it keeps
two facts, best-effort:

- each ticket's creation time, written as `created:` from the ticket's
  earliest log line (one inserted frontmatter line per ticket);
- each recurring template's serviced period, written as `serviced_period:`
  under `## Recurring` from its `created|reused recurring/<name> for <period>`
  lines. It never lowers an existing value.

Nothing in the log refuses the migration. An unreadable file, bytes that are
not UTF-8, malformed lines, tickets with no log line and templates that cannot
be resolved are listed as notes and skipped. Only a `coga/log.md` that is a
symlink or not a regular file is a conflict.

## What to run

Run this in **every checkout** of the repo, on the branch that holds ticket
state:

```bash
coga launch bootstrap/migrate              # report only
coga launch bootstrap/migrate -- --apply   # backfill, seed, delete
git add -A coga
git commit -m "Migrate: backfill created, seed ledgers, drop coga/log.md"
git push
```

The command uses no Git: it does not commit or push. A second run prints
`Nothing to do.`. `coga validate` warns `legacy-shared-log` while
`coga/log.md` exists, and recurring commands that find an unmigrated ledger
name the same command.

## Accepted consequences

- A ticket that gets no `created:` loses its age, which shifts megalaunch and
  `coga status --order-by created` order once.
- A template that gets no seeded period may re-run its current period once.
- Recurring activity detection may flip between active and inactive once,
  after old human events vanish from the logs it reads.
- `coga show`, `coga usage`, phone-home movement counts and the `coga status`
  updated column only see events in ticket, session and retired logs. Events
  from before the upgrade disappear from these reports.
- Lines not yet published from a checkout are lost.

## Recovery

If Git refuses a pull because the local `coga/log.md` has changes, migrate
first, then pull: the migration deletes the file, so the pull no longer
conflicts with it. Ticket branches need nothing special; the file is
carried as a deletion and branch commits never include it.
