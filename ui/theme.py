"""Modern light studio theme and crisp programmatic SVG icons for NetSeal-Next."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

try:
    from PySide6.QtSvg import QSvgRenderer
except ImportError:  # pragma: no cover
    QSvgRenderer = None  # type: ignore[assignment]


THEME_COLORS: dict[str, str] = {
    "bg_app": "#F8FAFC",
    "bg_panel": "#FFFFFF",
    "bg_subtle": "#F1F5F9",
    "bg_hover": "#F1F5F9",
    "bg_canvas": "#EEF2F6",
    "border": "#E2E8F0",
    "border_strong": "#CBD5E1",
    "text_primary": "#0F172A",
    "text_secondary": "#475569",
    "text_muted": "#64748B",
    "accent": "#D92626",
    "accent_hover": "#B91C1C",
    "accent_pressed": "#991B1B",
    "accent_soft": "#FEF2F2",
    "accent_border": "#FECACA",
    "selection": "#2563EB",
    "selection_soft": "#EFF6FF",
    "success": "#16A34A",
    "warning": "#D97706",
}


MODERN_LIGHT_QSS = """
/* === Global Base === */
QWidget {
    background-color: #F8FAFC;
    color: #0F172A;
    font-family: "PingFang SC", "Microsoft YaHei UI", "Segoe UI", "Hiragino Sans GB", sans-serif;
    font-size: 9pt;
    selection-background-color: #D92626;
    selection-color: #FFFFFF;
}

QMainWindow {
    background-color: #F8FAFC;
}

QDialog {
    background-color: #F8FAFC;
}

QLabel {
    background-color: transparent;
    color: #0F172A;
}

QLabel[role="muted"], QLabel[muted="true"] {
    color: #64748B;
}

QLabel[role="section"] {
    color: #334155;
    font-weight: 600;
}

/* === Menu Bar & Menus === */
QMenuBar {
    background-color: #FFFFFF;
    color: #1E293B;
    border-bottom: 1px solid #E2E8F0;
    padding: 2px 6px;
    spacing: 2px;
}

QMenuBar::item {
    background-color: transparent;
    padding: 5px 10px;
    border-radius: 6px;
}

QMenuBar::item:selected {
    background-color: #F1F5F9;
    color: #0F172A;
}

QMenuBar::item:pressed {
    background-color: #FEF2F2;
    color: #D92626;
}

QMenu {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    padding: 5px;
}

QMenu::item {
    padding: 6px 26px 6px 12px;
    border-radius: 5px;
    color: #1E293B;
}

QMenu::item:selected {
    background-color: #FEF2F2;
    color: #B91C1C;
}

QMenu::item:disabled {
    color: #94A3B8;
}

QMenu::separator {
    height: 1px;
    background-color: #E2E8F0;
    margin: 4px 8px;
}

/* === Toolbar === */
QToolBar {
    background-color: #FFFFFF;
    border: none;
    border-bottom: 1px solid #E2E8F0;
    padding: 4px 8px;
    spacing: 4px;
}

QToolBar::separator {
    width: 1px;
    background-color: #E2E8F0;
    margin: 4px 6px;
}

QToolButton {
    background-color: transparent;
    color: #334155;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 8px;
    font-weight: 500;
}

QToolButton:hover {
    background-color: #F1F5F9;
    border-color: #E2E8F0;
    color: #0F172A;
}

QToolButton:pressed {
    background-color: #E2E8F0;
}

QToolButton:checked {
    background-color: #FEF2F2;
    border-color: #FECACA;
    color: #D92626;
}

QToolButton:disabled {
    color: #94A3B8;
}

/* === Push Buttons === */
QPushButton {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 500;
    min-height: 20px;
}

QPushButton:hover {
    background-color: #F8FAFC;
    border-color: #94A3B8;
    color: #0F172A;
}

QPushButton:pressed {
    background-color: #F1F5F9;
}

QPushButton:focus {
    border-color: #D92626;
}

