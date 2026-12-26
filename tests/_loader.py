"""Load standalone integration submodules without importing Home Assistant."""

from __future__ import annotations

import importlib
from pathlib import Path
import sys
import types

PKG_NAME = "_uhppote_test_pkg"
PKG_DIR = Path(__file__).resolve().parent.parent / "custom_components" / "uhppote"


def load_modules():
    """Return (const, protocol, cards_store) modules."""
    if PKG_NAME not in sys.modules:
        pkg = types.ModuleType(PKG_NAME)
        pkg.__path__ = [str(PKG_DIR)]
        sys.modules[PKG_NAME] = pkg
    const = importlib.import_module(f"{PKG_NAME}.const")
    protocol = importlib.import_module(f"{PKG_NAME}.protocol")
    cards_store = importlib.import_module(f"{PKG_NAME}.cards_store")
    return const, protocol, cards_store


def load_activity_log():
    """Return standalone activity_log module without importing Home Assistant."""
    load_modules()
    return importlib.import_module(f"{PKG_NAME}.activity_log")
