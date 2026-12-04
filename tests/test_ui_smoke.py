"""Offscreen Qt6 UI smoke tests for NetSeal-Next.

Verifies:
- MainWindow instantiation and core panels
- Clean 5-menu IA with ZERO empty menus, ZERO duplicate shortcuts, ZERO Ctrl+Space / Alt+Space / F5 hijacks
- Explicit physical unit suffixes on every numeric spinbox
- Preset switching + QUndoStack undo/redo
- 1-click ink aging toggle with immediate state effect
- Minority keyboard glyph labels (zero 'Button1' placeholders)
- Export dialog instantiation, defaults (transparent PNG, 600 DPI), and size grip
- Help dialog containing ONLY an OK button (no useless Cancel button)
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_APP_ROOT = Path(__file__).resolve().parent.parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QMessageBox,
    QPushButton,
    QSpinBox,
)

from core.assets import get_my_seals_dir, load_bundled_fonts
from core.models import PRESET_LIBRARY, ArcTextElement, HorizTextElement, get_preset
from core.settings import AppSettings
from ui.export_dialog import ExportDialog
from ui.main_window import MainWindow
from ui.minority_keyboard import MinorityKeyboardDialog
from ui.settings_dialog import SettingsDialog
from ui.theme import apply_modern_theme


# Ensure a full QApplication (subclass of QGuiApplication) exists before any
# other test file's fixture creates a bare QGuiApplication in the same session.
if QApplication.instance() is None:
    _SESSION_QAPP = QApplication([])
else:
    _SESSION_QAPP = QApplication.instance()


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    if isinstance(app, QApplication):
        apply_modern_theme(app)
    return app


@pytest.fixture(scope="session")
def bundled_fonts(qapp):
    return load_bundled_fonts()


def _make_isolated_settings(tmp_path: Path, show_welcome: bool = False, onboarding_done: bool = True) -> AppSettings:
    ini_path = tmp_path / "settings.ini"
    qs = QSettings(str(ini_path), QSettings.Format.IniFormat)
    settings = AppSettings(qsettings=qs)
    settings.show_welcome_on_startup = show_welcome
    settings.onboarding_completed = onboarding_done
    settings.sync()
    return settings


@pytest.fixture()
def main_window(qapp, bundled_fonts, tmp_path):
    settings = _make_isolated_settings(tmp_path, show_welcome=False, onboarding_done=True)
    win = MainWindow(bundled_fonts=bundled_fonts, settings=settings)
    yield win
    win._skip_close_prompt = True
    win.close()
    win.deleteLater()


def test_main_window_creation(main_window: MainWindow):
    assert main_window.canvas is not None
    assert main_window.inspector is not None
    assert main_window.asset_panel is not None
    assert main_window.doc.width_mm == 42.0
    assert main_window.doc.height_mm == 42.0
    assert main_window.asset_panel.preset_list.count() == len(PRESET_LIBRARY)
    assert len(PRESET_LIBRARY) >= 15
    assert "已自动跳过" in main_window.asset_panel.legacy_info_banner.text()


def test_menu_and_shortcut_hygiene(main_window: MainWindow):
    mb = main_window.menuBar()
    menus = [act.menu() for act in mb.actions() if act.menu() is not None]
    titles = [re.sub(r"\(&?[A-Za-z]\)", "", m.title()).replace("&", "").strip() for m in menus]
    assert titles == ["文件", "编辑", "视图", "工具", "帮助"]

    forbidden = {
        QKeySequence("Ctrl+Space").toString(QKeySequence.SequenceFormat.PortableText),
        QKeySequence("Alt+Space").toString(QKeySequence.SequenceFormat.PortableText),
        QKeySequence("F5").toString(QKeySequence.SequenceFormat.PortableText),
    }

    seen_shortcuts: dict[str, str] = {}
    seen_actions = set()

    for menu in menus:
        real_actions = [a for a in menu.actions() if not a.isSeparator()]
        assert len(real_actions) > 0, f"Empty menu detected: {menu.title()}"
        for act in real_actions:
            assert act.statusTip().strip(), f"Action missing statusTip: {act.text()}"
            if act in seen_actions:
                continue
            seen_actions.add(act)
            for seq in act.shortcuts():
                key = seq.toString(QKeySequence.SequenceFormat.PortableText)
                if not key:
                    continue
                assert key not in forbidden, f"Forbidden shortcut {key} on {act.text()}"
                assert key not in seen_shortcuts, (
                    f"Duplicate shortcut {key} on {act.text()} and {seen_shortcuts[key]}"
                )
                seen_shortcuts[key] = act.text()


def test_inspector_spinboxes_have_unit_suffixes(main_window: MainWindow):
    valid_suffixes = (" mm", " °", " %", " dpi", " 条")
    spinboxes = list(main_window.inspector.findChildren(QDoubleSpinBox)) + list(
        main_window.inspector.findChildren(QSpinBox)
    )
    assert len(spinboxes) >= 16
    for sb in spinboxes:
        assert sb.suffix() in valid_suffixes, f"Spinbox {sb.objectName()!r} missing unit suffix: {sb.suffix()!r}"


def test_preset_switching_and_undo_redo(main_window: MainWindow):
    original_name = main_window.doc.name
    invoice_preset = get_preset("invoice_oval_40x30")
    assert invoice_preset is not None

    main_window.apply_preset_document(invoice_preset.create_document())
    assert main_window.doc.name == invoice_preset.document.name
    assert main_window.doc.width_mm == 40.0
    assert main_window.doc.height_mm == 30.0
    assert main_window.undo_stack.canUndo()

    main_window.undo_stack.undo()
    assert main_window.doc.name == original_name
    assert main_window.doc.width_mm == 42.0
    assert main_window.undo_stack.canRedo()

    main_window.undo_stack.redo()
    assert main_window.doc.name == invoice_preset.document.name
    assert main_window.doc.width_mm == 40.0


def test_one_click_aging_toggle(main_window: MainWindow):
    assert main_window.doc.aging.enabled is False
    assert main_window.aging_action.isChecked() is False

    # 1-click toggle from toolbar action immediately enables ink aging
    main_window.aging_action.trigger()
    assert main_window.doc.aging.enabled is True
    assert main_window.doc.aging.intensity > 0.0
    assert main_window.inspector.aging_enabled_cb.isChecked() is True
    # Toolbar Undo label stays concise while tooltip holds the full action name
    assert main_window.undo_action.text() == "撤销"
    assert "做旧" in main_window.undo_action.toolTip()

    # Undo cleanly reverts it
    main_window.undo_stack.undo()
    assert main_window.doc.aging.enabled is False
    assert main_window.aging_action.isChecked() is False
    assert main_window.redo_action.text() == "重做"
    assert "做旧" in main_window.redo_action.toolTip()


def test_minority_keyboard_glyph_labels(qapp, bundled_fonts):
    dlg = MinorityKeyboardDialog(bundled_fonts=bundled_fonts)
    try:
        buttons = dlg.findChildren(QPushButton)
        assert len(buttons) > 20
        for btn in buttons:
            text = btn.text().strip()
            assert "Button1" not in text
            assert not text.startswith("Button"), f"Placeholder button label found: {text!r}"
            assert (btn.accessibleName() or text), "Button missing accessibleName/text"
    finally:
        dlg.close()
        dlg.deleteLater()


def test_export_dialog_defaults_and_units(main_window: MainWindow):
    dlg = ExportDialog(main_window.doc, main_window)
    try:
        assert dlg.isSizeGripEnabled() is True
        assert dlg.transparent_cb.isChecked() is True
        assert dlg.dpi_spin.value() == 600
        assert dlg.dpi_spin.suffix() == " dpi"
        assert dlg.margin_spin.value() == 2.0
        assert dlg.margin_spin.suffix() == " mm"
        assert "42.0 × 42.0 mm" in dlg.metrics_label.text()
        # 600 DPI preset is checked by default; 300 DPI is neither checked nor autoDefault
        assert dlg._dpi_buttons[600].isChecked() is True
        assert dlg._dpi_buttons[300].isChecked() is False
        assert dlg._dpi_buttons[300].autoDefault() is False
    finally:
        dlg.close()
        dlg.deleteLater()


def test_inspector_horizontal_fit(main_window: MainWindow):
    container = main_window.inspector.widget()
    assert container is not None
    # Inspector content minimum width must comfortably fit within default 355px pane (minus scrollbar)
    assert container.minimumSizeHint().width() <= 335


def test_help_dialog_has_only_ok_button(main_window: MainWindow):
    dlg = main_window.build_help_dialog()
    try:
        buttons = dlg.standardButtons()
        assert buttons == QMessageBox.StandardButton.Ok
    finally:
        dlg.deleteLater()


def test_legacy_template_and_icon_integration(main_window: MainWindow):
    if main_window.asset_panel.legacy_list.count() == 0:
        pytest.skip("External legacy template/icon library not present in standalone checkout")
    assert main_window.asset_panel.legacy_list.count() == 197
    first_legacy_path = main_window.asset_panel.legacy_list.item(0).data(0x0100)  # Qt.UserRole
    assert first_legacy_path
    main_window.load_file(first_legacy_path)
    assert main_window.undo_stack.canUndo()
    assert main_window.banner.isHidden() is False

    # Switch to icon tab to populate 147 deduplicated icons and apply one
    main_window.asset_panel.tabs.setCurrentIndex(2)
    assert main_window.asset_panel.icon_list.count() == 147
    first_icon_path = main_window.asset_panel.icon_list.item(0).data(0x0100)
    main_window.apply_emblem_icon(first_icon_path)
    assert any(
        getattr(e, "emblem_type", None) == "icon" and getattr(e, "icon_path", "") == first_icon_path
        for e in main_window.doc.elements
    )


def test_current_file_cleared_on_preset_and_legacy_load(main_window: MainWindow):
    fake_json = Path("previous_project.json")

    main_window._current_file = fake_json
    invoice = get_preset("invoice_oval_40x30")
    assert invoice is not None
    main_window.apply_preset_document(invoice.create_document())
    assert main_window._current_file is None

    if main_window.asset_panel.legacy_list.count() > 0:
        main_window._current_file = fake_json
        first_legacy = main_window.asset_panel.legacy_list.item(0).data(0x0100)
        main_window.load_file(first_legacy)
        assert main_window._current_file is None

    main_window._current_file = fake_json
    main_window.new_document()
    assert main_window._current_file is None


def test_dirty_tracking_and_close_event(main_window: MainWindow, monkeypatch):
    assert main_window.undo_stack.isClean() is True
    assert not main_window.windowTitle().startswith("* ")

    main_window.aging_action.trigger()
    assert main_window.undo_stack.isClean() is False
    assert main_window.windowTitle().startswith("* ")

    # Clicking 取消 ignores the close event
    def _make_fake_exec(target_text: str):
        def _fake_exec(box: QMessageBox) -> int:
            for btn in box.buttons():
                if btn.text() == target_text:
                    box._test_clicked = btn  # type: ignore[attr-defined]
                    break
            return 0

        return _fake_exec

    monkeypatch.setattr(
        QMessageBox,
        "clickedButton",
        lambda box: getattr(box, "_test_clicked", None),
    )

    monkeypatch.setattr(QMessageBox, "exec", _make_fake_exec("取消"))
    ev_cancel = QCloseEvent()
    main_window.closeEvent(ev_cancel)
    assert ev_cancel.isAccepted() is False

    # Clicking 不保存 accepts the close event
    monkeypatch.setattr(QMessageBox, "exec", _make_fake_exec("不保存"))
    ev_discard = QCloseEvent()
    main_window.closeEvent(ev_discard)
    assert ev_discard.isAccepted() is True

    main_window.undo_stack.setClean()
    assert not main_window.windowTitle().startswith("* ")


def test_undo_coalescing_for_rapid_spinbox_edits(main_window: MainWindow):
    assert main_window.undo_stack.count() == 0
    assert main_window.doc.width_mm == 42.0

    for w in (43.0, 44.0, 45.0, 46.0):
        main_window.inspector.width_spin.setValue(w)

    assert main_window.doc.width_mm == 46.0
    assert main_window.undo_stack.count() == 1

    main_window.undo_stack.undo()
    assert main_window.doc.width_mm == 42.0


def test_multi_seal_yzf_switcher(main_window: MainWindow):
    if not get_my_seals_dir().is_dir():
        pytest.skip("External legacy My Seals directory not present in standalone checkout")
    matches = list(get_my_seals_dir().rglob("*长方形2版*.yzf"))
    assert matches, "Expected multi-seal fixture *长方形2版*.yzf under My Seals"
    multi_path = matches[0]

    assert main_window.multi_seal_bar.isHidden() is True
    main_window.load_file(str(multi_path))
    assert main_window.multi_seal_bar.isHidden() is False
    assert main_window.multi_seal_bar.combo.count() > 1

    first_name = main_window.doc.name
    main_window.multi_seal_bar.combo.setCurrentIndex(1)
    assert main_window.doc is not None
    assert main_window.undo_stack.undoText().startswith("切换印章：第 2/")

    # Switching back to a preset hides the multi-seal bar
    preset = get_preset("official_circle_42")
    assert preset is not None
    main_window.apply_preset_document(preset.create_document())
    assert main_window.multi_seal_bar.isHidden() is True
    assert first_name is not None


def test_layer_reorder_duplicate_and_extra_inspector_controls(main_window: MainWindow):
    # Default 42mm seal has [arc_main, emblem_star]
    initial_ids = [e.id for e in main_window.doc.elements]
    assert len(initial_ids) == 2

    # Move first layer down -> order swaps
    main_window.inspector.set_selected_element(initial_ids[0])
    main_window.inspector.move_down_btn.click()
    assert [e.id for e in main_window.doc.elements] == [initial_ids[1], initial_ids[0]]

    # Move it back up -> original order restored
    main_window.inspector.move_up_btn.click()
    assert [e.id for e in main_window.doc.elements] == initial_ids

    # Duplicate selected element -> element count increases by 1
    main_window.inspector.duplicate_elem_btn.click()
    assert len(main_window.doc.elements) == 3

    # Toggle ArcTextElement inward checkbox
    arc_elem = next(e for e in main_window.doc.elements if isinstance(e, ArcTextElement))
    main_window.inspector.set_selected_element(arc_elem.id)
    assert arc_elem.inward is False
    main_window.inspector.arc_inward_cb.setChecked(True)
    updated_arc = main_window.doc.get_element(arc_elem.id)
    assert isinstance(updated_arc, ArcTextElement) and updated_arc.inward is True

    # Adjust HorizTextElement max_width_mm spinbox
    invoice = get_preset("invoice_oval_40x30")
    assert invoice is not None
    main_window.apply_preset_document(invoice.create_document())
    horiz_elem = next(e for e in main_window.doc.elements if isinstance(e, HorizTextElement))
    main_window.inspector.set_selected_element(horiz_elem.id)
    main_window.inspector.horiz_max_width_spin.setValue(26.5)
    updated_horiz = main_window.doc.get_element(horiz_elem.id)
    assert isinstance(updated_horiz, HorizTextElement) and updated_horiz.max_width_mm == 26.5


def test_legacy_lyz_thumbnails_populated(main_window: MainWindow):
    if main_window.asset_panel.legacy_list.count() == 0:
        pytest.skip("External legacy Templates directory not present in standalone checkout")
    lyz_checked = 0
    for row in range(main_window.asset_panel.legacy_list.count()):
        item = main_window.asset_panel.legacy_list.item(row)
        path_str = str(item.data(0x0100) or "")
        if path_str.lower().endswith(".lyz"):
            assert not item.icon().isNull(), f"Missing thumbnail icon for {path_str}"
            lyz_checked += 1
    assert lyz_checked == 29


def test_welcome_gallery_startup_and_onboarding_tour_flow(qapp, bundled_fonts, tmp_path):
    ini_path = tmp_path / "fresh_user.ini"
    settings = AppSettings(qsettings=QSettings(str(ini_path), QSettings.Format.IniFormat))
    assert settings.show_welcome_on_startup is True
    assert settings.onboarding_completed is False

    win = MainWindow(bundled_fonts=bundled_fonts, settings=settings)
    try:
        # Default fresh startup opens WelcomeGalleryWidget (stack index 0)
        assert win.root_stack.currentIndex() == 0
        assert win.root_stack.currentWidget() is win.welcome_gallery

        # Picking a preset transitions to editor and auto-starts 5-step onboarding tour
        preset = get_preset("anti_counterfeit_round_42") or PRESET_LIBRARY[0]
        win.welcome_gallery.presetChosen.emit(preset)
        assert win.root_stack.currentIndex() == 1
        assert win.tour_overlay is not None
        assert win.tour_overlay.is_active() is True
        assert win.tour_overlay.current_index() == 0

        # Step through all 5 steps cleanly
        for expected_idx in range(1, 5):
            win.tour_overlay.next_step()
            assert win.tour_overlay.current_index() == expected_idx

        # Final next_step completes the tour & persists onboarding_completed=True
        win.tour_overlay.next_step()
        assert win.tour_overlay.is_active() is False
        assert settings.onboarding_completed is True

        # Re-entry 1: 帮助 -> 重新开启新手引导 restarts tour cleanly
        win.restart_tour_action.trigger()
        assert win.tour_overlay.is_active() is True
        assert win.tour_overlay.current_index() == 0
        win.tour_overlay.finish(completed=True)
        assert win.tour_overlay.is_active() is False

        # Re-entry 2: SettingsDialog -> 重新开启新手引导 signal restarts tour cleanly
        dlg = SettingsDialog(settings, parent=win)
        dlg.restartOnboardingRequested.connect(win.restart_onboarding_tour)
        try:
            dlg.restartOnboardingRequested.emit()
            assert win.tour_overlay.is_active() is True
            assert win.tour_overlay.current_index() == 0
        finally:
            dlg.close()
            dlg.deleteLater()
    finally:
        win._skip_close_prompt = True
        win.close()
        win.deleteLater()


def test_quick_fill_card_and_anti_counterfeit_toggle(main_window: MainWindow):
    # Quick-Fill card exposes text edits at top of inspector and edits seal live
    assert main_window.inspector.quick_text_section is not None
    assert len(main_window.inspector._quick_text_edits) >= 1
    first_elem_id, first_edit = next(iter(main_window.inspector._quick_text_edits.items()))
    first_edit.setText("星河未来科技集团有限公司")
    updated = main_window.doc.get_element(first_elem_id)
    assert isinstance(updated, (ArcTextElement, HorizTextElement))
    assert updated.text == "星河未来科技集团有限公司"

    # Border anti-counterfeit notches work independently of aging.enabled
    assert main_window.doc.aging.enabled is False
    assert main_window.doc.aging.anti_counterfeit is False
    main_window.inspector.anti_counterfeit_cb.setChecked(True)
    assert main_window.doc.aging.anti_counterfeit is True
    assert main_window.doc.aging.enabled is False
    main_window.inspector.anti_counterfeit_count_spin.setValue(16)
    assert main_window.doc.aging.anti_counterfeit_count == 16


def test_recent_files_submenu_populates_and_clears(main_window: MainWindow, tmp_path):
    # Starts empty
    assert main_window.settings.recent_files == []
    assert len(main_window.recent_menu.actions()) == 1
    assert main_window.recent_menu.actions()[0].isEnabled() is False

    # Save a temp project -> populates Recent Files submenu
    proj_path = tmp_path / "sample_seal.json"
    main_window._current_file = proj_path
    main_window.save_document()
    assert str(proj_path) in main_window.settings.recent_files
    labels = [a.text() for a in main_window.recent_menu.actions() if not a.isSeparator()]
    assert "sample_seal.json" in labels
    assert any("清空" in lbl for lbl in labels)

    # Clear recent files -> submenu returns to empty state
    main_window._clear_recent_files()
    assert main_window.settings.recent_files == []
    assert main_window.recent_menu.actions()[0].isEnabled() is False


def test_reference_image_underlay_and_export_isolation(main_window: MainWindow, qapp, tmp_path: Path):
    """Reference underlay displays on canvas with opacity/scale/offset/on_top and NEVER leaks into exports."""
    import numpy as np
    from PIL import Image
    from core.renderer import render_seal_pil

    main_window.show()
    qapp.processEvents()

    before_arr = np.array(render_seal_pil(main_window.doc, dpi=150, apply_aging=False))

    ref_png = tmp_path / "ref_sample.png"
    Image.new("RGBA", (120, 120), (0, 200, 80, 255)).save(ref_png)

    assert main_window.load_reference_image(str(ref_png)) is True
    state = main_window.canvas.get_reference_state()
    assert state["loaded"] is True
    assert state["visible"] is True
    assert main_window.toggle_reference_action.isEnabled()
    assert main_window.clear_reference_action.isEnabled()

    main_window.inspector.ref_opacity_spin.setValue(60)
    main_window.inspector.ref_scale_spin.setValue(115.0)
    main_window.inspector.ref_offset_x_spin.setValue(2.5)
    main_window.inspector.ref_offset_y_spin.setValue(-1.5)
    main_window.inspector.ref_rot_spin.setValue(12.0)
    main_window.inspector.ref_on_top_cb.setChecked(True)
    qapp.processEvents()

    state2 = main_window.canvas.get_reference_state()
    assert abs(float(state2["opacity"]) - 0.60) < 1e-6
    assert abs(float(state2["scale_pct"]) - 115.0) < 1e-6
    assert abs(float(state2["offset_x_mm"]) - 2.5) < 1e-6
    assert abs(float(state2["offset_y_mm"]) + 1.5) < 1e-6
    assert abs(float(state2["rotation_deg"]) - 12.0) < 1e-6
    assert state2["on_top"] is True

    main_window.canvas.grab()
    main_window.inspector.ref_on_top_cb.setChecked(False)
    main_window.canvas.grab()

    after_arr = np.array(render_seal_pil(main_window.doc, dpi=150, apply_aging=False))
    assert np.array_equal(before_arr, after_arr)

    main_window.clear_reference_image()
    assert main_window.canvas.get_reference_state()["loaded"] is False
    assert not main_window.toggle_reference_action.isEnabled()



