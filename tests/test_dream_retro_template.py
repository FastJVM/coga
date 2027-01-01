from __future__ import annotations

from pathlib import Path


TEMPLATES = (
    Path(__file__).resolve().parents[1] / "src" / "coga" / "resources" / "templates" / "coga"
)
DREAM = TEMPLATES / "recurring" / "dream"
RETRO = DREAM / "retro-done-ticket.md"


def test_retro_done_ticket_is_prompt_only_knowledge_extraction_procedure() -> None:
    text = RETRO.read_text(encoding="utf-8")
    norm = " ".join(text.split())

    assert not text.startswith("---")
    assert "skill" not in text.replace("SKILL.md", "").replace("skill: retro/done-ticket", "")
    assert "prompt-only knowledge-extraction gate" in norm
    assert "every eligible done and canceled ticket Dream" in norm
    assert "## Retro Contract" in text
    assert "delete every processed source task" in text
    assert "`pr-required` for knowledge edits and the source-task deletions" in text
    assert "`direct-delete` for\n  unreferenced no-durable-knowledge source tasks" in text
    assert "resolve `<contexts-dir>` once from `[layout] contexts`" in text
    assert "local `<contexts-dir>/**/SKILL.md`" in text
    assert "snapshot-local `<contexts-dir>/**/SKILL.md`" in text
    assert "local `coga/contexts/**/SKILL.md`" not in text
    assert "package\n  `bootstrap/contexts/**/SKILL.md`" in text
    assert "read the workflow definitions under local `coga/workflows/**`" in text
    assert "coga/skills" not in text and "bootstrap/skills" not in text
    assert "from importlib.resources import files" in text
    assert "Load the snapshot and\n  packaged corpus once before ticket-by-ticket extraction" in text
    assert "The caller passes one or more exact done or canceled ticket slugs" in text
    assert "Retro partitions them into coherent PR" in norm
    assert "Do not:" in text
    assert "running in-memory delta" in text
    assert "## Retro" in text
    assert "status: processed" in text
    # Existing blackboards carry this marker line; cleanup matches it exactly.
    assert "skill: retro/done-ticket" in text
    assert "result: knowledge-pr" in text
    assert "delete local or remote git branches" in text
    assert "Repeatable process knowledge" in text
    assert "Inventory procedure contexts once." in text
    assert "Maintain the running delta." in text
    assert "Partition the run into coherent PR batches." in text
    assert "there is no per-run ticket cap" in text
    assert "five source tickets" in text
    assert "touch at most three knowledge files" in text
    assert "need \"and\" in the PR title" in text
    assert "Update an existing procedure context, or create a focused one if none fits." in text
    assert "Record the Retro markers for knowledge-bearing tickets." in text
    assert "The title should carry the new finding." in text
    assert "`New context: <finding>` or `New procedure: <finding>`" in text
    assert "Tickets: deleted `<task-dir>`, ..." in text
    assert "Markers: PR history for each deleted ticket records its `## Retro`" in text
    assert "`<PR title>. PR: <url>`" in text


def test_retro_repoints_inbound_references_before_deleting() -> None:
    text = RETRO.read_text(encoding="utf-8")
    norm = " ".join(text.split())

    # A durable link to a deleted ticket must not land on the control branch.
    assert "### Inbound references" in text
    assert "git grep -n -F -e '<tasks-root>/<slug>'" in text
    assert "':!<tasks-root>' ':!<coga-os>/log'" in text
    assert "-e '<task-leaf>'" in text
    assert "../<task-leaf>/ticket.md" in text
    assert "resolve relative targets from the referring file" in norm
    assert "Honor the repository's search restrictions" in norm
    assert "Existing commit permalinks already preserve the source" in norm
    assert "commit permalink of the fresh base tip" in norm
    assert "Never add a new live-tree link to a source task you are deleting" in norm
    assert "land a deletion that leaves a live-tree reference to the deleted task" in norm

    # Knowledge-bearing sources repoint in their knowledge PR; referenced
    # no-knowledge sources leave in one reference-pin PR, not by direct delete.
    assert (
        "Files changed only to repair a reference do not count toward the per-PR "
        "knowledge-file limit"
    ) in norm
    assert "it does not take the direct delete" in norm
    assert "one reference-pin PR" in norm
    assert "`codex/retro-pin-references-<run-id>`" in text
    assert "pr <theme | pin-references>" in text
    assert "- Repointed references:" in text
    assert "Re-run the inbound-reference search against each branch" in norm


