"""Visual Start Screen Template Wall for NetSeal-Next."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.models import PRESET_LIBRARY, SealPreset
from ui.theme import make_svg_icon

if TYPE_CHECKING:
    from core.settings import AppSettings


_THUMB_CACHE: dict[str, QPixmap] = {}
_PREVIEW_SIZE = 148
_GALLERY_COLUMNS = 4

_FILTER_CATEGORIES: tuple[str, ...] = (
    "全部",
    "公章与合同",
    "财务与发票",
    "双语与民族",
    "名章与条形",
    "做旧与防伪",
)


def _preset_matches_filter(preset: SealPreset, filter_cat: str) -> bool:
    if filter_cat == "全部":
        return True
    doc = preset.document
    text_blob = f"{preset.name} {preset.category} {' '.join(preset.tags)}".lower()
    has_aging = bool(getattr(doc.aging, "enabled", False))
    has_anti = bool(getattr(doc.aging, "anti_counterfeit", False))

    if filter_cat == "做旧与防伪":
        return has_aging or has_anti or ("防伪" in text_blob) or ("做旧" in text_blob)
    if filter_cat == "公章与合同":
        return (
            preset.category in {"常用公章", "公章与合同"}
            or ("公章" in text_blob and "双语" not in text_blob)
            or ("合同" in text_blob)
        )
    if filter_cat == "财务与发票":
        return any(k in text_blob for k in ("财务", "发票", "业务", "税"))
    if filter_cat == "双语与民族":
        return (
            preset.category in {"双语/涉外", "民族文字"}
            or any(k in text_blob for k in ("双语", "中英", "维", "藏", "蒙", "民族"))
        )
    if filter_cat == "名章与条形":
        return (
            preset.category in {"方形/名章", "条形/事务"}
            or any(k in text_blob for k in ("名章", "私章", "方形", "条形", "受控", "日期"))
        )
    return True


def _preset_matches_query(preset: SealPreset, query: str) -> bool:
    q = query.strip().lower()
    if not q:
        return True
    haystack = " ".join(
        [
            preset.name,
            preset.category,
            preset.spec_label,
            preset.description,
            *preset.tags,
        ]
    ).lower()
    return all(token in haystack for token in q.split())


def _render_preset_thumbnail(preset: SealPreset) -> QPixmap:
    cached = _THUMB_CACHE.get(preset.id)
    if cached is not None and not cached.isNull():
        return cached

    from core.renderer import render_seal_qimage

    qimg = render_seal_qimage(
        preset.document,
        dpi=180,
        margin_mm=2.0,
        apply_aging=True,
    )
    pm = QPixmap.fromImage(qimg)
    if not pm.isNull():
        pm = pm.scaled(
            QSize(_PREVIEW_SIZE, _PREVIEW_SIZE),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        _THUMB_CACHE[preset.id] = pm
    return pm


def _feature_badge_for_preset(preset: SealPreset) -> tuple[str, str, str, str]:
    """Return (label, bg, border, fg) feature badge styling for a preset card."""
    doc = preset.document
    if getattr(doc.aging, "enabled", False):
        return ("含做旧效果", "#FEF3C7", "#FDE68A", "#B45309")
    if getattr(doc.aging, "anti_counterfeit", False):
        return ("含边线防伪纹", "#FEF2F2", "#FECACA", "#B91C1C")
    if preset.category in {"双语/涉外", "民族文字"}:
        return ("民族/双语", "#EFF6FF", "#BFDBFE", "#1D4ED8")
    return ("透明直出", "#ECFDF5", "#A7F3D0", "#047857")


class _PresetCard(QFrame):
    """Interactive visual seal gallery card."""

    clicked = Signal(object)

    def __init__(self, preset: SealPreset, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._preset = preset
        self.setObjectName("WelcomePresetCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"{preset.name} ({preset.spec_label})，点击立即改字")
        self.setToolTip(f"{preset.name} ({preset.spec_label})\n{preset.description}")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(200)
        self.setStyleSheet(
            """
            QFrame#WelcomePresetCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }
            QFrame#WelcomePresetCard:hover {
                border: 1.5px solid #D92626;
                background-color: #FFFDFD;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 10)
        layout.setSpacing(8)

        # Preview stage
        stage = QFrame(self)
        stage.setFixedHeight(_PREVIEW_SIZE + 14)
        stage.setStyleSheet(
            "background-color: #F8FAFC; border: 1px solid #F1F5F9; border-radius: 9px;"
        )
        stage_layout = QVBoxLayout(stage)
        stage_layout.setContentsMargins(6, 6, 6, 6)
        stage_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        thumb_lbl = QLabel(stage)
        thumb_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        thumb_lbl.setStyleSheet("background: transparent; border: none;")
        pm = _render_preset_thumbnail(preset)
        if not pm.isNull():
            thumb_lbl.setPixmap(pm)
        stage_layout.addWidget(thumb_lbl)
        layout.addWidget(stage)

        # Title + spec badge row
        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        title_lbl = QLabel(preset.name, self)
        title_lbl.setStyleSheet("font-size: 10pt; font-weight: 700; color: #0F172A;")
        title_lbl.setWordWrap(False)
        title_row.addWidget(title_lbl, 1)

        spec_lbl = QLabel(preset.spec_label, self)
        spec_lbl.setStyleSheet(
            "background-color: #F1F5F9; color: #475569; border: 1px solid #E2E8F0; "
            "border-radius: 4px; padding: 1px 6px; font-size: 8pt; font-weight: 600;"
        )
        title_row.addWidget(spec_lbl)
        layout.addLayout(title_row)

        # Description
        desc_lbl = QLabel(preset.description, self)
        desc_lbl.setStyleSheet("font-size: 8.5pt; color: #64748B;")
        desc_lbl.setWordWrap(True)
        desc_lbl.setMinimumHeight(32)
        desc_lbl.setMaximumHeight(36)
        layout.addWidget(desc_lbl)

        # Bottom badges + cue
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(6)
        feat_text, bg, bd, fg = _feature_badge_for_preset(preset)
        feat_lbl = QLabel(feat_text, self)
        feat_lbl.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            "border-radius: 9px; padding: 1px 8px; font-size: 8pt; font-weight: 600;"
        )
        bottom_row.addWidget(feat_lbl)
        bottom_row.addStretch(1)

        cue_lbl = QLabel("点击立即改字 →", self)
        cue_lbl.setStyleSheet("color: #D92626; font-size: 8.5pt; font-weight: 600;")
        bottom_row.addWidget(cue_lbl)
        layout.addLayout(bottom_row)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit(self._preset)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit(self._preset)
            event.accept()
            return
        super().keyPressEvent(event)


