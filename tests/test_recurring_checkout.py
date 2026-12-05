"""`coga.recurring_checkout` repo identity and `coga recurring --all` dedupe."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

import coga.recurring_runner as runner
from coga.cli import app
from coga.recurring_checkout import PreparedCheckout, normalize_remote_url, repo_identity

from conftest import init_git_repo


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/Owner/repo.git",
        "https://user:token@GitHub.com/Owner/repo",
        "https://github.com:443/Owner/repo/",
        "ssh://git@github.com/Owner/repo.git",
        "ssh://git@GITHUB.COM:22/Owner/repo",
        "git@github.com:Owner/repo.git",
        "github.com:Owner/repo",
    ],
)
def test_remote_spellings_of_one_repository_agree(url: str, tmp_path: Path) -> None:
    assert normalize_remote_url(url, tmp_path) == "github.com/Owner/repo"


def test_local_remotes_resolve_against_the_checkout(tmp_path: Path) -> None:
    checkout = tmp_path / "work" / "repo"
    expected = str((tmp_path / "work" / "origin.git").resolve())
    assert normalize_remote_url("../origin.git", checkout) == expected
    assert normalize_remote_url(expected, tmp_path) == expected
    assert normalize_remote_url(Path(expected).as_uri(), tmp_path) == expected


def test_identity_without_a_remote_is_the_shared_git_dir(tmp_path: Path) -> None:
    root = tmp_path / "solo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@example.com", "-c", "user.name=T",
                    "commit", "-q", "--allow-empty", "-m", "seed"], check=True)
    linked = tmp_path / "linked"
    subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "--detach", str(linked)], check=True)
    assert repo_identity(root) == repo_identity(linked) == str((root / ".git").resolve())
    plain = tmp_path / "plain"
    plain.mkdir()
    assert repo_identity(plain) == str(plain.resolve())


def _local_user(coga_os: Path) -> None:
    (coga_os / "coga.local.toml").write_text('user = "marc"\n', encoding="utf-8")


def test_recurring_all_sweeps_one_repo_once_across_its_checkouts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A dirty clone is skipped; the first usable linked worktree sweeps; no others run."""
    workspace = tmp_path / "ws"
    workspace.mkdir()
    repo = init_git_repo(workspace)
    # A relative remote, shared by the linked worktrees through the repo config.
    repo.git("remote", "set-url", "origin", "../origin.git")
    repo.git("switch", "-q", "-c", "work")
    first_tree = workspace / "b-tree"
    second_tree = workspace / "d-tree"
    repo.git("worktree", "add", "-q", str(first_tree), "main")
    repo.git("worktree", "add", "-q", "--detach", str(second_tree), "main")
    clone = workspace / "a-clone"
    subprocess.run(["git", "clone", "-q", str(repo.origin), str(clone)], check=True)
    for checkout in (clone, first_tree, second_tree):
        _local_user(checkout / "coga")
    config = clone / "coga" / "coga.toml"
    config.write_text(config.read_text(encoding="utf-8") + "# uncommitted\n", encoding="utf-8")

    seen: list[Path] = []
    monkeypatch.setattr(
        runner, "_run_repo_recurring", lambda coga_os, **kwargs: seen.append(coga_os) or 0
    )
    result = CliRunner().invoke(app, ["recurring", "--all", str(workspace)])

    assert result.exit_code == 0, result.output
    assert seen == [first_tree / "coga"]
    assert "Found 1 Coga repo(s) in 4 checkouts" in result.output
    assert "a-clone — skipped: Recurring sweep refused: uncommitted changes" in result.output
    assert "`coga/coga.toml`" in result.output
    assert "Swept 1 of 1 Coga repo(s)." in result.output


