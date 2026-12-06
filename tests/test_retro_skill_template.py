from __future__ import annotations

from pathlib import Path


RETRO_SKILL = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "coga"
    / "resources"
    / "templates"
    / "coga"
    / "bootstrap"
    / "skills"
    / "retro"
    / "done-ticket"
    / "SKILL.md"
)


def test_retro_done_ticket_is_prompt_only_knowledge_extraction_skill() -> None:
    text = RETRO_SKILL.read_text(encoding="utf-8")
    norm = " ".join(text.split())

    assert "name: retro/done-ticket" in text
    assert "prompt-only Codex skill" in text
    assert "knowledge-extraction gate for" in text
    assert "every eligible done ticket Dream passes in a" in text
    assert "## Known Skill Contract" in text
    assert "delete every processed source task" in text
    assert "`pr-required` for knowledge edits and the source-task deletions" in text
    assert "`direct-delete` for\n  unreferenced no-durable-knowledge source tasks" in text
    assert "resolve `<contexts-dir>` once from `[layout] contexts`" in text
    assert "local `<contexts-dir>/**/SKILL.md`" in text
    assert "snapshot-local `<contexts-dir>/**/SKILL.md`" in text
    assert "local `coga/contexts/**/SKILL.md`" not in text
    assert "package\n  `bootstrap/contexts/**/SKILL.md`" in text
    assert "read every skill file under local `coga/skills/**/SKILL.md`" in text
    assert "package\n  `bootstrap/skills/**/SKILL.md`" in text
    assert "from importlib.resources import files" in text
    assert "Load the snapshot and\n  packaged corpus once before ticket-by-ticket extraction" in text
    assert "This skill is invoked with one or more parameters: exact done ticket slugs" in text
    assert "the skill partitions them into coherent PR" in norm
    assert "Do not:" in text
    assert "running in-memory delta" in text
    assert "## Retro" in text
    assert "status: processed" in text
    assert "result: knowledge-pr" in text
    assert "delete local or remote git branches" in text
    assert "Repeatable process knowledge" in text
    assert "Inventory skills once." in text
    assert "Maintain the running delta." in text
    assert "Partition the run into coherent PR batches." in text
    assert "there is no per-run ticket cap" in text
    assert "five source tickets" in text
    assert "touch at most three knowledge files" in text
    assert "need \"and\" in the PR title" in text
    assert "Update an existing skill, or create a focused skill if none fits." in text
    assert "Record the Retro markers for knowledge-bearing tickets." in text
    assert "The title should carry the new finding." in text
    assert "`New context: <finding>` or `New skill: <finding>`" in text
    assert "Tickets: deleted `<task-dir>`, ..." in text
    assert "Markers: PR history for each deleted ticket records its `## Retro`" in text
    assert "`<PR title>. PR: <url>`" in text


def test_retro_repoints_inbound_references_before_deleting() -> None:
    text = RETRO_SKILL.read_text(encoding="utf-8")
    norm = " ".join(text.split())

    # A durable link to a deleted ticket must not land on the control branch.
    assert "### Inbound references" in text
    assert "git grep -n -F -e '<tasks-root>/<slug>'" in text
    assert "':!<tasks-root>' ':!<coga-os>/log.md'" in text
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
    assert "Repointed files do not count toward the per-PR knowledge-file limit" in norm
    assert "it does not take the direct delete" in norm
    assert "one reference-pin PR" in norm
    assert "`codex/retro-pin-references-<run-id>`" in text
    assert "pr <theme | pin-references>" in text
    assert "- Repointed references:" in text
    assert "Re-run the inbound-reference search against each branch" in norm


def test_retro_reference_pin_route_has_no_markers_or_shared_run_branch() -> None:
    norm = " ".join(RETRO_SKILL.read_text(encoding="utf-8").split())

    assert "Never reuse another run's branch" in norm
    assert "its Source omits the Markers bullet (there are no markers)" in norm
    assert "direct-deleted tickets and any reference-pin PR" in norm
    assert "through the reference-pin PR when referenced" in norm


def test_retro_hands_untracked_period_tickets_back_to_the_caller() -> None:
    """A never-committed period ticket is absent from the isolated base, so
    Retro classifies it from the snapshot and hands deletion back to Dream."""
    text = RETRO_SKILL.read_text(encoding="utf-8")
    norm = " ".join(text.replace("**", "").split())

    assert "### Untracked period tickets" in text
    assert "`untracked: <slug> [<slug> ...]`" in norm
    assert "Never run `coga delete` on an untracked slug" in norm
    assert "Do not add a `## Retro` marker or a source deletion" in norm
    assert "handoff <slug>" in norm
    assert "<H> handoffs" in norm
    assert "a knowledge PR receipt does not replace the required `handoff`" in norm
    assert "For a `read <slug> — extract`, first push and open its knowledge PR and append the matching `pr` receipt" in norm
    assert "the caller did not list it as untracked" in norm
    assert "Only the caller assigns this route." in norm
    assert "For each source task on the base that contributed new durable knowledge, append or update" in norm
    assert "Apply this step only to sources on the base. Untracked slugs go to step 12." in norm
    assert "Append the untracked handoff receipts in the order defined under Untracked period tickets, then append `complete`" in norm


def test_no_surface_promises_retro_for_a_canceled_retire() -> None:
    """`coga retire` reviews a canceled ticket through `retire.md`, never Retro.

    The command, Retro, Dream, and the extension guide describe that route.
    """
    templates = RETRO_SKILL.parents[3]
    retire_py = (templates / "retire" / "ticket.py").read_text(encoding="utf-8")
    scan = (
        templates / "skills" / "bootstrap" / "dream" / "scan" / "knowledge-scan" / "SKILL.md"
    ).read_text(encoding="utf-8")
    dream = (templates.parent / "recurring" / "dream" / "ticket.md").read_text(encoding="utf-8")
    retro = RETRO_SKILL.read_text(encoding="utf-8")
    extension_model = (
        templates / "contexts" / "coga" / "extension-model" / "SKILL.md"
    ).read_text(encoding="utf-8")
    retire_md = (templates.parents[2] / "retire.md").read_text(encoding="utf-8")

    norm = {
        name: " ".join(text.split())
        for name, text in {
            "retire.py": retire_py,
            "scan": scan,
            "dream": dream,
            "retro": retro,
            "extension-model": extension_model,
        }.items()
    }
    for name, text in norm.items():
        assert "runs Retro on" not in text, name
        assert "runs Retro over" not in text, name
        assert "retro a canceled" not in text, name
        assert "the retro is multi-step" not in text, name
    assert "retro/done-ticket" not in retire_md
    assert "Retro accepts only done tickets from Dream" in norm["retro"]
    assert "from `retire.md` and launches it unless `--no-launch` is set" in norm["retire.py"]
    assert "`coga retire <slug>` launches a review task" in norm["scan"]
    assert "lists the finding under retirement debt rather than opening a PR" in norm["scan"]
    assert "launches a review task from `retire.md`" in norm["dream"]
    assert "deciding what to carry forward needs agent judgment" in norm["extension-model"]
