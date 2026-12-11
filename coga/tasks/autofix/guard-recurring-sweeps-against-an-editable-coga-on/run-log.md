# Recurring sweep — 2026-12-07 13:10:28

- repo: coga
- mode: bare sweep
- templates scanned: 8
- tasks run: 8
- problems: 2

## Scan

```
address-pr-comments  ready (Mon 07:00)          launch
blackboard-size      ready (Mon 08:00)          launch
blocker-reminders    ready (Mon 10:00)          launch
dream                ready (Mon 09:00)          launch
resolve-conflicts    ready (Mon 08:00)          launch
trim-log             ready (Mon 04:00)          launch
upstream-coga        overdue 6d (Tue 08:00)     launch
usage-report         ready (Mon 08:00)          launch
```

## Template errors

- `phone-home`: /home/n/Code/claude/coga/coga/recurring/jobs.toml enables 'phone-home', but neither a local recurring/phone-home/ticket.md nor a bundled definition exists. Remove the stale entry or provide a local definition.

## Task outcomes

### recurring/upstream-coga — completed

- template: `upstream-coga`

### recurring/trim-log — completed

- template: `trim-log`

### recurring/address-pr-comments — completed

- template: `address-pr-comments`

### recurring/blackboard-size — completed

- template: `blackboard-size`

### recurring/resolve-conflicts — completed

- template: `resolve-conflicts`

### recurring/usage-report — completed

- template: `usage-report`
- ticket status after the run: done

What the run wrote to its blackboard:

```


The blackboard is a notepad to be written to often as the human and agent works through a task.
```

### recurring/dream — damaged-template

- template: `dream`
- note: the firing rewrote its recurring template's Description (the region above the blackboard fence); a firing may only write below the fence. Confirm against git history before restoring anything: both reads come from the live working tree, so a run that left the checkout on another branch, or that fast-forwarded repo state mid-run, can surface a legitimate edit here

### recurring/blocker-reminders — completed

- template: `blocker-reminders`
