from __future__ import annotations

from pathlib import Path


RESOURCES = Path(__file__).resolve().parents[1] / "src" / "coga" / "resources"
CONTEXTS = RESOURCES / "templates" / "coga" / "bootstrap" / "contexts" / "coga"
RECURRING_TEMPLATES = (
    RESOURCES / "templates" / "coga" / "recurring"
)
# Dream's supporting files sit beside its template in the definition directory.
DREAM = RECURRING_TEMPLATES / "dream"
SCAN = DREAM / "scan"
OWNERSHIP = CONTEXTS / "context-layout" / "ownership" / "SKILL.md"
# Dream is a recurring task template, not a built-in command. Its body lives
# in the recurring template's `## Description` section.
DREAM_PROMPT = RECURRING_TEMPLATES / "dream" / "ticket.md"
# Single-file format: the recurring template's blackboard is the region of
# `ticket.md` below the `<!-- coga:blackboard -->` fence (no separate file).
DREAM_BLACKBOARD = DREAM_PROMPT
RETRO = DREAM / "retro-done-ticket.md"


def test_dream_ships_as_a_recurring_template() -> None:
    """Dream is a recurring task template, not a built-in command. The body
    lives in the template's `## Description` section so `create_task` picks
    it up the same way it does for any other recurring template."""
    text = DREAM_PROMPT.read_text(encoding="utf-8")

    assert text.startswith("---\n")
    assert "schedule:" in text
    assert 'title: "Dream"' in text
    assert "mode:" not in text
    assert "\n## Description\n" in text


def test_dream_leaves_recurring_runs_to_their_own_lifecycle() -> None:
    """Finished runs are deleted at completion; Retro never takes them."""
    text = DREAM_PROMPT.read_text(encoding="utf-8")
    # Prose wraps across lines; normalize whitespace and bold markers so phrase
    # assertions don't depend on where the line breaks fall.
    norm = " ".join(text.replace("**", "").split())

    # Phase 4 excludes recurring runs; the untracked-period route is gone.
    assert "it is not a recurring run (`recurring/<name>`)" in norm
    assert "Untracked period tickets" not in text
    assert "`untracked: <slug> [<slug> ...]`" not in norm
    assert "`git ls-tree <remote>/<base> -- <resolved task path>`" in norm
    assert "A successful empty result establishes absence" in norm
    assert "Report a candidate absent from the base as `human-needed`" in norm
    assert "Dream last" not in norm and "runs Dream last" not in norm

    # Phase 6 marks the Dream task done and STOPS — it must not self-delete;
    # completion's exit step deletes the run.
    assert "do not delete this task yourself" in norm
    assert "completion's exit step publishes its removal and deletes it" in norm
    assert "coga delete <this-dream-task>" not in text
    assert "Dream cleans up after itself in the same run" not in text

    from coga.taskfile import read_blackboard

    blackboard = read_blackboard(DREAM_BLACKBOARD)
    blackboard_norm = " ".join(blackboard.split())
    assert "Dream's run ticket is deleted at completion" in blackboard_norm
    assert "Dream keeps no durable state here" in blackboard_norm
    assert "`## Recurring` section" in blackboard_norm
    assert "deletes itself" not in blackboard
    assert "self-deleted" not in blackboard


def test_dream_documents_the_knowledge_scan() -> None:
    """Phase 2 delegates the reusable taxonomy/corpus/output contract to a
    supporting file in Dream's definition directory."""
    text = DREAM_PROMPT.read_text(encoding="utf-8")
    doc_text = (SCAN / "knowledge-scan.md").read_text(encoding="utf-8")
    doc_norm = " ".join(doc_text.split())

    assert "### Phase 2 — knowledge scan" in text
    assert "`<dream-dir>/scan/knowledge-scan.md`" in text
    assert "Classify each finding as exactly one of:" not in text
    # The scan covers the whole corpus, but as bounded shards: a single
    # full-corpus read is larger than a subagent can hold, and the run that
    # tried it returned no findings at all.
    assert "It is the single full-corpus read of the run" not in doc_norm
    assert "bounded shards, not one sweep" in doc_norm
    assert "every ticket body and blackboard" in doc_norm
    assert "every context and workflow file" in doc_norm
    assert "`scan-protocol.md`, beside this file in Dream's definition directory" in doc_norm
    # The de-duplication tradeoff the sharding costs is stated, while the
    # required ticket-vs-knowledge comparison is preserved inside area shards.
    assert "merge-time de-duplication compares titles, targets, and paragraphs" in doc_norm
    assert "both sides of the comparison in each shard" in doc_norm
    assert "Do not create disjoint ticket-only and knowledge-only shard groups" in doc_norm
    assert "For every ticket it includes path, bytes, slug, title, status" in doc_norm
    assert "the index entry alone is not evidence" in doc_norm
    assert "at least two independent tickets" in doc_norm
    assert "`extract`" in doc_text
    assert "`stale`" in doc_text
    assert "`gap`" in doc_text
    assert "raw ticket and blackboard contents stay inside the subagent" in doc_norm
    assert "Group the `extract` findings" in doc_norm
    assert "script:" not in doc_text
    assert "## Known Skill Contract" not in doc_text


