"""Shared validation and defaults for Coga CLI aliases."""

from __future__ import annotations

import shlex

from coga.config import ConfigError


# Names registered by ``coga.cli``. Alias validation uses this set without
# importing the command head, which keeps reusable config checks below the CLI
# layer. ``tests/test_aliases.py`` verifies that it matches Typer's registry.
BUILTIN_COMMANDS: frozenset[str] = frozenset(
    {
        "init",
        "uninstall",
        "create",
        "launch",
        "bump",
        "block",
        "owner",
        "delete",
        "mark",
        "recurring",
        "validate",
        "secret",
        "sync",
        "run",
    }
)


# Slug of the first-run onboarding ticket ``coga init`` seeds on an empty repo
# and prunes on a filled one. Shared by the ``build`` alias below, init's
# seed/prune step, and launch's missing-ticket explanation.
ONBOARDING_TASK = "coga-build"


# Aliases registered for every user, regardless of whether their ``coga.toml``
# has an ``[aliases]`` section. User aliases override matching defaults. This
# keeps ``coga chat`` discoverable and dispatchable in repos initialized before
# the defaults convention, or where the user dropped the section.
#
# ``dream`` is a default alias rather than a built-in command: a Dream run is an
# ordinary recurring task, and ``coga dream`` takes the same path as ``coga
# recurring launch dream``. ``build`` is similarly the first-run alias for
# ``launch coga-build``. ``skill-update`` and ``autoclose`` launch ordinary
# recurring tasks on demand; ``autoclose`` also reruns a completed period.
# ``pick`` is the short spelling for the interactive megalaunch picker.
# PR discussion aliases accept a short launch-argument block.
# launch-argument prompt block through the same argv rewrite. ``retire`` fronts
# the script command ticket ``bootstrap/retire``; its trailing ``--`` keeps
# ``--agent`` and ``--no-launch`` away from launch's own parser, so they reach
# the script's argv. ``slack`` fronts the script command ticket
# ``bootstrap/slack`` the same way, so ``--task``/``--message`` reach its script,
# and ``autofix-analyze`` fronts ``bootstrap/autofix-analyze`` so ``--agent`` and
# ``--dry-run`` reach the run-log replay.
# ``skill`` and ``skill-status`` both front ``bootstrap/skill-manage``: ``skill``
# runs the writers under ordinary launch, while ``skill-status`` launches the
# same script read-only and prepends the hidden ``--read-status`` operand, which
# the script uses to route to its reader and refuse writer operands (the child
# cannot otherwise see that it was dispatched read-only).
DEFAULT_ALIASES: dict[str, str] = {
    "ticket": "launch bootstrap/ticket --",
    "usage": "launch --read-only bootstrap/usage --",
    "status": "launch --read-only bootstrap/status --",
    "show": "launch --read-only bootstrap/show --",
    "chat": "launch bootstrap/orient",
    "dream": "recurring launch dream",
    "build": f"launch {ONBOARDING_TASK}",
    "skill-update": "recurring launch skill-update",
    "megalaunch": "launch bootstrap/megalaunch --",
    "pick": "launch bootstrap/megalaunch -- --pick",
    "resolve-conflicts": "launch bootstrap/resolve-conflicts",
    "address-pr-comments": "launch bootstrap/address-pr-comments",
    "unblock": "launch bootstrap/unblock --",
    "retire": "launch bootstrap/retire --",
    "promote-recurring": "launch bootstrap/recurring-promote --",
    "slack": "launch bootstrap/slack --",
    "autofix-analyze": "launch bootstrap/autofix-analyze --",
    "skill": "launch bootstrap/skill-manage --",
    "skill-status": "launch --read-only bootstrap/skill-manage -- --read-status",
}


# Former built-ins now fronted by a stateless script command ticket, mapped to
# that ticket's ref; an alias still targeting one gets the replacement expansion.
_RETIRED_BUILTINS: dict[str, str] = {
    "unblock": "bootstrap/unblock",
    "megalaunch": "bootstrap/megalaunch",
    "slack": "bootstrap/slack",
    "skill": "bootstrap/skill-manage",
    "ticket": "bootstrap/ticket",
}


def validate_aliases(aliases: dict[str, str]) -> None:
    """Reject aliases that collide with or target unknown built-in commands."""
    for name, expansion in aliases.items():
        if name in BUILTIN_COMMANDS:
            raise ConfigError(
                f"alias {name!r} collides with built-in command — rename it."
            )
        tokens = shlex.split(expansion)
        if not tokens:
            raise ConfigError(f"alias {name!r} expands to empty command")
        target = tokens[0]
        if target in _RETIRED_BUILTINS:
            raise ConfigError(
                f"alias {name!r} targets retired built-in {target}; "
                f"use launch {_RETIRED_BUILTINS[target]} -- followed by its arguments"
            )
        if target not in BUILTIN_COMMANDS:
            raise ConfigError(
                f"alias {name!r} expands to unknown command {target!r} "
                f"(known: {sorted(BUILTIN_COMMANDS)})"
            )
