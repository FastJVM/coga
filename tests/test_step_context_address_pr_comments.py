from __future__ import annotations

from pathlib import Path


def test_address_pr_comments_step_preserves_the_owner_gate() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    text = (
        repo_root
        / "src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/address-pr-comments/SKILL.md"
    ).read_text(encoding="utf-8")

    assert "`branch:`, `remote:`, `base:` and `pr:` under `## Dev`" in text
    assert "stop if Git refuses" in text
    assert "owner about ambiguous or conflicting requests" in " ".join(text.split())
    assert "Leave the final bump and merge to the owner." in text