def test_dream_documents_the_contract_audit_phase() -> None:
    """Phase 3 is a dedicated consistency audit: a subagent checks the living
    contract surface (contexts, workflows, recurring templates, shipped docs)
    against code reality, missing artifacts, and live/packaged copy drift,
    and classifies each finding as `drift` for Phase 6 to route."""
    text = DREAM_PROMPT.read_text(encoding="utf-8")
    doc_text = (SCAN / "contract-audit.md").read_text(encoding="utf-8")
    doc_norm = " ".join(doc_text.split())

    assert "### Phase 3 — contract audit" in text
    assert "contract audit" in text
    assert "`<dream-dir>/scan/contract-audit.md`" in text
    assert "decide-half audit complements" in text
    assert "decide-half complement to Phase 1" in doc_norm
    assert "living contract surface" in doc_norm
    assert "`drift`" in doc_text
    # The three sources of truth the audit checks claims against.
    assert "code reality" in doc_text
    assert "referenced artifacts" in doc_text
    assert "ownership drift" in doc_text
    # Frozen task artifacts are not contracts.
    assert "Frozen task artifacts under `coga/tasks/` are historical" in doc_text
    assert "script:" not in doc_text
    assert "## Known Skill Contract" not in doc_text
    # The audit shards too, and the single-source shard reads the suite's
    # derived inventory instead of diffing intentionally different trees.
    assert "bounded shards, not one sweep" in doc_norm
    assert "`scan-protocol.md`, beside this file in Dream's definition directory" in doc_norm
    assert "**single-source ownership**" in doc_text
    assert "tests/required_package_resources.txt" in doc_text
    assert "never edit installed package resources" in doc_norm
    assert "recursive diff" in doc_norm
    assert "diff -r coga/ src/coga/resources/templates/coga/" not in doc_text
    assert "never read them whole" in doc_norm
    # Phase 6 disposition routes `drift` findings to a proposal PR.
    assert (
        "Every Phase 1 `pr-proposal` or `human-needed` issue, Phase 2 or 3 finding "
        "and Phase 4 follow-up gets a durable home"
    ) in " ".join(text.split())
    assert "- `drift` — open a proposal PR" in text


def test_dream_routes_every_finding_class_to_a_durable_home() -> None:
    """Phase 6 closes the three routing holes the 2026-W36 run hit: Phase 1
    `human-needed` issues had no route past the blackboard, `extract` findings
    whose source ticket is not Retro-eligible fell through, and nothing stopped
    a shard from refiling a gap an earlier run had already ticketed."""
    text = DREAM_PROMPT.read_text(encoding="utf-8")
    norm = " ".join(text.replace("**", "").split())
    scan_text = (SCAN / "knowledge-scan.md").read_text(encoding="utf-8")
    scan_norm = " ".join(scan_text.split())
    drift_text = (DREAM / "validate-drift" / "README.md").read_text(encoding="utf-8")
    drift_norm = " ".join(drift_text.split())

    # Phase 1 tells the reader its buckets are Phase 6 inputs, not results.
    assert "`human-needed` issues are routed to hygiene tickets" in norm
    assert "an issue left only there was never reported" in norm

    # Hole 1: one ticket per validator kind, deduplicated by a greppable tag,
    # with machine-local kinds kept out of the ticket corpus.
    assert "one ticket per systematic class, never one per issue" in norm
    assert "`validate-drift: <kind>`" in text
    assert "--workflow brief-for-human" in text
    assert "`missing-user`, `unset-secret-env`, `slack-*`, `orphan-tmp`, `launch-work-dir`" in norm
    assert "They get no ticket" in norm
    assert "`coga validate --json` is the live member list" in norm
    assert "Membership is not copied from run to run" in norm
    assert "## Where `human-needed` goes" in drift_text
    assert "`human-needed` is a classification, not a destination" in drift_norm
    assert "`validate-drift: <kind>`" in drift_text

    # Hole 2: `extract` routes on the source ticket's Retro standing, which
    # the shard records, and retirement debt is reported, not re-copied.
    for source in (
        "`source: done`",
        "`source: done+checkout`",
        "`source: canceled`",
        "`source: canceled+checkout`",
    ):
        assert source in scan_text
    assert "`done+checkout` — the source ticket is retirement debt" in norm
    assert "Open no PR and file no carrier ticket" in norm
    assert "launches a task to review the source and carry forward lasting knowledge" in norm
    assert "`coga retire` deletes a done ticket without Retro, so this finding is the only route" in norm
    assert "`done` or `canceled` — use the actual Phase 4 disposition" in norm
    assert "`canceled+checkout` — the source ticket is retirement debt" in norm
    assert "`canceled` — the source ticket is retirement debt" not in norm
    assert "Phase 4 checks eligibility before Retro reviews it" in scan_norm
    assert "Open a proposal PR that edits the target context with the durable fact" in norm
    assert "a done or canceled ticket holds durable knowledge" in scan_norm
    assert "abandoned design is not durable knowledge" in scan_norm
    assert "So does an owner decision *not* to act that the ticket recorded" in scan_norm

    # Hole 3: both halves — the shard searches for an owner before emitting a
    # gap, and Phase 6 reconciles again with the whole corpus in view.
    assert "check whether the gap already has an owner" in scan_norm
    assert "all live-tree `ticket.md` files under `coga/tasks/`" in scan_norm
    assert "`owner: <slug>`" in scan_text
    assert "Still write the finding" in scan_norm
    assert "reconcile against open tickets before creating anything" in norm
    assert "Phase 6 repeats the search with the whole corpus in view" in norm
    assert "already ticketed as `<slug>`" in text
    assert "Dream does not edit another ticket's body or blackboard" in norm

    # Filing rules: top level only, greppable provenance, and the summary
    # carries what was not filed and why.
    assert "Dream never files into a parked (`_`-prefixed) directory" in norm
    assert "so a later run can find the owner by grep" in norm
    assert "every `already ticketed as` line" in norm
    assert (
        "the retirement-debt list (live-checkout tickets only) with the `extract` "
        "findings each retirement unlocks" in norm
    )


