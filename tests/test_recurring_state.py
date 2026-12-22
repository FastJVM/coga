"""Recurring definition catalog, selection, and repo state carriers.

Covers `coga.recurring_state` (carrier shape, classification, first-use
initialization) and the effective catalog in `coga.recurring`
(`iter_template_sources`/`resolve_template_source`, `jobs.toml` selection)
through the real scan/create/list/validate seams.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from subprocess import CalledProcessError
from textwrap import dedent

import pytest

from conftest import init_git_repo, seed_recent_activity, shared_log_text
from coga.config import load_config
from coga.paths import LocalOverrideError, packaged_template_path
from coga.recurring import (
    RecurringError,
    create_named,
    iter_template_sources,
    list_templates,
    resolve_template_source,
    scan_due,
)
from coga.blackboard import set_section_fields
from coga.recurring_runner import run_recurring_scan
from coga.recurring_state import (
    CARRIER,
    INCOMPLETE,
    STATE_ONLY,
    RecurringStateError,
    ensure_parent_state,
    inspect_parent_dir,
    parent_state_path,
    render_carrier,
)
from coga.taskfile import read_blackboard, replace_blackboard
from coga.tasks import TaskNotFoundError, resolve_bootstrap
from coga.validate import _check_recurring_templates


NOW = datetime(2026, 4, 22, 10, 0, 0)
BUNDLED = (
    "address-pr-comments", "autofix", "blackboard-size", "blocker-checks", "blocker-reminders",
    "dream", "merge-prs", "resolve-conflicts",
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


LOCAL_JOB = """
---
schedule: "0 9 * * 1"
title: "Local job"
---

## Description

Do the local thing.

<!-- coga:blackboard -->

cursor: 1
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    company = tmp_path / "coga"
    _write(company / "coga.toml", 'version = 1\n[agents.claude]\ncli = "claude"\nfile = "CLAUDE.md"\n')
    _write(company / "coga.local.toml", 'user = "marc"\n')
    return company


def _jobs(repo: Path, body: str) -> None:
    _write(repo / "recurring" / "jobs.toml", body)


def _sources(repo: Path) -> dict:
    return {s.name: s for s in iter_template_sources(load_config(repo))}


def test_without_selection_only_local_definitions_run(repo: Path) -> None:
    """Pre-upgrade repos keep local-only activation; bundled jobs stay off."""
    _write(repo / "recurring" / "local-job" / "ticket.md", LOCAL_JOB)
    sources = _sources(repo)
    assert sources["local-job"].enabled and sources["local-job"].origin == "local"
    for name in BUNDLED:
        assert sources[name].selection == "unselected"
        assert sources[name].origin == "package"
        assert not sources[name].enabled
    scan = scan_due(load_config(repo), now=NOW)
    assert [t.template for t in scan.tasks] == ["local-job"]
    assert scan.errors == []
    # A read-only scan of bundled jobs creates no state.
    assert sorted(p.name for p in (repo / "recurring").iterdir()) == ["local-job"]
    # Status views list the configured job; `recurring list` offers the rest.
    assert [s.name for s in list_templates(load_config(repo), NOW)] == ["local-job"]
    offered = list_templates(load_config(repo), NOW, include_available=True)
    assert {s.name for s in offered} == {"local-job", *BUNDLED}


