from __future__ import annotations

import os
import subprocess
from pathlib import Path
from textwrap import dedent

import pytest

from coga.config import (
    LOCAL_CONFIG_ENV,
    ConfigError,
    SecretError,
    build_launch_env,
    find_repo_root,
    load_config,
    local_config_path,
    parse_inline_secrets,
    scrub_op_auth_env,
    select_launch_secrets,
)
from coga.ticket import CANONICAL_TICKET_KEYS


def _write(path: Path, text: str) -> None:
    path.write_text(dedent(text).lstrip(), encoding="utf-8", newline="\n")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _write(
        tmp_path / "coga.toml",
        """
        version = 1

        [notification]
        channels = ["slack"]

        [notification.slack]
        webhook = "env:SLACK_WEBHOOK_URL"

        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        mode = "local"

        """,
    )
    _write(
        tmp_path / "coga.local.toml",
        """
        user = "marc"
        """,
    )
    return tmp_path


def test_load_basic(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/xxx")
    cfg = load_config(repo)
    assert cfg.current_user == "marc"
    assert not hasattr(cfg, "default_status")
    assert cfg.agents["claude"].cli == "claude"
    assert cfg.slack_webhook.startswith("https://")
    assert cfg.slack_enabled is True
    # The central [secrets] catalog is gone — Config no longer carries it.
    assert not hasattr(cfg, "secrets")
    # Deprecated notification spellings are rejected, not accumulated as notes.
    assert not hasattr(cfg, "notification_deprecation_notes")


def test_missing_local_toml_fails_loud(repo: Path) -> None:
    """With no coga.local.toml at all, load_config fails loud rather than
    guessing a name — the operator must set `user` explicitly."""
    (repo / "coga.local.toml").unlink()
    with pytest.raises(ConfigError, match="No `user` set in coga.local.toml"):
        load_config(repo)


def test_local_config_env_override_supplies_machine_settings(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`COGA_LOCAL_CONFIG` lets a checkout without the gitignored file load.

    A linked worktree made by `git worktree add` has no `coga.local.toml`, so
    `coga recurring`'s relay hands the child the operator's own copy instead of
    writing one into a checkout it does not own.
    """
    (repo / "coga.local.toml").unlink()
    elsewhere = tmp_path / "operator" / "coga.local.toml"
    elsewhere.parent.mkdir()
    elsewhere.write_text('user = "nick"\n', encoding="utf-8", newline="\n")
    monkeypatch.setenv(LOCAL_CONFIG_ENV, str(elsewhere))

    assert local_config_path(repo) == elsewhere
    assert load_config(repo).current_user == "nick"


def test_local_config_env_override_absent_keeps_the_checkout_copy(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unset, the loader reads the checkout's own file exactly as before."""
    monkeypatch.delenv(LOCAL_CONFIG_ENV, raising=False)

    assert local_config_path(repo) == repo / "coga.local.toml"
    assert load_config(repo).current_user == "marc"


def test_secrets_table_in_local_toml_rejected(repo: Path) -> None:
    """The central `[secrets]` catalog was removed; a stray `[secrets]` table in
    coga.local.toml now fails config load loud rather than being silently
    honored. Secrets are declared inline per-ticket instead."""
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"

        [secrets]
        stripe_key = "env:STRIPE_SECRET_KEY"
        """,
    )
    # A leftover `[secrets]` table gets the tailored migration error (it runs
    # before the generic unknown-section check) pointing at inline declaration.
    with pytest.raises(
        ConfigError,
        match=r"\[secrets\] in coga.local.toml is no longer supported",
    ):
        load_config(repo)


@pytest.mark.parametrize("source", ["coga.toml", "coga.local.toml"])
def test_removed_default_status_names_the_fix(tmp_path: Path, source: str) -> None:
    """`default_status` was removed with `draft`: a leftover line fails loud
    with its own remedy, not the generic unknown-key message."""
    shared = """
        version = 1
        DEFAULT_STATUS
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """
    local = 'user = "marc"\n'
    shared = shared.replace(
        "DEFAULT_STATUS",
        'default_status = "draft"' if source == "coga.toml" else "",
    )
    if source != "coga.toml":
        local += 'default_status = "draft"\n'
    _write(tmp_path / "coga.toml", shared)
    _write(tmp_path / "coga.local.toml", local)
    with pytest.raises(ConfigError) as excinfo:
        load_config(tmp_path)
    message = str(excinfo.value)
    assert f"`default_status` in {source} is no longer supported" in message
    assert "Delete the `default_status` line" in message
    assert "unknown key" not in message


def test_owner_defaults_to_unset(repo: Path) -> None:
    """No committed `owner` means recurring stays ungated."""
    assert load_config(repo).owner == ""


def test_owner_read_from_shared_config(repo: Path) -> None:
    """`owner` is committed repo policy, so it comes from coga.toml — a clone
    reads the same name as the operator it holds off."""
    _write(
        repo / "coga.toml",
        'owner = "nick"\n' + (repo / "coga.toml").read_text(encoding="utf-8"),
    )
    cfg = load_config(repo)
    assert cfg.owner == "nick"
    assert cfg.current_user == "marc"


def test_owner_must_be_a_string(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        "owner = 42\n" + (repo / "coga.toml").read_text(encoding="utf-8"),
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match="`owner` must be a string"):
        load_config(repo)


def test_owner_in_local_config_rejected(repo: Path) -> None:
    """A machine-local `owner` would say nothing to the other clones the gate
    exists to hold off, so it is not a local key."""
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"
        owner = "marc"
        """,
    )
    with pytest.raises(
        ConfigError, match=r"coga.local.toml has unknown key\(s\) \['owner'\]"
    ):
        load_config(repo)


def test_resolve_agent_type(repo: Path) -> None:
    cfg = load_config(repo)
    agent = cfg.agent_type("claude")
    assert agent.name == "claude"


def test_agent_discussion_template(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(
        text + 'discussion = "--append-system-prompt {prompt}"\n',
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    assert cfg.agent_type("claude").discussion == "--append-system-prompt {prompt}"


def test_agent_discussion_template_must_be_string(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + "discussion = 42\n", encoding="utf-8", newline="\n")
    with pytest.raises(ConfigError, match="agents.claude.discussion must be a string"):
        load_config(repo)


def test_agent_session_id_flag_loads_from_shared_config(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + 'session_id_flag = "--session-id"\n', encoding="utf-8", newline="\n")
    cfg = load_config(repo)
    assert cfg.agent_type("claude").session_id_flag == "--session-id"


def test_agent_session_id_flag_must_be_string(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + "session_id_flag = 42\n", encoding="utf-8", newline="\n")
    with pytest.raises(
        ConfigError, match="agents.claude.session_id_flag must be a string"
    ):
        load_config(repo)


def test_agent_launch_args_default_to_empty(repo: Path) -> None:
    assert load_config(repo).agent_type("claude").launch_args == ""


def test_agent_launch_args_load_from_shared_config(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + 'launch_args = "--no-daemon"\n', encoding="utf-8", newline="\n")
    cfg = load_config(repo)
    assert cfg.agent_type("claude").launch_args == "--no-daemon"


def test_agent_launch_args_local_overrides_shared(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + 'launch_args = "--no-daemon"\n', encoding="utf-8", newline="\n")
    local = (repo / "coga.local.toml").read_text(encoding="utf-8")
    (repo / "coga.local.toml").write_text(
        local + "\n[agents.claude]\nlaunch_args = \"--profile 'two words'\"\n",
        encoding="utf-8", newline="\n",
    )
    agent = load_config(repo).agent_type("claude")
    assert agent.launch_args == "--profile 'two words'"
    assert agent.cli == "claude"


def test_agent_launch_args_local_empty_string_clears_shared(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + 'launch_args = "--no-daemon"\n', encoding="utf-8", newline="\n")
    local = (repo / "coga.local.toml").read_text(encoding="utf-8")
    (repo / "coga.local.toml").write_text(
        local + '\n[agents.claude]\nlaunch_args = ""\n',
        encoding="utf-8", newline="\n",
    )
    assert load_config(repo).agent_type("claude").launch_args == ""


def test_agent_launch_args_must_be_string(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + 'launch_args = ["--no-daemon"]\n', encoding="utf-8", newline="\n")
    with pytest.raises(
        ConfigError, match="agents.claude.launch_args must be a string"
    ):
        load_config(repo)


def test_agent_prompt_flag_defaults_to_empty(repo: Path) -> None:
    assert load_config(repo).agent_type("claude").prompt_flag == ""


def test_agent_prompt_flag_local_overlays_shared(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + 'prompt_flag = "--prompt"\n', encoding="utf-8", newline="\n")
    assert load_config(repo).agent_type("claude").prompt_flag == "--prompt"
    local = (repo / "coga.local.toml").read_text(encoding="utf-8")
    (repo / "coga.local.toml").write_text(
        local + '\n[agents.claude]\nprompt_flag = "--message"\n',
        encoding="utf-8", newline="\n",
    )
    agent = load_config(repo).agent_type("claude")
    assert agent.prompt_flag == "--message"
    assert agent.cli == "claude"


def test_agent_prompt_flag_must_be_string(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + 'prompt_flag = ["--prompt"]\n', encoding="utf-8", newline="\n")
    with pytest.raises(
        ConfigError,
        match=r"agents.claude.prompt_flag must be a string \(got list\)",
    ):
        load_config(repo)


def test_agent_skip_keys_rejected_in_shared_toml(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + 'skip_permissions = "auto"\n', encoding="utf-8", newline="\n")
    with pytest.raises(
        ConfigError,
        match=(
            r"\[agents.claude\] in coga.toml has removed key\(s\)"
            r".*skip_permissions"
        ),
    ):
        load_config(repo)


def test_agent_skip_argv_rejected_in_shared_toml(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(
        text + 'skip_permissions_argv = "--dangerously-skip-permissions"\n',
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(
        ConfigError,
        match=(
            r"\[agents.claude\] in coga.toml has removed key\(s\)"
            r".*skip_permissions_argv"
        ),
    ):
        load_config(repo)


def test_agent_auto_argv_rejected_in_shared_toml(repo: Path) -> None:
    """`auto` was scaffolded into every 0.2.0-initialized coga.toml, so it must
    get the tailored migration error (delete the line), not the generic
    unknown-key one — otherwise upgrading the CLI bricks the repo with no hint."""
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + 'auto = "-p"\n', encoding="utf-8", newline="\n")
    with pytest.raises(
        ConfigError,
        match=(
            r"\[agents.claude\] in coga.toml has removed key\(s\).*auto.*Delete"
        ),
    ):
        load_config(repo)


def test_agent_unknown_key_error_survives_removed_keys(repo: Path) -> None:
    """A genuinely unknown key still gets the generic unknown-key error when no
    removed key is present — the migration carve-out narrows nothing."""
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + 'clii = "claude"\n', encoding="utf-8", newline="\n")
    with pytest.raises(
        ConfigError,
        match=r"\[agents.claude\] in coga.toml has unknown key\(s\).*clii",
    ):
        load_config(repo)


def test_agent_skip_key_rejected_in_local_toml_with_migration_error(
    repo: Path,
) -> None:
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"

        [agents.claude]
        skip_permissions = "auto"
        """,
    )
    with pytest.raises(
        ConfigError,
        match=r"coga\.local\.toml has removed key\(s\).*skip_permissions.*Delete",
    ):
        load_config(repo)


def test_agent_skip_argv_rejected_in_local_toml_with_migration_error(
    repo: Path,
) -> None:
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"

        [agents.claude]
        skip_permissions_argv = "--dangerously-skip-permissions"
        """,
    )
    with pytest.raises(
        ConfigError,
        match=r"coga\.local\.toml has removed key\(s\).*skip_permissions_argv.*Delete",
    ):
        load_config(repo)


def test_local_agent_override_layers_over_shared_table(repo: Path) -> None:
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"

        [agents.claude]
        cli = "claude-nightly"
        """,
    )
    agent = load_config(repo).agents["claude"]
    assert agent.cli == "claude-nightly"
    assert agent.file == "CLAUDE.md"
    assert agent.mode == "local"


def test_local_only_agent_is_appended_without_changing_default(repo: Path) -> None:
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"

        [agents.local-llm]
        cli = "ollama"
        file = "AGENTS.md"
        """,
    )
    cfg = load_config(repo)
    assert list(cfg.agents) == ["claude", "local-llm"]
    assert cfg.default_agent() == cfg.agents["claude"]


def test_non_table_local_agent_entry_is_ignored(repo: Path) -> None:
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"

        [agents]
        local-llm = "ollama"
        """,
    )
    assert list(load_config(repo).agents) == ["claude"]


def test_local_only_agent_removed_key_gets_migration_error(repo: Path) -> None:
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"

        [agents.local-llm]
        auto = "--headless"
        """,
    )
    with pytest.raises(
        ConfigError,
        match=r"coga\.local\.toml has removed key\(s\).*auto",
    ):
        load_config(repo)