def test_dream_phase4_selects_canceled_tickets_by_the_done_ticket_gates() -> None:
    """Phase 4 retires canceled tickets on the same eligibility gates as done
    ones; a live checkout or an open PR skips and lists either status."""
    norm = " ".join(DREAM_PROMPT.read_text(encoding="utf-8").replace("**", "").split())
    phase4 = norm[norm.index("### Phase 4 — Retro") : norm.index("### Phase 5")]

    assert "every eligible done and canceled ticket in a single run" in phase4
    assert "A done or canceled ticket is eligible when it passes the source checks below" in phase4
    # The gates themselves, shared by both statuses.
    assert "its resolved task directory under `coga/tasks/` still exists" in phase4
    assert "records no live checkout" in phase4
    assert "A probe that cannot answer (an unreadable branch list, an unreachable remote) counts as live" in phase4
    assert "no open PR touches any file under that resolved task directory" in phase4
    assert "including attachments, renames and deletions" in phase4
    assert "If PR coverage cannot be verified, skip and report the ticket" in phase4
    assert "each open-PR skip with its PR" in phase4
    assert "it is not a recurring run (`recurring/<name>`)" in phase4
    assert "Eligibility gates are the same for both statuses" in phase4
    # Skipped tickets: left on disk, listed, never retired from Dream by hand.
    assert (
        "A done or canceled ticket with a live checkout, or with an open PR editing "
        "its directory, is skipped, not Retro input" in phase4
    )
    assert "do not invoke `coga retire` from Dream" in phase4
    assert "List each skipped live-checkout ticket, with its status and the live branch or path" in phase4
    # Canceled tickets are no longer parked for a human.
    assert "leaves canceled tickets for retirement" not in norm


def test_dream_routes_blackboard_cleanup_to_owner_state_edits() -> None:
    text = DREAM_PROMPT.read_text(encoding="utf-8")
    norm = " ".join(text.replace("**", "").split())

    assert "`large-blackboard` is a `human-needed` owner-directed state edit" in norm
    assert "`brief-for-human` ticket with no branch or PR requirement" in norm
    assert "ordinary Git" in norm
    assert "done and canceled tickets follow Phase 4's Retro/retirement split" in norm
    assert "a recurring writer's own state goes to that writer's owner" in norm
    assert "even when an older recipe lists it in `PR Proposal`" in norm


