# Operate trim-log

Fresh workspaces select weekly audit maintenance. To adopt it in an existing
workspace, use the interpreter from
[coga/edge-code upgrades](../../bootstrap/contexts/coga/edge-code/edge-code-upgrades.md)
and run the packaged script from that workspace:

```sh
"$COGA_PY" "$("$COGA_PY" -c 'from coga.paths import packaged_template_path as p; print(p("recurring", "trim-log", "ticket.py"))')" --install
```

The installer selects the packaged job in `recurring/jobs.toml`. Review
that change before sharing it. Preserve any local override and use the
[ticket](ticket.md) for the retention and preservation rules.

Trim-log operates on the local `coga/log.md` only. Set `[log].retention_days` to zero
to disable compaction. Audit history can exceed the window when in-use data
needs to be kept.

If maintenance reports an error, inspect the local ticket and log before
retrying. Resolve any ask in a blocked run through `coga unblock
recurring/trim-log --answer "..."`. See [coga/git](../../bootstrap/contexts/coga/git/SKILL.md)
for the log's merge and compaction behavior.
