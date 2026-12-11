from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from coga.config import ConfigError, load_config
from coga.paths import (
    load_workflow,
    LocalOverrideError,
    SCRIPTS_DIR,
    bootstrap_context_path,
    bootstrap_workflow_path,
    packaged_template_path,
    resolve_context_path,
    resolve_script_library,
    resolve_workflow_path,
    workflow_path,
)
from coga.workflow import WorkflowError, WorkflowNotFoundError


def _cfg(repo_root, contexts_root=None):
    """Stub config for the context resolvers, which read `contexts_root`.

    `contexts_root` is a real `Config` property (`[layout] contexts` or the
    default beside coga.toml), so the stub has to carry it too; pass an
    explicit value to stand in for a relocated contexts directory.
    """
    return SimpleNamespace(
        repo_root=repo_root,
        contexts_root=contexts_root or repo_root / "contexts",
    )


def test_resolve_context_path_falls_back_to_configured_contexts_dir(tmp_path):
    """A relocated contexts directory resolves ahead of the packaged batteries."""
    cfg = _cfg(tmp_path, contexts_root=tmp_path / "docs" / "contexts")
    local = tmp_path / "docs" / "contexts" / "coga" / "git" / "SKILL.md"
    local.parent.mkdir(parents=True)
    local.write_text("relocated\n", encoding="utf-8", newline="\n")
    # The default location holds a decoy: resolution must not fall back to it.
    decoy = tmp_path / "contexts" / "coga" / "git" / "SKILL.md"
    decoy.parent.mkdir(parents=True)
    decoy.write_text("default\n", encoding="utf-8", newline="\n")

    assert resolve_context_path(cfg, "coga/git") == local


def test_script_library_falls_back_to_packaged(tmp_path):
    assert resolve_script_library(tmp_path, "git/ticket-enter") == packaged_template_path(
        "bootstrap", "workflows", SCRIPTS_DIR, "git", "ticket-enter"
    )
    assert resolve_script_library(None, "git/_lib").is_dir()


def test_script_library_prefers_whole_local_directory(tmp_path):
    local = tmp_path / "workflows" / SCRIPTS_DIR / "git" / "_lib"
    local.mkdir(parents=True)
    assert resolve_script_library(tmp_path, "git/_lib") == local


def test_unmigrated_override_refuses_config_and_standalone_script_lookup(tmp_path: Path) -> None:
    (tmp_path / "coga.toml").write_text("version = 1\n", encoding="utf-8")
    override = tmp_path / "skills/git/ticket-enter/run.py"
    override.parent.mkdir(parents=True)
    override.write_text("pass\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="Unsupported directory .*skills"):
        load_config(tmp_path, require_user=False)
    with pytest.raises(ConfigError, match="Unsupported directory .*skills"):
        resolve_script_library(tmp_path, "git/ticket-enter")


def test_script_library_refuses_missing_and_invalid_refs(tmp_path):
    with pytest.raises(FileNotFoundError, match="script directory"):
        resolve_script_library(tmp_path, "no/such-script")
    for ref in ("../escape", "a//b", "c:\\x"):
        with pytest.raises(ValueError, match="Invalid script ref"):
            resolve_script_library(tmp_path, ref)


def test_scripts_tree_never_lists_as_workflows(tmp_path):
    from coga.paths import _known_workflow_names

    local = tmp_path / "workflows" / SCRIPTS_DIR / "mine"
    local.mkdir(parents=True)
    (local / "run.md").write_text("---\nname: x\nsteps: []\n---\n", encoding="utf-8")
    names = _known_workflow_names(_cfg(tmp_path))
    assert names and not any(SCRIPTS_DIR in name for name in names)


def test_resolve_context_path_prefers_local_over_bootstrap(tmp_path):
    cfg = _cfg(tmp_path)
    local = tmp_path / "contexts" / "coga" / "git" / "SKILL.md"
    local.parent.mkdir(parents=True)
    local.write_text("local\n", encoding="utf-8", newline="\n")

    assert resolve_context_path(cfg, "coga/git") == local


def test_resolve_context_path_falls_back_to_packaged_bootstrap(tmp_path):
    cfg = _cfg(tmp_path)

    assert resolve_context_path(cfg, "coga/git") == bootstrap_context_path(
        cfg, "coga/git"
    )


def test_resolve_workflow_path_falls_back_to_bootstrap(tmp_path):
    cfg = SimpleNamespace(repo_root=tmp_path)

    assert resolve_workflow_path(cfg, "code/with-review") == bootstrap_workflow_path(
        cfg, "code/with-review"
    )


def test_resolve_workflow_path_prefers_local_over_bootstrap(tmp_path):
    cfg = SimpleNamespace(repo_root=tmp_path)
    local = tmp_path / "workflows" / "code" / "with-review.md"
    local.parent.mkdir(parents=True)
    local.write_text("local\n", encoding="utf-8", newline="\n")

    assert resolve_workflow_path(cfg, "code/with-review") == local


def test_resolve_workflow_path_falls_back_to_local_when_neither_exists(tmp_path):
    # When neither a local nor a bundled workflow exists, resolution returns the
    # conventional local path so a caller's Workflow.load(...) raises a
    # not-found error naming coga/workflows/ rather than bootstrap/.
    cfg = SimpleNamespace(repo_root=tmp_path)

    assert resolve_workflow_path(cfg, "code/nope") == workflow_path(cfg, "code/nope")


def _local_workflow(root, name):
    path = root / "workflows" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\nname: {name}\ndescription: x\nsteps:\n  - name: run\n---\n",
        encoding="utf-8",
        newline="\n",
    )