def test_dream_leaves_parked_directories_alone() -> None:
    """`_`-prefixed task directories are parked (the `_v2/` wish list): their
    contents may be stale or contradictory, so Dream neither scans them nor
    files premise findings or adjudication drafts about them."""
    repo_root = Path(__file__).resolve().parents[1]
    text = DREAM_PROMPT.read_text(encoding="utf-8")
    norm = " ".join(text.replace("**", "").split())
    scan_text = (SCAN / "knowledge-scan.md").read_text(encoding="utf-8")
    scan_norm = " ".join(scan_text.split())
    protocol_text = (SCAN / "scan-protocol.md").read_text(encoding="utf-8")
    readme_text = (repo_root / "coga" / "tasks" / "_v2" / "README.md").read_text(encoding="utf-8")
    readme_norm = " ".join(readme_text.replace("**", "").split())

    assert "A `_`-prefixed directory under `coga/tasks/`" in scan_norm
    assert "is outside the corpus" in scan_norm
    instructions = text.split("<!-- coga:blackboard -->")[0]
    for body in (scan_text, protocol_text, instructions):
        assert "premise" not in body.lower()
    assert "- class: <extract | stale | gap | drift>" in protocol_text

    # The wish list owes no verdict; the premise check runs only on pull-forward.
    assert "no verdict is ever due" in readme_norm
    assert "contradict each other and `main`" in readme_norm
    assert "Pulling a wish forward" in readme_text
    assert "Four questions, in order:" in readme_text
    # The parked-ticket index may name Dream work; the policy assigns none.
    parked_policy = readme_text.split("## What this is", 1)[1].split(
        "## Pulling a wish forward", 1
    )[0]
    assert "Dream" not in parked_policy


def test_validate_drift_worker_declares_contract() -> None:
    text = (DREAM / "validate-drift" / "README.md").read_text(encoding="utf-8")

    assert not text.startswith("---")
    assert "skill" not in text.lower().replace("## dream skill:", "")
    assert "## Worker Contract" in text
    assert "- Purpose: deterministic repo-health validation" in text
    assert "- Action: `direct-fix`" in text
    assert "- May change: a missing `<!-- coga:blackboard -->` fence + blackboard region" in text
    assert "- Idempotency: `coga validate --fix`" in text
    assert "- Output: append `## Dream Skill: validate-drift`" in text
    assert "COGA_TASK_BLACKBOARD" in text
    assert 'python "<dream-dir>/validate-drift/run.py"' in text
    assert "coga_edge" not in text
    assert "coga run validate-drift" not in text
    assert "script: run.py" not in text
    assert "--blackboard" not in text


def test_cleanup_orphan_markers_declares_contract() -> None:
    text = (DREAM / "cleanup-orphan-markers" / "README.md").read_text(encoding="utf-8")
    norm = " ".join(text.split())

    assert not text.startswith("---")
    assert "## Worker Contract" in text
    assert "- Purpose: detect already-processed done tickets" in text
    assert "- Action: `pr-required`" in text
    assert "`coga run delete-task`" in text
    assert "bootstrap/delete-task" not in text
    assert "exact `status: done`" in text
    assert "`skill: retro/done-ticket`" in text
    assert "`status: processed`" in text
    assert "`result: no-new-durable-knowledge`" in text
    assert "not a prefix match" in text
    assert "reports eligible candidates as `human-needed`" in norm
    assert 'python "<dream-dir>/cleanup-orphan-markers/run.py"' in text
    assert "coga run cleanup-orphan-markers" not in text
    assert "script: run.py" not in text


def test_dream_scans_stream_durable_findings_and_report_completion() -> None:
    """Both decide-half scans deliver findings through an on-disk file and end
    with an explicit per-shard completion line, so Dream can tell "scan ran,
    found nothing" from "scan never returned"."""
    protocol = (SCAN / "scan-protocol.md").read_text(encoding="utf-8")
    norm = " ".join(protocol.split())

    assert protocol.startswith("# Scan Protocol\n")
    assert "`knowledge-scan.md` and `contract-audit.md`" in protocol
    assert "script:" not in protocol

    # Findings land on disk as they are decided, never only in a final message.
    assert "the moment you decide it" in norm
    assert "Never accumulate findings in context to emit at the end" in norm
    assert "`findings.md`" in protocol
    assert "`progress.md`" in protocol
    assert "It does not parse your final message" in norm
    assert "Dream initializes all four as empty regular files" in norm
    assert (
        "`findings.md` therefore exists even when every shard reports zero findings"
        in norm
    )

    # An explicit zero is a result; a missing line is not.
    assert "<shard-id> complete — <N> findings" in protocol
    assert "`0 findings` is a real result" in norm
    assert "A shard that writes no line at all is treated as a shard that never returned" in norm
    assert "<shard-id> incomplete —" in protocol

    # Bounded reading is what makes a shard finishable.
    assert "150 KB" in protocol
    assert "owned and evidence paths together" in norm
    assert "Never read a file over 60 KB whole" in norm
    assert "Never read the event logs whole" in norm
    assert "find <paths> -type f -name '*.md' -exec wc -c {} \\;" in protocol
    assert "find -printf" in protocol

    # Retry children supersede an incomplete parent, so successful leaves can
    # reconcile without waiting for the failed parent to complete.
    assert "supersede <parent-id> -> <child-id>" in protocol
    assert "leaf assignments" in norm
    assert "reconciliation checks only those leaves" in norm.lower()
    assert "A superseded parent's late completion" in norm
    # `progress.md` is append-only and shared, so a duplicated completion line
    # must not inflate coverage; reconciliation is over the id set, and it
    # happens only once every shard has returned.
    assert "set of distinct shard ids" in norm
    assert "Count distinct shard ids, never completion lines" in norm
    assert "a shard can append its completion line more than once" in norm
    assert "the number of lines in the file is not the number of shards" in norm
    assert "Reconcile at the barrier, never while shards are still reporting" in norm
    assert "A shard that goes idle after writing its completion line has finished" in norm
    assert "phase's finding total comes from the de-duplicated `findings.md`" in norm
    assert "including durable findings written by a parent" in norm
    assert "Supersession changes coverage expectations, never delivery" in norm


