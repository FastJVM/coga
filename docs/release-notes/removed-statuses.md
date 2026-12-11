# Draft and paused status migration release notes

Tickets now use four statuses: `active`, `blocked`, `done` and `canceled`.
`coga validate` reports a ticket that still says `draft` or `paused` as
`invalid-status`. [coga/lifecycle](../../src/coga/resources/templates/coga/bootstrap/contexts/coga/lifecycle/SKILL.md#status-whether-work-happens)
owns the status contract.

What changes for operators:

- **One command migrates existing tickets.** Run it from the checkout that
  holds ticket state:

  ```bash
  coga launch bootstrap/migrate-removed-statuses            # list
  coga launch bootstrap/migrate-removed-statuses -- --apply # rewrite
  ```

  `draft` becomes `active`. `paused` becomes `blocked`, with a `## Blockers`
  entry "migrated from paused" for its owner to answer or resolve with
  `coga unblock`. Each ticket keeps its step. A stepped ticket with no
  `agent:` gets the configured default agent. Parked `_`-prefixed trees are
  migrated too. Review and commit the result.
- **The format bridge runs it for you until 2027-03-09.** If discovered
  tickets still carry `draft` or `paused`, an active repo's sweep applies the
  migration and publishes it with the other format migrations. An attended
  launch asks first ([format migration bridge](format-migration-bridge.md)).