QPushButton:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}

QPushButton[primary="true"], QPushButton[variant="primary"] {
    background-color: #D92626;
    color: #FFFFFF;
    border: 1px solid #D92626;
    font-weight: 600;
}

QPushButton[primary="true"]:hover, QPushButton[variant="primary"]:hover {
    background-color: #B91C1C;
    border-color: #B91C1C;
}

QPushButton[primary="true"]:pressed, QPushButton[variant="primary"]:pressed {
    background-color: #991B1B;
    border-color: #991B1B;
}

QPushButton[primary="true"]:disabled, QPushButton[variant="primary"]:disabled {
    background-color: #FCA5A5;
    border-color: #FCA5A5;
    color: #FFFFFF;
}

QPushButton[variant="soft"] {
    background-color: #FEF2F2;
    color: #B91C1C;
    border: 1px solid #FECACA;
}

QPushButton[variant="soft"]:hover {
    background-color: #FEE2E2;
    border-color: #FCA5A5;
}

QPushButton[variant="ghost"] {
    background-color: transparent;
    border-color: transparent;
    color: #475569;
}

QPushButton[variant="ghost"]:hover {
    background-color: #F1F5F9;
    color: #0F172A;
}

/* === Inputs === */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 4px 8px;
    min-height: 22px;
}

QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover,
QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {
    border-color: #94A3B8;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1.5px solid #D92626;
    background-color: #FFFFFF;
}

QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}

QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {
    width: 18px;
    border: none;
    background-color: transparent;
}

QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background-color: #F1F5F9;
    border-radius: 3px;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 22px;
    border-left: 1px solid #E2E8F0;
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
    background-color: #F8FAFC;
}

QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 3px;
    selection-background-color: #FEF2F2;
    selection-color: #B91C1C;
    outline: none;
}

/* === CheckBox & RadioButton === */
QCheckBox, QRadioButton {
    background-color: transparent;
    spacing: 7px;
    color: #1E293B;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1.5px solid #94A3B8;
    background-color: #FFFFFF;
}

QCheckBox::indicator:hover {
    border-color: #D92626;
}

QCheckBox::indicator:checked {
    background-color: #D92626;
    border-color: #D92626;
    image: url("__CHECKMARK_SVG_URL__");
}

QCheckBox::indicator:checked:hover {
    background-color: #B91C1C;
    border-color: #B91C1C;
}

QCheckBox::indicator:checked:disabled {
    background-color: #FCA5A5;
    border-color: #FCA5A5;
}

QRadioButton::indicator {
    width: 16px;
    height: 16px;
    border-radius: 8px;
    border: 1.5px solid #94A3B8;
    background-color: #FFFFFF;
}

QRadioButton::indicator:checked {
    border: 5px solid #D92626;
    background-color: #FFFFFF;
}

/* === Sliders === */
QSlider::groove:horizontal {
    height: 5px;
    background-color: #E2E8F0;
    border-radius: 2.5px;
}

QSlider::sub-page:horizontal {
    background-color: #D92626;
    border-radius: 2.5px;
}

QSlider::handle:horizontal {
    width: 15px;
    height: 15px;
    margin: -5px 0;
    border-radius: 7.5px;
    background-color: #FFFFFF;
    border: 2px solid #D92626;
}

QSlider::handle:horizontal:hover {
    background-color: #FEF2F2;
}

/* === Tabs === */
QTabWidget::pane {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    top: -1px;
}

QTabBar {
    background-color: transparent;
}

QTabBar::tab {
    background-color: #F1F5F9;
    color: #475569;
    border: 1px solid #E2E8F0;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 6px 12px;
    margin-right: 3px;
    font-weight: 500;
}

QTabBar::tab:hover {
    background-color: #E2E8F0;
    color: #0F172A;
}

QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #D92626;
    border-color: #E2E8F0;
    font-weight: 600;
}

/* === GroupBox & Cards === */
QGroupBox {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    margin-top: 10px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: #1E293B;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 5px;
    background-color: #FFFFFF;
    color: #334155;
}

