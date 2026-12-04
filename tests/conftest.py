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


def _get_or_create_qapp() -> QApplication:
    inst = QApplication.instance()
    if inst is None:
        inst = QApplication([])
    return inst  # type: ignore[return-value]


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    return _get_or_create_qapp()


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Cleanly shut down Qt before Python interpreter teardown to prevent macOS/Windows PySide6 exit segfaults."""
    app = QApplication.instance()
    if app is not None:
        try:
            app.closeAllWindows()
            app.processEvents()
            app.quit()
            if hasattr(app, "shutdown"):
                app.shutdown()
        except Exception:
            pass