class WelcomeGalleryWidget(QWidget):
    """Visual start screen template wall inspired by NetSeal5, elevated for modern 4K displays."""

    presetChosen = Signal(object)
    legacyFileChosen = Signal(str)
    openFileRequested = Signal()
    newBlankRequested = Signal()
    startOnboardingRequested = Signal()
    startupPreferenceChanged = Signal(bool)

    def __init__(
        self,
        settings: Optional["AppSettings"] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._active_category: str = "全部"
        self._recent_paths: list[str] = []
        self.setAccessibleName("快速开始模板墙")

        self._build_ui()

        if settings is not None:
            self.set_show_on_startup(bool(getattr(settings, "show_welcome_on_startup", True)))
            self.refresh_recent_files(list(getattr(settings, "recent_files", [])))
        else:
            self.set_show_on_startup(True)
            self.refresh_recent_files([])

        self._rebuild_grid()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def refresh_recent_files(self, paths: list[str]) -> None:
        self._recent_paths = list(paths or [])
        while self._recent_chips_layout.count():
            item = self._recent_chips_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if not self._recent_paths:
            empty_lbl = QLabel("暂无最近打开文件", self)
            empty_lbl.setStyleSheet("color: #94A3B8; font-size: 8.5pt;")
            self._recent_chips_layout.addWidget(empty_lbl)
            return

        for raw_path in self._recent_paths[:5]:
            p = Path(raw_path)
            chip = QPushButton(p.name or raw_path, self)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setToolTip(f"打开最近文件：{raw_path}")
            chip.setAccessibleName(f"打开最近文件 {p.name}")
            chip.setStyleSheet(
                """
                QPushButton {
                    background-color: #F8FAFC;
                    color: #334155;
                    border: 1px solid #CBD5E1;
                    border-radius: 11px;
                    padding: 3px 10px;
                    font-size: 8.5pt;
                }
                QPushButton:hover {
                    background-color: #FEF2F2;
                    border-color: #FECACA;
                    color: #B91C1C;
                }
                """
            )
            chip.clicked.connect(lambda _c=False, fp=raw_path: self.legacyFileChosen.emit(fp))
            self._recent_chips_layout.addWidget(chip)

    def set_show_on_startup(self, checked: bool) -> None:
        self._startup_checkbox.blockSignals(True)
        self._startup_checkbox.setChecked(bool(checked))
        self._startup_checkbox.blockSignals(False)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- Top Hero Header ---
        header = QFrame(self)
        header.setStyleSheet(
            "QFrame { background-color: #FFFFFF; border-bottom: 1px solid #E2E8F0; }"
        )
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 16, 24, 16)
        header_layout.setSpacing(14)

        # App Logo (40x40)
        logo_lbl = QLabel(header)
        logo_lbl.setFixedSize(44, 44)
        logo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_lbl.setStyleSheet("background: transparent; border: none;")
        icon_path = Path(__file__).resolve().parent.parent / "assets" / "app_icon.png"
        if icon_path.is_file():
            pm = QPixmap(str(icon_path))
            if not pm.isNull():
                logo_lbl.setPixmap(
                    pm.scaled(
                        QSize(40, 40),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        header_layout.addWidget(logo_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QLabel("印章设计大师", header)
        title_lbl.setStyleSheet(
            "font-size: 14pt; font-weight: 700; color: #0F172A; border: none;"
        )
        subtitle_lbl = QLabel("一眼选定印章样式，30 秒完成改字与透明盖章", header)
        subtitle_lbl.setStyleSheet(
            "font-size: 9pt; color: #64748B; border: none;"
        )
        title_col.addWidget(title_lbl)
        title_col.addWidget(subtitle_lbl)
        header_layout.addLayout(title_col)

        header_layout.addStretch(1)

        # Search bar
        self._search_edit = QLineEdit(header)
        self._search_edit.setPlaceholderText("搜索印章样式、毫米规格或用途…")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.setMinimumWidth(240)
        self._search_edit.setMaximumWidth(320)
        self._search_edit.setAccessibleName("搜索印章模板")
        self._search_edit.textChanged.connect(self._rebuild_grid)
        header_layout.addWidget(self._search_edit)

        # Action buttons
        self._btn_tour = QPushButton("开始新手引导", header)
        self._btn_tour.setIcon(make_svg_icon("help", "#B91C1C", 16))
        self._btn_tour.setProperty("variant", "soft")
        self._btn_tour.setAccessibleName("开始新手引导")
        self._btn_tour.clicked.connect(self.startOnboardingRequested.emit)
        header_layout.addWidget(self._btn_tour)

        self._btn_open = QPushButton("打开本地文件", header)
        self._btn_open.setIcon(make_svg_icon("open", "#334155", 16))
        self._btn_open.setAccessibleName("打开本地项目或旧版印章文件")
        self._btn_open.clicked.connect(self.openFileRequested.emit)
        header_layout.addWidget(self._btn_open)

        self._btn_blank = QPushButton("进入画布", header)
        self._btn_blank.setIcon(make_svg_icon("add", "#FFFFFF", 16))
        self._btn_blank.setProperty("variant", "primary")
        self._btn_blank.setAccessibleName("直接进入画布编辑")
        self._btn_blank.clicked.connect(self.newBlankRequested.emit)
        header_layout.addWidget(self._btn_blank)

        root.addWidget(header)

        # --- Category Filter Bar ---
        filter_bar = QWidget(self)
        filter_bar.setStyleSheet("background-color: #F8FAFC;")
        filter_layout = QHBoxLayout(filter_bar)
        filter_layout.setContentsMargins(24, 14, 24, 8)
        filter_layout.setSpacing(8)

        self._cat_group = QButtonGroup(self)
        self._cat_group.setExclusive(True)
        for idx, cat_name in enumerate(_FILTER_CATEGORIES):
            pill = QPushButton(cat_name, filter_bar)
            pill.setCheckable(True)
            pill.setChecked(idx == 0)
            pill.setCursor(Qt.CursorShape.PointingHandCursor)
            pill.setAccessibleName(f"筛选分类：{cat_name}")
            pill.setStyleSheet(
                """
                QPushButton {
                    background-color: #FFFFFF;
                    color: #475569;
                    border: 1px solid #CBD5E1;
                    border-radius: 15px;
                    padding: 5px 14px;
                    font-weight: 500;
                }
                QPushButton:hover {
                    border-color: #94A3B8;
                    color: #0F172A;
                }
                QPushButton:checked {
                    background-color: #D92626;
                    color: #FFFFFF;
                    border-color: #D92626;
                    font-weight: 600;
                }
                """
            )
            pill.clicked.connect(lambda _c=False, c=cat_name: self._set_category(c))
            self._cat_group.addButton(pill, idx)
            filter_layout.addWidget(pill)

        filter_layout.addStretch(1)
        self._count_lbl = QLabel("", filter_bar)
        self._count_lbl.setStyleSheet("color: #64748B; font-size: 8.5pt;")
        filter_layout.addWidget(self._count_lbl)

        root.addWidget(filter_bar)

        # --- Scrollable 4-Column Visual Gallery ---
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setStyleSheet("QScrollArea { background-color: #F8FAFC; border: none; }")

        self._grid_container = QWidget(self._scroll)
        self._grid_container.setStyleSheet("background-color: #F8FAFC;")
        self._grid_layout = QGridLayout(self._grid_container)
        self._grid_layout.setContentsMargins(24, 6, 24, 20)
        self._grid_layout.setHorizontalSpacing(14)
        self._grid_layout.setVerticalSpacing(14)

        self._scroll.setWidget(self._grid_container)
        root.addWidget(self._scroll, 1)

        # --- Bottom Footer Bar ---
        footer = QFrame(self)
        footer.setStyleSheet(
            "QFrame { background-color: #FFFFFF; border-top: 1px solid #E2E8F0; }"
        )
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(24, 10, 24, 10)
        footer_layout.setSpacing(10)

        recent_title = QLabel("最近打开：", footer)
        recent_title.setStyleSheet("color: #475569; font-weight: 600; border: none;")
        footer_layout.addWidget(recent_title)

        self._recent_chips_host = QWidget(footer)
        self._recent_chips_host.setStyleSheet("background: transparent;")
        self._recent_chips_layout = QHBoxLayout(self._recent_chips_host)
        self._recent_chips_layout.setContentsMargins(0, 0, 0, 0)
        self._recent_chips_layout.setSpacing(6)
        footer_layout.addWidget(self._recent_chips_host, 1)

        self._startup_checkbox = QCheckBox("启动时显示快速开始模板墙", footer)
        self._startup_checkbox.setAccessibleName("启动时显示快速开始模板墙")
        self._startup_checkbox.toggled.connect(self._on_startup_checkbox_toggled)
        footer_layout.addWidget(self._startup_checkbox)

        root.addWidget(footer)

    # ------------------------------------------------------------------
    # Internal Slots
    # ------------------------------------------------------------------

    def _set_category(self, category: str) -> None:
        self._active_category = category
        self._rebuild_grid()

    def _on_startup_checkbox_toggled(self, checked: bool) -> None:
        if self._settings is not None:
            self._settings.show_welcome_on_startup = bool(checked)
        self.startupPreferenceChanged.emit(bool(checked))

    def _rebuild_grid(self) -> None:
        while self._grid_layout.count():
            item = self._grid_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        query = self._search_edit.text() if hasattr(self, "_search_edit") else ""
        filtered = [
            p
            for p in PRESET_LIBRARY
            if _preset_matches_filter(p, self._active_category)
            and _preset_matches_query(p, query)
        ]
        self._count_lbl.setText(f"共 {len(filtered)} 套精选印章样式")

        if not filtered:
            empty = QLabel("未找到匹配的印章样式，可尝试清空搜索词或切换分类。", self._grid_container)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("color: #64748B; font-size: 10pt; padding: 48px;")
            self._grid_layout.addWidget(empty, 0, 0, 1, _GALLERY_COLUMNS)
            return

        for idx, preset in enumerate(filtered):
            card = _PresetCard(preset, self._grid_container)
            card.clicked.connect(self.presetChosen.emit)
            row = idx // _GALLERY_COLUMNS
            col = idx % _GALLERY_COLUMNS
            self._grid_layout.addWidget(card, row, col)

        for col in range(_GALLERY_COLUMNS):
            self._grid_layout.setColumnStretch(col, 1)
        self._grid_layout.setRowStretch((len(filtered) // _GALLERY_COLUMNS) + 1, 1)