def test_selected_bundled_job_creates_a_carrier_once_from_the_seed(repo: Path) -> None:
    _jobs(repo, "[jobs]\ndream = true\n")
    cfg = load_config(repo)
    source = resolve_template_source(cfg, "dream")
    assert source.enabled and source.origin == "package"
    assert source.definition_dir == packaged_template_path("recurring", "dream")
    parent = repo / "recurring" / "dream" / "ticket.md"
    assert not parent.exists()

    outcome = create_named(cfg, "dream")
    assert outcome.created
    seed = read_blackboard(packaged_template_path("recurring", "dream", "ticket.md"))
    # The carrier is seeded once, then the sweep records the serviced period
    # in its own `## Recurring` section.
    assert parent.read_text(encoding="utf-8") == render_carrier(
        set_section_fields(
            seed, "Recurring", frozenset({"serviced_period"}),
            serviced_period=outcome.period_key,
        )
    )
    assert inspect_parent_dir(parent.parent).kind == CARRIER
    # The period froze the packaged body; the carrier holds no instructions.
    assert "Coga's generic ticket cleanup pass" not in parent.read_text(encoding="utf-8")

    # Existing state, even an intentionally empty region, is never reseeded.
    replace_blackboard(parent, "\n")
    assert ensure_parent_state(
        cfg, "dream", seed_ticket=packaged_template_path("recurring", "dream", "ticket.md")
    ) == parent
    assert read_blackboard(parent) == "\n"
    # Still package-backed: a carrier never shadows the definition.
    assert resolve_template_source(load_config(repo), "dream").origin == "package"


@pytest.mark.parametrize("width", [80, 120])
def test_listing_keeps_names_and_schedules_visible_with_disabled_reasons(
    repo: Path, width: int,
) -> None:
    from io import StringIO
    from rich.console import Console
    from report_helpers import report_module
    _print_templates_table = report_module("recurring-list")._print_templates_table

    _jobs(repo, "[jobs]\nbranch-sweep = true\nblackboard-size = true\ndream = false\nblocker-reminders = true\n")
    _write(repo / "recurring/_blocker-reminders/ticket.md", render_carrier("\ncursor: 1\n"))
    output = StringIO()
    _print_templates_table(
        Console(file=output, width=width, color_system=None),
        list_templates(load_config(repo), NOW, include_available=True), NOW,
    )
    text = output.getvalue()
    table = text.split("Recurring templates", 1)[1].split("dream:", 1)[0]
    for name in ("branch-sweep", "dream", "blocker-reminders"):
        assert name in table
    assert "0 8 * * 1" in table
    assert "disabled" in table and "parked" in table
    assert "…" not in table
    # The note names an absolute tmp path, which Rich may wrap mid-word.
    flat = text.replace("\n", "")
    assert "jobs.toml" in flat and "_blocker-reminders" in flat