def test_dream_shards_and_reconciles_the_scan_phases() -> None:
    """Dream sizes the corpus, shards it, and reconciles launched shards
    against completion lines before believing a scan's result."""
    text = DREAM_PROMPT.read_text(encoding="utf-8")
    norm = " ".join(text.replace("**", "").split())

    assert "### Decide-half scan mechanics (Phases 2 and 3)" in text
    assert "bounded shards writing durable findings to disk" in norm
    assert "`<dream-dir>/scan/scan-protocol.md`" in text
    assert '$TMPDIR/dream-scans/<phase>' in text
    assert "manifest.md" in text and "index.md" in text
    assert "Immediately create all four as empty regular files" in norm
    assert (
        "`findings.md` must exist even when every shard reports zero findings" in norm
    )
    assert "no more than 150 KB across at most 40 distinct files" in norm
    assert "Compare the active leaf shard rows" in norm
    assert "Do not treat a missing line as zero findings" in norm
    assert "Reconcile only at the barrier" in norm
    assert "set of distinct shard ids" in norm
    assert "Count distinct shard ids, never completion lines" in norm
    assert "supersede <parent> -> <children>" in norm
    assert "retry those leaves once" in norm
    assert "de-duplicated findings across all attempts total zero" in norm
    assert "the phase result is `partial`" in norm
    assert "de-duplicating across shards" in norm
    # `partial` joins the run-summary vocabulary so an incomplete scan is
    # visible in the summary instead of reading as a clean run.
    assert "`no-op`, `reported`, `partial`, `proposed`" in norm
    assert "how many shards were launched and how many wrote a completion line" in norm
    # A sharded scan still covers the whole corpus before Phase 4 deletes
    # done-ticket evidence.
    assert "sharded corpus read; classifies every finding" in text


def test_dream_roots_scan_directories_in_launch_scratch() -> None:
    """A scan directory under bare `/tmp` was reaped mid-run, which empties a
    live scan into a false `no-op`. It lives in the launch's locked `$TMPDIR`
    scratch — never in the checkout — and a `partial` phase records what it
    needs on the blackboard because the directory ends with the launch."""
    text = DREAM_PROMPT.read_text(encoding="utf-8")
    norm = " ".join(text.replace("**", "").split())
    protocol = (SCAN / "scan-protocol.md").read_text(encoding="utf-8")
    protocol_norm = " ".join(protocol.split())

    assert '`mkdir -p "$TMPDIR/dream-scans/<phase>"`' in norm
    assert "Never write it inside the checkout" in norm
    assert "`mktemp -d` one directory per phase" not in norm
    assert "record the unread paths and a `human-needed` line" in norm
    assert "Coga removes the scan directory with the launch scratch" in norm
    assert ".coga" not in text

    assert "`$TMPDIR/dream-scans/<phase>/`" in protocol_norm
    assert "never in the checkout" in protocol_norm
    assert "empty `findings.md` that reads as a clean `no-op`" in protocol_norm
    assert "complete or `partial`, into its blackboard" in protocol_norm
    assert "dream-scans/<run-id>" not in protocol_norm


