"""Load packaged ticket and workflow-script code for unit tests.

Packaged code lives beside its owner under `src/coga/resources/templates/`
and is run as a script, never imported by core. Tests still want module
objects to call and monkeypatch. `load_packaged_module` loads one file by
path and registers it in `sys.modules` under a stable name, so string targets
such as `monkeypatch.setattr("packaged.megalaunch.spawn_agent_session", ...)`
and repeated loads see one module object.

`install()` (called from conftest) adds a `packaged.<name>` import finder for
the names in `PACKAGED_MODULES` and puts the Git script library on `sys.path`,
so tests import `ticket_git` exactly as the Git step scripts do.
"""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

TEMPLATES = Path(__file__).resolve().parents[1] / "src" / "coga" / "resources" / "templates" / "coga"
GIT_LIB = TEMPLATES / "bootstrap" / "workflows" / "_scripts" / "git" / "_lib"
PACKAGE = "packaged"

PACKAGED_MODULES: dict[str, tuple[str, ...]] = {
    "authoring": ("bootstrap", "ticket", "ticket.py"),
    "megalaunch": ("bootstrap", "megalaunch", "ticket.py"),
    "session_publish": ("bootstrap", "workflows", "_scripts", "git", "session-exit", "session_publish.py"),
    "slack": ("bootstrap", "slack", "ticket.py"),
    "blocker_reminders": ("recurring", "blocker-reminders", "ticket.py"),
    "blackboard_size": ("recurring", "blackboard-size", "ticket.py"),
    "autofix": ("recurring", "autofix", "ticket.py"),
    "autofix_draft": ("recurring", "autofix", "draft.py"),
    "blocker_checks": ("recurring", "blocker-checks", "ticket.py"),
    "blocker_checks_resolve": ("recurring", "blocker-checks", "resolve.py"),
    "validate_drift": ("recurring", "dream", "validate-drift", "run.py"),
    "cleanup_orphan_markers": ("recurring", "dream", "cleanup-orphan-markers", "run.py"),
    "migrate_step_scripts": ("bootstrap", "migrate-step-scripts", "ticket.py"),
    "migrate_in_progress": ("bootstrap", "migrate-in-progress", "ticket.py"),
    "migrate_removed_statuses": ("bootstrap", "migrate-removed-statuses", "ticket.py"),
    "migrate_recurring_state": ("bootstrap", "migrate-recurring-state", "ticket.py"),
}


def packaged_path(*parts: str) -> Path:
    """Source path of a packaged template file in this checkout."""
    return TEMPLATES.joinpath(*parts)


def load_packaged_module(*parts: str, name: str) -> ModuleType:
    """Load `templates/coga/<parts>` once, registered as `sys.modules[name]`."""
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    path = packaged_path(*parts)
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def packaged(name: str) -> ModuleType:
    """The packaged module registered as `packaged.<name>`."""
    return load_packaged_module(*PACKAGED_MODULES[name], name=f"{PACKAGE}.{name}")


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == PACKAGE:
            spec = importlib.machinery.ModuleSpec(PACKAGE, None, is_package=True)
            spec.submodule_search_locations = []
            return spec
        prefix = PACKAGE + "."
        if fullname.startswith(prefix) and fullname[len(prefix):] in PACKAGED_MODULES:
            location = packaged_path(*PACKAGED_MODULES[fullname[len(prefix):]])
            return importlib.util.spec_from_file_location(fullname, location)
        return None


def install() -> None:
    if not any(isinstance(finder, _Finder) for finder in sys.meta_path):
        sys.meta_path.insert(0, _Finder())
    if str(GIT_LIB) not in sys.path:
        sys.path.insert(0, str(GIT_LIB))
