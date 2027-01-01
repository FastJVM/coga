# Validate Drift

This worker is Dream's Phase 1, its deterministic repo-health pass. It runs the same
validation surface as:

```
python -m coga.validate --json
```

It then classifies every validator issue into one of three buckets:

- `direct-fix` - safe to apply automatically without changing task lifecycle state.
- `pr-proposal` - a file-backed fix that needs a reviewable PR after reading the target.
- `human-needed` - lifecycle, ownership, secret, or ambiguous state decision.

## Worker Contract

- Purpose: deterministic repo-health validation and conservative safe repair
- Runs: `run.py` in this directory, from the active Dream task
- Inputs: `coga.toml`, `coga.local.toml`, task directories, workflow refs,
  and context refs. It does not probe the Slack webhook
- May change: a missing `<!-- coga:blackboard -->` fence + blackboard region
  in an existing ticket file, and orphan launch scratch areas for this
  checkout under the launch work directory (`[launch] work_dir`, the system
  temporary directory by default), which it deletes. The worker runs both repairs repo-wide by
  default. Repaired ticket files may be committed and pushed when
  `--commit-and-push` is passed manually. The worker excludes machine-local
  `orphan-tmp` fixes from commits.
- Action: `direct-fix`
- Idempotency: `coga validate --fix` appends a fence and region only to an
  existing ticket that lacks a fence. It holds the area's lock while
  removing orphan launch tmp. Reruns leave repaired tickets and removed
  areas alone.
- Stop and ask: invalid validator JSON, validator process failure, unsafe push
  branch, lifecycle changes, unknown ownership, or secret access
- Output: append `## Dream Skill: validate-drift` to the Dream run blackboard
  and optionally post a one-line Slack summary

## How to Run

From the host repo root, with the Python interpreter that runs `coga`:

```
python "<dream-dir>/validate-drift/run.py"
```

`<dream-dir>` is Dream's effective definition directory, which the command
near the top of Dream's `ticket.md` prints. It is the packaged definition, or
a full local `coga/recurring/dream/` override that replaces it
(`coga/edge-code`); a state-only local carrier does not. A missing worker
fails the phase. Run it from the active Dream task after reading this
contract. The agent launch already carries `COGA_TASK_SLUG`, `COGA_TASK_DIR`,
and `COGA_TASK_BLACKBOARD`; the worker inherits that metadata and appends its
result directly to the Dream task blackboard. Run from a stateless bootstrap
session there is no blackboard to append to — the worker writes its report to
stdout instead of into a packaged `bootstrap/<name>/ticket.md`. It never
advances the Dream task.

The default safe-repair pass runs `coga validate --json --fix` repo-wide.
It repairs missing blackboard fences in `ticket.md` files. It reports successful orphan launch tmp
deletions as `orphan-tmp` fixes and failed deletions as warnings. To publish
the ticket repairs from a Dream repair branch, run the worker manually with
`--commit-and-push`. It stages only repaired ticket files and pushes the
current branch, refusing `main`/`master` by default.

The worker exits `0` when validation completed, even if the validator found
issues. It exits `2` when the validator itself failed or emitted invalid JSON,
when config loading fails, or when an opt-in step fails: `--commit-and-push`
with `--no-fix`, a refused push from `main`/`master` without
`--allow-main-push`, a detached HEAD, pre-existing staged changes, any failed
`git` command, or an unresolvable task for `--post-slack`.

## Output

The worker appends a concise section to the Dream run blackboard:

```
## Dream Skill: validate-drift
```

The section includes the exact command, issue counts by bucket, and one
remediation line per issue. It also lists any fixes the default `--fix` pass
applies. When `--post-slack` is passed, it posts a
one-line Slack summary against the active Dream task's `COGA_TASK_SLUG`.

## Flags

The worker accepts:

- `--cwd <path>` — run validation from this repo directory (default: cwd).
- `--no-fix` — disable the default `coga validate --fix` repair pass.
- `--post-slack` — post the one-line summary to Slack against
  `COGA_TASK_SLUG`.
- `--commit-and-push` — commit any repaired files and push the current
  non-main branch (requires the fix pass).
- `--allow-main-push` — allow `--commit-and-push` on `main`/`master`.
- `--remote <name>` — Git remote `--commit-and-push` pushes to (default:
  `origin`).
- `--commit-message <subject>` — commit subject when pushing
  (default: `Dream: repair validation drift`).
- `--max-blackboard-kb <kb>` — passed through to `coga validate`.

The unknown-kind `human-needed` result is a runtime backstop, not the normal
route for validator output. A source-derived coverage test follows literal
issue tags and dynamically generated kind families so a new emitter cannot
silently rely on that fallback; extend the classifier when the test finds one.

## Where `human-needed` goes

The blackboard section is deleted with the Dream run when it completes, so
`human-needed` is a classification, not a destination. Dream's Phase 6 routes
those issues by validator `kind`, one ticket per systematic class rather
than one per issue. Machine-local kinds (`missing-user`, `unset-secret-env`,
`slack-*`, `orphan-tmp`, `launch-work-dir`) and config-only `unresolvable-step-assignee` failures
whose remedy is a local peer setting are reported in the run summary and
Slack line. A bad frozen role or shared workflow still needs a repo-state
decision. Repo-state issues get a `brief-for-human` ticket carrying the tag
line `validate-drift: <kind>` unless an open ticket already owns the class or
a recorded context decision covers the current issues. Decisions preserve
the same tag with their rationale and scope in a context before the owner
closes, so later runs can find and apply them after that ticket is retired;
an accepted subset does not waive other issues of the same kind. The report's
per-issue `kind` is what makes grouping possible; keep it on every remediation
line. Membership is never copied between runs — this worker's live output is
the member list.
