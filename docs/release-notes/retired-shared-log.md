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
- `coga show`, `coga usage`, idle detection and the `coga status` updated
  column only see events in ticket, session and retired logs. Events from
  before the upgrade disappear from these reports, even before a checkout
  migrates.
- Lines not yet published from a checkout are lost.

## Retired with the shared log

Coga no longer carries `coga/log.md` across branch switches, merges its
lines into publications or excludes it from code commits. Migrate a checkout
before its next launch: until then, local changes to the file block branch
switches like any other modified file, and a step exit would commit them to
the ticket branch.

- **`merge=union`.** The `/log.md merge=union` line in `coga/.gitattributes`
  does nothing now; delete it. Fresh `coga init` no longer writes
  `coga/.gitattributes`.
- **`trim-log`.** The retention job is removed; it only trimmed
  `coga/log.md`. Delete `trim-log = true` from `coga/recurring/jobs.toml`
  (a stale entry is reported as an error that names it) and any
  `coga/recurring/trim-log/` state carrier. A `[log]` table in `coga.toml`
  now fails config loading as an unknown section; delete it.

## Recovery

If Git refuses a pull because the local `coga/log.md` has changes, migrate
first, then pull: the migration deletes the file, so the pull no longer
conflicts with it.
