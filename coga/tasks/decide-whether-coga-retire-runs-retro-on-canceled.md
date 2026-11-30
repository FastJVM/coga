---
title: Decide whether coga retire runs Retro on canceled tickets
status: in_progress
owner: nicktoper
workflow:
  name: code/with-review
  steps:
  - name: open-branch
    skills: []
    assignee: agent
    requires: branch
    run: git/open-branch
  - name: implement
    skills:
    - code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    skills:
    - code/peer-review
    assignee: other-agent
  - name: push-and-open-pr
    skills: []
    assignee: agent
    requires: pr
    run: git/push-and-open-pr
  - name: review
    skills:
    - code/address-pr-comments
    assignee: owner
step: 5 (review)
agent: claude
---

## Description

Filed by Dream recurring/dream, period 2026-W48 (run 20261125T175534Z), Phase 6 disposition of Phase 2/3 findings.

Docs and code disagree about retiring a canceled ticket. These docs say coga retire runs Retro (retro/done-ticket) on a canceled ticket and extracts its negative learning:
- G7 (ks-04): src/coga/resources/templates/coga/bootstrap/skills/retro/done-ticket/SKILL.md l.3/78/161/222/438/462, and the src/coga/resources/templates/coga/bootstrap/retire/ticket.py docstring l.1/48-56.
- G17 (ks-04): src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/knowledge-scan/SKILL.md l.156 (source: canceled bullet).
- G34 (ks-04): src/coga/resources/templates/coga/recurring/dream/ticket.md l.289-290 and l.630-632. Phase 6 opens no PR for a source: canceled extract because retirement runs Retro on it.

The code does not do that: src/coga/resources/retire.md is a generic review prompt that ends in coga delete. It never delegates to retro/done-ticket.

Decision needed: restore Retro delegation for canceled tickets, or reword all three surfaces. If you reword, Dream's no-PR rule for source: canceled extract findings loses its rationale. Those findings would then have no route other than this run summary, so decide their route as well. Related parked redesign: _v2/add-a-failed-terminal-status. Its owner decision of 2026-10-14 gives canceled no agent and failed a Retro.

This run had three canceled extract findings that depend on the answer: close-the-presence-not-freshness-hole-in-the-branc, retire-canceled-tickets-without-retro, and marketing/fix-installer/add-gemini-as-an-agent-coga-can-drive.

## Context

### Codebase facts

- `src/coga/resources/templates/coga/bootstrap/retire/ticket.py` `retire()`:
  a `done` ticket goes to `run_delete_task`; a `canceled` one gets a
  `direct/body` task whose body is `_retire_body()` rendering
  `src/coga/resources/retire.md`. Nothing on that path names
  `retro/done-ticket`, so the docs were the drift, not the code.
- `src/coga/resources/retire.md` (since `91c688048`, the plain-Git migration
  checkpoint, which deleted the 140-line Retro launcher) is an agent review:
  move lasting knowledge to its canonical topic or file follow-ups, record
  the disposition, then `coga delete`. A canceled ticket therefore still gets
  an agent pass that consumes its knowledge before deletion.

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, draft cleanup, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal draft has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: draft                          # CLI state: draft, active, in_progress, paused, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    agent: codex                           # Optional configured main agent; activation supplies the default if absent.
    contexts:                              # Optional facts to include in every launch; attach only what is needed.
      - service/retries
    skills:                                # Optional ticket-wide procedures, in addition to workflow step skills.
      - infra/testing-conventions
    workflow: code/with-review             # Draft reference or null; live tickets have the frozen mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts, skills, and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow must be selected before activation. Creation with --workflow, or
activation of a draft reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      steps:
        - name: open-branch
          run: git/open-branch               # Local-first skill directory containing run.py.
          assignee: agent
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (open-branch)                    # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
A workflow run: selects a script for its step. A sibling ticket.py supplies the default script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents activation while it is empty. Actual
values live below the extensions marker comment in the YAML header. Preserve
them; do not invent extension fields or change their definitions in config.

The recurring runner writes delegate on materialized period tickets. It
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

