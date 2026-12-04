"""Interactive vector seal canvas with mm rulers, inline editing, live aging preview, and drag-and-drop."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QFontMetrics,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPicture,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import QLineEdit, QWidget

from core.models import (
    ArcTextElement,
    EmblemElement,
    HorizTextElement,
    LineElement,
    SealDocument,
    SealElement,
    create_default_document,
)

_SUPPORTED_DROP_EXTS = {
    ".yzf",
    ".lyz",
    ".json",
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".bmp",
    ".webp",
}

_SELECTION_COLOR = QColor("#2563EB")
_SELECTION_FILL = QColor(37, 99, 235, 22)
_HANDLE_RADIUS = 5.5
_RULER_THICKNESS = 24
_BASE_PX_PER_MM = 7.5
_MIN_ZOOM = 0.25
_MAX_ZOOM = 8.0
_AGING_MARGIN_MM = 2.0


def _get_renderers():
    from core.renderer import render_seal_on_painter, render_seal_qimage

    return render_seal_on_painter, render_seal_qimage


def _normalize_angle_delta(delta: float) -> float:
    """Wrap angle difference to [-180, 180] degrees."""
    while delta > 180.0:
        delta -= 360.0
    while delta < -180.0:
        delta += 360.0
    return delta


def _arc_point_mm(rx: float, ry: float, angle_deg: float) -> tuple[float, float]:
    """Convert seal arc angle (0 deg = 12 o'clock, CW+) to (x_mm, y_mm)."""
    rad = math.radians(angle_deg)
    return rx * math.sin(rad), -ry * math.cos(rad)


def _point_to_arc_angle_deg(x_mm: float, y_mm: float, rx: float, ry: float) -> float:
    """Convert (x_mm, y_mm) to seal arc angle in degrees (0 deg = 12 o'clock, CW+)."""
    nx = x_mm / max(rx, 0.1)
    ny = -y_mm / max(ry, 0.1)
    return math.degrees(math.atan2(nx, ny))


def _angle_in_arc(angle_deg: float, start_deg: float, sweep_deg: float, pad_deg: float = 12.0) -> bool:
    """Return True if angle_deg lies within [start_deg - pad, start_deg + sweep_deg + pad] mod 360."""
    rel = (angle_deg - (start_deg - pad_deg)) % 360.0
    return rel <= min(360.0, max(0.0, sweep_deg) + 2.0 * pad_deg)


def _point_to_segment_dist(
    px: float, py: float, x1: float, y1: float, x2: float, y2: float
) -> float:
    dx = x2 - x1
    dy = y2 - y1
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq <= 1e-9:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / seg_len_sq))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return math.hypot(px - proj_x, py - proj_y)


class _InlineTextEdit(QLineEdit):
    """Canvas-floating inline text editor (Enter commits, Esc cancels)."""

    committed = Signal(str)
    cancelled = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._closed = False
        self.setObjectName("CanvasInlineTextEdit")
        self.setStyleSheet(
            """
            QLineEdit#CanvasInlineTextEdit {
                background-color: #FFFFFF;
                color: #0F172A;
                border: 2px solid #2563EB;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 11pt;
                font-weight: 600;
            }
            """
        )

    def reset_open_state(self) -> None:
        self._closed = False

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not self._closed:
                self._closed = True
                self.committed.emit(self.text())
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape:
            if not self._closed:
                self._closed = True
                self.cancelled.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if not self._closed and not self.isHidden():
            self._closed = True
            self.committed.emit(self.text())