def test_dream_keeps_coga_owned_files_out_of_a_client_repo_scan() -> None:
    """In a client repo Dream must not audit the installed Coga OS files as if
    they were the client's own knowledge: identity is decided once, Rule A is
    applied while writing `index.md`, and a Coga-owned conclusion from a
    client file goes upstream instead of becoming a local edit."""
    protocol_text = (SCAN / "scan-protocol.md").read_text(encoding="utf-8")
    protocol = " ".join(protocol_text.split())
    knowledge = " ".join(
        (SCAN / "knowledge-scan.md").read_text(encoding="utf-8").split()
    )
    audit = " ".join(
        (SCAN / "contract-audit.md").read_text(encoding="utf-8").split()
    )
    owner_text = OWNERSHIP.read_text(encoding="utf-8")
    owner = " ".join(owner_text.split())
    dream_text = DREAM_PROMPT.read_text(encoding="utf-8")
    dream = " ".join(dream_text.replace("**", "").split())

    # Repo identity: the user topic owns the test; Dream evaluates it once and
    # records it in the index.
    assert "## Repo identity" in protocol_text
    assert "context-layout/ownership" in protocol_text
    assert "`<checkout-root>/src/coga/resources/templates/coga/` is a directory" in owner
    assert "repo-identity: client | coga-source" in protocol_text
    assert "Nothing re-derives it" in protocol
    for doc in (knowledge, audit):
        assert "Repo identity" in doc
        assert "re-derive" in doc
        assert "templates/coga/` is a directory" not in doc

    # Rule A: the derivation is the packaging test's twin mapping, per file,
    # applied once at index time, under the interpreter that backs `coga`.
    assert "## Rule A — path ownership in a client repo" in owner_text
    assert "per file, not per directory" in owner
    assert "`templates/coga/<rel>` → `coga/<rel>`" in owner
    assert (
        "`templates/coga/bootstrap/<contexts|workflows>/<rel>` → "
        "`coga/<contexts|workflows>/<rel>`"
    ) in owner
    for seed in (
        '"coga/coga.toml"', '"coga/context.md"', '"coga/.gitignore"',
        '"coga/contexts/.gitignore"',
    ):
        assert seed in owner_text
    assert 'parts[0] == "tasks"' in owner_text
    assert 'files("coga.resources").joinpath("templates", "coga")' in owner_text
    assert "COGA_PY=$(python3 -c 'from pathlib import Path; from shutil import which;" in owner_text
    assert "A non-zero exit is a failed scan, never an empty owned set" in owner
    assert "In the Coga source repo Rule A is not applied" in owner
    assert "as it writes `index.md`" in protocol
    assert "excluded-coga-owned: <N>" in protocol_text
    assert "When `repo-identity: coga-source`, the index gains the identity line" in protocol
    assert "repo-identity: client | coga-source" in dream_text
    assert "subtract the Rule A owned-path list from the corpus as you write the index" in dream
    assert "excluded-coga-owned: <N>" in dream_text
    assert "In the Coga source repo apply no exclusion" in dream
    assert "add no filter of your own" in knowledge

    # Rule B: code reality is the client's own code; Coga claims are not local
    # findings, and `owner: coga` never proposes a local edit anywhere.
    assert "## Rule B — source-of-truth ownership" in owner_text
    assert "- owner: <local | coga>" in protocol_text
    assert "defaults to `local`" in protocol
    assert "`coga` is a reserved value" in protocol
    assert "code reality means the client's own code" in " ".join(audit.replace("**", "").split())
    assert "not checkable there and not a local finding" in " ".join(audit.replace("**", "").split())
    assert "Do not invent a `drift` from a Coga claim you cannot verify" in audit
    for doc in (owner, knowledge, audit):
        assert "never proposes a local edit" in doc

    # Phase 4: the mark reaches Retro and stops only the Coga-owned fact.
    assert "Pass `## Findings` to Retro as it stands, `owner: coga` lines included" in dream
    assert "must not write that fact into a local context" in dream
    assert "contributes the local one and still gets deleted" in dream
    retro = " ".join(RETRO.read_text(encoding="utf-8").split())
    assert "### Coga-owned findings are not local knowledge" in retro
    assert "Do not write that fact into a local context" in retro
    assert "contributes the local fact and is deleted like any other" in retro

    # Phase 6: upstream capture with a parseable, append-only entry shape.
    assert "Coga-owned findings go upstream, whatever their class" in dream
    assert "<checkout-root>/coga/upstream-coga.md" in dream_text
    assert "not routed to a proposal PR, a ticket, or a local knowledge edit" in dream
    assert "# Upstream Coga findings" in dream_text
    for line in (
        "- id: 2026-09-09-phase-6-names-a-dead-recipe",
        "- repo: multiply",
        "- date: 2026-09-09",
        "- class: drift",
        "- target: coga/recurring/dream/ticket.md",
        "- evidence: coga/contexts/multiply/developer-flow/SKILL.md:44",
    ):
        assert line in dream_text
    assert "`id` is `<YYYY-MM-DD>-<slug-of-title>`, suffixed `-2`, `-3`" in dream
    assert "The file is append-only: never reorder, rewrite, or remove an entry" in dream
    assert "`upstream-captured`" in dream_text
    assert "the number of entries appended to `coga/upstream-coga.md`" in dream
    assert "In the Coga source repo no `owner: coga` finding arises" in dream
    # The example entry is indented so its `## <title>` cannot end the
    # template's `## Description` section under compose's plain `^##` regex.
    assert "\n## <title>" not in dream_text
    assert "\n  ## <title>" in dream_text
    # This template owns the contract; test_packaging enforces its live twin.