QFrame[card="true"] {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
}

/* === Lists, Trees & ScrollAreas === */
QListWidget, QTreeWidget, QTableWidget {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}

QListWidget::item, QTreeWidget::item {
    border-radius: 6px;
    padding: 5px 6px;
    color: #1E293B;
}

QListWidget::item:hover, QTreeWidget::item:hover {
    background-color: #F8FAFC;
}

QListWidget::item:selected, QTreeWidget::item:selected {
    background-color: #FEF2F2;
    color: #B91C1C;
    border: 1px solid #FECACA;
}

QScrollArea {
    background-color: transparent;
    border: none;
}

/* === Modern Thin Scrollbars === */
QScrollBar:vertical {
    background-color: transparent;
    width: 10px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background-color: #CBD5E1;
    border-radius: 4px;
    min-height: 28px;
}

QScrollBar::handle:vertical:hover {
    background-color: #94A3B8;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
    height: 0px;
}

QScrollBar:horizontal {
    background-color: transparent;
    height: 10px;
    margin: 2px;
}

QScrollBar::handle:horizontal {
    background-color: #CBD5E1;
    border-radius: 4px;
    min-width: 28px;
}

QScrollBar::handle:horizontal:hover {
    background-color: #94A3B8;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: none;
    width: 0px;
}

/* === Splitter & StatusBar === */
QSplitter::handle {
    background-color: #E2E8F0;
}

QSplitter::handle:horizontal {
    width: 1px;
}

QSplitter::handle:vertical {
    height: 1px;
}

QStatusBar {
    background-color: #FFFFFF;
    color: #475569;
    border-top: 1px solid #E2E8F0;
    padding: 2px 8px;
}

QStatusBar::item {
    border: none;
}