class SealCanvasWidget(QWidget):
    """Interactive vector canvas with mm rulers, selection handles, inline editing, and aging preview."""

    elementSelected = Signal(str)
    documentModified = Signal(object, str)
    fileDropped = Signal(str)
    zoomChanged = Signal(float)
    cursorMovedMm = Signal(float, float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(320, 320)
        self.setAccessibleName("印章矢量编辑画布")

        self._doc: SealDocument = create_default_document()
        self._selected_id: Optional[str] = None
        self._hovered_id: Optional[str] = None
        self._hit_boxes: dict[str, QRectF] = {}

        self._zoom: float = 1.0
        self._user_zoomed: bool = False
        self._pan_offset: QPointF = QPointF(0.0, 0.0)
        self._show_rulers: bool = True
        self._show_guides: bool = True

        # Cursor tracking (widget coords + mm coords)
        self._cursor_widget_pos: Optional[QPointF] = None
        self._cursor_mm: Optional[tuple[float, float]] = None

        # Panning state
        self._space_pressed: bool = False
        self._is_panning: bool = False
        self._pan_start_pos: QPointF = QPointF()
        self._pan_start_offset: QPointF = QPointF()

        # Element dragging state
        self._drag_mode: Optional[str] = None
        self._drag_elem_id: Optional[str] = None
        self._drag_start_doc: Optional[SealDocument] = None
        self._drag_start_mm: tuple[float, float] = (0.0, 0.0)
        self._drag_last_angle_deg: float = 0.0
        self._drag_accum_angle_deg: float = 0.0
        self._drag_action_label: str = ""
        self._drag_dirty: bool = False
        self._hud_text: str = ""

        # Drag-and-drop highlight
        self._drop_active: bool = False

        # Aging preview cache
        self._aging_cache_key: Optional[tuple[str, int]] = None
        self._aging_cache_img: Optional[QImage] = None

        # Reference comparison image (pure view-layer guide; NEVER exported)
        self._ref_path: str = ""
        self._ref_pixmap: Optional[QPixmap] = None
        self._ref_visible: bool = True
        self._ref_opacity: float = 0.40
        self._ref_scale_pct: float = 100.0
        self._ref_offset_x_mm: float = 0.0
        self._ref_offset_y_mm: float = 0.0
        self._ref_rotation_deg: float = 0.0
        self._ref_on_top: bool = False

        # Inline editor
        self._inline_edit = _InlineTextEdit(self)
        self._inline_edit.hide()
        self._inline_edit_elem_id: Optional[str] = None
        self._inline_edit.committed.connect(self._on_inline_committed)
        self._inline_edit.cancelled.connect(self._on_inline_cancelled)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_document(self, doc: SealDocument, preserve_selection: bool = True) -> None:
        self._close_inline_editor(commit=False)
        self._doc = doc.clone()
        self._invalidate_aging_cache()

        if preserve_selection and self._selected_id:
            if self._doc.get_element(self._selected_id) is None:
                self._selected_id = None
                self.elementSelected.emit("")
        elif not preserve_selection:
            if self._selected_id is not None:
                self._selected_id = None
                self.elementSelected.emit("")

        self.update()

    def get_document(self) -> SealDocument:
        return self._doc.clone()

    def select_element(self, elem_id: str | None) -> None:
        normalized = elem_id if (elem_id and self._doc.get_element(elem_id) is not None) else None
        if normalized == self._selected_id:
            self.update()
            return
        self._selected_id = normalized
        self.elementSelected.emit(normalized or "")
        self.update()

    def selected_element_id(self) -> Optional[str]:
        return self._selected_id

    def zoom_in(self) -> None:
        self._set_zoom(self._zoom * 1.18, user_initiated=True)

    def zoom_out(self) -> None:
        self._set_zoom(self._zoom / 1.18, user_initiated=True)

    def zoom_reset(self) -> None:
        self._pan_offset = QPointF(0.0, 0.0)
        self._set_zoom(1.0, user_initiated=True)

    def zoom_fit(self) -> None:
        vp = self._viewport_rect()
        if vp.width() <= 20 or vp.height() <= 20:
            return
        target_w_mm = max(self._doc.width_mm, 12.0) + 16.0
        target_h_mm = max(self._doc.height_mm, 12.0) + 16.0
        fit_px_per_mm = min(vp.width() / target_w_mm, vp.height() / target_h_mm)
        fit_zoom = max(_MIN_ZOOM, min(_MAX_ZOOM, fit_px_per_mm / _BASE_PX_PER_MM))
        self._pan_offset = QPointF(0.0, 0.0)
        self._set_zoom(fit_zoom, user_initiated=False)

    def get_zoom(self) -> float:
        return float(self._zoom)

    def set_show_rulers(self, show: bool) -> None:
        show_bool = bool(show)
        if self._show_rulers != show_bool:
            self._show_rulers = show_bool
            self.update()

    def set_show_guides(self, show: bool) -> None:
        show_bool = bool(show)
        if self._show_guides != show_bool:
            self._show_guides = show_bool
            self.update()

    # Reference underlay API (view-only comparison, never affects SealDocument or exports)
    def set_reference_image(self, path: str) -> bool:
        pix = QPixmap(str(path))
        if pix.isNull():
            return False
        self._ref_path = str(path)
        self._ref_pixmap = pix
        self._ref_visible = True
        self._ref_scale_pct = 100.0
        self._ref_offset_x_mm = 0.0
        self._ref_offset_y_mm = 0.0
        self._ref_rotation_deg = 0.0
        self.update()
        return True

    def clear_reference_image(self) -> None:
        self._ref_path = ""
        self._ref_pixmap = None
        self.update()

    def set_reference_options(
        self,
        *,
        visible: Optional[bool] = None,
        opacity: Optional[float] = None,
        scale_pct: Optional[float] = None,
        offset_x_mm: Optional[float] = None,
        offset_y_mm: Optional[float] = None,
        rotation_deg: Optional[float] = None,
        on_top: Optional[bool] = None,
    ) -> None:
        if visible is not None:
            self._ref_visible = bool(visible)
        if opacity is not None:
            self._ref_opacity = max(0.05, min(1.0, float(opacity)))
        if scale_pct is not None:
            self._ref_scale_pct = max(10.0, min(400.0, float(scale_pct)))
        if offset_x_mm is not None:
            self._ref_offset_x_mm = float(offset_x_mm)
        if offset_y_mm is not None:
            self._ref_offset_y_mm = float(offset_y_mm)
        if rotation_deg is not None:
            self._ref_rotation_deg = float(rotation_deg)
        if on_top is not None:
            self._ref_on_top = bool(on_top)
        self.update()

    def get_reference_state(self) -> dict[str, object]:
        return {
            "path": self._ref_path,
            "loaded": self._ref_pixmap is not None and not self._ref_pixmap.isNull(),
            "visible": self._ref_visible,
            "opacity": self._ref_opacity,
            "scale_pct": self._ref_scale_pct,
            "offset_x_mm": self._ref_offset_x_mm,
            "offset_y_mm": self._ref_offset_y_mm,
            "rotation_deg": self._ref_rotation_deg,
            "on_top": self._ref_on_top,
        }

    def insert_text_at_selected(self, text: str) -> None:
        """Insert text into active inline editor or selected (or first) text element."""
        if not text:
            return
        if not self._inline_edit.isHidden():
            self._inline_edit.insert(text)
            self._inline_edit.setFocus()
            return

        target = self._resolve_editable_text_element()
        if target is None:
            return
        if target.id != self._selected_id:
            self.select_element(target.id)

        new_doc = self._doc.clone()
        cloned_elem = new_doc.get_element(target.id)
        if isinstance(cloned_elem, (ArcTextElement, HorizTextElement)):
            cloned_elem.text = f"{cloned_elem.text}{text}"
            self._doc = new_doc
            self._invalidate_aging_cache()
            self.update()
            self.documentModified.emit(new_doc.clone(), "输入文字")

    def backspace_at_selected(self) -> None:
        """Delete last character from active inline editor or selected text element."""
        if not self._inline_edit.isHidden():
            self._inline_edit.backspace()
            self._inline_edit.setFocus()
            return

        target = self._resolve_editable_text_element()
        if target is None or not target.text:
            return
        if target.id != self._selected_id:
            self.select_element(target.id)

        new_doc = self._doc.clone()
        cloned_elem = new_doc.get_element(target.id)
        if isinstance(cloned_elem, (ArcTextElement, HorizTextElement)) and cloned_elem.text:
            cloned_elem.text = cloned_elem.text[:-1]
            self._doc = new_doc
            self._invalidate_aging_cache()
            self.update()
            self.documentModified.emit(new_doc.clone(), "删除文字")

    # ------------------------------------------------------------------
    # Coordinate & Geometry Helpers
    # ------------------------------------------------------------------

    def _ruler_offset(self) -> int:
        return _RULER_THICKNESS if self._show_rulers else 0

    def _viewport_rect(self) -> QRectF:
        r = self._ruler_offset()
        return QRectF(r, r, max(1.0, self.width() - r), max(1.0, self.height() - r))

    def _px_per_mm(self) -> float:
        return _BASE_PX_PER_MM * self._zoom

    def _seal_center(self) -> QPointF:
        vp = self._viewport_rect()
        return QPointF(
            vp.center().x() + self._pan_offset.x(),
            vp.center().y() + self._pan_offset.y(),
        )

    def _mm_to_widget(self, x_mm: float, y_mm: float) -> QPointF:
        center = self._seal_center()
        ppm = self._px_per_mm()
        return QPointF(center.x() + x_mm * ppm, center.y() + y_mm * ppm)

    def _widget_to_mm(self, pos: QPointF) -> tuple[float, float]:
        center = self._seal_center()
        ppm = max(self._px_per_mm(), 1e-6)
        return (pos.x() - center.x()) / ppm, (pos.y() - center.y()) / ppm

    def _set_zoom(
        self,
        new_zoom: float,
        anchor_widget_pos: Optional[QPointF] = None,
        user_initiated: bool = True,
    ) -> None:
        clamped = max(_MIN_ZOOM, min(_MAX_ZOOM, float(new_zoom)))
        if abs(clamped - self._zoom) < 1e-5:
            return
        if user_initiated:
            self._user_zoomed = True

        if anchor_widget_pos is not None:
            before_mm = self._widget_to_mm(anchor_widget_pos)
            self._zoom = clamped
            after_pos = self._mm_to_widget(before_mm[0], before_mm[1])
            self._pan_offset += anchor_widget_pos - after_pos
        else:
            self._zoom = clamped

        self._invalidate_aging_cache()
        if not self._inline_edit.isHidden():
            self._reposition_inline_editor()
        self.zoomChanged.emit(self._zoom)
        self.update()

    def _invalidate_aging_cache(self) -> None:
        self._aging_cache_key = None
        self._aging_cache_img = None

    def _resolve_editable_text_element(self) -> Optional[ArcTextElement | HorizTextElement]:
        if self._selected_id:
            elem = self._doc.get_element(self._selected_id)
            if isinstance(elem, (ArcTextElement, HorizTextElement)):
                return elem
        for elem in self._doc.elements:
            if elem.visible and isinstance(elem, (ArcTextElement, HorizTextElement)):
                return elem
        for elem in self._doc.elements:
            if isinstance(elem, (ArcTextElement, HorizTextElement)):
                return elem
        return None

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._user_zoomed:
            self.zoom_fit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not self._user_zoomed and self.width() > 60 and self.height() > 60:
            self.zoom_fit()
        if not self._inline_edit.isHidden():
            self._reposition_inline_editor()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        vp = self._viewport_rect()
        # Desk backdrop
        painter.fillRect(self.rect(), QColor("#EEF2F6"))

        # Clip seal workspace to viewport (below/right of rulers)
        painter.save()
        painter.setClipRect(vp)

        center = self._seal_center()
        ppm = self._px_per_mm()

        self._draw_checkerboard_stage(painter, center, ppm)
        if not self._ref_on_top:
            self._draw_reference_image(painter, center, ppm)
        self._draw_seal(painter, center, ppm)
        if self._ref_on_top:
            self._draw_reference_image(painter, center, ppm)

        if self._show_guides:
            self._draw_center_guides(painter, vp, center)

        self._draw_selection_overlay(painter, center, ppm)

        if self._hud_text:
            self._draw_hud_pill(painter, vp, self._hud_text)

        if self._drop_active:
            self._draw_drop_overlay(painter, vp)

        painter.restore()

        if self._show_rulers:
            self._draw_rulers(painter, vp, center, ppm)

        painter.end()

    def _draw_reference_image(
        self, painter: QPainter, center: QPointF, ppm: float
    ) -> None:
        if not self._ref_visible or self._ref_pixmap is None or self._ref_pixmap.isNull():
            return
        pw = max(1, self._ref_pixmap.width())
        ph = max(1, self._ref_pixmap.height())
        # Base fit to seal width/height at 100% scale, preserving aspect ratio
        seal_w_px = max(10.0, self._doc.width_mm * ppm)
        seal_h_px = max(10.0, self._doc.height_mm * ppm)
        fit_ratio = min(seal_w_px / pw, seal_h_px / ph) * (self._ref_scale_pct / 100.0)
        draw_w = pw * fit_ratio
        draw_h = ph * fit_ratio

        cx = center.x() + self._ref_offset_x_mm * ppm
        cy = center.y() + self._ref_offset_y_mm * ppm

        painter.save()
        painter.setOpacity(self._ref_opacity)
        painter.translate(cx, cy)
        if abs(self._ref_rotation_deg) > 1e-4:
            painter.rotate(self._ref_rotation_deg)
        target = QRectF(-draw_w / 2.0, -draw_h / 2.0, draw_w, draw_h)
        painter.drawPixmap(target, self._ref_pixmap, QRectF(0.0, 0.0, float(pw), float(ph)))
        painter.restore()

    def _draw_checkerboard_stage(
        self, painter: QPainter, center: QPointF, ppm: float
    ) -> None:
        pad_mm = 4.0
        stage_w = (self._doc.width_mm + 2.0 * pad_mm) * ppm
        stage_h = (self._doc.height_mm + 2.0 * pad_mm) * ppm
        stage_rect = QRectF(
            center.x() - stage_w / 2.0,
            center.y() - stage_h / 2.0,
            stage_w,
            stage_h,
        )

        # Subtle studio card shadow
        shadow_rect = stage_rect.translated(0.0, 4.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(15, 23, 42, 22))
        painter.drawRoundedRect(shadow_rect, 10.0, 10.0)

        # Clipped rounded checkerboard representing transparency
        clip_path = QPainterPath()
        clip_path.addRoundedRect(stage_rect, 8.0, 8.0)

        painter.save()
        painter.setClipPath(clip_path)
        painter.fillRect(stage_rect, QColor("#FFFFFF"))

        cell = 10
        left = int(math.floor(stage_rect.left()))
        top = int(math.floor(stage_rect.top()))
        right = int(math.ceil(stage_rect.right()))
        bottom = int(math.ceil(stage_rect.bottom()))
        checker_color = QColor("#F1F5F9")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(checker_color)

        row_idx = 0
        y = top
        while y < bottom:
            col_start = left + (cell if (row_idx % 2 == 1) else 0)
            x = col_start
            while x < right:
                painter.drawRect(QRect(x, y, cell, cell))
                x += cell * 2
            y += cell
            row_idx += 1
        painter.restore()

        # Crisp border around transparent stage
        painter.setPen(QPen(QColor("#CBD5E1"), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(stage_rect, 8.0, 8.0)

    def _draw_seal(self, painter: QPainter, center: QPointF, ppm: float) -> None:
        render_seal_on_painter, render_seal_qimage = _get_renderers()

        if self._doc.aging.enabled:
            # Compute crisp vector hit-boxes on a lightweight QPicture without drawing un-aged ink
            pic = QPicture()
            pic_painter = QPainter(pic)
            self._hit_boxes = render_seal_on_painter(
                pic_painter,
                self._doc,
                ppm,
                center.x(),
                center.y(),
                selected_id=None,
                show_guides=False,
            )
            pic_painter.end()

            # Preview aged seal using cached screen-DPI raster
            dpr = max(1.0, float(self.devicePixelRatioF()))
            target_dpi = int(round(max(140.0, min(280.0, ppm * 25.4 * dpr))))
            if self._drag_mode is not None:
                target_dpi = min(target_dpi, 150)

            cache_key = (self._doc.to_json(indent=0), target_dpi)
            if self._aging_cache_key != cache_key or self._aging_cache_img is None:
                self._aging_cache_img = render_seal_qimage(
                    self._doc,
                    dpi=target_dpi,
                    margin_mm=_AGING_MARGIN_MM,
                    apply_aging=True,
                )
                self._aging_cache_key = cache_key

            if self._aging_cache_img is not None and not self._aging_cache_img.isNull():
                total_w = (self._doc.width_mm + 2.0 * _AGING_MARGIN_MM) * ppm
                total_h = (self._doc.height_mm + 2.0 * _AGING_MARGIN_MM) * ppm
                target_rect = QRectF(
                    center.x() - total_w / 2.0,
                    center.y() - total_h / 2.0,
                    total_w,
                    total_h,
                )
                painter.drawImage(target_rect, self._aging_cache_img)
        else:
            self._hit_boxes = render_seal_on_painter(
                painter,
                self._doc,
                ppm,
                center.x(),
                center.y(),
                selected_id=self._selected_id,
                show_guides=self._show_guides,
            )

    def _draw_center_guides(
        self, painter: QPainter, vp: QRectF, center: QPointF
    ) -> None:
        painter.save()
        pen = QPen(QColor(100, 116, 139, 95), 1.0, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawLine(QPointF(vp.left(), center.y()), QPointF(vp.right(), center.y()))
        painter.drawLine(QPointF(center.x(), vp.top()), QPointF(center.x(), vp.bottom()))
        painter.restore()

    def _draw_selection_overlay(
        self, painter: QPainter, center: QPointF, ppm: float
    ) -> None:
        # Subtle hover highlight when not selected
        if self._hovered_id and self._hovered_id != self._selected_id:
            hover_rect = self._hit_boxes.get(self._hovered_id)
            if hover_rect and not hover_rect.isNull():
                painter.save()
                pen = QPen(QColor(37, 99, 235, 110), 1.0, Qt.PenStyle.DotLine)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(hover_rect.adjusted(-3, -3, 3, 3), 3.0, 3.0)
                painter.restore()

        if not self._selected_id:
            return
        elem = self._doc.get_element(self._selected_id)
        if elem is None or not elem.visible:
            return

        painter.save()
        if isinstance(elem, ArcTextElement):
            self._draw_arc_selection(painter, elem, center, ppm)
        elif isinstance(elem, LineElement):
            self._draw_line_selection(painter, elem, center, ppm)
        else:
            rect = self._element_bounds_widget(elem)
            if rect is not None and not rect.isNull():
                frame = rect.adjusted(-4.0, -4.0, 4.0, 4.0)
                painter.setPen(QPen(_SELECTION_COLOR, 1.4, Qt.PenStyle.DashLine))
                painter.setBrush(_SELECTION_FILL)
                painter.drawRoundedRect(frame, 4.0, 4.0)

                # Corner accents
                for pt in (frame.topLeft(), frame.topRight(), frame.bottomLeft(), frame.bottomRight()):
                    self._draw_handle_dot(painter, pt, radius=3.5)

                if isinstance(elem, EmblemElement) and not elem.locked:
                    # Emphasize bottom-right resize handle
                    self._draw_handle_dot(
                        painter,
                        frame.bottomRight(),
                        radius=_HANDLE_RADIUS,
                        accent=True,
                    )
        painter.restore()

    def _draw_arc_selection(
        self, painter: QPainter, elem: ArcTextElement, center: QPointF, ppm: float
    ) -> None:
        rx_px = max(2.0, elem.radius_x_mm * ppm)
        ry_px = max(2.0, elem.radius_y_mm * ppm)
        ellipse_rect = QRectF(
            center.x() - rx_px, center.y() - ry_px, rx_px * 2.0, ry_px * 2.0
        )

        # Draw elliptical arc path matching start_angle_deg..start+sweep
        # Qt angles: 0 deg = 3 o'clock, CCW positive -> qt_deg = 90 - seal_deg
        path = QPainterPath()
        qt_start = 90.0 - elem.start_angle_deg
        qt_span = -elem.sweep_angle_deg
        path.arcMoveTo(ellipse_rect, qt_start)
        path.arcTo(ellipse_rect, qt_start, qt_span)

        painter.setPen(QPen(_SELECTION_COLOR, 1.5, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        if not elem.locked:
            handles = self._arc_handle_positions(elem)
            # Subtle radial guide line for mid radius handle
            mid_pt = handles["arc_radius"]
            painter.setPen(QPen(QColor(37, 99, 235, 110), 1.0, Qt.PenStyle.DotLine))
            painter.drawLine(center, mid_pt)
            self._draw_handle_dot(painter, handles["arc_start"], radius=_HANDLE_RADIUS)
            self._draw_handle_dot(painter, handles["arc_end"], radius=_HANDLE_RADIUS)
            self._draw_handle_dot(painter, mid_pt, radius=_HANDLE_RADIUS + 0.5, accent=True)

    def _draw_line_selection(
        self, painter: QPainter, elem: LineElement, center: QPointF, ppm: float
    ) -> None:
        p1 = self._mm_to_widget(elem.x1_mm, elem.y1_mm)
        p2 = self._mm_to_widget(elem.x2_mm, elem.y2_mm)
        painter.setPen(QPen(_SELECTION_COLOR, 1.6, Qt.PenStyle.DashLine))
        painter.drawLine(p1, p2)
        if not elem.locked:
            self._draw_handle_dot(painter, p1, radius=_HANDLE_RADIUS, accent=True)
            self._draw_handle_dot(painter, p2, radius=_HANDLE_RADIUS, accent=True)

    def _draw_handle_dot(
        self,
        painter: QPainter,
        pt: QPointF,
        radius: float = _HANDLE_RADIUS,
        accent: bool = False,
    ) -> None:
        painter.setPen(QPen(_SELECTION_COLOR, 1.8))
        painter.setBrush(QColor("#EFF6FF") if accent else QColor("#FFFFFF"))
        painter.drawEllipse(pt, radius, radius)

    def _draw_hud_pill(self, painter: QPainter, vp: QRectF, text: str) -> None:
        painter.save()
        font = QFont("Microsoft YaHei UI", 9, QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = QFontMetrics(font)
        text_w = fm.horizontalAdvance(text)
        text_h = fm.height()
        pad_x = 14.0
        pad_y = 6.0
        pill_w = text_w + pad_x * 2.0
        pill_h = text_h + pad_y * 2.0
        pill_rect = QRectF(
            vp.center().x() - pill_w / 2.0,
            vp.bottom() - pill_h - 14.0,
            pill_w,
            pill_h,
        )
        painter.setPen(QPen(QColor(255, 255, 255, 45), 1.0))
        painter.setBrush(QColor(15, 23, 42, 224))
        painter.drawRoundedRect(pill_rect, pill_h / 2.0, pill_h / 2.0)

        painter.setPen(QColor("#F8FAFC"))
        painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    def _draw_drop_overlay(self, painter: QPainter, vp: QRectF) -> None:
        painter.save()
        inset = vp.adjusted(14, 14, -14, -14)
        painter.setPen(QPen(_SELECTION_COLOR, 2.2, Qt.PenStyle.DashLine))
        painter.setBrush(QColor(37, 99, 235, 24))
        painter.drawRoundedRect(inset, 12.0, 12.0)

        font = QFont("Microsoft YaHei UI", 12, QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(_SELECTION_COLOR)
        painter.drawText(
            inset,
            Qt.AlignmentFlag.AlignCenter,
            "松开鼠标以导入印章文件 (.yzf / .lyz / .json) 或徽标图片",
        )
        painter.restore()

    def _draw_rulers(
        self, painter: QPainter, vp: QRectF, center: QPointF, ppm: float
    ) -> None:
        r = _RULER_THICKNESS
        w = self.width()
        h = self.height()

        bg = QColor("#FFFFFF")
        border = QColor("#CBD5E1")
        tick_major = QColor("#475569")
        tick_minor = QColor("#94A3B8")
        label_color = QColor("#475569")
        accent = QColor("#D92626")

        ruler_font = QFont("Segoe UI", 7)
        painter.setFont(ruler_font)

        # Ruler backgrounds
        painter.fillRect(QRect(r, 0, max(0, w - r), r), bg)
        painter.fillRect(QRect(0, r, r, max(0, h - r)), bg)

        # Adaptive millimeter tick step
        major_step = 10
        for candidate in (1, 2, 5, 10, 20, 50):
            if candidate * ppm >= 42.0:
                major_step = candidate
                break
        minor_step = major_step / 5.0 if major_step >= 5 else major_step / 2.0

        # Horizontal ruler ticks
        min_x_mm = math.floor((vp.left() - center.x()) / ppm / minor_step) * minor_step
        max_x_mm = math.ceil((vp.right() - center.x()) / ppm / minor_step) * minor_step

        painter.save()
        painter.setClipRect(QRect(r, 0, max(0, w - r), r))
        val = min_x_mm
        steps = int(round((max_x_mm - min_x_mm) / minor_step)) + 1
        for i in range(max(0, min(steps, 1200))):
            mm = min_x_mm + i * minor_step
            x = center.x() + mm * ppm
            is_major = abs(round(mm / major_step) * major_step - mm) < 1e-4
            if is_major:
                painter.setPen(QPen(tick_major, 1.0))
                painter.drawLine(QPointF(x, r - 9), QPointF(x, r))
                painter.setPen(label_color)
                txt = str(int(round(mm)))
                painter.drawText(QRectF(x + 2, 1, 34, 13), Qt.AlignmentFlag.AlignLeft, txt)
            else:
                painter.setPen(QPen(tick_minor, 1.0))
                painter.drawLine(QPointF(x, r - 5), QPointF(x, r))

        # Active horizontal cursor hairline
        if self._cursor_widget_pos is not None:
            cx = self._cursor_widget_pos.x()
            if vp.left() <= cx <= vp.right():
                painter.setPen(QPen(accent, 1.5))
                painter.drawLine(QPointF(cx, 0), QPointF(cx, r))
        painter.restore()

        # Vertical ruler ticks
        min_y_mm = math.floor((vp.top() - center.y()) / ppm / minor_step) * minor_step
        max_y_mm = math.ceil((vp.bottom() - center.y()) / ppm / minor_step) * minor_step

        painter.save()
        painter.setClipRect(QRect(0, r, r, max(0, h - r)))
        steps = int(round((max_y_mm - min_y_mm) / minor_step)) + 1
        for i in range(max(0, min(steps, 1200))):
            mm = min_y_mm + i * minor_step
            y = center.y() + mm * ppm
            is_major = abs(round(mm / major_step) * major_step - mm) < 1e-4
            if is_major:
                painter.setPen(QPen(tick_major, 1.0))
                painter.drawLine(QPointF(r - 9, y), QPointF(r, y))
                painter.save()
                painter.translate(11, y + 2)
                painter.rotate(-90)
                painter.setPen(label_color)
                painter.drawText(QRectF(-20, -10, 32, 12), Qt.AlignmentFlag.AlignRight, str(int(round(mm))))
                painter.restore()
            else:
                painter.setPen(QPen(tick_minor, 1.0))
                painter.drawLine(QPointF(r - 5, y), QPointF(r, y))

        # Active vertical cursor hairline
        if self._cursor_widget_pos is not None:
            cy = self._cursor_widget_pos.y()
            if vp.top() <= cy <= vp.bottom():
                painter.setPen(QPen(accent, 1.5))
                painter.drawLine(QPointF(0, cy), QPointF(r, cy))
        painter.restore()

        # Corner box ("mm")
        painter.fillRect(QRect(0, 0, r, r), QColor("#F8FAFC"))
        painter.setPen(QPen(border, 1.0))
        painter.drawLine(r, 0, r, h)
        painter.drawLine(0, r, w, r)
        painter.setPen(QColor("#64748B"))
        painter.drawText(QRect(0, 0, r, r), Qt.AlignmentFlag.AlignCenter, "mm")

    # ------------------------------------------------------------------
    # Handle & Hit-Testing Geometry
    # ------------------------------------------------------------------

    def _arc_handle_positions(self, elem: ArcTextElement) -> dict[str, QPointF]:
        mid_deg = elem.start_angle_deg + elem.sweep_angle_deg / 2.0
        end_deg = elem.start_angle_deg + elem.sweep_angle_deg
        sx, sy = _arc_point_mm(elem.radius_x_mm, elem.radius_y_mm, elem.start_angle_deg)
        mx, my = _arc_point_mm(elem.radius_x_mm, elem.radius_y_mm, mid_deg)
        ex, ey = _arc_point_mm(elem.radius_x_mm, elem.radius_y_mm, end_deg)
        return {
            "arc_start": self._mm_to_widget(sx, sy),
            "arc_radius": self._mm_to_widget(mx, my),
            "arc_end": self._mm_to_widget(ex, ey),
        }

    def _element_bounds_widget(self, elem: SealElement) -> Optional[QRectF]:
        rect = self._hit_boxes.get(elem.id)
        if rect is not None and not rect.isNull() and rect.width() > 0.5 and rect.height() > 0.5:
            return rect

        ppm = self._px_per_mm()
        if isinstance(elem, EmblemElement):
            c = self._mm_to_widget(elem.x_mm, elem.y_mm)
            half = max(elem.size_mm, 4.0) * ppm * 0.5
            return QRectF(c.x() - half, c.y() - half, half * 2.0, half * 2.0)
        if isinstance(elem, HorizTextElement):
            c = self._mm_to_widget(elem.x_mm, elem.y_mm)
            w_mm = max(elem.font_size_mm * max(len(elem.text), 2) * 0.85, 10.0)
            h_mm = max(elem.font_size_mm * 1.3, 4.0)
            return QRectF(
                c.x() - w_mm * ppm / 2.0,
                c.y() - h_mm * ppm / 2.0,
                w_mm * ppm,
                h_mm * ppm,
            )
        if isinstance(elem, LineElement):
            p1 = self._mm_to_widget(elem.x1_mm, elem.y1_mm)
            p2 = self._mm_to_widget(elem.x2_mm, elem.y2_mm)
            return QRectF(p1, p2).normalized().adjusted(-4, -4, 4, 4)
        return None

    def _hit_test_selected_handle(self, pos: QPointF) -> Optional[str]:
        if not self._selected_id:
            return None
        elem = self._doc.get_element(self._selected_id)
        if elem is None or not elem.visible or elem.locked:
            return None

        tol = _HANDLE_RADIUS + 5.0
        if isinstance(elem, ArcTextElement):
            for handle_name, hpos in self._arc_handle_positions(elem).items():
                if math.hypot(pos.x() - hpos.x(), pos.y() - hpos.y()) <= tol:
                    return handle_name
        elif isinstance(elem, EmblemElement):
            rect = self._element_bounds_widget(elem)
            if rect is not None:
                br = rect.adjusted(-4.0, -4.0, 4.0, 4.0).bottomRight()
                if math.hypot(pos.x() - br.x(), pos.y() - br.y()) <= tol:
                    return "emblem_resize"
        elif isinstance(elem, LineElement):
            p1 = self._mm_to_widget(elem.x1_mm, elem.y1_mm)
            p2 = self._mm_to_widget(elem.x2_mm, elem.y2_mm)
            if math.hypot(pos.x() - p1.x(), pos.y() - p1.y()) <= tol:
                return "line_p1"
            if math.hypot(pos.x() - p2.x(), pos.y() - p2.y()) <= tol:
                return "line_p2"
        return None

    def _hit_test_element(self, pos: QPointF) -> Optional[SealElement]:
        x_mm, y_mm = self._widget_to_mm(pos)

        # Check elements in reverse z-order (topmost first), prioritizing inner elements
        # over outer arc bounding boxes via precise arc-ring hit testing.
        for elem in reversed(self._doc.elements):
            if not elem.visible:
                continue

            if isinstance(elem, ArcTextElement):
                rx = max(elem.radius_x_mm, 1.0)
                ry = max(elem.radius_y_mm, 1.0)
                norm_r = math.hypot(x_mm / rx, y_mm / ry)
                avg_r = 0.5 * (rx + ry)
                radial_dist_mm = abs(norm_r - 1.0) * avg_r
                band_mm = max(elem.font_size_mm * 0.85 + 2.0, 3.2)
                angle_deg = _point_to_arc_angle_deg(x_mm, y_mm, rx, ry)
                if radial_dist_mm <= band_mm and _angle_in_arc(
                    angle_deg, elem.start_angle_deg, elem.sweep_angle_deg, pad_deg=10.0
                ):
                    return elem
            elif isinstance(elem, LineElement):
                dist = _point_to_segment_dist(
                    x_mm, y_mm, elem.x1_mm, elem.y1_mm, elem.x2_mm, elem.y2_mm
                )
                if dist <= max(elem.width_mm * 0.5 + 2.0, 2.5):
                    return elem
            else:
                rect = self._element_bounds_widget(elem)
                if rect is not None and rect.adjusted(-6.0, -6.0, 6.0, 6.0).contains(pos):
                    return elem

        return None

    # ------------------------------------------------------------------
    # Mouse, Wheel, and Keyboard Events
    # ------------------------------------------------------------------

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            event.ignore()
            return
        factor = 1.14 if delta > 0 else (1.0 / 1.14)
        self._set_zoom(self._zoom * factor, anchor_widget_pos=event.position(), user_initiated=True)
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        pos = event.position()

        if not self._inline_edit.isHidden():
            self._close_inline_editor(commit=True)

        # Middle button or Space + Left button -> Pan
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self._space_pressed
        ):
            self._is_panning = True
            self._pan_start_pos = pos
            self._pan_start_offset = QPointF(self._pan_offset)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return

        # 1. Check handles of currently selected element
        handle = self._hit_test_selected_handle(pos)
        if handle is not None and self._selected_id is not None:
            self._begin_drag(handle, self._selected_id, pos)
            event.accept()
            return

        # 2. Hit test elements
        hit = self._hit_test_element(pos)
        if hit is not None:
            self.select_element(hit.id)
            if not hit.locked:
                if isinstance(hit, (HorizTextElement, EmblemElement)):
                    self._begin_drag("move_xy", hit.id, pos)
                elif isinstance(hit, ArcTextElement):
                    self._begin_drag("arc_radius", hit.id, pos)
                elif isinstance(hit, LineElement):
                    self._begin_drag("move_line", hit.id, pos)
            else:
                self._hud_text = f"元素「{hit.label or hit.id}」已锁定"
                self.update()
            event.accept()
            return

        # 3. Blank area -> deselect
        self.select_element(None)
        self._hud_text = ""
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        self._cursor_widget_pos = pos
        x_mm, y_mm = self._widget_to_mm(pos)
        self._cursor_mm = (x_mm, y_mm)
        self.cursorMovedMm.emit(x_mm, y_mm)

        if self._is_panning:
            self._pan_offset = self._pan_start_offset + (pos - self._pan_start_pos)
            self.update()
            event.accept()
            return

        if self._drag_mode is not None:
            self._update_drag(pos, event.modifiers())
            event.accept()
            return

        # Update hover feedback & cursor shape
        if self._space_pressed:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            handle = self._hit_test_selected_handle(pos)
            if handle in ("arc_radius", "emblem_resize"):
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif handle in ("arc_start", "arc_end", "line_p1", "line_p2"):
                self.setCursor(Qt.CursorShape.CrossCursor)
            else:
                hit = self._hit_test_element(pos)
                new_hover = hit.id if hit is not None else None
                if new_hover != self._hovered_id:
                    self._hovered_id = new_hover
                self.setCursor(
                    Qt.CursorShape.SizeAllCursor
                    if (hit is not None and not hit.locked)
                    else Qt.CursorShape.ArrowCursor
                )

        self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._is_panning and event.button() in (
            Qt.MouseButton.MiddleButton,
            Qt.MouseButton.LeftButton,
        ):
            self._is_panning = False
            self.setCursor(
                Qt.CursorShape.OpenHandCursor
                if self._space_pressed
                else Qt.CursorShape.ArrowCursor
            )
            event.accept()
            return

        if self._drag_mode is not None and event.button() == Qt.MouseButton.LeftButton:
            self._finish_drag()
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseDoubleClickEvent(event)
            return

        pos = event.position()
        hit = self._hit_test_element(pos)
        if hit is not None and isinstance(hit, (ArcTextElement, HorizTextElement)):
            self.select_element(hit.id)
            self._open_inline_editor(hit, pos)
            event.accept()
            return

        super().mouseDoubleClickEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._cursor_widget_pos = None
        self._hovered_id = None
        self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = True
            if not self._is_panning:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return

        if event.key() == Qt.Key.Key_Escape:
            if not self._inline_edit.isHidden():
                self._close_inline_editor(commit=False)
            else:
                self.select_element(None)
            event.accept()
            return

        # Precision arrow-key nudging for selected movable element
        if event.key() in (
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
        ) and self._selected_id:
            elem = self._doc.get_element(self._selected_id)
            if elem is not None and not elem.locked and isinstance(
                elem, (HorizTextElement, EmblemElement, LineElement)
            ):
                step = 0.1 if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 0.5
                dx = -step if event.key() == Qt.Key.Key_Left else (step if event.key() == Qt.Key.Key_Right else 0.0)
                dy = -step if event.key() == Qt.Key.Key_Up else (step if event.key() == Qt.Key.Key_Down else 0.0)
                new_doc = self._doc.clone()
                cloned = new_doc.get_element(self._selected_id)
                if isinstance(cloned, (HorizTextElement, EmblemElement)):
                    cloned.x_mm = round(cloned.x_mm + dx, 2)
                    cloned.y_mm = round(cloned.y_mm + dy, 2)
                elif isinstance(cloned, LineElement):
                    cloned.x1_mm = round(cloned.x1_mm + dx, 2)
                    cloned.y1_mm = round(cloned.y1_mm + dy, 2)
                    cloned.x2_mm = round(cloned.x2_mm + dx, 2)
                    cloned.y2_mm = round(cloned.y2_mm + dy, 2)
                self._doc = new_doc
                self._invalidate_aging_cache()
                self.update()
                self.documentModified.emit(new_doc.clone(), "微调元素位置")
                event.accept()
                return

        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = False
            if not self._is_panning:
                self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().keyReleaseEvent(event)

    # ------------------------------------------------------------------
    # Drag Lifecycle
    # ------------------------------------------------------------------

    def _begin_drag(self, mode: str, elem_id: str, pos: QPointF) -> None:
        self._drag_mode = mode
        self._drag_elem_id = elem_id
        self._drag_start_doc = self._doc.clone()
        self._drag_start_mm = self._widget_to_mm(pos)
        self._drag_dirty = False
        self._drag_accum_angle_deg = 0.0

        elem = self._drag_start_doc.get_element(elem_id)
        if isinstance(elem, ArcTextElement):
            self._drag_last_angle_deg = _point_to_arc_angle_deg(
                self._drag_start_mm[0],
                self._drag_start_mm[1],
                elem.radius_x_mm,
                elem.radius_y_mm,
            )
            if mode == "arc_radius":
                self._drag_action_label = "调整环绕半径"
            else:
                self._drag_action_label = "调整环绕角度"
            self._hud_text = self._format_arc_hud(elem)
        elif mode == "emblem_resize" and isinstance(elem, EmblemElement):
            self._drag_action_label = "调整徽标尺寸"
            self._hud_text = f"尺寸: {elem.size_mm:.1f} mm"
        elif isinstance(elem, (HorizTextElement, EmblemElement)):
            self._drag_action_label = "移动元素"
            self._hud_text = f"X: {elem.x_mm:.1f} mm  Y: {elem.y_mm:.1f} mm"
        elif isinstance(elem, LineElement):
            self._drag_action_label = "调整分隔线"
            self._hud_text = f"({elem.x1_mm:.1f}, {elem.y1_mm:.1f}) → ({elem.x2_mm:.1f}, {elem.y2_mm:.1f}) mm"
        self.update()

    def _update_drag(self, pos: QPointF, modifiers: Qt.KeyboardModifiers) -> None:
        if self._drag_start_doc is None or self._drag_elem_id is None:
            return
        orig_elem = self._drag_start_doc.get_element(self._drag_elem_id)
        cur_elem = self._doc.get_element(self._drag_elem_id)
        if orig_elem is None or cur_elem is None:
            return

        cur_mm = self._widget_to_mm(pos)
        dx = cur_mm[0] - self._drag_start_mm[0]
        dy = cur_mm[1] - self._drag_start_mm[1]
        snap = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)

        if self._drag_mode == "move_xy" and isinstance(
            orig_elem, (HorizTextElement, EmblemElement)
        ) and isinstance(cur_elem, (HorizTextElement, EmblemElement)):
            nx = orig_elem.x_mm + dx
            ny = orig_elem.y_mm + dy
            if snap:
                nx = round(nx * 2.0) / 2.0
                ny = round(ny * 2.0) / 2.0
            else:
                nx = round(nx, 1)
                ny = round(ny, 1)
            if nx != cur_elem.x_mm or ny != cur_elem.y_mm:
                cur_elem.x_mm = nx
                cur_elem.y_mm = ny
                self._drag_dirty = True
                self._invalidate_aging_cache()
            self._hud_text = f"X: {cur_elem.x_mm:.1f} mm  Y: {cur_elem.y_mm:.1f} mm"

        elif self._drag_mode == "emblem_resize" and isinstance(
            orig_elem, EmblemElement
        ) and isinstance(cur_elem, EmblemElement):
            dist_cur = math.hypot(cur_mm[0] - orig_elem.x_mm, cur_mm[1] - orig_elem.y_mm)
            dist_start = max(
                1.0,
                math.hypot(
                    self._drag_start_mm[0] - orig_elem.x_mm,
                    self._drag_start_mm[1] - orig_elem.y_mm,
                ),
            )
            new_size = round(max(2.0, min(self._doc.width_mm, orig_elem.size_mm * (dist_cur / dist_start))), 1)
            if new_size != cur_elem.size_mm:
                cur_elem.size_mm = new_size
                self._drag_dirty = True
                self._invalidate_aging_cache()
            self._hud_text = f"尺寸: {cur_elem.size_mm:.1f} mm"

        elif self._drag_mode == "arc_radius" and isinstance(
            orig_elem, ArcTextElement
        ) and isinstance(cur_elem, ArcTextElement):
            orig_rx = max(orig_elem.radius_x_mm, 1.0)
            orig_ry = max(orig_elem.radius_y_mm, 1.0)
            start_norm = max(0.15, math.hypot(self._drag_start_mm[0] / orig_rx, self._drag_start_mm[1] / orig_ry))
            cur_norm = max(0.15, math.hypot(cur_mm[0] / orig_rx, cur_mm[1] / orig_ry))
            ratio = cur_norm / start_norm
            max_rx = max(self._doc.width_mm * 0.6, 5.0)
            max_ry = max(self._doc.height_mm * 0.6, 5.0)
            new_rx = round(max(3.0, min(max_rx, orig_rx * ratio)), 1)
            new_ry = round(max(3.0, min(max_ry, orig_ry * ratio)), 1)
            if new_rx != cur_elem.radius_x_mm or new_ry != cur_elem.radius_y_mm:
                cur_elem.radius_x_mm = new_rx
                cur_elem.radius_y_mm = new_ry
                self._drag_dirty = True
                self._invalidate_aging_cache()
            self._hud_text = self._format_arc_hud(cur_elem)

        elif self._drag_mode in ("arc_start", "arc_end") and isinstance(
            orig_elem, ArcTextElement
        ) and isinstance(cur_elem, ArcTextElement):
            cur_angle = _point_to_arc_angle_deg(
                cur_mm[0], cur_mm[1], orig_elem.radius_x_mm, orig_elem.radius_y_mm
            )
            step_delta = _normalize_angle_delta(cur_angle - self._drag_last_angle_deg)
            self._drag_last_angle_deg = cur_angle
            self._drag_accum_angle_deg += step_delta

            orig_mid = orig_elem.start_angle_deg + orig_elem.sweep_angle_deg / 2.0
            mid_mod = orig_mid % 360.0
            is_symmetric = (
                min(mid_mod, 360.0 - mid_mod) < 2.5
                or abs(mid_mod - 180.0) < 2.5
            )
            if snap:
                is_symmetric = not is_symmetric

            if is_symmetric:
                sign = 1.0 if self._drag_mode == "arc_end" else -1.0
                new_sweep = round(
                    max(15.0, min(350.0, orig_elem.sweep_angle_deg + 2.0 * sign * self._drag_accum_angle_deg)),
                    1,
                )
                new_start = round(orig_mid - new_sweep / 2.0, 1)
            elif self._drag_mode == "arc_end":
                new_start = orig_elem.start_angle_deg
                new_sweep = round(
                    max(15.0, min(350.0, orig_elem.sweep_angle_deg + self._drag_accum_angle_deg)),
                    1,
                )
            else:
                new_sweep = round(
                    max(15.0, min(350.0, orig_elem.sweep_angle_deg - self._drag_accum_angle_deg)),
                    1,
                )
                applied = orig_elem.sweep_angle_deg - new_sweep
                new_start = round(orig_elem.start_angle_deg + applied, 1)

            if (
                new_start != cur_elem.start_angle_deg
                or new_sweep != cur_elem.sweep_angle_deg
            ):
                cur_elem.start_angle_deg = new_start
                cur_elem.sweep_angle_deg = new_sweep
                self._drag_dirty = True
                self._invalidate_aging_cache()
            self._hud_text = self._format_arc_hud(cur_elem)

        elif self._drag_mode in ("move_line", "line_p1", "line_p2") and isinstance(
            orig_elem, LineElement
        ) and isinstance(cur_elem, LineElement):
            if self._drag_mode == "move_line":
                nx1, ny1 = round(orig_elem.x1_mm + dx, 1), round(orig_elem.y1_mm + dy, 1)
                nx2, ny2 = round(orig_elem.x2_mm + dx, 1), round(orig_elem.y2_mm + dy, 1)
            elif self._drag_mode == "line_p1":
                nx1, ny1 = round(orig_elem.x1_mm + dx, 1), round(orig_elem.y1_mm + dy, 1)
                nx2, ny2 = orig_elem.x2_mm, orig_elem.y2_mm
            else:
                nx1, ny1 = orig_elem.x1_mm, orig_elem.y1_mm
                nx2, ny2 = round(orig_elem.x2_mm + dx, 1), round(orig_elem.y2_mm + dy, 1)
            if (nx1, ny1, nx2, ny2) != (
                cur_elem.x1_mm,
                cur_elem.y1_mm,
                cur_elem.x2_mm,
                cur_elem.y2_mm,
            ):
                cur_elem.x1_mm, cur_elem.y1_mm = nx1, ny1
                cur_elem.x2_mm, cur_elem.y2_mm = nx2, ny2
                self._drag_dirty = True
                self._invalidate_aging_cache()
            self._hud_text = f"({cur_elem.x1_mm:.1f}, {cur_elem.y1_mm:.1f}) → ({cur_elem.x2_mm:.1f}, {cur_elem.y2_mm:.1f}) mm"

        self.update()

    def _finish_drag(self) -> None:
        was_dirty = self._drag_dirty
        label = self._drag_action_label or "修改元素"

        self._drag_mode = None
        self._drag_elem_id = None
        self._drag_start_doc = None
        self._drag_dirty = False
        self._hud_text = ""

        if was_dirty:
            self._invalidate_aging_cache()
            self.documentModified.emit(self._doc.clone(), label)
        self.update()

    @staticmethod
    def _format_arc_hud(elem: ArcTextElement) -> str:
        if abs(elem.radius_x_mm - elem.radius_y_mm) < 0.05:
            return f"半径 {elem.radius_x_mm:.1f} mm / 环绕 {elem.sweep_angle_deg:.0f}°"
        return (
            f"半径 {elem.radius_x_mm:.1f}×{elem.radius_y_mm:.1f} mm / "
            f"环绕 {elem.sweep_angle_deg:.0f}°"
        )

    # ------------------------------------------------------------------
    # Inline Text Editing (Double-Click)
    # ------------------------------------------------------------------

    def _open_inline_editor(
        self, elem: ArcTextElement | HorizTextElement, click_pos: QPointF
    ) -> None:
        self._inline_edit_elem_id = elem.id
        self._inline_edit.reset_open_state()
        self._inline_edit.setText(elem.text)
        self._inline_edit.setPlaceholderText("输入印章文字（Enter 确认，Esc 取消）")
        if isinstance(elem, HorizTextElement) and elem.rtl:
            self._inline_edit.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        else:
            self._inline_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

        self._reposition_inline_editor(fallback_pos=click_pos)
        self._inline_edit.show()
        self._inline_edit.raise_()
        self._inline_edit.setFocus(Qt.FocusReason.MouseFocusReason)
        self._inline_edit.selectAll()

    def _reposition_inline_editor(
        self, fallback_pos: Optional[QPointF] = None
    ) -> None:
        if not self._inline_edit_elem_id:
            return
        elem = self._doc.get_element(self._inline_edit_elem_id)
        if elem is None:
            return

        vp = self._viewport_rect()
        if isinstance(elem, ArcTextElement):
            mid_deg = elem.start_angle_deg + elem.sweep_angle_deg / 2.0
            mx, my = _arc_point_mm(elem.radius_x_mm, elem.radius_y_mm, mid_deg)
            anchor = self._mm_to_widget(mx, my)
        elif isinstance(elem, HorizTextElement):
            anchor = self._mm_to_widget(elem.x_mm, elem.y_mm)
        elif fallback_pos is not None:
            anchor = fallback_pos
        else:
            anchor = vp.center()

        edit_w = max(210, min(360, int(vp.width() * 0.55)))
        edit_h = 36
        x = int(round(anchor.x() - edit_w / 2.0))
        y = int(round(anchor.y() - edit_h / 2.0))
        x = max(int(vp.left()) + 8, min(int(vp.right()) - edit_w - 8, x))
        y = max(int(vp.top()) + 8, min(int(vp.bottom()) - edit_h - 8, y))
        self._inline_edit.setGeometry(x, y, edit_w, edit_h)

    def _close_inline_editor(self, commit: bool) -> None:
        if self._inline_edit.isHidden():
            self._inline_edit_elem_id = None
            return
        elem_id = self._inline_edit_elem_id
        new_text = self._inline_edit.text()
        self._inline_edit._closed = True
        self._inline_edit.hide()
        self._inline_edit_elem_id = None

        if commit and elem_id:
            self._commit_inline_text(elem_id, new_text)

    def _on_inline_committed(self, text: str) -> None:
        elem_id = self._inline_edit_elem_id
        self._inline_edit.hide()
        self._inline_edit_elem_id = None
        if elem_id:
            self._commit_inline_text(elem_id, text)
        self.setFocus()

    def _on_inline_cancelled(self) -> None:
        self._inline_edit.hide()
        self._inline_edit_elem_id = None
        self.setFocus()

    def _commit_inline_text(self, elem_id: str, new_text: str) -> None:
        elem = self._doc.get_element(elem_id)
        if not isinstance(elem, (ArcTextElement, HorizTextElement)):
            return
        if elem.text == new_text:
            return
        new_doc = self._doc.clone()
        cloned = new_doc.get_element(elem_id)
        if isinstance(cloned, (ArcTextElement, HorizTextElement)):
            cloned.text = new_text
            self._doc = new_doc
            self._invalidate_aging_cache()
            self.update()
            self.documentModified.emit(new_doc.clone(), "编辑文字")

    # ------------------------------------------------------------------
    # Native Drag & Drop (.yzf / .lyz / .json / images)
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_supported_file(mime_data) -> Optional[str]:
        if not mime_data or not mime_data.hasUrls():
            return None
        for url in mime_data.urls():
            if not url.isLocalFile():
                continue
            local_path = url.toLocalFile()
            if Path(local_path).suffix.lower() in _SUPPORTED_DROP_EXTS:
                return local_path
        return None

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._extract_supported_file(event.mimeData()) is not None:
            self._drop_active = True
            event.acceptProposedAction()
            self.update()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if self._extract_supported_file(event.mimeData()) is not None:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._drop_active = False
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._drop_active = False
        self.update()
        path = self._extract_supported_file(event.mimeData())
        if path is not None:
            event.acceptProposedAction()
            self.fileDropped.emit(path)
        else:
            event.ignore()