def test_dream_preflights_agent_capabilities_before_phase_1() -> None:
    """A sandboxed agent (codex workspace-write) can read the repo but not
    write `.git`, reach the remote, or call `gh`; Dream checks those first and
    escalates instead of spending the decide half on a run that cannot land."""
    text = DREAM_PROMPT.read_text(encoding="utf-8")
    norm = " ".join(text.replace("**", "").split())

    preflight = text.index("### Agent capability preflight")
    phase_1 = text.index("### Phase 1 — validate-drift")
    assert preflight < phase_1
    section = " ".join(text[preflight:phase_1].replace("**", "").split())

    assert "agent capability preflight, validate-drift, knowledge scan" in norm
    assert "git rev-parse --path-format=absolute --git-common-dir" in section
    assert "create a uniquely named probe file" in section
    assert "then remove it" in section
    assert "A permission-bit check does not count" in section
    assert "never uses a Git lock name" in section
    assert "`git ls-remote <configured-remote> <base>`" in section
    assert "`gh auth status` succeeds" in section
    assert "the preflight fails before Phase 1" in section
    assert "do not start Phase 1 or any later phase" in section
    assert "Name the missing capability" in section
    assert "`coga/sandboxes` topic, under `## Restricted sandboxes`" in section
    assert "escalate per this prompt's Session conduct layer" in section
    assert "attended, ask the human and wait" in section
    assert "unattended, run `coga block --task <this-dream-task>" in section


def test_dream_delegates_fresh_context_subagents_in_waves() -> None:
    text = DREAM_PROMPT.read_text(encoding="utf-8")
    norm = " ".join(text.replace("**", "").split())

    assert "Start every shard subagent with a fresh context" in norm
    assert "the subagent inherits none of this conversation" in norm
    assert '(codex: `spawn_agent` with `fork_turns: "none"`' in norm
    assert "no larger than the agent's concurrent-subagent limit (codex: 3)" in norm
    assert "let each wave join" in norm
    assert "before launching the next" in norm
    # A wave's join frees slots; the attempt reconciles once, after all waves.
    assert "manifest rows not launched yet are pending, not missing" in norm
    assert "A subagent has *returned* when its final answer has been delivered" in norm
    assert "once per attempt, after every wave of that attempt has joined" in norm
    # Retro's worker is a fresh-context subagent too, in a writable checkout
    # whose absolute path the delegation message carries.
    assert "Start it with a fresh context and a self-contained delegation" in norm
    assert "`git worktree add` at `<run-dir>/checkout`" in norm
    assert "check write access there by creating and removing a" in norm
    assert "the delegation message names the checkout's absolute path" in norm


def test_retro_isolation_covers_codex_children_without_a_cwd() -> None:
    retro = " ".join(RETRO.read_text(encoding="utf-8").split())

    assert "A Codex child takes no cwd: it starts in the caller's cwd." in retro
    assert "The delegation message therefore names the checkout's absolute path" in retro
    assert "every shell command sets that path as its working directory" in retro
    assert "This fallback only works around a read-only `.git`" in retro
    assert "fetch, push, and PR creation still need network access" in retro
    assert "Dream agent capability preflight" in retro
    assert "Dream uses `<run-dir>/checkout` inside its `mktemp -d` run directory" in retro


def test_sandboxes_topic_owns_the_codex_sandbox_grant() -> None:
    testing = " ".join(
        (CONTEXTS / "sandboxes" / "SKILL.md")
        .read_text(encoding="utf-8")
        .split()
    )
    dream_contract = " ".join(DREAM_PROMPT.read_text(encoding="utf-8").split())

    assert '`.codex/config.toml`: ```toml sandbox_mode = "workspace-write"' in testing
    assert "[sandbox_workspace_write] network_access = true" in testing
    assert 'writable_roots = ["<git common dir>"]' in testing
    assert "git rev-parse --path-format=absolute --git-common-dir" in testing
    assert "Do not substitute `<checkout>/.git`" in testing
    assert "`.git` is a gitfile pointing into the primary checkout" in testing
    assert "gitignored and machine-local" in testing
    assert "only for a trusted project" in testing
    assert "covers every codex session launched in that checkout" in testing
    assert "agent capability preflight" in dream_contract
    assert "fresh context" in dream_contract
    assert "agent sandbox grant recipe in the `coga/sandboxes` topic" in dream_contract
    assert "`## Restricted sandboxes`" in dream_contract


