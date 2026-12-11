from __future__ import annotations

from pathlib import Path


def test_design_step_requires_symbol_citations() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    text = (
        repo_root
        / "src/coga/resources/templates/coga/bootstrap/contexts/coga/steps/code/design/SKILL.md"
    ).read_text(encoding="utf-8")

    assert "**Cite symbols, not line numbers.**" in text
    assert "never a bare" in text
    assert "navigational aid that is\n     expected to drift" in text
    assert "state the *relationship* that makes the fact" in text
    assert "Every source citation in the spec names a file and a symbol." in text