def test_sweep_warns_about_package_branch_before_missing_job(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    install = init_git_repo(tmp_path)
    install.git("remote", "set-head", "origin", "main")
    install.checkout_branch("remove-job")
    package = install.root / "resources" / "recurring"
    package.mkdir(parents=True)
    monkeypatch.setattr("coga.recurring.packaged_recurring_dir", lambda: package)
    _jobs(repo, "[jobs]\nphone-home = true\n")
    _write(repo / "recurring/phone-home/ticket.md", render_carrier("\nsaved report\n"))
    cfg = load_config(repo)

    assert run_recurring_scan(cfg) == 2
    warning, failure = shared_log_text(repo).splitlines()
    assert "[recurring/_sweep]" in warning
    assert "unstable coga package" in warning and str(package) in warning
    assert "source checkout on remove-job" in warning and "expected main" in warning
    assert "[recurring/phone-home]" in failure and "failed" in failure
    assert "source checkout on remove-job" in capsys.readouterr().err
    diagnostic = resolve_template_source(cfg, "phone-home").error
    assert diagnostic and str(package / "phone-home") in diagnostic
    assert "source checkout on remove-job" in diagnostic


def test_sweep_warns_only_for_unstable_source(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    install = init_git_repo(tmp_path)
    install.git("remote", "set-head", "origin", "main")
    seed_recent_activity(repo)
    monkeypatch.setattr("coga.recurring.packaged_recurring_dir", lambda: install.root)
    cfg = load_config(repo)
    assert run_recurring_scan(cfg) == 0
    assert not shared_log_text(repo)
    _write(install.root / "untracked", "change")
    assert run_recurring_scan(cfg) == 0
    assert "dirty working tree" in shared_log_text(repo)


@pytest.mark.parametrize("operation", ["merge", "rebase"])
def test_sweep_identifies_interrupted_package_operation(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str,
) -> None:
    install = init_git_repo(tmp_path)
    install.checkout_branch("feature")
    for branch in ("feature", "main"):
        install.git("checkout", branch)
        _write(install.root / "conflict", branch)
        install.git("add", "conflict")
        install.git("commit", "-m", branch)
    with pytest.raises(CalledProcessError):
        install.git(operation, "feature")
    seed_recent_activity(repo)
    monkeypatch.setattr("coga.recurring.packaged_recurring_dir", lambda: install.root)
    assert run_recurring_scan(load_config(repo)) == 0
    assert f"{operation} in progress" in shared_log_text(repo)


def test_removed_job_reports_stale_schedule_and_alias(repo: Path) -> None:
    with (repo / "coga.toml").open("a", encoding="utf-8") as stream:
        stream.write('[aliases]\nweekly = "recurring --agent claude launch skill-update"\n')
    cfg = load_config(repo)
    issues = _check_recurring_templates(cfg)
    stale_alias = next(issue for issue in issues if issue.kind == "broken-recurring-alias")
    assert all(term in stale_alias.message for term in ("coga.toml", "weekly", "skill-update"))

    _jobs(repo, "[jobs]\nskill-update = true\n")
    _write(repo / "recurring/skill-update/ticket.md", render_carrier("\nsaved report\n"))
    [(name, diagnostic)] = scan_due(cfg, now=NOW).errors
    assert name == "skill-update"
    assert "jobs.toml" in diagnostic and "remove the stale entry" in diagnostic
    assert str(packaged_template_path("recurring", "skill-update")) in diagnostic
    assert "running coga install" in diagnostic
    assert any(issue.message == diagnostic for issue in _check_recurring_templates(cfg))

    _jobs(repo, "[jobs]\nskill-update = false\n")
    assert any(issue.kind == "stale-recurring-selection" for issue in _check_recurring_templates(cfg))

    # A repo-owned definition with the old name still resolves.
    _jobs(repo, "[jobs]\nskill-update = true\n")
    _write(repo / "recurring/skill-update/ticket.md", LOCAL_JOB)
    assert not _check_recurring_templates(cfg)


def test_invalid_selection_preserves_alias_definition_diagnostics(repo: Path) -> None:
    with (repo / "coga.toml").open("a", encoding="utf-8") as stream:
        stream.write(
            '[aliases]\nnightly = "recurring launch dream"\nweekly = "recurring launch missing"\n'
        )
    _jobs(repo, '[jobs]\ndream = "true"\n')
    issues = _check_recurring_templates(load_config(repo))
    assert any(
        issue.kind == "bad-recurring-template" and "must be true or false" in issue.message
        for issue in issues
    )
    [broken] = [issue for issue in issues if issue.kind == "broken-recurring-alias"]
    assert "'weekly'" in broken.message and "recurring/missing" in broken.message


def test_local_override_wins_and_owns_its_state(repo: Path) -> None:
    _jobs(repo, "[jobs]\ndream = true\n")
    _write(repo / "recurring" / "dream" / "ticket.md", LOCAL_JOB)
    source = resolve_template_source(load_config(repo), "dream")
    assert source.enabled and source.origin == "local"
    template = source.load(now=NOW)
    assert template.state_path == template.ticket_path == repo / "recurring/dream/ticket.md"


def test_false_disables_local_and_bundled_even_when_forced(repo: Path) -> None:
    _write(repo / "recurring" / "local-job" / "ticket.md", LOCAL_JOB)
    _jobs(repo, "[jobs]\nlocal-job = false\ndream = false\n")
    cfg = load_config(repo)
    for name in ("local-job", "dream"):
        assert resolve_template_source(cfg, name).selection == "disabled"
        with pytest.raises(RecurringError, match=r"jobs\.toml"):
            create_named(cfg, name)
    assert scan_due(cfg, now=NOW, force=True).tasks == []


def test_a_newly_bundled_job_needs_explicit_selection(repo: Path) -> None:
    _jobs(repo, "[jobs]\ndream = true\n")
    cfg = load_config(repo)
    with pytest.raises(RecurringError, match="not selected"):
        create_named(cfg, "blackboard-size")


def test_parked_jobs_stay_parked_and_keep_their_state(repo: Path) -> None:
    _jobs(repo, "[jobs]\ndream = true\n")
    parked = repo / "recurring" / "_dream" / "ticket.md"
    _write(parked, render_carrier("\nsaved: yes\n"))
    cfg = load_config(repo)
    source = resolve_template_source(cfg, "dream")
    assert source.selection == "parked" and source.origin == "package"
    with pytest.raises(RecurringError, match="parked"):
        create_named(cfg, "dream")
    assert scan_due(cfg, now=NOW, force=True).tasks == []
    assert parent_state_path(cfg, "dream") == parked
    listed = {s.name: s for s in list_templates(cfg, NOW, include_available=True)}
    assert listed["dream"].selection == "parked"
    assert str(parked.parent) in listed["dream"].reason


def test_ambiguous_active_and_parked_configurations_are_errors(repo: Path) -> None:
    _write(repo / "recurring" / "dream" / "ticket.md", LOCAL_JOB)
    _write(repo / "recurring" / "_dream" / "ticket.md", LOCAL_JOB)
    _write(repo / "recurring" / "blackboard-size" / "ticket.md", render_carrier("\n"))
    _write(repo / "recurring" / "_blackboard-size" / "ticket.md", render_carrier("\n"))
    sources = _sources(repo)
    assert "parked" in sources["dream"].error
    assert "reconcile their cursors" in sources["blackboard-size"].error
    with pytest.raises(RecurringStateError):
        parent_state_path(load_config(repo), "blackboard-size")


def test_carrier_shape_and_incomplete_forks_fail_visibly(repo: Path) -> None:
    _jobs(repo, "[jobs]\nblackboard-size = true\nbranch-sweep = true\ndream = true\n")
    # A script beside a carrier is an incomplete fork, never inherited.
    _write(repo / "recurring" / "blackboard-size" / "ticket.md", render_carrier("\nperiod_state: {}\n"))
    _write(repo / "recurring" / "blackboard-size" / "ticket.py", "raise SystemExit(0)\n")
    # A marked file carrying definition fields is malformed.
    _write(
        repo / "recurring" / "branch-sweep" / "ticket.md",
        '---\nschedule: "0 7 * * *"\n---\n<!-- coga:recurring-state -->\n\n<!-- coga:blackboard -->\n',
    )
    # Recognized runtime state beside a carrier is fine.
    _write(repo / "recurring" / "dream" / "ticket.md", render_carrier("\n"))
    _write(repo / "recurring" / "dream" / "retires.md", "# Retire follow-ups\n")
    sources = _sources(repo)
    assert "incomplete fork" in sources["blackboard-size"].error
    assert "state-only carrier" in sources["branch-sweep"].error
    assert sources["dream"].enabled and sources["dream"].origin == "package"
    issues = [i for i in _check_recurring_templates(load_config(repo)) if i.kind == "bad-recurring-template"]
    assert {i.task for i in issues} == {"recurring/blackboard-size", "recurring/branch-sweep"}
    with pytest.raises(RecurringError, match="incomplete fork"):
        create_named(load_config(repo), "blackboard-size")


def test_unmarked_ticket_without_schedule_is_not_a_quiet_fallback(repo: Path) -> None:
    _jobs(repo, "[jobs]\ndream = true\n")
    _write(repo / "recurring" / "dream" / "ticket.md", "---\n{}\n---\n\n<!-- coga:blackboard -->\n")
    source = resolve_template_source(load_config(repo), "dream")
    assert source.origin == "local"
    with pytest.raises(RecurringError, match="schedule"):
        create_named(load_config(repo), "dream")


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("[jobs\n", "not valid TOML"),
        ("[jobs]\ndream = 1\n", "true or false"),
        ("[jobs]\n_dream = true\n", "not a recurring job name"),
        ("schedule = 1\n[jobs]\n", "unknown top-level keys"),
        ("[jobs]\nmissing = true\n", "neither a local"),
    ],
)
def test_selection_errors_are_visible(repo: Path, body: str, message: str) -> None:
    _jobs(repo, body)
    errors = [s.error for s in iter_template_sources(load_config(repo)) if s.error]
    assert errors and all(message in e for e in errors), errors
    scan = scan_due(load_config(repo), now=NOW)
    assert scan.tasks == [] and scan.errors


