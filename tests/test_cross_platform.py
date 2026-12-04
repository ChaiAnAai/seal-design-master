"""Cross-platform (macOS / Linux / Windows) compatibility tests for font fallback & clipboard export."""

from __future__ import annotations

import os
from pathlib import Path
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

APP_ROOT = Path(__file__).resolve().parent.parent
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from PySide6.QtWidgets import QApplication

from core.exporter import _copy_png_via_qt_clipboard, copy_seal_to_clipboard, insert_into_word_or_wps
from core.models import create_default_document
from core.renderer import _select_available_family, render_seal_pil

if QApplication.instance() is None:
    _SESSION_QAPP = QApplication([])
else:
    _SESSION_QAPP = QApplication.instance()


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_macos_font_fallback_mapping() -> None:
    mac_fonts = {
        "Songti SC",
        "Kaiti SC",
        "STFangsong",
        "Heiti SC",
        "PingFang SC",
        "Helvetica Neue",
        "Geeza Pro",
        "Kailasa",
    }
    assert _select_available_family("SimSun", mac_fonts) == "Songti SC"
    assert _select_available_family("NSimSun", mac_fonts) == "Songti SC"
    assert _select_available_family("KaiTi", mac_fonts) == "Kaiti SC"
    assert _select_available_family("FangSong", mac_fonts) == "STFangsong"
    assert _select_available_family("SimHei", mac_fonts) == "Heiti SC"
    assert _select_available_family("Microsoft YaHei UI", mac_fonts) == "PingFang SC"
    assert _select_available_family("Arial", mac_fonts) == "Helvetica Neue"
    assert _select_available_family("Microsoft Uighur", mac_fonts) == "Geeza Pro"
    assert _select_available_family("Microsoft Himalaya", mac_fonts) == "Kailasa"


def test_windows_font_exact_match_preserved() -> None:
    win_fonts = {"SimSun", "KaiTi", "FangSong", "SimHei", "Microsoft YaHei UI", "Arial"}
    assert _select_available_family("SimSun", win_fonts) == "SimSun"
    assert _select_available_family("KaiTi", win_fonts) == "KaiTi"
    assert _select_available_family("Microsoft YaHei UI", win_fonts) == "Microsoft YaHei UI"


def test_qt_clipboard_png_fallback_preserves_alpha_and_dpi(qapp) -> None:
    from io import BytesIO

    doc = create_default_document()
    img = render_seal_pil(doc, dpi=300, margin_mm=2.0, apply_aging=False)
    buf = BytesIO()
    img.save(buf, format="PNG", dpi=(300, 300))
    png_bytes = buf.getvalue()

    info = {
        "ok": False,
        "width_px": img.width,
        "height_px": img.height,
        "width_mm": 46.0,
        "height_mm": 46.0,
        "dpi": 300,
        "formats": [],
    }
    try:
        res = _copy_png_via_qt_clipboard(png_bytes, img, info)
        assert res["ok"] is True
        assert "image/png" in res["formats"]

        mime = qapp.clipboard().mimeData()
        assert mime is not None
        assert mime.hasFormat("image/png")
        assert bytes(mime.data("image/png")) == png_bytes
    finally:
        qapp.clipboard().clear()


def test_macos_insert_word_graceful_fallback(qapp, monkeypatch) -> None:
    monkeypatch.setattr("core.exporter.sys.platform", "darwin")
    doc = create_default_document()
    try:
        ok, msg = insert_into_word_or_wps(doc, dpi=300)
        assert ok is False
        assert "⌘+V" in msg

        clip = copy_seal_to_clipboard(doc, dpi=300)
        assert clip["ok"] is True
        assert "image/png" in clip["formats"]
    finally:
        qapp.clipboard().clear()