Optional ## Blockers and ## Blocker reminders are CLI-maintained. Preserve
blocker IDs, timestamps, actor names, resolved answers, and reminder fingerprints
with last_reminded timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

<!-- coga:blackboard -->
## Dev

pr: https://github.com/FastJVM/coga/pull/1302
branch: coga/decide-whether-coga-retire-runs-retro-on-cancele-346c72
base: main
remote: origin
reviewed: 7d4419da16588829c9fd74d3f84c7e9687991ea5


## Decision

Reword the docs; do not restore Retro delegation. Reasons:
- The plain-Git migration removed the delegation on purpose (`91c688048`),
  and `retire.md` still has an agent review that carries a canceled ticket's
  lasting knowledge forward. Restoring Retro would undo a deliberate
  simplification and re-add the isolated-checkout PR machinery.
- The parked `_v2/add-a-failed-terminal-status` (owner decision 2026-10-14)
  moves canceled even further from Retro (no agent at all) and gives Retro
  to `failed`. Re-adding Retro for canceled would point the opposite way.
- Dream's no-PR rule for `source: canceled` extract findings keeps its
  rationale: retirement, now the `retire.md` review rather than Retro, is
  still the consumer, and a carrier copy would decay while the source stays.
  Their route is unchanged: list them under the run summary's
  retirement-debt section until `coga retire <slug>` runs the review.
  This covers the three W48 findings (close-the-presence-not-freshness-hole-
  in-the-branc, retire-canceled-tickets-without-retro,
  marketing/fix-installer/add-gemini-as-an-agent-coga-can-drive).
- Follow-on for `_v2/add-a-failed-terminal-status`: once canceled retirement
  becomes deterministic with no agent, this no-PR rationale lapses, and
  that ticket already plans `source: canceled` -> proposal PR.

## Implementation notes

- Cherry-picked the two commits of an earlier attempt of this same ticket on
  local branch `coga/decide-whether-coga-retire-runs-retro-on-cancele-017486`
  (`a3266f065` -> `d84ef4653`, `bedf2bda9` -> `1a047b855`). The second one
  had dropped the "retirement is its consumer / second copy decays" reason
  from Dream Phase 6 and the "rather than opening a PR" from the scan;
  `b05638aa7` restores both and pins them in tests. The `-017486` branch is
  now redundant and can be deleted.
- `coga/tasks/recurring/dream/ticket.md` still carries the old wording but is
  a done period ticket that has already diverged from the template, not a
  twin; left untouched.
- `git/ticket-enter/run.py rebase` refused because other tickets had dirty
  live files in the checkout. HEAD already contained `origin/main`
  (`999a441c4`), so no rebase was needed. The script had moved `coga/log.md`
  and this ticket into its rebase-saved dir; both restored verbatim.
- Codex peer review added the cancellation reason from `coga/log.md` to
  the evidence requested by the default `retire.md` prompt. The existing
  alias test checks that `--no-launch` leaves the source in place and writes
  the evidence instruction and deletion command into the review ticket.
  The correction is `7d4419da16588829c9fd74d3f84c7e9687991ea5`.
- Peer review verified the remote `main` tip with `git ls-remote` and the
  merge base with `git merge-base`. Both equal the recorded base, so the
  rebase would replay onto the same commit with unrelated live ticket edits
  still present in the checkout.
- On Pop!_OS 24.04 LTS, the Python 3.11.15 failure also reproduced in a
  source snapshot of `999a441c452550f41f1ad2c17330578bfb79fbae`, using the
  same environment and `PYTHONPATH` pointed at the base snapshot. The command
  below returned one failure in 0.37s.

  ```sh
  TERM=dumb PYTHONPATH=$PWD/src TMPDIR=/tmp/coga-retire-review.r7d4R63V /tmp/coga-retire-review.r7d4R63V/venv/bin/python -m pytest -q -p no:cacheprovider tests/test_config.py::test_layout_context_artifact_symlink_rejected
  ```

## PR