def _two_checkouts_of_one_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    root = tmp_path / "workspaces"
    first = root / "alpha" / "coga"
    second = root / "beta" / "coga"
    for coga_os in (first, second):
        coga_os.mkdir(parents=True)
        (coga_os / "coga.toml").write_text("version = 1\n", encoding="utf-8")
        _local_user(coga_os)
    monkeypatch.setattr(runner, "repo_identity", lambda path: "example.com/one/repo")
    return root, first, second


def test_recurring_all_counts_a_child_refusal_without_falling_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, first, _ = _two_checkouts_of_one_repo(tmp_path, monkeypatch)
    seen: list[tuple[Path, dict]] = []
    monkeypatch.setattr(
        runner, "_run_repo_recurring", lambda coga_os, **kwargs: seen.append((coga_os, kwargs)) or 2
    )
    result = CliRunner().invoke(app, ["recurring", "--all", str(root)])
    assert result.exit_code == 1
    assert [path for path, _ in seen] == [first]
    assert "Recurring failed in 1 repo(s): alpha." in result.output


def test_recurring_all_child_skips_its_own_checkout_preparation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[list[str]] = []
    monkeypatch.setattr(
        runner.subprocess, "run",
        lambda argv, **kwargs: captured.append(argv) or subprocess.CompletedProcess(argv, 0),
    )
    assert runner._run_repo_recurring(
        tmp_path, force=False, interactive=False, agent_override=None, clone_only=False,
    ) == 0
    assert captured[0][-1] == "--checkout-prepared"


def test_recurring_all_alerts_only_when_no_checkout_is_usable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, first, second = _two_checkouts_of_one_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(
        runner, "prepare_checkout",
        lambda path: PreparedCheckout(f"Recurring sweep refused: {path.parent.name} is dirty."),
    )
    monkeypatch.setattr(
        runner, "_run_repo_recurring", lambda *args, **kwargs: pytest.fail("no checkout is usable")
    )
    alerts: list[str] = []
    monkeypatch.setattr(runner, "notify", lambda cfg, message, **kwargs: alerts.append(message))

    result = CliRunner().invoke(app, ["recurring", "--all", str(root)])

    assert result.exit_code == 1
    assert "alpha — skipped: Recurring sweep refused: alpha is dirty." in result.output
    assert "beta — skipped: Recurring sweep refused: beta is dirty." in result.output
    assert "Recurring failed in 1 repo(s): alpha." in result.output
    assert len(alerts) == 1
    assert "no usable checkout" in alerts[0] and "beta is dirty" in alerts[0]


def test_identity_keeps_nonstandard_ports_distinct(tmp_path: Path) -> None:
    assert normalize_remote_url("ssh://git@host:2301/x", tmp_path) != normalize_remote_url(
        "ssh://git@host:2302/x", tmp_path
    )


def test_feature_checkout_groups_with_base_even_with_a_different_upstream(tmp_path: Path) -> None:
    repo = init_git_repo(tmp_path)
    expected = repo_identity(repo.coga_os)
    repo.git("remote", "add", "fork", str(tmp_path / "fork"))
    repo.git("switch", "-c", "feature")
    repo.git("config", "branch.feature.remote", "fork")
    repo.git("config", "branch.feature.merge", "refs/heads/feature")
    assert repo_identity(repo.coga_os) == expected


def test_identity_uses_active_base_upstream_when_origin_hosts_a_different_base(tmp_path: Path) -> None:
    repo = init_git_repo(tmp_path)
    upstream = tmp_path / "upstream.git"
    repo.git("clone", "-q", "--bare", str(repo.origin), str(upstream))
    repo.git("branch", "release", "main", cwd=upstream)
    repo.git("symbolic-ref", "HEAD", "refs/heads/release", cwd=upstream)
    repo.git("remote", "add", "upstream", str(upstream))
    repo.git("fetch", "-q", "upstream")
    repo.git("remote", "set-head", "origin", "main")
    repo.git("remote", "set-head", "upstream", "release")
    repo.git("switch", "-q", "--track", "upstream/release")
    assert repo_identity(repo.coga_os) == str(upstream)
