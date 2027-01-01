---
name: coga/changing-coga
description: Find the files behind a Coga command, workflow or context, change them with a PR to Coga, and add a new command (alias + command ticket).
---

# Changing Coga

## Which files control this command?

Start without running the command. `coga --help` lists every effective alias
with its expansion. A repo's own aliases are in `coga/coga.toml` under
`[aliases]`; an entry there silently replaces a default of the same name.
`coga/recurring/jobs.toml` `[jobs]` says which recurring jobs are on.

Follow the expansion:

- `launch bootstrap/<name>` and `launch --read-only bootstrap/<name>` both
  lead to the command ticket at `coga/bootstrap/<name>/` or its packaged copy.
  For example, the default `ticket` alias expands to `launch bootstrap/ticket --`
  and runs [bootstrap/ticket](../../../ticket/ticket.md).
- `recurring launch <name>` → the recurring job `recurring/<name>/`, and its
  `delegate:` target if its ticket has one (as
  [resolve-conflicts](../../../../recurring/resolve-conflicts/ticket.md)
  does).
- `launch <slug>` → a task under `coga/tasks/`.
- Any other built-in → core code in `src/coga/`. One built-in still runs a
  packaged ticket: `coga recurring list` runs
  [bootstrap/recurring-list](../../../recurring-list/ticket.md).

From a ticket, follow its `workflow` and `contexts`, and a sibling
`ticket.py` if there is one. From a workflow, follow each step's `contexts`
and its step scripts: `enter`, `exit` and `run:` name a directory under
[`workflows/_scripts/`](../../../workflows/_scripts/) that carries a `run.py`.
A `ticket.py` or `run.py` holds its own implementation. `from coga.X import`
means core code in `src/coga/X.py`. The Git scripts also import helpers from
[`workflows/_scripts/git/_lib/`](../../../workflows/_scripts/git/_lib/).

## Where are they in Coga's source?

- Definitions:
  [`src/coga/resources/templates/coga/bootstrap/`](../../../)
  holds [`workflows/`](../../../workflows/) with their step scripts under
  `workflows/_scripts/`, [`contexts/`](../../) and one directory per command
  ticket;
  [`.../coga/recurring/`](../../../../recurring/) holds recurring jobs.
- Scripts: beside the ticket, recurring job or workflow that owns them
  ([coga/edge-code](../edge-code/SKILL.md)).
- Core:
  [`src/coga/`](https://github.com/FastJVM/coga/blob/main/src/coga/).

## How do I change it?

First check whether something already ships that does what you want: list
[`workflows/`](../../../workflows/) and [`contexts/`](../../), and read the
command tickets. Otherwise edit the file in Coga's source and send a
PR to Coga; see
[CONTRIBUTING.md](https://github.com/FastJVM/coga/blob/main/CONTRIBUTING.md).

A file at the same path in your own repo overrides the packaged one
([coga/context-layout](../context-layout/SKILL.md#local-first-then-bundled)).

## Example: peer review with one agent

[`code/with-review`](../../../workflows/code/with-review.md) runs the
[`coga/steps/code/peer-review`](../steps/code/peer-review/SKILL.md) context in
its `peer-review` step as `assignee: other-agent`.
[`code/with-self-review`](../../../workflows/code/with-self-review.md)
already uses one agent: its `self-qa` step is `assignee: agent`. Select it
instead of `code/with-review`.

To change it only in your repo, copy `code/with-review` to
`coga/workflows/code/with-review.md` and set the `peer-review` step's
`assignee: agent`. Fix its relative links, which break after the move. The
copy applies to newly frozen tickets.

Changing the shipped `code/with-review` changes the workflow for users who
select the packaged version and must satisfy
[`tests/test_bootstrap_workflow_review_sections.py`](https://github.com/FastJVM/coga/blob/main/tests/test_bootstrap_workflow_review_sections.py).

## How do I add a command?

A command is an alias plus a command ticket.

1. Write `coga/bootstrap/<name>/ticket.md`, with no `status:` or `workflow:`.
   - **Agent prompt:** the body is the prompt, like
     [bootstrap/orient](../../../orient/ticket.md). Run unattended, it ends
     with `coga mark done bootstrap/<name>`
     ([coga/cli](../cli/SKILL.md#stateless-command-completion)).
   - **Script:** add a sibling `ticket.py`, like
     [bootstrap/retire](../../../retire/ticket.py). It gets the arguments
     after `--`. In its command body, after argument parsing has handled
     `--help`, it exits 2 before any effect when `COGA_SCRIPT_HELP=1` is set
     ([coga/script-tickets](../script-tickets/SKILL.md#stateless-command-help-and-interrupts)).
     A `--read-only` alias passes `--help` straight to the script without
     the marker. It never imports another command ticket's script.
2. Add under `[aliases]` in `coga/coga.toml`:
   `<name> = "launch bootstrap/<name> --"`, or
   `<name> = "launch --read-only bootstrap/<name> --"` for a script that
   writes nothing (`--read-only` needs a `ticket.py`). The name must not be a
   built-in and the expansion must start with one. A bad alias stops the CLI
   at startup. `coga validate` also reports a `recurring launch <name>` alias
   whose job has no definition (`broken-recurring-alias`). Neither checks that
   a `launch bootstrap/<name>` target exists.
3. Check: `coga --help` lists the alias. For a script, run
   `coga <name> --help`. For an agent prompt, run `coga show bootstrap/<name>`;
   `coga <name> --help` would start a session.

To ship it to everyone, in a PR to Coga:

- the ticket under
  `src/coga/resources/templates/coga/bootstrap/<name>/`;
- the alias in `DEFAULT_ALIASES` in
  [`coga/aliases.py`](https://github.com/FastJVM/coga/blob/main/src/coga/aliases.py);
- `ticket.md` and any sibling `ticket.py` in
  [`tests/required_package_resources.txt`](https://github.com/FastJVM/coga/blob/main/tests/required_package_resources.txt);
- a row in the [coga/cli](../cli/SKILL.md#aliases-and-recipes) alias list;
- a case in
  [`tests/test_aliases.py`](https://github.com/FastJVM/coga/blob/main/tests/test_aliases.py).

Something that should run on a schedule is a recurring job instead
([coga/recurring/templates](../recurring/templates/SKILL.md)). The full rules
are in [coga/extension-model](../extension-model/SKILL.md) ("Aliases",
"Choosing a home") and [coga/script-tickets](../script-tickets/SKILL.md).