```yaml
title: Stop promising Retro when coga retire reviews a canceled ticket
author: claude
author_evidence: >-
  Implement session ran on Claude (Opus 5.5). Two of the three commits are
  cherry-picks of an earlier Claude attempt of this same ticket. Codex
  authored the cancellation-reason prompt correction during peer review.
head: 7d4419da16588829c9fd74d3f84c7e9687991ea5
base: 999a441c452550f41f1ad2c17330578bfb79fbae
depth: deep
rationale: >-
  The change aligns shipped guidance with the existing retirement review.
  Canceled findings stay in Dream's retirement-debt summary for the agent
  review to consume. The full Linux suite passed on Python 3.12 and exposed
  a pre-existing configuration symlink failure on Python 3.11.
implementation: >-
  Retro, the knowledge scan, the Dream template, the retire docstrings and
  the extension-model topic now describe the retire.md review task for
  canceled tickets. Dream Phase 6 reports canceled extract findings in
  its retirement-debt summary and leaves their source tickets for review.
deviations: >-
  Reused earlier implementation commits. Peer review added the audit-log
  evidence instruction to the default prompt and checked the generated
  review ticket through the CLI alias.
limitations: >-
  Native Windows and macOS runs deferred to release per coga-dev/testing.
  Python 3.11 full-suite verification is open because of the configuration
  symlink failure reproduced on the base.
files:
  src/coga/resources/retire.md: "Read the canceled ticket's audit-log reason before deciding what to carry forward."
  src/coga/resources/templates/coga/bootstrap/retire/ticket.py: "Describe the retire.md review task in the CLI help."
  src/coga/resources/templates/coga/bootstrap/skills/retro/done-ticket/SKILL.md: "Define Dream's eligible done tickets as Retro inputs."
  src/coga/resources/templates/coga/bootstrap/skills/bootstrap/dream/scan/knowledge-scan/SKILL.md: "Route canceled sources to retirement debt."
  src/coga/resources/templates/coga/recurring/dream/ticket.md: "Describe the canceled-ticket review and its role in Dream's retirement-debt routing."
  src/coga/resources/templates/coga/bootstrap/contexts/coga/extension-model/SKILL.md: "Explain why a canceled retire uses an agent."
  tests/test_retro_skill_template.py: "Check that the shipped instructions agree on the retirement path."
  tests/test_dream_worker_templates.py: "Check that Dream preserves the rationale for the retirement-debt route."
  tests/test_retire.py: "Verify that the alias preserves the source and renders the review prompt with --no-launch."
review:
  reviewer: codex
  kind: independent
  status: passed
  head: 7d4419da16588829c9fd74d3f84c7e9687991ea5
  base: 999a441c452550f41f1ad2c17330578bfb79fbae
  detail: >-
    Codex independently reviewed the Claude implementation, then authored
    and checked the audit-log prompt correction. Reviewed the full diff and
    traced the CLI alias, done and canceled paths, local template override,
    and Dream's routing for eligible done tickets and retirement debt.
    No unresolved findings in this diff.
checks:
  - command: TERM=dumb PYTHONPATH=$PWD/src TMPDIR=/tmp/coga-retire-review.r7d4R63V .venv/bin/python -m pytest -q -p no:cacheprovider
    status: passed
    head: 7d4419da16588829c9fd74d3f84c7e9687991ea5
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.12.12. 3285 passed, 29 skipped, 0 failed
      in 189.51s.
  - command: TERM=dumb PYTHONPATH=$PWD/src TMPDIR=/tmp/coga-retire-review.r7d4R63V /tmp/coga-retire-review.r7d4R63V/venv/bin/python -m pytest -q -p no:cacheprovider
    status: failed
    head: 7d4419da16588829c9fd74d3f84c7e9687991ea5
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: >-
      Pop!_OS 24.04 LTS, Python 3.11.15. 3284 passed, 29 skipped, 1 failed
      in 190.40s. The failure was test_layout_context_artifact_symlink_rejected,
      which reproduced on the recorded base in the same environment.
  - command: git diff --check 999a441c452550f41f1ad2c17330578bfb79fbae HEAD
    status: passed
    head: 7d4419da16588829c9fd74d3f84c7e9687991ea5
    base: 999a441c452550f41f1ad2c17330578bfb79fbae
    detail: "Git reported no whitespace errors in the reviewed diff."
```