def test_unknown_local_agent_key_names_source_file(repo: Path) -> None:
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"

        [agents.claude]
        clii = "claude-nightly"
        """,
    )
    with pytest.raises(
        ConfigError,
        match=r"\[agents\.claude\] in coga\.local\.toml has unknown key\(s\).*clii",
    ):
        load_config(repo)


def test_agent_peer_must_name_another_configured_type(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + 'peer = "codex"\n', encoding="utf-8", newline="\n")
    with pytest.raises(ConfigError, match="peer names unconfigured agent type 'codex'"):
        load_config(repo)


def test_agent_peer_cannot_name_itself(repo: Path) -> None:
    text = (repo / "coga.toml").read_text(encoding="utf-8")
    (repo / "coga.toml").write_text(text + 'peer = "claude"\n', encoding="utf-8", newline="\n")
    with pytest.raises(ConfigError, match="peer cannot name itself"):
        load_config(repo)


@pytest.mark.parametrize(
    ("local_table", "name", "source"),
    [
        ("", "claude", "coga.toml"),
        ('[agents.claude]\nname_flag = "-n"\n', "claude", "coga.toml"),
        ('[agents.claude]\ncli = "/opt/claude"\n', "claude", "coga.local.toml"),
        (
            '[agents.opencode]\ncli = "opencode"\nfile = "AGENTS.md"\n',
            "opencode",
            "coga.local.toml",
        ),
    ],
)
def test_agent_cli_source_is_the_file_that_set_cli(
    repo: Path, local_table: str, name: str, source: str
) -> None:
    local = repo / "coga.local.toml"
    local.write_text(
        local.read_text(encoding="utf-8") + "\n" + local_table,
        encoding="utf-8",
        newline="\n",
    )
    assert load_config(repo).agents[name].cli_source == source


def test_agent_peer_can_be_supplied_by_local_override(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[agents.codex]\ncli = "codex"\nfile = "AGENTS.md"\n',
        encoding="utf-8", newline="\n",
    )
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"

        [agents.claude]
        peer = "codex"
        """,
    )
    cfg = load_config(repo)
    assert cfg.agents["claude"].peer == "codex"
    assert cfg.agents["claude"].cli == "claude"


def test_unknown_agent_type(repo: Path) -> None:
    cfg = load_config(repo)
    with pytest.raises(ConfigError, match="Agent type 'goat' is not defined"):
        cfg.agent_type("goat")


def test_default_agent_is_first_declared(repo: Path) -> None:
    cfg = load_config(repo)
    default = cfg.default_agent()
    assert default is not None
    assert default.name == "claude"


def test_launch_limits_default_to_none(repo: Path) -> None:
    """No `[launch]` table → both liveness limits are unset (config contributes
    no default; the recurring sweep supplies its own)."""
    cfg = load_config(repo)
    assert cfg.launch_liveness_interval is None
    assert cfg.launch_liveness_interval_present is False
    assert cfg.launch_session_limit is None
    assert cfg.launch_session_limit_present is False


def test_launch_limits_parsed(repo: Path) -> None:
    """`[launch]` liveness_interval / session_limit parse to floats (int accepted)."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + "\n[launch]\nliveness_interval = 600\nsession_limit = 3600.0\n",
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    assert cfg.launch_liveness_interval == 600.0
    assert cfg.launch_liveness_interval_present is True
    assert cfg.launch_session_limit == 3600.0
    assert cfg.launch_session_limit_present is True


def test_launch_limits_non_positive_disarm(repo: Path) -> None:
    """A `<= 0` value disarms that limit (None), matching the env override.

    Both limits have built-in recurring defaults, so the presence bits are
    load-bearing: `0` must mean "explicitly disabled", not "omitted, fall back
    to the default".
    """
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + "\n[launch]\nliveness_interval = 0\nsession_limit = -1\n",
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    assert cfg.launch_liveness_interval is None
    assert cfg.launch_liveness_interval_present is True
    assert cfg.launch_session_limit is None
    assert cfg.launch_session_limit_present is True


def test_launch_limit_non_number_rejected(repo: Path) -> None:
    """A non-numeric limit fails config load loudly (booleans included)."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + '\n[launch]\nliveness_interval = "soon"\n',
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match=r"\[launch\].liveness_interval must be a number"):
        load_config(repo)