def test_retro_reference_pin_route_has_no_markers_or_shared_run_branch() -> None:
    norm = " ".join(RETRO.read_text(encoding="utf-8").split())

    assert "Never reuse another run's branch" in norm
    assert "its Source omits the Markers bullet (there are no markers)" in norm
    assert "direct-deleted tickets, any reference-pin PR and every follow-up file" in norm
    assert "through the reference-pin PR when referenced" in norm


def test_retro_removes_provenance_references_and_pins_needed_ones() -> None:
    text = RETRO.read_text(encoding="utf-8")
    norm = " ".join(text.split())
    knowledge = " ".join(
        (TEMPLATES / "bootstrap" / "contexts" / "coga" / "knowledge" / "SKILL.md")
        .read_text(encoding="utf-8")
        .split()
    )
    dream = " ".join((DREAM / "ticket.md").read_text(encoding="utf-8").split())

    assert "first ask whether the reader needs the ticket" in norm
    assert "**Remove** a reference that only says where a fact or file came from" in norm
    assert "**Pin** a reference only when the text relies on something that exists only" in norm
    assert "- Removed references:" in text
    assert "a PR removes each one that only gives provenance and pins" in dream
    assert "removes durable live-tree references that only give provenance and pins" in knowledge


def test_retro_keeps_ticket_history_out_of_contexts() -> None:
    norm = " ".join(RETRO.read_text(encoding="utf-8").split())

    assert "### Current facts, not ticket history" in norm
    assert "its outcome, its counts, its dates, and its name" in norm
    assert "Temporary status" in norm and "It never goes in a context" in norm
    # Evidence for unfixed bugs must still survive the source's deletion.
    assert "An unfixed defect is not temporary status" in norm
    assert "Retro preserves the evidence" in norm


def test_corrections_to_open_tickets_reach_the_ticket() -> None:
    scan = " ".join((DREAM / "scan" / "knowledge-scan.md").read_text(encoding="utf-8").split())
    retro = " ".join(RETRO.read_text(encoding="utf-8").split())
    dream = " ".join((DREAM / "ticket.md").read_text(encoding="utf-8").split())
    phase2 = dream[dream.index("### Phase 2 — knowledge scan") : dream.index("### Phase 3")]
    phase6 = dream[dream.index("### Phase 6 — disposition") :]

    assert "uses `gap`, even for a single occurrence with no wider lesson" in scan
    assert "`corrects: <open-slug>`" in scan
    assert "each `gap` finding's `owner:` and `corrects:` lines" in phase2
    assert "### Corrections to open tickets" in retro
    assert "Check the named plan in the isolated base checkout" in retro
    assert "`corrects: <open-slug>` line" in retro
    assert "Do not edit the open ticket in the isolated checkout" in retro
    assert "with `target:` and any `corrects:` line from the file" in dream
    assert "edit the wrong statement in its body" in phase6
    assert "no live checkout by Phase 4's test" in phase6
    assert "Otherwise file or reuse a `brief-for-human` ticket" in phase6
    assert phase6.index("**Corrections to open tickets.**") < phase6.index("- `extract` —")


def test_retro_has_no_untracked_period_route() -> None:
    """Recurring runs are deleted at completion and never reach Retro, so the
    untracked-period handoff route and its receipts are gone."""
    text = RETRO.read_text(encoding="utf-8")
    norm = " ".join(text.replace("**", "").split())

    assert "Untracked period tickets" not in text
    assert "untracked slug" not in norm
    assert "handoff <slug>" not in norm
    assert "complete — <N> PRs, <M> direct deletes, <K> tickets" in norm
    assert "For each source task on the base that contributed new durable knowledge, append or update" in norm
    assert "a selected source task does not exist in the isolated base, a single coherent theme" in norm