def test_retro_checks_a_done_tickets_scope_reached_the_control_branch() -> None:
    retro = " ".join(RETRO.read_text(encoding="utf-8").split())
    assert "### Done is a status, not a receipt" in retro
    assert "against the current files of the isolated checkout" in retro
    assert "do not extract its claimed fix, and do not cite it as delivered" in retro
    assert "| Unshipped scope |" in retro
    assert "- Unshipped scope: <ticket, missing scope, and target context" in retro
    assert "every unshipped scope is preserved as required above" in retro
    assert "Skip this check for a claim the snapshot marks `owner: coga`." in retro
    assert "never as unshipped scope, a local context edit, or a knowledge PR" in retro
    lifecycle = " ".join(
        (CONTEXTS / "lifecycle" / "SKILL.md")
        .read_text(encoding="utf-8")
        .split()
    )
    assert "Mark abandoned or superseded work `canceled`" in lifecycle
    assert "on the branch workflows it publishes the ticket to the base" in lifecycle


def test_dream_blocks_instead_of_done_when_retro_work_is_stranded() -> None:
    """A preserved Retro checkout ends the run blocked, never `done`."""
    norm = " ".join(DREAM_PROMPT.read_text(encoding="utf-8").split())

    assert "Dream posts each FYI from its own checkout" in norm
    assert "the isolated checkout holds nothing unlanded, by the check the Retro file's **Isolation boundary** defines" in norm
    assert "`### Stranded Retro work`" in norm
    assert "This run then ends blocked, never `done`" in norm
    assert "coga block --task <this-dream-task> --reason \"Retro work stranded on" in norm
    assert "Otherwise, run `coga mark done <this-dream-task>`" in norm


def test_retro_defines_nothing_unlanded_for_the_caller() -> None:
    """Unpushed commits are unlanded; a landed direct delete's deletion is not."""
    retro = " ".join(RETRO.read_text(encoding="utf-8").split())

    assert "`git log <remote>/<base>..HEAD` prints nothing" in retro
    assert "`git diff --name-only <remote>/<base> -- <every listed path>` prints nothing" in retro
    assert "Leave the isolated checkout clean" not in retro


def test_retro_hands_pr_fyis_to_the_caller() -> None:
    """Retro never runs `coga slack` in its isolated checkout."""
    retro = " ".join(RETRO.read_text(encoding="utf-8").split())

    assert "**Hand PR FYIs to the caller.** Do not run `coga slack` here" in retro
    assert "hand each PR's one-line Slack FYI to the caller (step 12)" in retro


def test_dream_phase4_defers_inbound_reference_rule_to_retro() -> None:
    norm = " ".join(DREAM_PROMPT.read_text(encoding="utf-8").split())

    assert "Retro also searches tracked files for durable references" in norm
    assert "leaves in the run's reference-pin PR, not by direct delete" in norm
    assert "The Retro file's **Inbound references** section owns the rule." in norm


def test_dream_treats_a_merged_recorded_branch_as_not_live() -> None:
    """Repos that keep head branches after merge leave every merged ticket
    branch on the remote; Retro must still consume those done tickets."""
    text = DREAM_PROMPT.read_text(encoding="utf-8")
    start = text.index("### Phase 4 — Retro")
    end = text.index("### Phase 5", start)
    section = " ".join(text[start:end].replace("**", "").split())

    assert "recorded `remote:` and `base:`, defaulting each missing field" in section
    assert "git ls-remote --heads <remote> refs/heads/<branch>" in section
    assert "every tip is an ancestor of the freshly fetched `<remote>/<base>`" in section
    assert "`git merge-base --is-ancestor <tip> <base-oid>`" in section
    assert "each distinct OID, even when local and remote tips differ" in section
    assert "An unmerged tip or a failed probe blocks Retro" in section

    scan = " ".join((SCAN / "knowledge-scan.md").read_text(encoding="utf-8").split())
    assert "all local and remote tips are ancestors of the current remote base" in scan
    assert "Unknown probes count as live" in scan

    retro = " ".join(RETRO.read_text(encoding="utf-8").split())
    assert "A recorded branch whose tips are all merged can still exist" in retro
    assert "Leave the recorded branches intact" in retro

    git = " ".join((CONTEXTS / "git" / "SKILL.md").read_text(encoding="utf-8").split())
    assert "Coga does not delete a ticket's branch after its PR merges." in git
    assert "all local and remote tips of its recorded branch are ancestors" in git
