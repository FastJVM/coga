from __future__ import annotations

from pathlib import Path

BOOTSTRAP = (
    Path(__file__).resolve().parents[1] / "src/coga/resources/templates/coga/bootstrap"
)


def test_implement_step_uses_the_entered_branch_and_keeps_ticket_state_off_it() -> None:
    text = " ".join(
        (BOOTSTRAP / "contexts/coga/steps/code/implement/SKILL.md").read_text(encoding="utf-8").split()
    )

    assert "recorded Git fields" in text
    assert "The workflow's `enter` script has switched to the recorded branch" in text
    assert "rather than opening a branch by hand" in text
    assert "without `coga/tasks/**`, `coga/log/**` or `coga/log.md`" in text
    assert "`git/ticket-enter/run.py rebase`" in text
    assert "git/open-branch" not in text
