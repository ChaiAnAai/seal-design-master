"""Tests for mandatory 30-second UserAgreementDialog with scroll speed limiting."""

from __future__ import annotations

import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_APP_ROOT = Path(__file__).resolve().parent.parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QKeyEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from core.settings import AGREEMENT_VERSION, AppSettings
from ui.agreement_dialog import DEFAULT_REQUIRED_SECONDS, UserAgreementDialog
from ui.export_dialog import ExportDialog
from ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_settings(tmp_path: Path, name: str = "agreement.ini") -> AppSettings:
    qs = QSettings(str(tmp_path / name), QSettings.Format.IniFormat)
    qs.clear()
    return AppSettings(qs)


def test_agreement_settings_persistence(tmp_path: Path) -> None:
    s = _make_settings(tmp_path)
    assert not s.has_accepted_agreement(AGREEMENT_VERSION)
    assert s.agreement_accepted_version == ""
    s.accept_agreement(AGREEMENT_VERSION)
    assert s.has_accepted_agreement(AGREEMENT_VERSION)
    assert s.agreement_accepted_at != ""
    assert not s.has_accepted_agreement("2.0")
    s.reset_agreement()
    assert not s.has_accepted_agreement(AGREEMENT_VERSION)


def test_agreement_scroll_speed_limit_blocks_fast_jump(qapp: QApplication, tmp_path: Path) -> None:
    s = _make_settings(tmp_path, "throttle.ini")
    dlg = UserAgreementDialog(
        settings=s,
        read_only=False,
        required_seconds=DEFAULT_REQUIRED_SECONDS,
        require_active_window=False,
    )
    # Stop wall-clock QTimer so test drives reading progress deterministically on busy CI runners
    dlg._timer.stop()
    dlg.show()
    qapp.processEvents()

    sb = dlg.browser.verticalScrollBar()
    assert sb.maximum() > 50, "Agreement text should be scrollable"
    assert dlg.remaining_seconds == 30
    assert not dlg.consent_cb.isEnabled()
    assert not dlg.accept_btn.isEnabled()

    throttled_hits: list[bool] = []
    dlg.browser.scrollThrottled.connect(lambda: throttled_hits.append(True))

    # Attempt 1: Dragging scrollbar straight to bottom at t=0 must be clamped to 0
    sb.setValue(sb.maximum())
    qapp.processEvents()
    assert sb.value() == 0
    assert len(throttled_hits) >= 1
    assert not dlg.scroll_satisfied

    # Attempt 2: Pressing End key must be blocked
    end_ev = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_End, Qt.KeyboardModifier.NoModifier)
    dlg.browser.keyPressEvent(end_ev)
    assert sb.value() == 0

    # Attempt 3: After 5s of reading, downward scroll is strictly capped below bottom
    dlg.advance_reading_time(5.0, force_active=True)
    sb.setValue(sb.maximum())
    qapp.processEvents()
    assert 0 < sb.value() < sb.maximum()
    assert not dlg.scroll_satisfied
    assert not dlg.consent_cb.isEnabled()
    assert not dlg.accept_btn.isEnabled()

    # Upward scrolling is always allowed freely
    prev_val = sb.value()
    sb.setValue(max(0, prev_val - 20))
    assert sb.value() == max(0, prev_val - 20)

    # Rejecting does NOT accept agreement
    dlg.reject()
    dlg.close()
    dlg.deleteLater()
    qapp.processEvents()
    assert not s.has_accepted_agreement(AGREEMENT_VERSION)


def test_agreement_inactive_window_pauses_timer(qapp: QApplication, tmp_path: Path) -> None:
    s = _make_settings(tmp_path, "pause.ini")
    dlg = UserAgreementDialog(
        settings=s,
        read_only=False,
        required_seconds=30,
        require_active_window=True,
    )
    # Hidden/inactive window should pause countdown
    dlg.advance_reading_time(5.0, force_active=False)
    assert dlg.elapsed_seconds == 0.0
    assert dlg.remaining_seconds == 30
    dlg.reject()
    dlg.close()
    dlg.deleteLater()


def test_agreement_unlocks_only_after_30s_scroll_bottom_and_checkbox(
    qapp: QApplication, tmp_path: Path
) -> None:
    s = _make_settings(tmp_path, "unlock.ini")
    dlg = UserAgreementDialog(
        settings=s,
        read_only=False,
        required_seconds=30,
        require_active_window=False,
    )
    dlg._timer.stop()
    dlg.show()
    qapp.processEvents()

    # Finish full 30 seconds, but haven't scrolled to bottom yet -> still locked!
    dlg.advance_reading_time(30.0, force_active=True)
    assert dlg.time_satisfied
    assert not dlg.scroll_satisfied
    assert not dlg.consent_cb.isEnabled()
    assert not dlg.accept_btn.isEnabled()

    # Now scroll down to bottom (unlocked by rate-limited frontier)
    sb = dlg.browser.verticalScrollBar()
    sb.setValue(sb.maximum())
    qapp.processEvents()
    assert dlg.scroll_satisfied
    assert dlg.consent_cb.isEnabled()
    # Still cannot accept until checkbox is checked
    assert not dlg.accept_btn.isEnabled()

    # Check consent box -> accept button enables
    dlg.consent_cb.setChecked(True)
    assert dlg.accept_btn.isEnabled()

    # Click accept -> persists acceptance
    dlg.accept_btn.click()
    assert dlg.result() == UserAgreementDialog.DialogCode.Accepted
    assert s.has_accepted_agreement(AGREEMENT_VERSION)
    assert s.agreement_accepted_at != ""
    dlg.close()
    dlg.deleteLater()
    qapp.processEvents()


def test_agreement_readonly_mode_and_ui_integration(qapp: QApplication, tmp_path: Path) -> None:
    s = _make_settings(tmp_path, "readonly.ini")
    s.accept_agreement(AGREEMENT_VERSION)
    s.show_welcome_on_startup = False
    s.onboarding_completed = True

    ro_dlg = UserAgreementDialog(settings=s, read_only=True)
    ro_dlg.show()
    qapp.processEvents()
    sb = ro_dlg.browser.verticalScrollBar()
    sb.setValue(sb.maximum())
    assert sb.value() == sb.maximum()
    ro_dlg.accept()

    win = MainWindow(settings=s)
    win._skip_close_prompt = True
    assert hasattr(win, "agreement_action")
    assert "用户使用协议" in win.agreement_action.text()

    exp = ExportDialog(win.doc)
    assert "严禁伪造印章" in exp.compliance_footer_label.text()
    exp.close()
    win.close()