def test_load_workflow_group_lists_local_and_bundled_members(tmp_path):
    cfg = SimpleNamespace(repo_root=tmp_path)
    _local_workflow(tmp_path, "code/local-only")

    with pytest.raises(WorkflowNotFoundError) as excinfo:
        load_workflow(cfg, "code")

    message = str(excinfo.value)
    assert "'code' is a workflow group; use one of: " in message
    assert "code/local-only" in message
    assert "code/with-review" in message
    assert "\n" not in message


def test_load_workflow_suggests_local_close_match(tmp_path):
    cfg = SimpleNamespace(repo_root=tmp_path)
    _local_workflow(tmp_path, "team/release-train")

    with pytest.raises(WorkflowNotFoundError, match="did you mean: team/release-train"):
        load_workflow(cfg, "team/release-trian")


def test_load_workflow_unknown_name_has_no_suggestion(tmp_path):
    cfg = SimpleNamespace(repo_root=tmp_path)

    with pytest.raises(WorkflowNotFoundError) as excinfo:
        load_workflow(cfg, "zzqx")

    assert str(excinfo.value) == (
        f"Workflow not found: 'zzqx' (no {workflow_path(cfg, 'zzqx')} "
        "and no bundled definition)"
    )


def test_load_workflow_prefers_local_definition(tmp_path):
    cfg = SimpleNamespace(repo_root=tmp_path)
    _local_workflow(tmp_path, "code/with-review")

    assert load_workflow(cfg, "code/with-review").steps[0].name == "run"


@pytest.mark.parametrize("kind", ["directory", "broken-symlink"])
def test_unusable_local_workflow_is_not_replaced_with_bundled_text(tmp_path, kind):
    cfg = SimpleNamespace(repo_root=tmp_path)
    local = workflow_path(cfg, "code/with-review")
    local.parent.mkdir(parents=True)
    if kind == "directory":
        local.mkdir()
    else:
        local.symlink_to(tmp_path / "missing.md")
    assert resolve_workflow_path(cfg, "code/with-review") == local


def test_workflow_path_with_file_as_parent_reports_workflow_error(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    local = workflow_path(cfg, "code/with-review")
    local.parent.parent.mkdir(parents=True)
    local.parent.write_text("not a directory\n", encoding="utf-8", newline="\n")
    with pytest.raises(WorkflowError) as caught:
        resolve_workflow_path(cfg, "code/with-review")
    assert str(local) in str(caught.value)
    assert isinstance(caught.value.__cause__, NotADirectoryError)


@pytest.mark.parametrize("bundled", [False, True])
def test_unsearchable_workflow_path_reports_workflow_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bundled: bool,
) -> None:
    cfg = _cfg(tmp_path)
    candidate = (bootstrap_workflow_path if bundled else workflow_path)(cfg, "code/with-review")
    original = Path.lstat

    def deny(path: Path, *args, **kwargs):
        if path == candidate:
            raise PermissionError("workflow directory cannot be searched")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", deny)
    with pytest.raises(WorkflowError) as caught:
        resolve_workflow_path(cfg, "code/with-review")
    assert str(candidate) in str(caught.value)
    assert isinstance(caught.value.__cause__, PermissionError)