/* === Tooltip === */
QToolTip {
    background-color: #0F172A;
    color: #F8FAFC;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 8.5pt;
}
"""


_SVG_PATHS: dict[str, str] = {
    "undo": (
        '<path d="M9 14L4 9l5-5"/>'
        '<path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>'
    ),
    "redo": (
        '<path d="M15 14l5-5-5-5"/>'
        '<path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>'
    ),
    "save": (
        '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>'
        '<polyline points="17 21 17 13 7 13 7 21"/>'
        '<polyline points="7 3 7 8 15 8"/>'
    ),
    "open": (
        '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>'
    ),
    "copy": (
        '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>'
        '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>'
    ),
    "export": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="7 10 12 15 17 10"/>'
        '<line x1="12" y1="15" x2="12" y2="3"/>'
    ),
    "word": (
        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
        '<polyline points="14 2 14 8 20 8"/>'
        '<path d="M7.5 12.5l1.5 5 2-4 2 4 1.5-5"/>'
    ),
    "zoom_in": (
        '<circle cx="11" cy="11" r="7"/>'
        '<line x1="21" y1="21" x2="16.65" y2="16.65"/>'
        '<line x1="11" y1="8" x2="11" y2="14"/>'
        '<line x1="8" y1="11" x2="14" y2="11"/>'
    ),
    "zoom_out": (
        '<circle cx="11" cy="11" r="7"/>'
        '<line x1="21" y1="21" x2="16.65" y2="16.65"/>'
        '<line x1="8" y1="11" x2="14" y2="11"/>'
    ),
    "zoom_fit": (
        '<polyline points="15 3 21 3 21 9"/>'
        '<polyline points="9 21 3 21 3 15"/>'
        '<line x1="21" y1="3" x2="14" y2="10"/>'
        '<line x1="3" y1="21" x2="10" y2="14"/>'
    ),
    "keyboard": (
        '<rect x="2" y="5" width="20" height="14" rx="2"/>'
        '<line x1="6" y1="9" x2="6.01" y2="9"/>'
        '<line x1="10" y1="9" x2="10.01" y2="9"/>'
        '<line x1="14" y1="9" x2="14.01" y2="9"/>'
        '<line x1="18" y1="9" x2="18.01" y2="9"/>'
        '<line x1="6" y1="13" x2="6.01" y2="13"/>'
        '<line x1="18" y1="13" x2="18.01" y2="13"/>'
        '<line x1="9" y1="15" x2="15" y2="15"/>'
    ),
    "star": (
        '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 '
        '12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>'
    ),
    "text": (
        '<polyline points="4 7 4 4 20 4 20 7"/>'
        '<line x1="9" y1="20" x2="15" y2="20"/>'
        '<line x1="12" y1="4" x2="12" y2="20"/>'
    ),
    "arc_text": (
        '<path d="M4 17a8 8 0 0 1 16 0"/>'
        '<path d="M9.5 14L12 8.5 14.5 14"/>'
        '<line x1="10.2" y1="12.4" x2="13.8" y2="12.4"/>'
    ),
    "line": (
        '<line x1="4" y1="19" x2="20" y2="5"/>'
        '<circle cx="4" cy="19" r="1.5"/>'
        '<circle cx="20" cy="5" r="1.5"/>'
    ),
    "trash": (
        '<polyline points="3 6 5 6 21 6"/>'
        '<path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>'
        '<path d="M10 11v6"/>'
        '<path d="M14 11v6"/>'
        '<path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>'
    ),
    "add": (
        '<line x1="12" y1="5" x2="12" y2="19"/>'
        '<line x1="5" y1="12" x2="19" y2="12"/>'
    ),
    "aging": (
        '<circle cx="12" cy="12" r="8" stroke-dasharray="3 2.2"/>'
        '<circle cx="9.5" cy="10" r="1" fill="currentColor" stroke="none"/>'
        '<circle cx="14.5" cy="9" r="1.2" fill="currentColor" stroke="none"/>'
        '<circle cx="13" cy="14.5" r="1" fill="currentColor" stroke="none"/>'
        '<path d="M8.5 14.5l7-5"/>'
    ),
    "eye": (
        '<path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7-11-7-11-7z"/>'
        '<circle cx="12" cy="12" r="3"/>'
    ),
    "eye_off": (
        '<path d="M17.94 17.94A10.94 10.94 0 0 1 12 19c-7 0-11-7-11-7a21.8 21.8 0 0 1 5.06-5.94"/>'
        '<path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/>'
        '<line x1="1" y1="1" x2="23" y2="23"/>'
    ),
    "reset": (
        '<polyline points="1 4 1 10 7 10"/>'
        '<path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="7"/>'
        '<line x1="21" y1="21" x2="16.65" y2="16.65"/>'
    ),
    "help": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 2.5-3 4"/>'
        '<line x1="12" y1="17.5" x2="12.01" y2="17.5"/>'
    ),
    # Helpful extras
    "new": (
        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
        '<polyline points="14 2 14 8 20 8"/>'
        '<line x1="12" y1="11" x2="12" y2="17"/>'
        '<line x1="9" y1="14" x2="15" y2="14"/>'
    ),
    "image": (
        '<rect x="3" y="3" width="18" height="18" rx="2"/>'
        '<circle cx="8.5" cy="8.5" r="1.5"/>'
        '<polyline points="21 15 16 10 5 21"/>'
    ),
    "ruler": (
        '<path d="M3 7h18v10H3z"/>'
        '<line x1="7" y1="7" x2="7" y2="11"/>'
        '<line x1="11" y1="7" x2="11" y2="13"/>'
        '<line x1="15" y1="7" x2="15" y2="11"/>'
    ),
    "grid": (
        '<rect x="3" y="3" width="7" height="7"/>'
        '<rect x="14" y="3" width="7" height="7"/>'
        '<rect x="14" y="14" width="7" height="7"/>'
        '<rect x="3" y="14" width="7" height="7"/>'
    ),
    "lock": (
        '<rect x="5" y="11" width="14" height="10" rx="2"/>'
        '<path d="M8 11V7a4 4 0 0 1 8 0v4"/>'
    ),
    "unlock": (
        '<rect x="5" y="11" width="14" height="10" rx="2"/>'
        '<path d="M8 11V7a4 4 0 0 1 7.5-2"/>'
    ),
    "check": '<polyline points="20 6 9 17 4 12"/>',
    "close": (
        '<line x1="18" y1="6" x2="6" y2="18"/>'
        '<line x1="6" y1="6" x2="18" y2="18"/>'
    ),
}


_CHECKMARK_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" '
    'viewBox="0 0 16 16" fill="none">'
    '<path d="M3.2 8.3L6.6 11.7L12.8 4.5" stroke="#FFFFFF" stroke-width="2.4" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    "</svg>"
)


def _ensure_checkmark_svg_url() -> str:
    """Write a tiny crisp checkmark SVG to OS temp dir for Qt6 QSS checkbox indicators."""
    svg_path = Path(tempfile.gettempdir()) / "netseal_next_checkbox_check.svg"
    try:
        if not svg_path.exists() or svg_path.read_text(encoding="utf-8") != _CHECKMARK_SVG:
            svg_path.write_text(_CHECKMARK_SVG, encoding="utf-8")
    except OSError:
        return ""
    return svg_path.resolve().as_posix()


def _resolved_modern_qss() -> str:
    qss = MODERN_LIGHT_QSS
    if sys.platform == "darwin":
        qss = qss.replace("font-size: 9pt;", "font-size: 12px;")
    url = _ensure_checkmark_svg_url()
    if url:
        return qss.replace("__CHECKMARK_SVG_URL__", url)
    return qss.replace('    image: url("__CHECKMARK_SVG_URL__");\n', "")


def apply_modern_theme(app: QApplication) -> None:
    """Apply the clean modern light studio palette, typography, and QSS to QApplication."""
    app.setStyle("Fusion")

    if sys.platform == "darwin":
        base_font = QFont("PingFang SC", 12)
    else:
        base_font = QFont("Microsoft YaHei UI", 9)
    base_font.setStyleHint(QFont.StyleHint.SansSerif)
    app.setFont(base_font)

    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#F8FAFC"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#0F172A"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#F1F5F9"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#0F172A"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#F8FAFC"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#0F172A"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#1E293B"))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#D92626"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.Link, QColor("#D92626"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#94A3B8"))
    palette.setColor(
        QPalette.ColorGroup.Disabled,
        QPalette.ColorRole.Text,
        QColor("#94A3B8"),
    )
    palette.setColor(
        QPalette.ColorGroup.Disabled,
        QPalette.ColorRole.ButtonText,
        QColor("#94A3B8"),
    )
    app.setPalette(palette)
    app.setStyleSheet(_resolved_modern_qss())


def make_svg_icon(name: str, color: str = "#334155", size: int = 18) -> QIcon:
    """Create a crisp HiDPI programmatic SVG QIcon for toolbars and buttons."""
    body = _SVG_PATHS.get(name, '<circle cx="12" cy="12" r="7"/>')
    body = body.replace("currentColor", color)
    svg_markup = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.9" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )

    icon = QIcon()
    if QSvgRenderer is not None:
        renderer = QSvgRenderer(QByteArray(svg_markup.encode("utf-8")))
        if renderer.isValid():
            for dpr in (1.0, 1.5, 2.0):
                px_size = max(1, int(round(size * dpr)))
                pixmap = QPixmap(px_size, px_size)
                pixmap.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pixmap)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                renderer.render(painter, QRectF(0.0, 0.0, float(px_size), float(px_size)))
                painter.end()
                pixmap.setDevicePixelRatio(dpr)
                icon.addPixmap(pixmap)
            return icon

    # Minimal fallback if QtSvg is unavailable
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QColor(color))
    painter.drawEllipse(3, 3, max(2, size - 6), max(2, size - 6))
    painter.end()
    icon.addPixmap(pixmap)
    return icon