def test_dangling_selection_never_restores_local_only_activation(repo: Path) -> None:
    _write(repo / "recurring/local-job/ticket.md", LOCAL_JOB)
    selection = repo / "recurring/jobs.toml"
    selection.symlink_to(repo / "missing-selection.toml")
    cfg = load_config(repo)
    sources = iter_template_sources(cfg)
    assert all(s.error and "symlink target is missing" in s.error for s in sources)
    scan = scan_due(cfg, now=NOW, force=True)
    assert scan.tasks == [] and scan.errors
    with pytest.raises(RecurringError, match="symlink target is missing"):
        create_named(cfg, "local-job", now=NOW)
    assert not (repo / "tasks/recurring/local-job").exists()


def test_cache_only_directory_does_not_shadow_the_package(repo: Path) -> None:
    _jobs(repo, "[jobs]\nblackboard-size = true\n")
    cache = repo / "recurring" / "blackboard-size" / "__pycache__"
    cache.mkdir(parents=True)
    (cache / "ticket.cpython-312.pyc").write_bytes(b"")
    source = resolve_template_source(load_config(repo), "blackboard-size")
    assert source.enabled and source.origin == "package"


def test_unreadable_override_does_not_hide_healthy_jobs(repo, monkeypatch):
    _jobs(repo, "[jobs]\ndream = true\nblackboard-size = true\n")
    bad = repo / "recurring/dream"
    bad.mkdir()
    original = Path.iterdir
    def denied(path):
        if path == bad:
            raise PermissionError("unreadable parent")
        return original(path)
    monkeypatch.setattr(Path, "iterdir", denied)
    sources = _sources(repo)
    assert "unreadable parent" in sources["dream"].error
    assert sources["blackboard-size"].enabled


