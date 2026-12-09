"""Launch readiness (`coga.readiness`): whether a ticket can run, and the
in-memory preparation launch writes once its preflights pass."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from coga.config import load_config
from coga.create import create_task
from coga.readiness import (
    DescriptionMissing,
    MainAgentUnavailable,
    RequiredExtensionMissing,
    TicketTerminal,
    WorkflowMissing,
    has_description,
    needs_preparation,
    prepare_launch,
    prepared_copy,
    unlaunchable_reason,
)
from coga.tasks import resolve_task
from coga.ticket import Ticket
from coga.workflow import WorkflowError


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    company = tmp_path / "coga"
    _write(
        company / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(company / "coga.local.toml", 'user = "marc"\n')
    _write(
        company / "workflows" / "code.md",
        """
        ---
        name: code
        steps:
          - name: implement
            assignee: agent
          - name: review
            assignee: owner
        ---

        ## implement
        Write the code.

        ## review
        Review the code.
        """,
    )
    monkeypatch.chdir(company)
    return company


def _add_agent(repo: Path, name: str, *, first: bool = False) -> None:
    toml = repo / "coga.toml"
    block = f'[agents.{name}]\ncli = "{name}"\nfile = "AGENTS.md"\n'
    text = toml.read_text(encoding="utf-8")
    text = text.replace("[agents.claude]", block + "[agents.claude]", 1) if first else text + "\n" + block
    toml.write_text(text, encoding="utf-8", newline="\n")


def _require_field(repo: Path, name: str = "docket") -> None:
    toml = repo / "coga.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8")
        + f'\n[ticket.fields.{name}]\ndescription = "x"\nrequired = true\n',
        encoding="utf-8", newline="\n",
    )


def _stub(repo: Path, *, workflow: str | None = None, description: str | None = "Do it.",
          agent: str | None = None):
    cfg = load_config(repo)
    created = create_task(
        cfg=cfg, title="Work", workflow_name=workflow, contexts=[], owner="marc",
        status="active", agent=agent, description=description,
    )
    ref = resolve_task(cfg, created["slug"])
    return cfg, ref, Ticket.read(ref.ticket_path)


def test_stub_without_workflow_is_refused(repo: Path) -> None:
    cfg, ref, ticket = _stub(repo)
    assert unlaunchable_reason(ticket) == "it has no workflow"
    with pytest.raises(WorkflowMissing):
        prepare_launch(cfg, ref, ticket)


def test_stub_without_description_is_refused(repo: Path) -> None:
    cfg, ref, ticket = _stub(repo, workflow="code", description=None)
    assert not has_description(ticket)
    assert unlaunchable_reason(ticket) == "its `## Description` is empty"
    with pytest.raises(DescriptionMissing):
        prepare_launch(cfg, ref, ticket)


def test_prose_under_an_uncomposed_heading_is_not_a_description(repo: Path) -> None:
    """A launched agent never sees `## What broke`, so it does not count."""
    cfg, ref, ticket = _stub(repo, workflow="code", description=None)
    ticket.body = ticket.body.replace(
        "## Description\n", "## What broke\n\nThe build.\n\n## Description\n", 1
    )
    assert not has_description(ticket)
    with pytest.raises(DescriptionMissing):
        prepare_launch(cfg, ref, ticket)


@pytest.mark.parametrize("status", ["done", "canceled"])
def test_terminal_ticket_is_refused(repo: Path, status: str) -> None:
    cfg, ref, ticket = _stub(repo, workflow="code")
    ticket.frontmatter["status"] = status
    ticket.frontmatter.pop("step", None)
    with pytest.raises(TicketTerminal):
        prepare_launch(cfg, ref, ticket)


def test_bare_workflow_is_frozen_seeded_and_given_an_agent(repo: Path) -> None:
    cfg, ref, ticket = _stub(repo)
    ticket.frontmatter["workflow"] = "code"
    assert needs_preparation(ticket)

    assert prepare_launch(cfg, ref, ticket) is True

    assert ticket.status == "active"
    assert isinstance(ticket.workflow, dict) and ticket.workflow["name"] == "code"
    assert ticket.step == "1 (implement)"
    assert ticket.agent == "claude"
    assert not needs_preparation(ticket)


def test_prepared_ticket_reports_no_change(repo: Path) -> None:
    """`coga create --workflow` already froze, seeded and chose an agent."""
    cfg, ref, ticket = _stub(repo, workflow="code")
    before = dict(ticket.frontmatter)
    assert prepare_launch(cfg, ref, ticket) is False
    assert ticket.frontmatter == before


def test_blocked_ticket_keeps_its_status(repo: Path) -> None:
    cfg, ref, ticket = _stub(repo)
    ticket.frontmatter["workflow"] = "code"
    ticket.frontmatter["status"] = "blocked"
    assert prepare_launch(cfg, ref, ticket) is True
    assert ticket.status == "blocked"
    assert ticket.step == "1 (implement)"


def test_unknown_workflow_ref_is_refused(repo: Path) -> None:
    cfg, ref, ticket = _stub(repo)
    ticket.frontmatter["workflow"] = "no-such-workflow"
    with pytest.raises(WorkflowError):
        prepare_launch(cfg, ref, ticket)


def test_unresolvable_step_one_role_is_refused(repo: Path) -> None:
    _write(
        repo / "workflows" / "peer.md",
        """
        ---
        name: peer
        steps:
          - name: implement
            assignee: other-agent
        ---

        ## implement
        Write the code.
        """,
    )
    cfg, ref, ticket = _stub(repo)
    ticket.frontmatter["workflow"] = "peer"
    with pytest.raises(WorkflowError, match="other-agent"):
        prepare_launch(cfg, ref, ticket)


def test_required_field_is_checked_even_when_already_frozen(repo: Path) -> None:
    """`create --workflow` seeds an empty required field and a frozen step, so
    nothing needs preparing — the check still refuses the launch."""
    _require_field(repo)
    cfg, ref, ticket = _stub(repo, workflow="code")
    assert ticket.step and isinstance(ticket.workflow, dict)
    with pytest.raises(RequiredExtensionMissing) as excinfo:
        prepare_launch(cfg, ref, ticket)
    assert excinfo.value.fields == ["docket"]

    ticket.frontmatter["docket"] = "55-12345"
    assert prepare_launch(cfg, ref, ticket) is False


def test_explicit_agent_is_kept_and_default_follows_config(repo: Path) -> None:
    _add_agent(repo, "codex", first=True)
    cfg, ref, ticket = _stub(repo, agent="claude")
    ticket.frontmatter["workflow"] = "code"
    prepare_launch(cfg, ref, ticket)
    assert ticket.agent == "claude"

    cfg, ref, ticket = _stub(repo)
    ticket.frontmatter["workflow"] = "code"
    prepare_launch(cfg, ref, ticket)
    assert ticket.agent == "codex"


def test_unconfigured_agent_is_refused(repo: Path) -> None:
    cfg, ref, ticket = _stub(repo)
    ticket.frontmatter["workflow"] = "code"
    ticket.frontmatter["agent"] = "ghost"
    with pytest.raises(MainAgentUnavailable):
        prepare_launch(cfg, ref, ticket)


def test_prepared_copy_leaves_the_original_untouched(repo: Path) -> None:
    cfg, ref, ticket = _stub(repo)
    ticket.frontmatter["workflow"] = "code"
    before = dict(ticket.frontmatter)
    prepared, changed = prepared_copy(cfg, ref, ticket)
    assert changed and prepared.step == "1 (implement)"
    assert ticket.frontmatter == before
