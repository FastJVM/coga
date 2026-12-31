---
title: Dream keeps ticket history in contexts
status: active
owner: nicktoper
created: 2026-12-31 07:14
agent: claude
workflow:
  name: code/with-review
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: implement
    contexts:
    - coga/steps/code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    contexts:
    - coga/steps/code/peer-review
    assignee: other-agent
  - name: push-and-open-pr
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    assignee: owner
step: 1 (implement)
---

## Description

Retro, Dream's knowledge-extraction phase, leaves ticket history in durable contexts. When a done ticket is due for deletion, it pins every reference to that ticket to a commit permalink, even where the topic does not need the reference. It also adds the ticket's own results and dated status notes as if they were lasting facts. Readers of the context then pay tokens for history that does not help them.

### What happened

Seen on 2026-12-31 in [magicator2 PR #1172](https://github.com/manycore-com/magicator2/pull/1172), a Dream knowledge PR. The owner asked why it explained ticket-dependent details when the tickets will move soon. Next to useful rules, it had:

- long pinned links to the source ticket in two topics, only to say which ticket wrote a test suite;
- one ticket's outcome added to a general rule ("none of the 11 older classes was subsumed, so all were kept");
- a dated status that expires with the next good weekly run ("No scheduled week has yet run the classes that sort after ...").

Also seen the same day in [magicator2 PR #1174](https://github.com/manycore-com/magicator2/pull/1174): Dream found a mistake in the plan of an open ticket, `inject-and-rewire`, and named that ticket in the PR body. It wrote the fact in a context and left the ticket's plan wrong. The owner asked why it was not simply fixed or written in a ticket. The ticket was corrected and the PR closed.

### Cause

Both points are in `src/coga/resources/templates/coga/recurring/dream/retro-done-ticket.md`:

- "Inbound references" allows one repair only: "Repoint every real reference to a commit permalink", and "Leave everything else in the sentence as it is". Removing a reference that is only provenance is not an option.
- The extraction rules do not apply the `coga/knowledge` rule that topics describe only the current model, with what changed and why left to the archive or commit history.

For the second case, Retro has no route from a finding to an existing open ticket: it writes contexts, or follow-ups for new tickets.

### Suggested fix

- In "Inbound references", first ask whether the reader needs the ticket. If the reference only says where a fact or file came from, remove it, and the sentence too when it is only history. Pin a permalink only when the topic relies on something that exists only in the ticket.
- In the extraction rules, keep the rule and drop the ticket's own outcome, counts and dates. Send temporary status or a known breakage to a follow-up ticket. Take care not to weaken "Unresolved adjacent bugs", which requires evidence to be kept for unfixed bugs.
- When a finding corrects the plan of an existing open ticket, send it to that ticket. Write a context only if the fact is also useful outside that ticket. Decide how the edit is made: Retro runs in an isolated checkout, so it may have to hand the finding to its caller, as it does for follow-ups.
- Update the matching text in `recurring/dream/ticket.md` and the paragraph on Retro in `coga/knowledge`, which both say references are repointed to permalinks.

### Done when

- Retro's instructions say when to remove a ticket reference and when to pin it, and the PR body template can report removed references as well as repointed ones.
- The instructions exclude ticket outcomes and temporary status from contexts.
- The instructions say what to do with a finding that corrects an open ticket.
- `recurring/dream/ticket.md` and `coga/knowledge` agree with them.

## Context

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, stale notes, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal stub has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: active                         # CLI state: active, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    created: 2026-12-05 22:41              # Set by `coga create`; CLI-owned.
    agent: codex                           # Optional configured main agent; launch supplies the default if absent.
    contexts:                              # Optional knowledge to include in every launch; attach only what is needed.
      - service/retries
    workflow: code/with-review             # Bare reference or null; launch freezes it into the mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow and a non-empty Description must be in place before launch.
Creation with --workflow, or launching with a bare reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      enter: git/ticket-enter              # Optional step scripts: run.py before each step,
      exit: git/ticket-exit                #   and after each step change.
      steps:
        - name: implement                  # Ordered step name.
          contexts:                        # Optional procedure contexts for this step; else its inline section.
            - coga/steps/code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                      # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
A workflow run: selects a script for its step. A sibling ticket.py supplies the default script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents launch while it is empty. Actual
values live below the extensions marker comment in the YAML header. Preserve
them; do not invent extension fields or change their definitions in config.

The recurring runner writes delegate on recurring run tickets. It
names the parent template's frozen bootstrap/<name> target.

BLACKBOARD (BELOW THE FENCE)
Keep current decisions and their reasons, verification, next actions, and
blockers here. Update current values in place instead of appending stale copies.

Optional ## Dev records branch:, base:, remote:, reviewed: (the commit OID),
and pr: (the full /pull/ URL). Write one field per line and omit unknown
values. coga/git owns the fields and the workflow that writes them.

Optional ## PR: one fenced YAML mapping of PR-preparation receipts (title,
author, head/base OIDs, review depth, files, review, checks). Record only actual
implementation and evidence, never placeholders; coga/pr-publication/
preparation owns the fields and the publishing workflow the review rules.

Optional ## Blockers, ## Blocker reminders and ## Blocker checks are
CLI-maintained. Preserve blocker IDs, timestamps, actor names, resolved
answers, reminder fingerprints with last_reminded timestamps, and ask keys
with last_checked timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->

The blackboard is a notepad to be written to often as the human and agent works through a task.