def test_invalid_local_bootstrap_override_never_selects_stock(repo: Path) -> None:
    cfg = load_config(repo)
    (repo / "bootstrap" / "retire").mkdir(parents=True)
    (repo / "bootstrap" / "retire" / "ticket.md").symlink_to(repo / "missing.md")
    with pytest.raises(TaskNotFoundError, match="link to no regular file"):
        resolve_bootstrap(cfg, "bootstrap/retire")


@pytest.mark.parametrize("feature", [False, True])
def test_first_package_period_creates_carrier_and_serviced_period_locally(git_repo, feature):
    _jobs(git_repo.coga_os, "[jobs]\nblackboard-size = true\n")
    git_repo.git("add", "coga/recurring/jobs.toml")
    git_repo.git("commit", "-m", "select packaged blackboard-size")
    git_repo.git("push", "origin", "main")
    if feature:
        git_repo.checkout_branch("feature/test")
    cfg = load_config(git_repo.coga_os)
    outcome = create_named(cfg, "blackboard-size", now=NOW)
    parent_rel = "coga/recurring/blackboard-size/ticket.md"
    assert not git_repo.origin_tracks(parent_rel)
    assert (git_repo.root / parent_rel).is_file()
    assert (outcome.ref.task_dir / "ticket.py").is_file()
    parent_text = (git_repo.root / parent_rel).read_text()
    assert f"## Recurring\n\nserviced_period: {outcome.period_key}\n" in parent_text
    assert (outcome.ref.task_dir / "ticket.py").read_bytes() == packaged_template_path(
        "recurring", "blackboard-size", "ticket.py").read_bytes()