def test_launch_worktree_key_rejected(repo: Path) -> None:
    """The removed `[launch].worktree` isolation knob fails loud as unknown."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + "\n[launch]\nworktree = false\n",
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match=r"\[launch\] has unknown key\(s\).*worktree"):
        load_config(repo)


def test_launch_work_dir_is_shape_checked_and_local_wins(repo: Path, tmp_path: Path) -> None:
    with (repo / "coga.toml").open("a", encoding="utf-8") as shared:
        shared.write(f"\n[launch]\nwork_dir = '{tmp_path / 'absent'}'\nliveness_interval = 12\n")
    assert load_config(repo).launch_work_dir == tmp_path / "absent"
    with (repo / "coga.local.toml").open("a", encoding="utf-8") as local:
        local.write('\n[launch]\nwork_dir = "~/scratch"\n')
    cfg = load_config(repo)
    assert cfg.launch_work_dir == Path.home() / "scratch"
    assert cfg.launch_liveness_interval == 12


@pytest.mark.parametrize("filename", ["coga.toml", "coga.local.toml"])
@pytest.mark.parametrize("value", ['"relative/path"', '""', "false", "7"])
def test_launch_work_dir_rejects_invalid_values(repo: Path, filename: str, value: str) -> None:
    with (repo / filename).open("a", encoding="utf-8") as stream:
        stream.write(f"\n[launch]\nwork_dir = {value}\n")
    with pytest.raises(ConfigError, match=rf"{filename}.*work_dir.*absolute path string"):
        load_config(repo)


@pytest.mark.parametrize("key", ["liveness_interval", "session_limit"])
def test_launch_limits_are_shared_policy(repo: Path, key: str) -> None:
    with (repo / "coga.local.toml").open("a", encoding="utf-8") as local:
        local.write(f"\n[launch]\n{key} = 5\n")
    with pytest.raises(ConfigError, match=rf"{key} is team policy; set it in coga.toml"):
        load_config(repo)


def test_authoring_agent_defaults_to_empty(repo: Path) -> None:
    assert load_config(repo).authoring_agent == ""


def test_authoring_agent_parsed_from_local(repo: Path) -> None:
    """Shape only: the name is checked against `[agents]` when authoring
    resolves it, so a stale value breaks authoring, not every command."""
    (repo / "coga.local.toml").write_text(
        (repo / "coga.local.toml").read_text(encoding="utf-8") + '\n[authoring]\nagent = "codex"\n',
        encoding="utf-8", newline="\n",
    )
    assert load_config(repo).authoring_agent == "codex"


@pytest.mark.parametrize("value", ["1", '""', '"  "'])
def test_authoring_agent_non_string_or_empty_rejected(repo: Path, value: str) -> None:
    (repo / "coga.local.toml").write_text(
        (repo / "coga.local.toml").read_text(encoding="utf-8") + f"\n[authoring]\nagent = {value}\n",
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match=r"\[authoring\].agent must be a non-empty"):
        load_config(repo)


def test_authoring_unknown_key_rejected(repo: Path) -> None:
    (repo / "coga.local.toml").write_text(
        (repo / "coga.local.toml").read_text(encoding="utf-8") + '\n[authoring]\nmodel = "opus"\n',
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match=r"\[authoring\] has unknown key\(s\).*model"):
        load_config(repo)


def test_authoring_table_in_shared_toml_rejected(repo: Path) -> None:
    """Which agent a quota-limited operator authors with is machine-local, so
    the shared table gets a tailored error, not the generic unknown-key one."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + '\n[authoring]\nagent = "claude"\n',
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(
        ConfigError, match=r"\[authoring\] is machine-local and belongs in coga.local.toml"
    ):
        load_config(repo)


def test_autofix_contexts_parsed(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[autofix]\ncontexts = ["coga/architecture"]\n',
        encoding="utf-8", newline="\n",
    )
    assert load_config(repo).autofix_contexts == ("coga/architecture",)


@pytest.mark.parametrize("table", [
    '[autofix]\nagent = "claude"',
    '[agents.other]\ncli = "other"\nfile = "AGENTS.md"\nanalyze = "-p {prompt}"',
])
def test_removed_analyst_keys_rejected(repo: Path, table: str) -> None:
    """`[autofix] agent` and `[agents.*].analyze` left with the post-sweep analyst."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + f"\n{table}\n",
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match=r"unknown|not allowed|Unknown"):
        load_config(repo)


@pytest.mark.parametrize(
    "settings",
    ["", "\n[autofix]\n", "\n[autofix]\ncontexts = []\n"],
)
def test_autofix_contexts_default_to_empty(repo: Path, settings: str) -> None:
    toml = repo / "coga.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + settings, encoding="utf-8", newline="\n")
    assert load_config(repo).autofix_contexts == ()


@pytest.mark.parametrize("contexts_root", ["contexts", "docs/contexts"])
def test_autofix_contexts_resolve_locally_in_declaration_order(
    layout_repo: Path, contexts_root: str,
) -> None:
    from coga.paths import resolve_context_path

    refs = ("team/triage", "coga/architecture")
    for ref in refs:
        path = layout_repo / contexts_root / ref / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text(f"---\nname: {ref}\ndescription: Local guidance.\n---\nLocal {ref}.\n", encoding="utf-8", newline="\n")
    if contexts_root != "contexts":
        _set_layout_contexts(layout_repo, contexts_root)
    toml = layout_repo / "coga.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8")
        + '\n[autofix]\ncontexts = ["team/triage", "coga/architecture"]\n',
        encoding="utf-8", newline="\n",
    )

    cfg = load_config(layout_repo)

    assert cfg.autofix_contexts == refs
    assert cfg.default_agent().name == "claude"
    # Uncommitted, unignored contexts work, including an override of a bundle ref.
    for ref in refs:
        assert resolve_context_path(cfg, ref) == layout_repo / contexts_root / ref / "SKILL.md"


@pytest.mark.parametrize("contexts_root", ["contexts", "docs/contexts"])
def test_autofix_contexts_use_bundled_fallback(
    layout_repo: Path, contexts_root: str,
) -> None:
    from coga.paths import bootstrap_context_path, resolve_context_path

    if contexts_root != "contexts":
        root = layout_repo / contexts_root
        root.mkdir(parents=True)
        (root / ".gitkeep").write_text("", encoding="utf-8", newline="\n")
        _set_layout_contexts(layout_repo, contexts_root)
    toml = layout_repo / "coga.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + '\n[autofix]\ncontexts = ["coga/architecture"]\n', encoding="utf-8", newline="\n")

    cfg = load_config(layout_repo)

    assert cfg.autofix_contexts == ("coga/architecture",)
    assert resolve_context_path(cfg, "coga/architecture") == bootstrap_context_path(
        cfg, "coga/architecture"
    )


@pytest.mark.parametrize(
    ("value", "offender"),
    [
        ('"team/triage"', "'team/triage'"),
        ("1", "1"),
        ("true", "True"),
        ('{ref = "team/triage"}', "{'ref': 'team/triage'}"),
        ('[""]', "''"),
        ('["  "]', "'  '"),
        ('["\\t"]', "'\\t'"),
        ('["coga/architecture", 1]', "1"),
        ("[false]", "False"),
        ('[["team/triage"]]', "['team/triage']"),
    ],
)
def test_autofix_contexts_invalid_values_rejected(
    repo: Path, value: str, offender: str,
) -> None:
    toml = repo / "coga.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + f"\n[autofix]\ncontexts = {value}\n", encoding="utf-8", newline="\n")

    with pytest.raises(ConfigError) as exc:
        load_config(repo)

    assert "[autofix].contexts" in str(exc.value)
    assert f"got {offender}" in str(exc.value)


@pytest.mark.parametrize("require_user", [True, False])
def test_autofix_contexts_missing_ref_fails_at_config_load(
    repo: Path, require_user: bool,
) -> None:
    toml = repo / "coga.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + '\n[autofix]\ncontexts = ["team/missing"]\n', encoding="utf-8", newline="\n")

    with pytest.raises(ConfigError) as exc:
        load_config(repo, require_user=require_user)

    message = str(exc.value)
    assert "[autofix].contexts" in message
    assert "team/missing" in message
    assert str(repo / "contexts" / "team" / "missing" / "SKILL.md") in message
    assert str(Path("bootstrap/contexts/team/missing/SKILL.md")) in message


@pytest.mark.parametrize(
    ("artifact", "reason"),
    [("symlink", "symlink"), ("directory", "not a regular file")],
)
@pytest.mark.parametrize("contexts_root", ["contexts", "docs/contexts"])
def test_autofix_contexts_reject_invalid_local_override_of_bundled_ref(
    layout_repo: Path, artifact: str, reason: str, contexts_root: str,
) -> None:
    path = layout_repo / contexts_root / "coga" / "architecture" / "SKILL.md"
    path.parent.mkdir(parents=True)
    (layout_repo / contexts_root / ".gitkeep").write_text("", encoding="utf-8", newline="\n")
    if contexts_root != "contexts":
        _set_layout_contexts(layout_repo, contexts_root)
    if artifact == "symlink":
        path.symlink_to(layout_repo / "missing.md")
    else:
        path.mkdir()
    toml = layout_repo / "coga.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + '\n[autofix]\ncontexts = ["coga/architecture"]\n', encoding="utf-8", newline="\n")

    with pytest.raises(ConfigError) as exc:
        load_config(layout_repo)

    message = str(exc.value)
    assert "[autofix].contexts" in message
    assert "coga/architecture" in message
    assert reason in message


_CODEX_TABLE = '\n[agents.codex]\ncli = "codex"\nfile = "AGENTS.md"\n'


def _prepend_default_agent(path: Path, value: str) -> None:
    """Put a top-level `default_agent = <value>` line (a TOML literal) first,
    ahead of every table."""
    path.write_text(f"default_agent = {value}\n" + path.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")


def test_default_agent_unset_keeps_first_declared(repo: Path) -> None:
    """Unset in both files: the first-declared table stays the default."""
    (repo / "coga.toml").write_text((repo / "coga.toml").read_text(encoding="utf-8") + _CODEX_TABLE, encoding="utf-8", newline="\n")
    cfg = load_config(repo)
    assert cfg.default_agent_name is None
    assert cfg.default_agent().name == "claude"


def test_default_agent_shared_key_wins_over_declaration_order(repo: Path) -> None:
    (repo / "coga.toml").write_text((repo / "coga.toml").read_text(encoding="utf-8") + _CODEX_TABLE, encoding="utf-8", newline="\n")
    _prepend_default_agent(repo / "coga.toml", '"codex"')
    cfg = load_config(repo)
    assert cfg.default_agent_name == "codex"
    assert cfg.default_agent().name == "codex"
    assert list(cfg.agents) == ["claude", "codex"]


def test_default_agent_local_overrides_shared(repo: Path) -> None:
    (repo / "coga.toml").write_text((repo / "coga.toml").read_text(encoding="utf-8") + _CODEX_TABLE, encoding="utf-8", newline="\n")
    _prepend_default_agent(repo / "coga.toml", '"claude"')
    _prepend_default_agent(repo / "coga.local.toml", '"codex"')
    assert load_config(repo).default_agent().name == "codex"


def test_default_agent_local_may_name_a_local_only_type(repo: Path) -> None:
    """Checked against the *effective* agents table, like `[autofix] agent`."""
    _prepend_default_agent(repo / "coga.local.toml", '"codex"')
    (repo / "coga.local.toml").write_text(
        (repo / "coga.local.toml").read_text(encoding="utf-8") + _CODEX_TABLE,
        encoding="utf-8", newline="\n",
    )
    assert load_config(repo).default_agent().name == "codex"


@pytest.mark.parametrize("source", ["coga.toml", "coga.local.toml"])
@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("1", r"must be a non-empty agent type name \(got 1\)"),
        ('"  "', r"must be a non-empty agent type name \(got '  '\)"),
        ('"codx"', r"names 'codx', which is not defined in \[agents\]"),
    ],
)
def test_default_agent_bad_value_rejected(
    repo: Path, source: str, value: str, message: str
) -> None:
    """Each bad value fails at load, naming the file and the known types."""
    _prepend_default_agent(repo / source, value)
    with pytest.raises(ConfigError, match=rf"default_agent in {source} {message}") as exc:
        load_config(repo)
    assert "Known: ['claude']" in str(exc.value)


def test_default_agent_broken_shared_value_fails_even_when_local_wins(
    repo: Path,
) -> None:
    _prepend_default_agent(repo / "coga.toml", '"codx"')
    _prepend_default_agent(repo / "coga.local.toml", '"claude"')
    with pytest.raises(ConfigError, match=r"default_agent in coga.toml names 'codx'"):
        load_config(repo)


def test_autofix_unknown_key_rejected(repo: Path) -> None:
    """`[autofix]` is not a general agent-routing table."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + '\n[autofix]\nmodel = "opus"\n',
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match=r"\[autofix\] has unknown key\(s\).*model"):
        load_config(repo)


