"""Load the `bootstrap/skill-manage` command ticket's modules for tests.

`ticket.py` and `skill_update_pr.py` import their siblings by bare name, as a
launched script does. Tests share that one module identity: the stock
directory is on `sys.path`, `skill_manager` and `skill_update_pr` are the
ordinary bare-name modules, and `ticket.py` is loaded by path and imports
them. A monkeypatch on `skill_update_pr.update_skills` therefore reaches the
code `ticket.main` runs. `fork_modules` swaps in another copy and restores
the stock modules afterwards, as the recurring-promote fork tests do.
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace


SKILL_MANAGE_DIR = (
    Path(__file__).resolve().parents[1]
    / "src/coga/resources/templates/coga/bootstrap/skill-manage"
)
SIBLINGS = ("skill_manager", "skill_update_pr")
TICKET_MODULE = "coga_skill_manage_ticket"


def _load(directory: Path) -> SimpleNamespace:
    sys.path.insert(0, str(directory))
    try:
        manager = importlib.import_module("skill_manager")
        pr = importlib.import_module("skill_update_pr")
        spec = importlib.util.spec_from_file_location(TICKET_MODULE, directory / "ticket.py")
        assert spec is not None and spec.loader is not None
        ticket = importlib.util.module_from_spec(spec)
        sys.modules[TICKET_MODULE] = ticket
        spec.loader.exec_module(ticket)
    finally:
        sys.path.remove(str(directory))
    return SimpleNamespace(manager=manager, pr=pr, ticket=ticket)


def _stock() -> SimpleNamespace:
    for name in (*SIBLINGS, TICKET_MODULE):
        module = sys.modules.get(name)
        if module is not None and Path(module.__file__).parent != SKILL_MANAGE_DIR:
            raise RuntimeError(f"{name} is loaded from {module.__file__}, not the stock ticket")
    return _load(SKILL_MANAGE_DIR)


STOCK = _stock()
# Keep the stock directory importable by bare name for `monkeypatch.setattr`
# string targets such as "skill_update_pr.update_skills".
if str(SKILL_MANAGE_DIR) not in sys.path:
    sys.path.append(str(SKILL_MANAGE_DIR))


@contextmanager
def fork_modules(directory: Path) -> Iterator[SimpleNamespace]:
    """Load a copied directory's modules, then restore the stock ones."""
    saved: dict[str, ModuleType | None] = {
        name: sys.modules.pop(name, None) for name in (*SIBLINGS, TICKET_MODULE)
    }
    try:
        yield _load(directory)
    finally:
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
