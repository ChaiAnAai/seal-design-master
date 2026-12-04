"""Shared pytest configuration ensuring a single stable QApplication across all Qt tests."""

from __future__ import annotations

import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_APP_ROOT = Path(__file__).resolve().parent.parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

import pytest
from PySide6.QtWidgets import QApplication

# Keep a module-level strong reference so QApplication outlives all widgets at teardown
_SESSION_QAPP: QApplication | None = None


def _get_or_create_qapp() -> QApplication:
    global _SESSION_QAPP
    inst = QApplication.instance()
    if inst is None:
        _SESSION_QAPP = QApplication([])
        return _SESSION_QAPP
    if isinstance(inst, QApplication):
        _SESSION_QAPP = inst
        return inst
    return inst  # type: ignore[return-value]


_get_or_create_qapp()


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    return _get_or_create_qapp()