@pytest.mark.parametrize("settings", ['agent = "claude"', "contexts = []"])
def test_autofix_table_is_shared_only(repo: Path, settings: str) -> None:
    """Autofix defaults are repo policy, so the table is rejected
    from `coga.local.toml` like `[layout]` and `[launch]`."""
    (repo / "coga.local.toml").write_text(
        (repo / "coga.local.toml").read_text(encoding="utf-8") + f"\n[autofix]\n{settings}\n",
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match=r"coga.local.toml has unknown key\(s\).*autofix"):
        load_config(repo)


def test_legacy_assignees_table_rejected(tmp_path: Path) -> None:
    _write(
        tmp_path / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"

        [assignees.marc]
        agents = {"claude" = "claude"}
        """,
    )
    _write(tmp_path / "coga.local.toml", 'user = "marc"\n')
    with pytest.raises(ConfigError, match=r"\[assignees\] is no longer supported") as exc:
        load_config(tmp_path)
    assert "bundled `coga/tickets` context" in str(exc.value)
    assert "docs/reference.md" not in str(exc.value)


# --- unknown-key rejection (fail loud on stray/misspelled config) -------------


def test_unknown_keys_accepts_every_known_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A config exercising every known key at every fixed-schema level loads
    cleanly — the allowlists must not reject anything legitimate."""
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/xxx")
    _write(
        tmp_path / "coga.toml",
        """
        version = 1
        owner = "marc"

        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        mode = "local"
        name_flag = "-n"
        session_id_flag = "--session-id"
        launch_args = "--no-daemon"
        discussion = "--append-system-prompt {prompt}"

        [notification]
        channels = ["slack"]

        [notification.slack]
        webhook = "env:SLACK_WEBHOOK_URL"
        enabled = true

        [notification.slack.gifs]
        done = ["https://example.test/a.gif"]

        [notification.slack.users]
        marc = "U01ABC234"

        [git]
        enabled = true
        remote = "origin"
        control_branch = "main"

        [launch]
        liveness_interval = 600
        session_limit = 3600

        [ticket.fields.docket]
        description = "USPTO docket number"

        [aliases]
        chat = "launch bootstrap/orient"
        """,
    )
    _write(
        tmp_path / "coga.local.toml",
        """
        user = "marc"

        [git]
        enabled = false
        """,
    )
    cfg = load_config(tmp_path)
    assert cfg.current_user == "marc"
    assert cfg.obsolete_git_config


def test_unknown_top_level_shared_section_rejected(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + "\n[notifcation]\nchannels = []\n",
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match=r"coga.toml has unknown key\(s\) \['notifcation'\]"):
        load_config(repo)


def test_unknown_top_level_local_section_rejected(repo: Path) -> None:
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"
        verison = 1
        """,
    )
    with pytest.raises(ConfigError, match=r"coga.local.toml has unknown key\(s\) \['verison'\]"):
        load_config(repo)


def test_local_ignored_shared_only_key_rejected(repo: Path) -> None:
    """`version` / `launch` are read only from shared; a stray copy in
    coga.local.toml is silently ignored today, which is the footgun.
    Reject it."""
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"
        version = 1
        """,
    )
    with pytest.raises(ConfigError, match=r"coga.local.toml has unknown key\(s\) \['version'\]"):
        load_config(repo)


def test_unknown_agent_key_rejected(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + 'clii = "claude"\n',
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(
        ConfigError,
        match=r"\[agents.claude\] in coga.toml has unknown key\(s\) \['clii'\]",
    ):
        load_config(repo)


def test_unknown_notification_subkey_rejected(repo: Path) -> None:
    """The title footgun: `[notification.slak]` is a stray key in `[notification]`
    that would silently shadow the real Slack config — now it fails loud."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[notification.slak]\nwebhook = "env:SLACK_WEBHOOK_URL"\n',
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(
        ConfigError,
        match=r"\[notification\] in coga.toml has unknown key\(s\) \['slak'\]",
    ):
        load_config(repo)


def test_unknown_notification_slack_key_rejected(tmp_path: Path) -> None:
    _write(
        tmp_path / "coga.toml",
        """
        version = 1

        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"

        [notification.slack]
        webhook = "env:SLACK_WEBHOOK_URL"
        webhok = "env:NOPE"
        """,
    )
    _write(tmp_path / "coga.local.toml", 'user = "marc"\n')
    with pytest.raises(
        ConfigError,
        match=r"\[notification.slack\] in coga.toml has unknown key\(s\) \['webhok'\]",
    ):
        load_config(tmp_path)


def test_removed_slack_table_has_migration_error_shared(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[slack]\nwebhook = "env:SLACK_WEBHOOK_URL"\n',
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(
        ConfigError,
        match=r"\[slack\] in coga.toml is no longer supported.*"
        r"\[notification.slack\]",
    ):
        load_config(repo)


def test_removed_slack_table_has_migration_error_local(repo: Path) -> None:
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"
        [slack]
        enabled = false
        """,
    )
    with pytest.raises(
        ConfigError,
        match=r"\[slack\] in coga.local.toml is no longer supported.*"
        r"\[notification.slack\]",
    ):
        load_config(repo)


