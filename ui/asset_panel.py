"""Left-hand asset browser: curated presets, legacy templates (.lyz/.yzf), and emblem icon library."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.assets import (
    IconAsset,
    IconScanResult,
    LegacyTemplateAsset,
    LegacyTemplateScanResult,
    scan_icons,
    scan_legacy_templates,
)
from core.models import PRESET_LIBRARY, SealPreset
from ui.theme import make_svg_icon


_PRESET_ICON_CACHE: dict[str, QIcon] = {}
_ICON_PIXMAP_CACHE: dict[str, QIcon] = {}
_LEGACY_THUMB_CACHE: dict[str, QIcon] = {}
_YZF_BADGE_CACHE: dict[str, QIcon] = {}


def _make_yzf_shape_badge(shape_hint: str) -> QIcon:
    cached = _YZF_BADGE_CACHE.get(shape_hint)
    if cached is not None:
        return cached
    size = 36
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.fillRect(1, 1, size - 2, size - 2, QColor("#FFF5F5"))
    pen = QPen(QColor("#D92626"), 2.0)
    p.setPen(pen)
    if shape_hint == "oval":
        p.drawEllipse(QRectF(4.0, 8.0, 28.0, 20.0))
    elif shape_hint == "square":
        p.drawRect(QRectF(6.0, 6.0, 24.0, 24.0))
    elif shape_hint == "strip":
        p.drawRect(QRectF(3.0, 11.0, 30.0, 14.0))
    elif shape_hint == "triangle":
        poly = QPolygonF([QPointF(5.0, 7.0), QPointF(31.0, 7.0), QPointF(18.0, 30.0)])
        p.drawPolygon(poly)
    else:
        p.drawEllipse(QRectF(5.0, 5.0, 26.0, 26.0))
    p.setPen(QPen(QColor("#E2E8F0"), 1.0))
    p.drawRoundedRect(QRectF(0.5, 0.5, size - 1.0, size - 1.0), 5.0, 5.0)
    p.end()
    icon = QIcon(pix)
    _YZF_BADGE_CACHE[shape_hint] = icon
    return icon


def _infer_yzf_shape_hint(asset: LegacyTemplateAsset) -> str:
    name = f"{asset.display_name} {asset.category}"
    if "三角" in name:
        return "triangle"
    if "椭圆" in name or "发票" in name:
        return "oval"
    if "条" in name or "长方" in name or "受控" in name or "日期" in name or "竣工" in name:
        return "strip"
    if "方" in name or "名章" in name or "私章" in name:
        return "square"
    return "circle"


def _load_legacy_thumbnail(asset: LegacyTemplateAsset) -> QIcon:
    cached = _LEGACY_THUMB_CACHE.get(asset.id)
    if cached is not None:
        return cached

    if asset.extension.lower() == ".lyz":
        try:
            from core.legacy_parser import extract_legacy_thumbnail

            png_bytes = extract_legacy_thumbnail(asset.file_path)
            if png_bytes:
                pix = QPixmap()
                if pix.loadFromData(png_bytes):
                    scaled = pix.scaled(
                        36,
                        36,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    icon = QIcon(scaled)
                    _LEGACY_THUMB_CACHE[asset.id] = icon
                    return icon
        except Exception:
            pass

    icon = _make_yzf_shape_badge(_infer_yzf_shape_hint(asset))
    _LEGACY_THUMB_CACHE[asset.id] = icon
    return icon


def _render_preset_icon(preset: SealPreset) -> QIcon:
    cached = _PRESET_ICON_CACHE.get(preset.id)
    if cached is not None:
        return cached
    try:
        from core.renderer import render_seal_qimage

        qimg = render_seal_qimage(preset.document, dpi=96, margin_mm=1.5, apply_aging=False)
        if not qimg.isNull():
            pix = QPixmap.fromImage(qimg).scaled(
                56,
                56,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            icon = QIcon(pix)
            _PRESET_ICON_CACHE[preset.id] = icon
            return icon
    except Exception:
        pass
    return make_svg_icon("star", preset.document.color, 36)


def _load_emblem_icon(asset: IconAsset) -> QIcon:
    key = str(asset.file_path)
    cached = _ICON_PIXMAP_CACHE.get(key)
    if cached is not None:
        return cached
    pix = QPixmap(key)
    if not pix.isNull():
        scaled = pix.scaled(
            42,
            42,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        icon = QIcon(scaled)
    else:
        icon = make_svg_icon("star", "#64748B", 32)
    _ICON_PIXMAP_CACHE[key] = icon
    return icon


class AssetBrowserWidget(QWidget):
    """Tabbed left browser for 13 curated presets, 197 legacy templates, and 147 deduplicated icons."""

    presetSelected = Signal(object)  # SealDocument clone
    legacyTemplateRequested = Signal(str)  # absolute file path
    iconSelected = Signal(str)  # absolute icon file path

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("AssetBrowser")

        self._legacy_scan: LegacyTemplateScanResult = scan_legacy_templates()
        self._icon_scan: IconScanResult = scan_icons()
        self._icons_populated: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        # Live Chinese search bar
        search_row = QHBoxLayout()
        search_row.setSpacing(6)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索预设、旧版模板或徽标…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.addAction(
            make_svg_icon("search", "#64748B", 15),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self.search_edit.textChanged.connect(self._on_search_changed)
        search_row.addWidget(self.search_edit)
        layout.addLayout(search_row)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        self._build_presets_tab()
        self._build_legacy_tab()
        self._build_icons_tab()

        layout.addWidget(self.tabs, 1)

        self._refresh_presets()
        self._refresh_legacy_templates()

    # ------------------------------------------------------------------
    # Tab 1: 标准预设 (13 presets)
    # ------------------------------------------------------------------
    def _build_presets_tab(self) -> None:
        page = QWidget()
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(2, 6, 2, 2)
        vbox.setSpacing(6)

        tip = QLabel(f"共 {len(PRESET_LIBRARY)} 套标准毫米预设，单击立即应用")
        tip.setStyleSheet("color: #64748B; font-size: 12px; padding: 0 2px;")
        vbox.addWidget(tip)

        self.preset_list = QListWidget()
        self.preset_list.setObjectName("PresetList")
        self.preset_list.setIconSize(QSize(52, 52))
        self.preset_list.setSpacing(4)
        self.preset_list.setWordWrap(True)
        self.preset_list.itemClicked.connect(self._on_preset_clicked)
        vbox.addWidget(self.preset_list, 1)

        self.tabs.addTab(page, "标准预设")

    def _refresh_presets(self) -> None:
        query = self.search_edit.text().strip().lower()
        self.preset_list.clear()
        for preset in PRESET_LIBRARY:
            if query:
                haystack = " ".join(
                    [preset.name, preset.category, preset.spec_label, preset.description, *preset.tags]
                ).lower()
                if not all(part in haystack for part in query.split()):
                    continue
            label = f"{preset.name}\n{preset.spec_label} · {preset.category}"
            item = QListWidgetItem(_render_preset_icon(preset), label)
            item.setData(Qt.ItemDataRole.UserRole, preset.id)
            item.setToolTip(f"{preset.name} ({preset.spec_label})\n{preset.description}")
            item.setSizeHint(QSize(0, 64))
            self.preset_list.addItem(item)

    def _on_preset_clicked(self, item: QListWidgetItem) -> None:
        preset_id = item.data(Qt.ItemDataRole.UserRole)
        for preset in PRESET_LIBRARY:
            if preset.id == preset_id:
                self.presetSelected.emit(preset.create_document())
                return

    # ------------------------------------------------------------------
    # Tab 2: 旧版模板 (.lyz/.yzf)
    # ------------------------------------------------------------------
    def _build_legacy_tab(self) -> None:
        page = QWidget()
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(2, 6, 2, 2)
        vbox.setSpacing(6)

        self.legacy_info_banner = QLabel(
            f"已自动跳过 {self._legacy_scan.skipped_broken_count} 个损坏模板并合并 "
            f"{self._legacy_scan.skipped_duplicate_count} 组重复文件"
        )
        self.legacy_info_banner.setObjectName("InfoBanner")
        self.legacy_info_banner.setWordWrap(True)
        self.legacy_info_banner.setStyleSheet(
            "QLabel#InfoBanner {"
            "  background-color: #F1F5F9;"
            "  color: #475569;"
            "  border: 1px solid #E2E8F0;"
            "  border-radius: 6px;"
            "  padding: 6px 8px;"
            "  font-size: 12px;"
            "}"
        )
        vbox.addWidget(self.legacy_info_banner)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self.legacy_source_combo = QComboBox()
        self.legacy_source_combo.addItem("全部来源", "all")
        self.legacy_source_combo.addItem("系统模板 (.lyz)", "system")
        self.legacy_source_combo.addItem("我的印章 (.yzf)", "my_seals")
        self.legacy_source_combo.currentIndexChanged.connect(self._refresh_legacy_templates)

        self.legacy_cat_combo = QComboBox()
        self.legacy_cat_combo.addItem("全部分类", "全部")
        for cat in self._legacy_scan.categories:
            self.legacy_cat_combo.addItem(cat, cat)
        self.legacy_cat_combo.currentIndexChanged.connect(self._refresh_legacy_templates)

        filter_row.addWidget(self.legacy_source_combo, 1)
        filter_row.addWidget(self.legacy_cat_combo, 1)
        vbox.addLayout(filter_row)

        self.legacy_count_label = QLabel()
        self.legacy_count_label.setStyleSheet("color: #64748B; font-size: 12px; padding: 0 2px;")
        vbox.addWidget(self.legacy_count_label)

        self.legacy_list = QListWidget()
        self.legacy_list.setObjectName("LegacyTemplateList")
        self.legacy_list.setIconSize(QSize(36, 36))
        self.legacy_list.setSpacing(2)
        self.legacy_list.itemDoubleClicked.connect(self._on_legacy_item_activated)
        vbox.addWidget(self.legacy_list, 1)

        load_btn = QPushButton("加载选中旧版模板")
        load_btn.setIcon(make_svg_icon("open", "#334155", 14))
        load_btn.clicked.connect(self._on_load_selected_legacy)
        vbox.addWidget(load_btn)

        self.tabs.addTab(page, "旧版模板")

    def _filtered_legacy_assets(self) -> list[LegacyTemplateAsset]:
        query = self.search_edit.text().strip()
        src = self.legacy_source_combo.currentData()
        cat = self.legacy_cat_combo.currentData()

        if src == "system":
            pool = self._legacy_scan.system_templates
        elif src == "my_seals":
            pool = self._legacy_scan.my_seals
        else:
            pool = self._legacy_scan.templates

        items = pool
        if cat and cat != "全部":
            items = [t for t in items if t.category == cat]
        if query:
            items = [t for t in items if t.matches(query)]
        return items

    def _refresh_legacy_templates(self) -> None:
        items = self._filtered_legacy_assets()
        self.legacy_count_label.setText(f"共 {len(items)} 个有效模板，双击解析加载")
        self.legacy_list.clear()
        for asset in items:
            ext_tag = asset.extension.lstrip(".").upper()
            text = f"{asset.display_name}  [{ext_tag}]"
            item = QListWidgetItem(_load_legacy_thumbnail(asset), text)
            item.setData(Qt.ItemDataRole.UserRole, str(asset.file_path))
            item.setSizeHint(QSize(0, 44))
            item.setToolTip(
                f"{asset.display_name}\n"
                f"分类：{asset.category}\n"
                f"相对路径：{asset.relative_path}\n"
                f"大小：{asset.size_bytes:,} 字节（双击解析打开）"
            )
            self.legacy_list.addItem(item)

    def _on_legacy_item_activated(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self.legacyTemplateRequested.emit(str(path))

    def _on_load_selected_legacy(self) -> None:
        item = self.legacy_list.currentItem()
        if item is not None:
            self._on_legacy_item_activated(item)

    # ------------------------------------------------------------------
    # Tab 3: 徽标图库 (147 deduplicated PNGs)
    # ------------------------------------------------------------------
    def _build_icons_tab(self) -> None:
        page = QWidget()
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(2, 6, 2, 2)
        vbox.setSpacing(6)

        cat_row = QHBoxLayout()
        cat_row.setSpacing(6)
        self.icon_cat_combo = QComboBox()
        self.icon_cat_combo.addItem("全部徽标分类", "全部")
        for cat in self._icon_scan.categories:
            self.icon_cat_combo.addItem(cat, cat)
        self.icon_cat_combo.currentIndexChanged.connect(self._refresh_icons)
        cat_row.addWidget(self.icon_cat_combo, 1)

        self.icon_count_label = QLabel(f"{len(self._icon_scan)} 枚")
        self.icon_count_label.setStyleSheet("color: #64748B; font-size: 12px;")
        cat_row.addWidget(self.icon_count_label)
        vbox.addLayout(cat_row)

        self.icon_list = QListWidget()
        self.icon_list.setObjectName("IconLibraryList")
        self.icon_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.icon_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.icon_list.setMovement(QListWidget.Movement.Static)
        self.icon_list.setIconSize(QSize(42, 42))
        self.icon_list.setGridSize(QSize(78, 76))
        self.icon_list.setSpacing(4)
        self.icon_list.setWordWrap(True)
        self.icon_list.setFrameShape(QFrame.Shape.NoFrame)
        self.icon_list.itemClicked.connect(self._on_icon_clicked)
        vbox.addWidget(self.icon_list, 1)

        self.tabs.addTab(page, "徽标图库")

    def _refresh_icons(self) -> None:
        self._icons_populated = True
        query = self.search_edit.text().strip()
        cat = self.icon_cat_combo.currentData()
        matches = self._icon_scan.search(query=query, category=cat)
        self.icon_count_label.setText(f"{len(matches)} 枚")
        self.icon_list.clear()
        for asset in matches:
            item = QListWidgetItem(_load_emblem_icon(asset), asset.display_name)
            item.setData(Qt.ItemDataRole.UserRole, str(asset.file_path))
            item.setToolTip(f"{asset.display_name}（{asset.category}）\n点击替换/添加中心徽标")
            self.icon_list.addItem(item)

    def _on_icon_clicked(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self.iconSelected.emit(str(path))

    # ------------------------------------------------------------------
    # Search & Tab switching
    # ------------------------------------------------------------------
    def _on_tab_changed(self, index: int) -> None:
        if index == 2 and not self._icons_populated:
            self._refresh_icons()

    def _on_search_changed(self, _text: str) -> None:
        self._refresh_presets()
        self._refresh_legacy_templates()
        if self._icons_populated or self.tabs.currentIndex() == 2:
            self._refresh_icons()