def test_canceled_tickets_retire_through_dream_retro_and_retire_md() -> None:
    """Dream's Retro reviews canceled tickets by `retire.md`'s rules; the manual
    `coga retire` still launches the `retire.md` review, never Retro.
    """
    templates = TEMPLATES / "bootstrap"
    retire_py = (templates / "retire" / "ticket.py").read_text(encoding="utf-8")
    dream = " ".join((DREAM / "ticket.md").read_text(encoding="utf-8").split())
    retro = " ".join(RETRO.read_text(encoding="utf-8").replace("**", "").split())
    extension_model = (
        templates / "contexts" / "coga" / "extension-model" / "SKILL.md"
    ).read_text(encoding="utf-8")
    retire_md = (templates.parents[2] / "retire.md").read_text(encoding="utf-8")

    # Manual path: unchanged.
    assert "retro/done-ticket" not in retire_md
    assert "from `retire.md` and launches it unless `--no-launch` is set" in " ".join(
        retire_py.split()
    )
    assert "deciding what to carry forward needs agent judgment" in " ".join(
        extension_model.split()
    )

    # Retro: accepts canceled tickets and applies the retire.md review rules.
    assert "Retro accepts only done tickets" not in retro
    assert "nor `status: canceled`" in retro
    assert "Read the cancellation reason in the ticket's `events.log`" in retro
    assert (
        "Abandoned design — the approach the ticket set out to build. It is not durable knowledge"
        in retro
    )
    assert "Rejected approach and why" in retro
    assert "Owner decision not to act" in retro
    assert "When the reason is `Superseded by <new>`, the successor owns it" in retro
    assert "Skip Done is a status, not a receipt for a canceled ticket" in retro
    assert "follow-up <slug> — follow-ups/<slug>-<n>.md" in retro
    assert "every piece of a canceled source's remaining work" in retro
    assert "has its `follow-up` receipt" in retro

    # Dream: copies follow-ups into findings before cleanup; Phase 6 files them.
    assert "copy each one into this task's `## Findings` as a `gap` finding" in dream
    assert "every `follow-up` receipt is copied into `## Findings`" in dream
    assert (
        "A `gap` with `follow-up-of: <source-slug>` and no `corrects:` is a canceled "
        "ticket's remaining work"
        in dream
    )
    assert "Phase 4 also leaves canceled tickets for retirement" not in dream
    assert "an open PR touches any file under the resolved task directory" in retro


def test_dream_preserves_follow_ups_before_publishing_deletion() -> None:
    retro = " ".join(RETRO.read_text(encoding="utf-8").split())
    dream = " ".join((DREAM / "ticket.md").read_text(encoding="utf-8").split())
    phase4 = dream[dream.index("### Phase 4 — Retro") : dream.index("### Phase 5")]
    phase6 = dream[dream.index("### Phase 6 — disposition") :]

    # A knowledge or reference-pin PR can merge before Phase 6 files anything.
    assert "For both PR types, include a `Follow-ups` section" in retro
    assert "full title, target and description under its source slug" in retro
    assert "its body includes every follow-up in full" in phase4

    # Without a PR, only Dream can publish the source deletion with the tickets.
    assert "Never direct-delete a source with follow-ups" in retro
    assert "record `pending-delete <slug>` and leave the source intact" in retro
    assert "Copy that receipt alongside its findings" in phase4
    assert "every other Phase 4 follow-up by class" in phase6
    pending = phase6[phase6.index("May change — pending deletions") :]
    assert "Each `corrects:` follow-up needs a disposition" in pending
    assert "The open ticket with the wrong plan alone never suffices" in pending
    assert pending.index("existing or newly created open ticket") < pending.index("coga delete")
    assert "Recheck Phase 4's eligibility gates" in pending
    assert "If any check fails, leave the source in place" in pending
    assert "commit the deletion and retired log together with any new tickets" in pending
    assert "Never delete a PR source here" in pending