def test_unknown_git_key_rejected_shared(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + '\n[git]\nremot = "origin"\n',
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(
        ConfigError, match=r"\[git\] in coga.toml has unknown key\(s\) \['remot'\]"
    ):
        load_config(repo)


def test_unknown_git_key_rejected_local(repo: Path) -> None:
    _write(
        repo / "coga.local.toml",
        """
        user = "marc"

        [git]
        enable = false
        """,
    )
    with pytest.raises(
        ConfigError, match=r"\[git\] in coga.local.toml has unknown key\(s\) \['enable'\]"
    ):
        load_config(repo)








@pytest.mark.parametrize(
    ("key", "value"),
    [("remote", '"upstream"'), ("control_branch", '"upstream"'),
     ("worktrees_ticket_owned", "true")],
)
def test_shared_only_git_keys_rejected_local(repo: Path, key: str, value: str) -> None:
    _write(
        repo / "coga.local.toml",
        f"""
        user = "marc"

        [git]
        {key} = {value}
        """,
    )
    with pytest.raises(
        ConfigError,
        match=rf"\[git\] in coga.local.toml has unknown key\(s\) \['{key}'\]",
    ):
        load_config(repo)


def test_unknown_launch_key_rejected(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + "\n[launch]\nidle_timout = 600\n",
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(
        ConfigError, match=r"\[launch\] has unknown key\(s\) \['idle_timout'\]"
    ):
        load_config(repo)


def test_unknown_ticket_key_rejected(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + "\n[ticket]\nfeilds = {}\n",
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(
        ConfigError, match=r"\[ticket\] has unknown key\(s\) \['feilds'\]"
    ):
        load_config(repo)


def test_free_form_maps_keep_arbitrary_keys(repo: Path) -> None:
    """Free-form maps (slack gifs/users, aliases) map user-chosen names to
    values — their keys are data and must NOT be rejected."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + (
            "\n[notification.slack.gifs]\n"
            'anything_goes = ["https://example.test/x.gif"]\n'
            "\n[notification.slack.users]\n"
            'whoever = "U0XXXXXXX"\n'
        ),
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    assert cfg.slack_gifs["anything_goes"] == ["https://example.test/x.gif"]
    assert cfg.slack_users["whoever"] == "U0XXXXXXX"


def test_assignees_dedicated_message_beats_generic(tmp_path: Path) -> None:
    """`[assignees]` is a known-but-rejected key: its tailored migration message
    must win over the generic unknown-key check."""
    _write(
        tmp_path / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"

        [assignees.marc]
        agents = {"claude" = "claude"}
        """,
    )
    _write(tmp_path / "coga.local.toml", 'user = "marc"\n')
    with pytest.raises(ConfigError, match=r"\[assignees\] is no longer supported"):
        load_config(tmp_path)


def test_extra_local_field_retired(repo: Path) -> None:
    """The dead `extra_local` field (written, never read) is gone."""
    cfg = load_config(repo)
    assert not hasattr(cfg, "extra_local")


def test_missing_user_fails_loud(tmp_path: Path) -> None:
    """A missing/empty `user` is a hard error on every command — coga reads the
    operator's name from config and never guesses it. The message points at
    `coga init --user` unconditionally — that command sets the name on a fresh
    repo and on a clone of an initialized one alike, so no "fresh repo"
    qualifier may send a clone down the wrong path."""
    _write(
        tmp_path / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(tmp_path / "coga.local.toml", "")
    with pytest.raises(ConfigError) as excinfo:
        load_config(tmp_path)
    message = str(excinfo.value)
    assert 'Add `user = "<name>"`' in message
    assert "coga.local.toml" in message
    assert "gitignored" in message
    assert "Run `coga init --user <name>`" in message
    assert "fresh repo" not in message


def test_missing_user_tolerated_when_not_required(tmp_path: Path) -> None:
    """`require_user=False` is the read-only escape hatch: a teammate's fresh
    clone has no gitignored `coga.local.toml` at all, and `--help` / `status` /
    `show` / `validate` / `usage` must still load config. `current_user` comes
    back empty instead of guessed — coga still never derives a name."""
    _write(
        tmp_path / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    # No coga.local.toml written at all — the fresh-clone shape.
    cfg = load_config(tmp_path, require_user=False)
    assert cfg.current_user == ""


def test_blank_user_tolerated_when_not_required(tmp_path: Path) -> None:
    """An empty `user = ""` line (the pre-init template shape) behaves like a
    missing one under `require_user=False`."""
    _write(
        tmp_path / "coga.toml",
        """
        version = 1
        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        """,
    )
    _write(tmp_path / "coga.local.toml", 'user = ""\n')
    cfg = load_config(tmp_path, require_user=False)
    assert cfg.current_user == ""


def test_find_repo_root(repo: Path) -> None:
    nested = repo / "a" / "b" / "c"
    nested.mkdir(parents=True)
    assert find_repo_root(nested) == repo


def test_find_repo_root_not_found(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="No coga.toml found"):
        find_repo_root(tmp_path)


def test_find_repo_root_nested_coga_only_from_inside_subtree(tmp_path: Path) -> None:
    """A coga/ nested in a monorepo subdir (`coga init tools/ops`) is found
    from anywhere inside its subtree, but discovery never descends more than
    one level — the host repo's root doesn't see it."""
    nested = tmp_path / "tools" / "ops" / "coga"
    nested.mkdir(parents=True)
    (nested / "coga.toml").write_text("version = 1\n", encoding="utf-8", newline="\n")
    inside = tmp_path / "tools" / "ops" / "src" / "deep"
    inside.mkdir(parents=True)

    assert find_repo_root(inside) == nested
    assert find_repo_root(tmp_path / "tools" / "ops") == nested
    with pytest.raises(ConfigError, match="No coga.toml found"):
        find_repo_root(tmp_path)


# --- inline per-ticket `secrets:` ---------------------------------------------
# Secrets are no longer a central catalog; each ticket declares them inline as
# `secrets:` frontmatter — a list of single-key `NAME: <ref>` maps where <ref>
# is `op://vault/item/field` or `env:VAR`. `select_launch_secrets(cfg, declared)`
# resolves that inline list at launch (cfg is unused). Coverage below mirrors the
# old catalog tests' intent against the inline model.


def test_parse_inline_secrets_none_and_empty_are_no_secrets() -> None:
    # Absent/null and an empty list both mean "no secrets".
    assert parse_inline_secrets(None) == []
    assert parse_inline_secrets([]) == []


def test_parse_inline_secrets_returns_name_ref_pairs() -> None:
    declared = [
        {"STRIPE_KEY": "env:STRIPE_SECRET_KEY"},
        {"OP_KEY": "op://vault/stripe/key"},
    ]
    assert parse_inline_secrets(declared) == [
        ("STRIPE_KEY", "env:STRIPE_SECRET_KEY"),
        ("OP_KEY", "op://vault/stripe/key"),
    ]


def test_parse_inline_secrets_rejects_bare_string() -> None:
    # A bare string is the removed catalog-key form — rejected.
    with pytest.raises(SecretError, match="bare string"):
        parse_inline_secrets(["stripe_key"])


def test_parse_inline_secrets_rejects_raw_literal() -> None:
    # A raw literal value may not live in a git-committed ticket.
    with pytest.raises(SecretError, match="literal value cannot live"):
        parse_inline_secrets([{"STRIPE_KEY": "just-a-value"}])


def test_parse_inline_secrets_rejects_non_list() -> None:
    with pytest.raises(SecretError, match="must be null or a list"):
        parse_inline_secrets("stripe_key")


def test_parse_inline_secrets_rejects_duplicate_name() -> None:
    with pytest.raises(SecretError, match="more than once"):
        parse_inline_secrets(
            [{"STRIPE_KEY": "env:A"}, {"STRIPE_KEY": "env:B"}]
        )


def test_parse_inline_secrets_rejects_reserved_coga_namespace() -> None:
    with pytest.raises(SecretError, match="reserved `COGA_` namespace"):
        parse_inline_secrets(
            [{"COGA_TASK_BLACKBOARD": "env:SECRET_BLACKBOARD_ALIAS"}]
        )


def test_select_launch_secrets_none_and_empty_inject_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_abc")
    # cfg is unused by the catalog-free resolver; None is accepted.
    assert select_launch_secrets(None, None) == {}
    assert select_launch_secrets(None, []) == {}


def test_select_launch_secrets_least_privilege(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_abc")
    monkeypatch.setenv("OTHER_SECRET", "nope")
    # Only the declared key is injected under its scoped name; an undeclared
    # env var is never leaked.
    env = select_launch_secrets(None, [{"STRIPE_KEY": "env:STRIPE_SECRET_KEY"}])
    assert env == {"STRIPE_KEY": "sk_test_abc"}


def test_select_launch_secrets_fails_on_unset_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    with pytest.raises(SecretError) as exc:
        select_launch_secrets(None, [{"STRIPE_KEY": "env:STRIPE_SECRET_KEY"}])
    # Message names both the scoped secret name and the missing env var.
    assert "STRIPE_KEY" in str(exc.value)
    assert "STRIPE_SECRET_KEY" in str(exc.value)


def test_select_launch_secrets_rejects_non_list() -> None:
    with pytest.raises(SecretError, match="must be null or a list"):
        select_launch_secrets(None, "stripe_key")


# --- 1Password `op://` references (inline) ------------------------------------


def test_select_launch_secrets_resolves_op_when_declared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        # `op read` prints the secret followed by a trailing newline.
        return subprocess.CompletedProcess(argv, 0, stdout="sk_op_secret\n", stderr="")

    monkeypatch.setattr("coga.config.subprocess.run", fake_run)
    env = select_launch_secrets(None, [{"STRIPE_KEY": "op://vault/stripe/key"}])
    # Trailing newline stripped, value otherwise untransformed.
    assert env == {"STRIPE_KEY": "sk_op_secret"}
    assert calls == [["op", "read", "op://vault/stripe/key"]]


def test_select_launch_secrets_op_missing_binary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(argv, **kwargs):
        raise FileNotFoundError("op")

    monkeypatch.setattr("coga.config.subprocess.run", fake_run)
    with pytest.raises(SecretError) as exc:
        select_launch_secrets(None, [{"STRIPE_KEY": "op://vault/stripe/key"}])
    msg = str(exc.value)
    # Names the key and reference; never a secret value (there is none).
    assert "STRIPE_KEY" in msg
    assert "op://vault/stripe/key" in msg
    assert "not installed" in msg


def test_select_launch_secrets_op_read_nonzero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(argv, **kwargs):
        return subprocess.CompletedProcess(
            argv, 1, stdout="", stderr="[ERROR] not signed in"
        )

    monkeypatch.setattr("coga.config.subprocess.run", fake_run)
    with pytest.raises(SecretError) as exc:
        select_launch_secrets(None, [{"STRIPE_KEY": "op://vault/stripe/key"}])
    msg = str(exc.value)
    assert "STRIPE_KEY" in msg
    assert "op://vault/stripe/key" in msg
    assert "not signed in" in msg


# --- 1Password CLI auth scrub --------------------------------------------------

_OP_AUTH_ENV = {
    "OP_SERVICE_ACCOUNT_TOKEN": "ops_token",
    "OP_CONNECT_TOKEN": "connect_token",
    "OP_CONNECT_HOST": "https://connect.example",
    "OP_SESSION_my": "personal_session",
}


def test_scrub_op_auth_env_drops_every_auth_var_and_keeps_the_rest() -> None:
    env = {**_OP_AUTH_ENV, "PATH": "/bin", "OP_BIOMETRIC_UNLOCK_ENABLED": "1"}
    scrubbed = scrub_op_auth_env(env)
    assert scrubbed == {"PATH": "/bin", "OP_BIOMETRIC_UNLOCK_ENABLED": "1"}
    # A copy: the caller's mapping (normally `os.environ`) is untouched.
    assert env["OP_SERVICE_ACCOUNT_TOKEN"] == "ops_token"


def test_build_launch_env_resolves_op_in_parent_then_scrubs_auth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key, value in _OP_AUTH_ENV.items():
        monkeypatch.setenv(key, value)
    seen: list[dict[str, object]] = []

    def fake_run(argv, **kwargs):
        # `op read` inherits the parent's own env: no scrubbed `env=` is passed,
        # and the parent still holds the token while it runs.
        seen.append(
            {
                "env": kwargs.get("env"),
                "token": os.environ.get("OP_SERVICE_ACCOUNT_TOKEN"),
            }
        )
        return subprocess.CompletedProcess(argv, 0, stdout="sk_op\n", stderr="")

    monkeypatch.setattr("coga.config.subprocess.run", fake_run)
    env = build_launch_env(None, [{"STRIPE_KEY": "op://vault/stripe/key"}])

    assert env["STRIPE_KEY"] == "sk_op"
    assert seen == [{"env": None, "token": "ops_token"}]
    assert not [key for key in env if key in _OP_AUTH_ENV]
    assert os.environ["OP_SERVICE_ACCOUNT_TOKEN"] == "ops_token"


def test_build_launch_env_scrubs_auth_from_an_explicit_base_env() -> None:
    env = build_launch_env(None, [], base_env={**_OP_AUTH_ENV, "HOME": "/h"})
    expected = {"HOME": "/h"}
    if os.name == "nt":
        expected["PYTHONIOENCODING"] = "utf-8"
    assert env == expected


def test_build_launch_env_honors_an_explicit_auth_destination(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Declaring an auth name as a destination is a visible, reviewable opt-in.
    monkeypatch.setenv("OP_SERVICE_ACCOUNT_TOKEN", "ops_token")
    monkeypatch.setenv("TASK_OP_SOURCE", "task_token")
    env = build_launch_env(
        None, [{"OP_SERVICE_ACCOUNT_TOKEN": "env:TASK_OP_SOURCE"}]
    )
    assert env["OP_SERVICE_ACCOUNT_TOKEN"] == "task_token"
    assert "TASK_OP_SOURCE" not in env


def test_build_launch_env_can_alias_the_token_under_another_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OP_SERVICE_ACCOUNT_TOKEN", "ops_token")
    env = build_launch_env(None, [{"TASK_OP_TOKEN": "env:OP_SERVICE_ACCOUNT_TOKEN"}])
    assert env["TASK_OP_TOKEN"] == "ops_token"
    assert "OP_SERVICE_ACCOUNT_TOKEN" not in env


def test_unsupported_version(tmp_path: Path) -> None:
    _write(tmp_path / "coga.toml", "version = 99\n")
    _write(tmp_path / "coga.local.toml", 'user = "marc"\n')
    with pytest.raises(ConfigError, match="Unsupported coga.toml version"):
        load_config(tmp_path)


def test_aliases_load_and_strip(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[aliases]\nchat = "  launch bootstrap/orient  "\n',
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    assert cfg.aliases == {"chat": "launch bootstrap/orient"}


def test_aliases_default_empty(repo: Path) -> None:
    cfg = load_config(repo)
    assert cfg.aliases == {}


def test_aliases_reject_non_string(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + "\n[aliases]\nchat = 42\n",
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match="aliases.chat must be a string"):
        load_config(repo)


def test_aliases_reject_empty_string(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + '\n[aliases]\nchat = "   "\n',
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match="aliases.chat is empty"):
        load_config(repo)


# --- [ticket.fields.*] -------------------------------------------------------


def test_ticket_fields_load_minimal(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + '\n[ticket.fields.docket]\ndescription = "USPTO docket number"\n',
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    assert "docket" in cfg.ticket_fields
    field = cfg.ticket_fields["docket"]
    assert field.description == "USPTO docket number"
    assert field.values is None
    assert field.default == ""
    assert field.required is False


def test_ticket_fields_preserve_declaration_order(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + (
            "\n[ticket.fields.docket]\ndescription = \"d\"\n"
            "\n[ticket.fields.application_number]\ndescription = \"a\"\n"
            "\n[ticket.fields.priority]\ndescription = \"p\"\n"
        ),
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    assert list(cfg.ticket_fields) == ["docket", "application_number", "priority"]


def test_ticket_fields_default_empty(repo: Path) -> None:
    cfg = load_config(repo)
    assert cfg.ticket_fields == {}


def test_ticket_fields_full_shape(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + (
            "\n[ticket.fields.priority]\n"
            'description = "triage tier"\n'
            'values = ["P0", "P1", "P2"]\n'
            'default = "P2"\n'
            "required = true\n"
        ),
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    field = cfg.ticket_fields["priority"]
    assert field.values == ("P0", "P1", "P2")
    assert field.default == "P2"
    assert field.required is True


@pytest.mark.parametrize("name", sorted(CANONICAL_TICKET_KEYS))
def test_ticket_fields_reject_reserved_name(repo: Path, name: str) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + f'\n[ticket.fields.{name}]\ndescription = "x"\n',
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match="canonical ticket frontmatter key"):
        load_config(repo)


def test_ticket_fields_reject_unsupported_key(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + (
            "\n[ticket.fields.docket]\n"
            'description = "d"\n'
            'kind = "string"\n'
        ),
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match="unsupported keys"):
        load_config(repo)


def test_ticket_fields_require_description(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8") + "\n[ticket.fields.docket]\n",
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match="description must be a non-empty string"):
        load_config(repo)


def test_ticket_fields_reject_empty_values_list(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + (
            "\n[ticket.fields.priority]\n"
            'description = "p"\n'
            "values = []\n"
        ),
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match="values must not be empty"):
        load_config(repo)


def test_ticket_fields_default_must_match_values(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + (
            "\n[ticket.fields.priority]\n"
            'description = "p"\n'
            'values = ["P0", "P1"]\n'
            'default = "P9"\n'
        ),
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match="not in declared values"):
        load_config(repo)


def test_ticket_fields_required_must_be_bool(repo: Path) -> None:
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + (
            "\n[ticket.fields.docket]\n"
            'description = "d"\n'
            'required = "yes"\n'
        ),
        encoding="utf-8", newline="\n",
    )
    with pytest.raises(ConfigError, match="required must be a boolean"):
        load_config(repo)


def test_extensions_freeform_passthrough(repo: Path) -> None:
    """`[extensions]` is a repo-owned namespace coga accepts verbatim — nested
    tables and arbitrary scalars pass through to `Config.extensions`."""
    (repo / "coga.toml").write_text(
        (repo / "coga.toml").read_text(encoding="utf-8")
        + (
            "\n[extensions]\n"
            "feature_flag = true\n"
            "\n[extensions.patent]\n"
            'calendar_id = "abc123@group.calendar.google.com"\n'
        ),
        encoding="utf-8", newline="\n",
    )
    cfg = load_config(repo)
    assert cfg.extensions["feature_flag"] is True
    assert (
        cfg.extensions["patent"]["calendar_id"]
        == "abc123@group.calendar.google.com"
    )


def test_extensions_absent_defaults_empty(repo: Path) -> None:
    assert load_config(repo).extensions == {}


def test_extensions_non_table_rejected(repo: Path) -> None:
    # insert as a top-level scalar (before any table header) so it's the
    # `[extensions]` section, not a key inside the trailing [agents.*] table
    text = (repo / "coga.toml").read_text(encoding="utf-8").replace(
        "version = 1", 'version = 1\nextensions = "nope"', 1
    )
    (repo / "coga.toml").write_text(text, encoding="utf-8", newline="\n")
    with pytest.raises(ConfigError, match=r"\[extensions\] must be a table"):
        load_config(repo)


def test_megalaunch_table_gets_migration_error(repo: Path) -> None:
    """The budget guard is gone; a leftover [megalaunch] table fails loud
    with the tailored removal message, not a generic unknown-key error."""
    with (repo / "coga.toml").open("a") as f:
        f.write("[megalaunch]\ndefault_token_budget = 20_000_000\n")

    with pytest.raises(ConfigError, match="budget guard was removed"):
        load_config(repo)


# --- [layout] contexts ---------------------------------------------------------


@pytest.fixture
def layout_repo(repo: Path) -> Path:
    """The `repo` fixture inside a real git checkout.

    `[layout]` paths anchor at the checkout root (`find_checkout_root`), so
    these tests need a `.git` to anchor against. The layout here is the *root*
    one — coga.toml sits at the checkout root — which is the case where
    `repo_root` and the checkout root coincide and the anchor is easiest to
    get wrong.
    """
    subprocess.run(
        ["git", "init", "-b", "main", str(repo)],
        check=True, capture_output=True, text=True, encoding="utf-8",
    )
    return repo


def _set_layout_contexts(repo: Path, value: str) -> None:
    with (repo / "coga.toml").open("a") as f:
        f.write(f'[layout]\ncontexts = "{value}"\n')


def test_layout_contexts_unset_keeps_default_location(repo: Path) -> None:
    """Byte-identical default: no key, no override, no checkout probe."""
    cfg = load_config(repo)
    assert cfg.contexts_dir is None
    assert cfg.contexts_root == repo / "contexts"


def test_explicit_contexts_root_can_be_named_skills(layout_repo: Path) -> None:
    directory = layout_repo / "skills"
    directory.mkdir()
    (directory / ".gitkeep").touch()
    _set_layout_contexts(layout_repo, "skills")
    assert load_config(layout_repo).contexts_root == directory


def test_layout_contexts_resolves_against_checkout_root(layout_repo: Path) -> None:
    (layout_repo / "docs" / "contexts").mkdir(parents=True)
    (layout_repo / "docs" / "contexts" / ".gitkeep").write_text("", encoding="utf-8", newline="\n")
    _set_layout_contexts(layout_repo, "docs/contexts")

    cfg = load_config(layout_repo)
    assert cfg.contexts_root == (layout_repo / "docs" / "contexts").resolve()


def test_layout_contexts_resolves_from_nested_coga_root(tmp_path: Path) -> None:
    """In the nested layout the anchor is still the checkout, not `coga/`.

    This is the whole point of anchoring at the checkout root: the same
    `docs/contexts` value must name `<checkout>/docs/contexts` here, not
    `<checkout>/coga/docs/contexts`.
    """
    subprocess.run(
        ["git", "init", "-b", "main", str(tmp_path)],
        check=True, capture_output=True, text=True, encoding="utf-8",
    )
    coga_os = tmp_path / "coga"
    coga_os.mkdir()
    _write(
        coga_os / "coga.toml",
        """
        version = 1

        [agents.claude]
        cli = "claude"
        file = "CLAUDE.md"
        mode = "local"

        [layout]
        contexts = "docs/contexts"
        """,
    )
    _write(coga_os / "coga.local.toml", "user = \"marc\"\n")
    (tmp_path / "docs" / "contexts").mkdir(parents=True)
    (tmp_path / "docs" / "contexts" / ".gitkeep").write_text("", encoding="utf-8", newline="\n")

    cfg = load_config(coga_os)
    assert cfg.contexts_root == (tmp_path / "docs" / "contexts").resolve()


def test_layout_contexts_cannot_contain_nested_coga_root(tmp_path: Path) -> None:
    subprocess.run(
        ["git", "init", "-b", "main", str(tmp_path)],
        check=True,
        capture_output=True,
        text=True, encoding="utf-8",
    )
    coga_os = tmp_path / "project" / "coga"
    coga_os.mkdir(parents=True)
    _write(
        coga_os / "coga.toml",
        """
        version = 1

        [layout]
        contexts = "project"
        """,
    )
    _write(coga_os / "coga.local.toml", 'user = "marc"\n')

    with pytest.raises(ConfigError, match="contains the coga root"):
        load_config(coga_os)


def test_layout_contexts_missing_directory_fails_loud(layout_repo: Path) -> None:
    """A typo'd directory must not silently fall back to the packaged batteries."""
    _set_layout_contexts(layout_repo, "docs/contexs")
    with pytest.raises(ConfigError, match="does not exist"):
        load_config(layout_repo)


def test_layout_contexts_file_rejected(layout_repo: Path) -> None:
    (layout_repo / "docs").mkdir()
    (layout_repo / "docs" / "contexts").write_text("not a dir\n", encoding="utf-8", newline="\n")
    _set_layout_contexts(layout_repo, "docs/contexts")
    with pytest.raises(ConfigError, match="not a directory"):
        load_config(layout_repo)


def test_layout_contexts_checkout_root_rejected(layout_repo: Path) -> None:
    _set_layout_contexts(layout_repo, ".")
    with pytest.raises(ConfigError, match="git checkout root"):
        load_config(layout_repo)


def test_layout_contexts_symlink_to_checkout_root_rejected(
    layout_repo: Path,
) -> None:
    (layout_repo / "all").symlink_to(layout_repo, target_is_directory=True)
    _set_layout_contexts(layout_repo, "all")
    with pytest.raises(ConfigError, match="git checkout root"):
        load_config(layout_repo)


def test_layout_contexts_internal_symlink_rejected(layout_repo: Path) -> None:
    contexts = layout_repo / "docs" / "contexts"
    contexts.mkdir(parents=True)
    (contexts / ".gitkeep").write_text("", encoding="utf-8", newline="\n")
    (layout_repo / "knowledge").symlink_to(contexts, target_is_directory=True)
    _set_layout_contexts(layout_repo, "knowledge")

    with pytest.raises(ConfigError, match="traverses the symlink"):
        load_config(layout_repo)


def test_layout_contexts_git_pathspec_metacharacters_rejected(
    layout_repo: Path,
) -> None:
    _set_layout_contexts(layout_repo, "docs/*")
    with pytest.raises(ConfigError, match="Git pathspec metacharacters"):
        load_config(layout_repo)


def test_layout_contexts_git_administrative_directory_rejected(
    layout_repo: Path,
) -> None:
    _set_layout_contexts(layout_repo, ".git/contexts")
    with pytest.raises(ConfigError, match="administrative directory"):
        load_config(layout_repo)


def test_layout_contexts_nested_git_checkout_rejected(layout_repo: Path) -> None:
    nested = layout_repo / "vendor"
    subprocess.run(
        ["git", "init", "-q", "-b", "main", str(nested)], check=True
    )
    (nested / "contexts").mkdir()
    (nested / "contexts" / ".gitkeep").write_text("", encoding="utf-8", newline="\n")
    _set_layout_contexts(layout_repo, "vendor/contexts")
    with pytest.raises(ConfigError, match="nested git checkout"):
        load_config(layout_repo)












def test_layout_contexts_absolute_path_rejected(layout_repo: Path) -> None:
    _set_layout_contexts(layout_repo, (layout_repo / "absolute-contexts").as_posix())
    with pytest.raises(ConfigError, match="must be a relative path"):
        load_config(layout_repo)


def test_layout_contexts_escaping_checkout_rejected(
    layout_repo: Path, tmp_path: Path
) -> None:
    """`..` out of the checkout is rejected — that state could never be synced."""
    outside = tmp_path.parent / "outside-contexts"
    outside.mkdir(exist_ok=True)
    _set_layout_contexts(layout_repo, f"../{outside.name}")
    with pytest.raises(ConfigError, match="outside the git checkout"):
        load_config(layout_repo)


def test_layout_contexts_outside_git_checkout_rejected(repo: Path) -> None:
    """With no checkout there is no anchor, so the key fails loud rather than
    guessing one of the two layouts."""
    (repo / "docs" / "contexts").mkdir(parents=True)
    _set_layout_contexts(repo, "docs/contexts")
    with pytest.raises(ConfigError, match="not inside a git checkout"):
        load_config(repo)


def test_layout_contexts_empty_value_rejected(layout_repo: Path) -> None:
    _set_layout_contexts(layout_repo, "")
    with pytest.raises(ConfigError, match="non-empty string"):
        load_config(layout_repo)


def test_layout_unknown_key_rejected(layout_repo: Path) -> None:
    """`[layout]` is a fixed-schema table: a stray key fails load, so a repo
    never silently keeps a tree where it thought it had moved it."""
    with (layout_repo / "coga.toml").open("a") as f:
        f.write('[layout]\nworkflows = "docs/workflows"\n')
    with pytest.raises(ConfigError, match=r"\[layout\] in coga.toml has unknown"):
        load_config(layout_repo)


def test_layout_in_local_toml_rejected(layout_repo: Path) -> None:
    """Where contexts live is shared repo policy, not a machine-local one."""
    with (layout_repo / "coga.local.toml").open("a") as f:
        f.write('[layout]\ncontexts = "docs/contexts"\n')
    with pytest.raises(ConfigError, match=r"coga.local.toml has unknown"):
        load_config(layout_repo)


def test_layout_context_artifact_symlink_rejected(layout_repo: Path) -> None:
    contexts = layout_repo / "docs" / "contexts"
    context = contexts / "team" / "style"
    context.mkdir(parents=True)
    (contexts / ".gitkeep").write_text("", encoding="utf-8", newline="\n")
    (context / "SKILL.md").symlink_to(layout_repo / "absent.md")
    _set_layout_contexts(layout_repo, "docs/contexts")

    with pytest.raises(ConfigError, match="symlink"):
        load_config(layout_repo)


def test_layout_context_artifact_lookup_uses_filesystem_casing(layout_repo: Path) -> None:
    contexts = layout_repo / "docs" / "contexts"
    context = contexts / "team" / "style"
    (context / "skill.md").mkdir(parents=True)
    (contexts / ".gitkeep").write_text("", encoding="utf-8", newline="\n")
    _set_layout_contexts(layout_repo, "docs/contexts")

    if (context / "SKILL.md").is_dir():
        with pytest.raises(ConfigError, match="not a regular file"):
            load_config(layout_repo)
    else:
        assert load_config(layout_repo).contexts_root == contexts


def test_layout_ignored_context_scaffold_remains_allowed(layout_repo: Path) -> None:
    contexts = layout_repo / "docs" / "contexts"
    scaffold = contexts / "_template" / "SKILL.md"
    scaffold.parent.mkdir(parents=True)
    scaffold.write_text("scaffold\n", encoding="utf-8", newline="\n")
    (contexts / ".gitkeep").write_text("", encoding="utf-8", newline="\n")
    (layout_repo / ".gitignore").write_text("**/_template/\n", encoding="utf-8", newline="\n")
    _set_layout_contexts(layout_repo, "docs/contexts")
    assert load_config(layout_repo).contexts_root == contexts


def test_layout_contexts_cyclic_root_rejected(layout_repo: Path) -> None:
    (layout_repo / "loop").symlink_to("loop")
    _set_layout_contexts(layout_repo, "loop")
    # resolve(strict=False) can leave the loop unresolved on newer Python;
    # the subsequent symlink traversal check must still reject the root.
    with pytest.raises(ConfigError, match="cyclic symlink|traverses the symlink"):
        load_config(layout_repo)


# --- [upstream] checkouts ------------------------------------------------------


def _set_upstream_checkouts(repo: Path, value: str) -> None:
    with (repo / "coga.local.toml").open("a") as f:
        f.write(f"[upstream]\ncheckouts = {value}\n")


def test_upstream_checkouts_absent_is_empty(repo: Path) -> None:
    assert load_config(repo).upstream_checkouts == ()


def test_upstream_checkouts_parsed_to_absolute_paths(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`~` expands and each entry resolves; a path that is not on disk is
    kept, because the processor — not config load — decides what a moved
    client checkout means. Failing here would brick every command."""
    monkeypatch.setenv("HOME", str(repo))
    monkeypatch.setenv("USERPROFILE", str(repo))
    missing = repo / "not-on-disk" / "magicator"
    _set_upstream_checkouts(
        repo, f'["~/clients/multiply", "{missing.as_posix()}"]'
    )
    cfg = load_config(repo)
    assert cfg.upstream_checkouts == (
        (repo / "clients" / "multiply").resolve(),
        missing,
    )


def test_upstream_checkouts_must_be_absolute(repo: Path) -> None:
    """A relative entry would resolve against the launch cwd, so the same
    config could sweep different repositories from different directories."""
    _set_upstream_checkouts(repo, '["../clients/multiply"]')
    with pytest.raises(
        ConfigError, match=r"\[upstream\]\.checkouts\[0\] must be an absolute path"
    ):
        load_config(repo)


def test_upstream_checkouts_must_be_a_list(repo: Path) -> None:
    _set_upstream_checkouts(repo, '"/one/path"')
    with pytest.raises(ConfigError, match=r"\[upstream\]\.checkouts must be a list"):
        load_config(repo)


def test_upstream_checkouts_elements_must_be_strings(repo: Path) -> None:
    _set_upstream_checkouts(repo, f'["{repo.as_posix()}", 2]')
    with pytest.raises(
        ConfigError, match=r"\[upstream\]\.checkouts\[1\] must be a non-empty string"
    ):
        load_config(repo)


def test_upstream_unknown_key_rejected(repo: Path) -> None:
    with (repo / "coga.local.toml").open("a") as f:
        f.write('[upstream]\ncheckout = ["/one/path"]\n')
    with pytest.raises(
        ConfigError, match=r"\[upstream\] in coga.local.toml has unknown"
    ):
        load_config(repo)


def test_upstream_in_shared_toml_rejected(repo: Path) -> None:
    """Checkout paths are machine-specific, so `[upstream]` is local-only."""
    with (repo / "coga.toml").open("a") as f:
        f.write('[upstream]\ncheckouts = ["/one/path"]\n')
    with pytest.raises(ConfigError, match=r"coga.toml has unknown key\(s\) \['upstream'\]"):
        load_config(repo)


@pytest.mark.parametrize("shared,local", [(None, None), (False, None), (True, False), (False, True)])
def test_retired_telemetry_table_still_loads(repo, shared, local):
    """phone-home is gone; configs written by an earlier init keep loading."""
    for filename, value in (("coga.toml",shared),("coga.local.toml",local)):
        if value is not None:
            p = repo/filename
            p.write_text(p.read_text(encoding="utf-8")+f"\n[telemetry]\nenabled = {str(value).lower()}\n", encoding="utf-8", newline="\n")
    cfg = load_config(repo)
    assert not hasattr(cfg, "telemetry_enabled")
    assert cfg.slack_enabled is True


@pytest.mark.parametrize("filename", ["coga.toml", "coga.local.toml"])
@pytest.mark.parametrize("invalid", ['telemetry = false\n', '[telemetry]\nenabled = "false"\n', '[telemetry]\nenabled = 1\n', '[telemetry]\nendpoint = "bad"\n'])
def test_telemetry_schema_rejects_invalid_both_layers(repo, filename, invalid):
    p = repo/filename
    p.write_text(invalid+p.read_text(encoding="utf-8") if not invalid.startswith("[") else p.read_text(encoding="utf-8")+"\n"+invalid, encoding="utf-8", newline="\n")
    with pytest.raises(ConfigError, match="telemetry"):
        load_config(repo)


def test_telemetry_invalid_shared_not_hidden_by_local(repo):
    p = repo/"coga.toml"
    p.write_text(p.read_text(encoding="utf-8")+'\n[telemetry]\nenabled = "bad"\n', encoding="utf-8", newline="\n")
    p = repo/"coga.local.toml"
    p.write_text(p.read_text(encoding="utf-8")+'\n[telemetry]\nenabled = true\n', encoding="utf-8", newline="\n")
    with pytest.raises(ConfigError, match="telemetry"):
        load_config(repo)


@pytest.mark.parametrize("value", [0, 1, 14, 30])
def test_recurring_idle_days(repo: Path, value: int) -> None:
    assert load_config(repo).recurring_idle_days == 14
    with (repo / "coga.toml").open("a") as stream:
        stream.write(f"\n[recurring]\nidle_days = {value}\n")
    assert load_config(repo).recurring_idle_days == value


@pytest.mark.parametrize("value", ['true', '-1', '1.5', '"14"', '[]'])
def test_recurring_idle_days_rejects_invalid(repo: Path, value: str) -> None:
    with (repo / "coga.toml").open("a") as stream:
        stream.write(f"\n[recurring]\nidle_days = {value}\n")
    with pytest.raises(ConfigError, match="non-negative int"):
        load_config(repo)


@pytest.mark.parametrize("filename, table", [
    ("coga.local.toml", "[recurring]\nidle_days = 7"),
    ("coga.toml", "[recurring]\nidle_day = 7"),
])
def test_recurring_rejects_local_policy_and_unknown_keys(repo: Path, filename: str, table: str) -> None:
    with (repo / filename).open("a") as stream:
        stream.write(f"\n{table}\n")
    with pytest.raises(ConfigError, match="recurring"):
        load_config(repo)


@pytest.mark.parametrize("file", ["coga.toml", "coga.local.toml"])
@pytest.mark.parametrize(("old", "new"), [
    ("idle_timeout", "liveness_interval"), ("max_session", "session_limit"),
])
def test_removed_launch_keys(repo: Path, file: str, old: str, new: str) -> None:
    with (repo / file).open("a") as stream:
        stream.write(f"\n[launch]\nunknown = true\n{new} = 1\n{old} = 2\n")
    with pytest.raises(ConfigError, match=new):
        load_config(repo)


@pytest.mark.parametrize("value", ["inf", "nan", "'later'", "false"])
def test_malformed_queue_budget(repo: Path, value: str) -> None:
    with (repo / "coga.toml").open("a") as stream:
        stream.write(f"\n[launch]\nmegalaunch_task_budget = {value}\n")
    with pytest.raises(ConfigError, match="megalaunch_task_budget"):
        load_config(repo)
