"""Resizable export & Word/WPS 1-click insertion dialog for NetSeal-Next."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.exporter import (
    copy_seal_to_clipboard,
    export_png,
    export_svg,
    insert_into_word_or_wps,
)
from core.models import SealDocument
from core.renderer import render_seal_qimage
from ui.theme import make_svg_icon


class _CheckerPreviewWidget(QFrame):
    """Transparent checkerboard preview widget displaying the rendered seal."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ExportPreviewFrame")
        self.setMinimumSize(280, 280)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._pixmap: Optional[QPixmap] = None
        self._transparent: bool = True

    def set_preview(self, pixmap: QPixmap, transparent: bool) -> None:
        self._pixmap = pixmap
        self._transparent = transparent
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = self.rect().adjusted(1, 1, -1, -1)
        if self._transparent:
            tile = 12
            light = QColor("#FFFFFF")
            dark = QColor("#E2E8F0")
            for y in range(rect.top(), rect.bottom(), tile):
                for x in range(rect.left(), rect.right(), tile):
                    is_dark = ((x // tile) + (y // tile)) % 2 == 1
                    painter.fillRect(x, y, tile, tile, dark if is_dark else light)
        else:
            painter.fillRect(rect, QColor("#FFFFFF"))

        if self._pixmap and not self._pixmap.isNull():
            avail = rect.adjusted(16, 16, -16, -16)
            scaled = self._pixmap.scaled(
                avail.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            px = rect.center().x() - scaled.width() // 2
            py = rect.center().y() - scaled.height() // 2
            painter.drawPixmap(px, py, scaled)

        painter.setPen(QColor("#CBD5E1"))
        painter.drawRect(rect)
        painter.end()


class ExportDialog(QDialog):
    """Resizable export dialog with live transparent preview, physical mm readout, and Word/WPS actions."""

    def __init__(
        self,
        doc: SealDocument,
        parent: Optional[QWidget] = None,
        default_dpi: Optional[int] = None,
        default_transparent: Optional[bool] = None,
    ) -> None:
        super().__init__(parent)
        self._doc = doc.clone()
        init_dpi = int(default_dpi) if default_dpi is not None else 600
        init_transparent = bool(default_transparent) if default_transparent is not None else True

        self.setWindowTitle("导出印章与 Word / WPS 盖章")
        self.setSizeGripEnabled(True)
        self.setMinimumSize(660, 440)
        self.resize(780, 500)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(12)

        body = QHBoxLayout()
        body.setSpacing(16)

        # Left column: live transparent preview + exact physical size readout
        left_col = QVBoxLayout()
        left_col.setSpacing(8)
        self.preview_widget = _CheckerPreviewWidget()
        left_col.addWidget(self.preview_widget, 1)

        self.metrics_label = QLabel()
        self.metrics_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.metrics_label.setWordWrap(True)
        self.metrics_label.setStyleSheet("color: #475569; font-size: 12px;")
        left_col.addWidget(self.metrics_label)
        body.addLayout(left_col, 5)

        # Right column: parameters + primary actions
        right_col = QVBoxLayout()
        right_col.setSpacing(10)

        settings_card = QFrame()
        settings_card.setObjectName("InspectorCard")
        form = QFormLayout(settings_card)
        form.setContentsMargins(12, 12, 12, 12)
        form.setSpacing(8)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        self._dpi_group = QButtonGroup(self)
        self._dpi_group.setExclusive(True)
        self._dpi_buttons: dict[int, QPushButton] = {}
        dpi_btn_qss = (
            "QPushButton {"
            "  background-color: #FFFFFF; color: #334155;"
            "  border: 1px solid #CBD5E1; border-radius: 6px;"
            "  padding: 5px 10px; font-weight: 500;"
            "}"
            "QPushButton:hover { border-color: #94A3B8; background-color: #F8FAFC; }"
            "QPushButton:checked {"
            "  background-color: #FEF2F2; color: #B91C1C;"
            "  border: 1.5px solid #D92626; font-weight: 700;"
            "}"
        )
        for preset_dpi in (300, 600, 1200):
            btn = QPushButton(f"{preset_dpi} DPI")
            btn.setCheckable(True)
            btn.setAutoDefault(False)
            btn.setDefault(False)
            btn.setStyleSheet(dpi_btn_qss)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setChecked(preset_dpi == init_dpi)
            btn.clicked.connect(lambda _c=False, d=preset_dpi: self.dpi_spin.setValue(d))
            self._dpi_group.addButton(btn, preset_dpi)
            self._dpi_buttons[preset_dpi] = btn
            preset_row.addWidget(btn)
        form.addRow("常用分辨率", preset_row)

        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(72, 2400)
        self.dpi_spin.setSingleStep(50)
        self.dpi_spin.setSuffix(" dpi")
        self.dpi_spin.setValue(init_dpi)
        self.dpi_spin.valueChanged.connect(self._on_dpi_changed)
        form.addRow("输出 DPI", self.dpi_spin)

        self.margin_spin = QDoubleSpinBox()
        self.margin_spin.setRange(0.0, 20.0)
        self.margin_spin.setSingleStep(0.5)
        self.margin_spin.setDecimals(1)
        self.margin_spin.setSuffix(" mm")
        self.margin_spin.setValue(2.0)
        self.margin_spin.valueChanged.connect(self._refresh_preview)
        form.addRow("四周留白", self.margin_spin)

        self.transparent_cb = QCheckBox("透明背景 PNG（推荐，直接盖在正文上方）")
        self.transparent_cb.setChecked(init_transparent)
        self.transparent_cb.toggled.connect(self._refresh_preview)
        form.addRow("背景模式", self.transparent_cb)

        self.aging_cb = QCheckBox("保留当前印泥做旧仿真效果")
        self.aging_cb.setChecked(bool(self._doc.aging.enabled))
        self.aging_cb.toggled.connect(self._refresh_preview)
        form.addRow("做旧仿真", self.aging_cb)

        right_col.addWidget(settings_card)

        # Primary action buttons
        paste_key = "⌘+V" if sys.platform == "darwin" else "Ctrl+V"
        self.copy_clipboard_btn = QPushButton(f"一键复制透明印章到剪贴板 ({paste_key} 粘入 Word/WPS)")
        self.copy_clipboard_btn.setObjectName("PrimaryButton")
        self.copy_clipboard_btn.setIcon(make_svg_icon("copy", "#FFFFFF", 16))
        self.copy_clipboard_btn.setMinimumHeight(38)
        self.copy_clipboard_btn.clicked.connect(self._on_copy_clipboard)
        right_col.addWidget(self.copy_clipboard_btn)

        insert_label = (
            "复制并指导粘贴到 Word / WPS / Pages"
            if sys.platform == "darwin"
            else "一键插入当前 Word / WPS 文档"
        )
        self.insert_word_btn = QPushButton(insert_label)
        self.insert_word_btn.setIcon(make_svg_icon("word", "#1D4ED8", 16))
        self.insert_word_btn.setMinimumHeight(34)
        self.insert_word_btn.clicked.connect(self._on_insert_word)
        right_col.addWidget(self.insert_word_btn)

        export_row = QHBoxLayout()
        export_row.setSpacing(8)
        self.export_png_btn = QPushButton("导出 PNG 图片…")
        self.export_png_btn.setIcon(make_svg_icon("export", "#334155", 16))
        self.export_png_btn.setMinimumHeight(34)
        self.export_png_btn.clicked.connect(self._on_export_png)

        self.export_svg_btn = QPushButton("导出矢量 SVG…")
        self.export_svg_btn.setIcon(make_svg_icon("save", "#334155", 16))
        self.export_svg_btn.setMinimumHeight(34)
        self.export_svg_btn.clicked.connect(self._on_export_svg)

        export_row.addWidget(self.export_png_btn)
        export_row.addWidget(self.export_svg_btn)
        right_col.addLayout(export_row)

        self.feedback_label = QLabel("")
        self.feedback_label.setWordWrap(True)
        self.feedback_label.setVisible(False)
        right_col.addWidget(self.feedback_label)
        right_col.addStretch(1)

        body.addLayout(right_col, 6)
        root.addLayout(body, 1)

        footer = QHBoxLayout()
        self.compliance_footer_label = QLabel(
            "合规提示：导出图形仅为普通平面图像，请仅用于学习、个人艺术章创作或已获书面授权场景，严禁伪造印章。"
        )
        self.compliance_footer_label.setStyleSheet("color: #64748B; font-size: 11.5px;")
        self.compliance_footer_label.setWordWrap(True)
        footer.addWidget(self.compliance_footer_label, 1)
        self.close_btn = QPushButton("关闭")
        self.close_btn.setAutoDefault(False)
        self.close_btn.setMinimumWidth(88)
        self.close_btn.clicked.connect(self.accept)
        footer.addWidget(self.close_btn)
        root.addLayout(footer)

        self.copy_clipboard_btn.setDefault(True)
        self.copy_clipboard_btn.setFocus()
        self._refresh_preview()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _effective_doc(self) -> SealDocument:
        doc = self._doc.clone()
        doc.aging.enabled = self.aging_cb.isChecked()
        if doc.aging.enabled and doc.aging.intensity <= 0.0:
            doc.aging.intensity = 38.0
        return doc

    def _on_dpi_changed(self, dpi: int) -> None:
        if dpi in self._dpi_buttons:
            self._dpi_buttons[dpi].setChecked(True)
        else:
            self._dpi_group.setExclusive(False)
            for btn in self._dpi_buttons.values():
                btn.setChecked(False)
            self._dpi_group.setExclusive(True)
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        dpi = self.dpi_spin.value()
        margin = self.margin_spin.value()
        transparent = self.transparent_cb.isChecked()

        total_w_mm = self._doc.width_mm + 2.0 * margin
        total_h_mm = self._doc.height_mm + 2.0 * margin
        px_w = max(1, int(round(total_w_mm / 25.4 * dpi)))
        px_h = max(1, int(round(total_h_mm / 25.4 * dpi)))

        self.metrics_label.setText(
            f"印章物理规格：{self._doc.width_mm:.1f} × {self._doc.height_mm:.1f} mm\n"
            f"导出像素：{px_w} × {px_h} px（含 {margin:.1f} mm 留白 @ {dpi} DPI）"
        )

        # Render preview at a responsive screen DPI for snappy dialog updates
        preview_dpi = min(dpi, 220)
        try:
            qimg = render_seal_qimage(
                self._effective_doc(),
                dpi=preview_dpi,
                margin_mm=margin,
                apply_aging=self.aging_cb.isChecked(),
            )
            self.preview_widget.set_preview(QPixmap.fromImage(qimg), transparent)
        except Exception as exc:
            self._show_feedback(f"预览渲染提示：{exc}", is_error=True)

    def _show_feedback(self, message: str, is_error: bool = False) -> None:
        bg = "#FEF2F2" if is_error else "#ECFDF5"
        fg = "#991B1B" if is_error else "#065F46"
        border = "#FECACA" if is_error else "#A7F3D0"
        self.feedback_label.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {border};"
            f"border-radius: 6px; padding: 8px 10px; font-size: 12px;"
        )
        self.feedback_label.setText(message)
        self.feedback_label.setVisible(True)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _on_copy_clipboard(self) -> None:
        try:
            info = copy_seal_to_clipboard(
                self._effective_doc(),
                dpi=self.dpi_spin.value(),
                transparent=self.transparent_cb.isChecked(),
                margin_mm=self.margin_spin.value(),
            )
            paste_key = "⌘+V" if sys.platform == "darwin" else "Ctrl+V"
            self._show_feedback(
                f"已复制透明印章到剪贴板（{info.get('width_px', '?')}×{info.get('height_px', '?')} px，"
                f"{info.get('dpi', self.dpi_spin.value())} DPI），在 Word / WPS 中按 {paste_key} 即可按真实毫米尺寸粘贴！"
            )
        except Exception as exc:
            self._show_feedback(f"复制到剪贴板失败：{exc}", is_error=True)

    def _on_insert_word(self) -> None:
        try:
            ok, msg = insert_into_word_or_wps(
                self._effective_doc(),
                target="auto",
                dpi=self.dpi_spin.value(),
            )
            self._show_feedback(msg, is_error=not ok)
        except Exception as exc:
            self._show_feedback(f"插入 Word / WPS 时发生异常：{exc}", is_error=True)

    def _on_export_png(self) -> None:
        default_name = f"{self._doc.name or '印章'}.png"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出 PNG 印章图片",
            default_name,
            "PNG 图片 (*.png)",
        )
        if not path:
            return
        try:
            info = export_png(
                self._effective_doc(),
                Path(path),
                dpi=self.dpi_spin.value(),
                transparent=self.transparent_cb.isChecked(),
                margin_mm=self.margin_spin.value(),
            )
            self._show_feedback(
                f"已导出 PNG：{Path(path).name}（{info['width_px']}×{info['height_px']} px，"
                f"{info['width_mm']:.1f}×{info['height_mm']:.1f} mm @ {info['dpi']} DPI）"
            )
        except Exception as exc:
            self._show_feedback(f"导出 PNG 失败：{exc}", is_error=True)

    def _on_export_svg(self) -> None:
        default_name = f"{self._doc.name or '印章'}.svg"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出矢量 SVG 印章",
            default_name,
            "SVG 矢量图 (*.svg)",
        )
        if not path:
            return
        try:
            export_svg(
                self._effective_doc(),
                Path(path),
                margin_mm=self.margin_spin.value(),
            )
            self._show_feedback(f"已导出矢量 SVG：{Path(path).name}")
        except Exception as exc:
            self._show_feedback(f"导出 SVG 失败：{exc}", is_error=True)
