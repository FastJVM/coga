"""Liveness limit resolution shared by recurring and queue callers."""
from __future__ import annotations

import math
import os

from coga.config import Config, ConfigError


def check_limit_environment() -> None:
    for old, new in (
        ("COGA_REPL_IDLE_TIMEOUT", "COGA_REPL_LIVENESS_INTERVAL"),
        ("COGA_REPL_MAX_SESSION", "COGA_REPL_SESSION_LIMIT"),
    ):
        if old in os.environ:
            raise ConfigError(f"{old} was replaced by {new}")


def _env_seconds(name: str) -> tuple[bool, float | None]:
    """Read a seconds value from env var `name`.

    Returns `(present, value)`: `present` is False when the var is unset (so
    the caller falls back to config/default); when set, `value` is the parsed
    seconds or None for a `<= 0`, non-finite, or unparseable value (an explicit
    "disarm this backstop"). The env override always wins over config when set —
    even to disarm — so a machine can turn a committed default off locally.
    """
    check_limit_environment()
    raw = os.environ.get(name)
    if raw is None:
        return False, None
    try:
        seconds = float(raw)
    except ValueError:
        return True, None
    if not math.isfinite(seconds) or seconds <= 0:
        return True, None
    return True, seconds


def resolve_liveness_interval(cfg: Config, *, default: float | None) -> float | None:
    """Resolve env > explicit config > the caller's idle default."""
    present, value = _env_seconds("COGA_REPL_LIVENESS_INTERVAL")
    if present:
        return value
    if cfg.launch_liveness_interval_present:
        return cfg.launch_liveness_interval
    return default


def resolve_session_limit(cfg: Config, *, default: float | None = None) -> float | None:
    """Resolve env > explicit config > the caller's default.

    Unattended recurring passes a default. Megalaunch passes none because
    its task budget already bounds each ticket.
    """
    present, value = _env_seconds("COGA_REPL_SESSION_LIMIT")
    if present:
        return value
    if cfg.launch_session_limit_present:
        return cfg.launch_session_limit
    return default


def resolve_task_budget(cfg: Config, *, default: float | None) -> float | None:
    name = "COGA_MEGALAUNCH_TASK_BUDGET"
    if name not in os.environ:
        return cfg.megalaunch_task_budget if cfg.megalaunch_task_budget_present else default
    try:
        seconds = float(os.environ[name])
    except ValueError:
        raise ConfigError(f"{name} must be finite seconds") from None
    if not math.isfinite(seconds):
        raise ConfigError(f"{name} must be finite seconds")
    return seconds if seconds > 0 else None


def wrap_after(limit: float) -> float:
    """Time to work before reserving the final ten minutes or half the cap."""
    return limit - min(600, limit / 2)
