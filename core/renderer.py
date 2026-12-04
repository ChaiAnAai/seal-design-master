"""High-DPI vector/Qt6 seal renderer, deterministic NumPy ink aging, and SVG export."""

from __future__ import annotations

import base64
from io import BytesIO
import math
from pathlib import Path
from typing import Optional
import unicodedata
from xml.sax.saxutils import escape as xml_escape

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QTransform,
)

from .assets import get_icons_dir, load_bundled_fonts, resolve_bundled_font_path
from .models import (
    AgingConfig,
    ArcTextElement,
    EmblemElement,
    HorizTextElement,
    LineElement,
    SealDocument,
    SealShape,
)


# ---------------------------------------------------------------------------
# Font & Image Caches
# ---------------------------------------------------------------------------

_BUNDLED_QT_FAMILIES: Optional[dict[str, str]] = None
_ICON_CACHE: dict[tuple[str, str, bool], QImage] = {}

# Cross-platform fallback font chains (macOS / Linux) when Windows CJK fonts are absent
_CROSS_PLATFORM_FONT_FALLBACKS: dict[str, tuple[str, ...]] = {
    "simsun": ("Songti SC", "STSong", "Noto Serif CJK SC", "Source Han Serif SC", "PingFang SC"),
    "nsimsun": ("Songti SC", "STSong", "Noto Serif CJK SC", "PingFang SC"),
    "宋体": ("Songti SC", "STSong", "Noto Serif CJK SC", "PingFang SC"),
    "fangsong": ("STFangsong", "Songti SC", "STSong", "Noto Serif CJK SC", "PingFang SC"),
    "仿宋": ("STFangsong", "Songti SC", "STSong", "Noto Serif CJK SC", "PingFang SC"),
    "kaiti": ("Kaiti SC", "STKaiti", "Songti SC", "Noto Serif CJK SC", "PingFang SC"),
    "楷体": ("Kaiti SC", "STKaiti", "Songti SC", "Noto Serif CJK SC", "PingFang SC"),
    "simhei": ("Heiti SC", "PingFang SC", "STHeiti", "Hiragino Sans GB", "Noto Sans CJK SC"),
    "黑体": ("Heiti SC", "PingFang SC", "STHeiti", "Hiragino Sans GB", "Noto Sans CJK SC"),
    "microsoft yahei": ("PingFang SC", "Hiragino Sans GB", "Heiti SC", "Noto Sans CJK SC"),
    "microsoft yahei ui": ("PingFang SC", "Hiragino Sans GB", "Heiti SC", "Noto Sans CJK SC"),
    "微软雅黑": ("PingFang SC", "Hiragino Sans GB", "Heiti SC", "Noto Sans CJK SC"),
    "arial": ("Helvetica Neue", "Helvetica", "PingFang SC", "DejaVu Sans"),
    "microsoft uighur": ("Geeza Pro", "Al Nile", "Damascus", "Arial"),
    "microsoft himalaya": ("Kailasa", "Kokonor", "PingFang SC"),
    "mongolian baiti": ("PingFang SC", "STSong"),
    "sil yi": ("PingFang SC", "STHeiti"),
}


def _select_available_family(preferred: str, available_families: set[str]) -> str:
    """Return ``preferred`` if installed, otherwise pick the first installed fallback family."""
    if not available_families:
        return preferred
    if preferred in available_families:
        return preferred
    lower_map = {fam.lower(): fam for fam in available_families}
    if preferred.lower() in lower_map:
        return lower_map[preferred.lower()]
    for candidate in _CROSS_PLATFORM_FONT_FALLBACKS.get(preferred.lower(), ()):
        if candidate in available_families:
            return candidate
        if candidate.lower() in lower_map:
            return lower_map[candidate.lower()]
    return preferred


def _ensure_bundled_fonts_loaded() -> dict[str, str]:
    global _BUNDLED_QT_FAMILIES
    if _BUNDLED_QT_FAMILIES is None:
        if QGuiApplication.instance() is not None:
            _BUNDLED_QT_FAMILIES = load_bundled_fonts(QFontDatabase)
        else:
            return {}
    return _BUNDLED_QT_FAMILIES


def _resolve_qt_font_family(font_family: str) -> str:
    """Resolve user-facing font names (incl. bundled & OS cross-platform fonts) to Qt family names."""
    name = (font_family or "SimSun").strip()
    loaded = _ensure_bundled_fonts_loaded()
    available: set[str] = set()
    if QGuiApplication.instance() is not None:
        try:
            available = set(QFontDatabase.families())
        except Exception:
            available = set()

    lower = name.lower()
    if lower in ("mongolian baiti", "microsoft himalaya", "microsoft uighur", "sil yi"):
        return _select_available_family(name, available)
    bundled_path = resolve_bundled_font_path(name)
    if bundled_path is not None:
        stem_lower = bundled_path.stem.lower()
        if "uighur" in stem_lower:
            return _select_available_family(loaded.get("uyghur", "Microsoft Uighur"), available)
        if "彝" in stem_lower or stem_lower == "yi":
            return _select_available_family(loaded.get("yi", "SIL Yi"), available)
        if "蒙" in stem_lower or "mongol" in stem_lower:
            # Explicit legacy Mongolian TTF name ('蒙文图章体' / '?????')
            return "?????"
        if "藏" in stem_lower or "tibetan" in stem_lower:
            return "Tibetan Modern A"
    return _select_available_family(name, available)


def _make_qfont(font_family: str, font_size_px: float, bold: bool) -> QFont:
    resolved = _resolve_qt_font_family(font_family)
    font = QFont(resolved)
    font.setPixelSize(max(1, int(round(font_size_px))))
    font.setBold(bool(bold))
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


def _has_arabic_or_uyghur(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06ff" or "\u0750" <= ch <= "\u077f" or "\ufb50" <= ch <= "\ufeff" for ch in text)


def _has_mongolian(text: str) -> bool:
    return any("\u1800" <= ch <= "\u18af" for ch in text)


def _split_grapheme_clusters(text: str) -> list[str]:
    """Group base characters with trailing Unicode combining marks (e.g. Tibetan vowels/subjoined)."""
    clusters: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        is_tibetan_subjoined = "\u0f90" <= ch <= "\u0fbc" or "\u0f71" <= ch <= "\u0f84"
        if clusters and (cat in ("Mn", "Mc", "Me") or is_tibetan_subjoined):
            clusters[-1] += ch
        else:
            clusters.append(ch)
    return clusters


def _split_arc_tokens(text: str) -> tuple[list[str], bool]:
    """Split arc text into layout tokens; returns (tokens, is_rtl_script)."""
    if _has_arabic_or_uyghur(text):
        # Preserve connected Arabic/Uyghur words as intact tokens laid out right-to-left
        words = [w for w in text.strip().split() if w]
        if words:
            return words, True
    return _split_grapheme_clusters(text), False


def _resolve_icon_file(icon_path: str) -> Optional[Path]:
    if not icon_path:
        return None
    p = Path(icon_path)
    if p.is_file():
        return p
    candidate = get_icons_dir() / icon_path
    if candidate.is_file():
        return candidate
    return None


def _pil_to_qimage(pil_img: Image.Image) -> QImage:
    rgba = pil_img.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    qimg = QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888)
    return qimg.copy()


def _qimage_to_pil(qimg: QImage) -> Image.Image:
    converted = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = converted.width(), converted.height()
    ptr = converted.constBits()
    raw = bytes(ptr[: converted.sizeInBytes()])
    return Image.frombytes("RGBA", (w, h), raw, "raw", "RGBA", converted.bytesPerLine(), 1)


def _load_prepared_icon_pil(icon_path: str, tint_color: str, tint_with_seal_color: bool) -> Optional[Image.Image]:
    """Load an emblem PNG/image, removing legacy opaque-white backgrounds and tinting cleanly."""
    resolved = _resolve_icon_file(icon_path)
    if resolved is None:
        return None
    img = Image.open(resolved).convert("RGBA")
    arr = np.asarray(img, dtype=np.uint8).copy()

    # Detect legacy SealIcon PNGs that are red/dark artwork on an opaque white background
    alpha = arr[:, :, 3]
    has_true_alpha = int(alpha.min()) < 250
    corners = [arr[0, 0, :3], arr[0, -1, :3], arr[-1, 0, :3], arr[-1, -1, :3]]
    white_corners = sum(1 for c in corners if int(c[0]) > 235 and int(c[1]) > 235 and int(c[2]) > 235)

    if not has_true_alpha and white_corners >= 3:
        # Convert white background -> alpha 0, saturated/dark ink -> alpha 255 smoothly
        min_rgb = arr[:, :, :3].min(axis=2).astype(np.float32)
        # Boost slightly near pure white so compression noise vanishes cleanly
        ink_alpha = np.clip((252.0 - min_rgb) * (255.0 / 245.0), 0.0, 255.0).astype(np.uint8)
        arr[:, :, 3] = ink_alpha

    if tint_with_seal_color:
        qc = QColor(tint_color)
        arr[:, :, 0] = qc.red()
        arr[:, :, 1] = qc.green()
        arr[:, :, 2] = qc.blue()

    return Image.fromarray(arr, mode="RGBA")


def _load_prepared_icon_qimage(icon_path: str, tint_color: str, tint_with_seal_color: bool) -> Optional[QImage]:
    key = (icon_path, tint_color if tint_with_seal_color else "", bool(tint_with_seal_color))
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached
    pil_img = _load_prepared_icon_pil(icon_path, tint_color, tint_with_seal_color)
    if pil_img is None:
        return None
    qimg = _pil_to_qimage(pil_img)
    if len(_ICON_CACHE) > 256:
        _ICON_CACHE.clear()
    _ICON_CACHE[key] = qimg
    return qimg


# ---------------------------------------------------------------------------
# Shape & Star Geometry Helpers
# ---------------------------------------------------------------------------

def _build_star_polygon(cx: float, cy: float, outer_r: float, rotation_deg: float = 0.0) -> QPolygonF:
    inner_r = outer_r * math.sin(math.radians(18.0)) / math.sin(math.radians(54.0))
    pts: list[QPointF] = []
    for i in range(10):
        r = outer_r if i % 2 == 0 else inner_r
        angle_deg = -90.0 + rotation_deg + i * 36.0
        rad = math.radians(angle_deg)
        pts.append(QPointF(cx + r * math.cos(rad), cy + r * math.sin(rad)))
    return QPolygonF(pts)


def _inverted_triangle_vertices(
    cx: float,
    cy: float,
    w: float,
    h: float,
    perp_inset: float,
) -> list[tuple[float, float]]:
    """Vertices of an inverted triangle (▽) concentrically inset by ``perp_inset`` on all 3 edges."""
    half_w = max(0.5, w / 2.0)
    height = max(0.5, h)
    hyp = math.hypot(half_w, height)
    sin_a = half_w / hyp
    tan_a = half_w / height

    y_top = (cy - height / 2.0) + perp_inset
    y_bot = (cy + height / 2.0) - (perp_inset / max(1e-4, sin_a))
    if y_bot <= y_top + 1.0:
        # Fallback for extreme insets so triangle never inverts
        mid_y = cy
        return [(cx - 1.0, mid_y - 0.5), (cx + 1.0, mid_y - 0.5), (cx, mid_y + 0.5)]
    hw_in = (y_bot - y_top) * tan_a
    return [
        (cx - hw_in, y_top),
        (cx + hw_in, y_top),
        (cx, y_bot),
    ]


def _draw_seal_border(
    painter: QPainter,
    shape: SealShape,
    cx: float,
    cy: float,
    w_px: float,
    h_px: float,
    stroke_px: float,
    color: QColor,
    corner_radius_px: float = 0.0,
    triangle_perp_inset_px: Optional[float] = None,
) -> None:
    if stroke_px <= 0.0 or w_px <= 0.0 or h_px <= 0.0:
        return
    pen = QPen(color, stroke_px, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.MiterJoin)
    if corner_radius_px > 0.0:
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    inset_w = max(1.0, w_px - stroke_px)
    inset_h = max(1.0, h_px - stroke_px)
    rect = QRectF(cx - inset_w / 2.0, cy - inset_h / 2.0, inset_w, inset_h)

    if shape == SealShape.CIRCLE:
        d = min(inset_w, inset_h)
        painter.drawEllipse(QRectF(cx - d / 2.0, cy - d / 2.0, d, d))
    elif shape == SealShape.OVAL:
        painter.drawEllipse(rect)
    elif shape == SealShape.DIAMOND:
        poly = QPolygonF(
            [
                QPointF(cx, cy - inset_h / 2.0),
                QPointF(cx + inset_w / 2.0, cy),
                QPointF(cx, cy + inset_h / 2.0),
                QPointF(cx - inset_w / 2.0, cy),
            ]
        )
        painter.drawPolygon(poly)
    elif shape == SealShape.TRIANGLE:
        perp = stroke_px / 2.0 if triangle_perp_inset_px is None else triangle_perp_inset_px
        verts = _inverted_triangle_vertices(cx, cy, w_px, h_px, perp)
        poly = QPolygonF([QPointF(vx, vy) for vx, vy in verts])
        pen.setMiterLimit(4.0)
        painter.setPen(pen)
        painter.drawPolygon(poly)
    else:
        # SQUARE, RECTANGLE, STRIP
        r = max(0.0, min(corner_radius_px, min(inset_w, inset_h) / 2.0))
        if r > 0.5:
            painter.drawRoundedRect(rect, r, r)
        else:
            painter.drawRect(rect)


def _draw_guides(
    painter: QPainter,
    doc: SealDocument,
    px_per_mm: float,
    cx: float,
    cy: float,
) -> None:
    painter.save()
    guide_pen = QPen(QColor(120, 140, 170, 110), 1.0, Qt.PenStyle.DashLine)
    guide_pen.setCosmetic(True)
    painter.setPen(guide_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    hw = doc.width_mm * px_per_mm * 0.55
    hh = doc.height_mm * px_per_mm * 0.55
    painter.drawLine(QPointF(cx - hw, cy), QPointF(cx + hw, cy))
    painter.drawLine(QPointF(cx, cy - hh), QPointF(cx, cy + hh))
    painter.restore()


# ---------------------------------------------------------------------------
# Element Renderers
# ---------------------------------------------------------------------------

def _render_arc_text(
    painter: QPainter,
    elem: ArcTextElement,
    color: QColor,
    px_per_mm: float,
    cx: float,
    cy: float,
) -> QRectF:
    if not elem.text:
        return QRectF()

    tokens, is_rtl = _split_arc_tokens(elem.text)
    if not tokens:
        return QRectF()

    font = _make_qfont(elem.font_family, elem.font_size_mm * px_per_mm, elem.bold)
    metrics = QFontMetricsF(font)
    rx = elem.radius_x_mm * px_per_mm
    ry = elem.radius_y_mm * px_per_mm

    n = len(tokens)
    mid = elem.start_angle_deg + elem.sweep_angle_deg / 2.0
    eff_sweep = elem.sweep_angle_deg * max(0.1, elem.char_spacing_ratio)
    a0 = mid - eff_sweep / 2.0
    a1 = mid + eff_sweep / 2.0

    painter.save()
    painter.setFont(font)
    painter.setPen(color)

    bounds = QRectF()
    ascent = metrics.ascent()
    descent = metrics.descent()
    baseline_y = (ascent - descent) / 2.0
    r_avg = max(1.0, (rx + ry) / 2.0)

    local_scale_x = max(0.1, elem.scale_x)
    if is_rtl:
        # Place each connected RTL word strictly inside [a0, a1] proportional to its
        # real angular width so multi-character words never overflow past start/end
        # or collide with neighboring arcs.
        vis_tokens = list(reversed(tokens)) if elem.top_side else list(tokens)
        raw_widths = [max(1.0, metrics.horizontalAdvance(tok)) for tok in vis_tokens]
        spans_deg = [math.degrees((w * local_scale_x) / r_avg) for w in raw_widths]
        min_gap_deg = math.degrees((elem.font_size_mm * px_per_mm * 0.25) / r_avg)
        avail_for_words = max(12.0, eff_sweep - max(0, n - 1) * min_gap_deg)
        total_span = sum(spans_deg)
        if total_span > avail_for_words and total_span > 1e-6:
            shrink = avail_for_words / total_span
            local_scale_x *= shrink
            spans_deg = [s * shrink for s in spans_deg]
            total_span = sum(spans_deg)

        if n == 1:
            placed = [(vis_tokens[0], mid)]
        else:
            gap = (eff_sweep - total_span) / (n - 1)
            cursor = a0
            placed = []
            for tok, sp in zip(vis_tokens, spans_deg):
                placed.append((tok, cursor + sp / 2.0))
                cursor += sp + gap
    else:
        if n == 1:
            angles = [mid]
        else:
            step = eff_sweep / (n - 1)
            if elem.top_side:
                angles = [a0 + i * step for i in range(n)]
            else:
                angles = [a1 - i * step for i in range(n)]
        placed = list(zip(tokens, angles))

    for token, angle_deg in placed:
        rad = math.radians(angle_deg)
        px = cx + rx * math.sin(rad)
        py = cy - ry * math.cos(rad)

        # Tangent heading along ellipse at angle_deg (0 deg = top, clockwise positive)
        dx = rx * math.cos(rad)
        dy = ry * math.sin(rad)
        tangent_deg = math.degrees(math.atan2(dy, dx))
        rot_deg = tangent_deg
        if not elem.top_side:
            rot_deg += 180.0
        if elem.inward:
            rot_deg += 180.0

        tw = metrics.horizontalAdvance(token)
        th = ascent + descent

        painter.save()
        if is_rtl:
            painter.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        painter.translate(px, py)
        painter.rotate(rot_deg)
        painter.scale(local_scale_x, 1.0)
        painter.drawText(QPointF(-tw / 2.0, baseline_y), token)
        painter.restore()

        # Accumulate transformed bounding box for accurate canvas hit-testing
        t = QTransform()
        t.translate(px, py)
        t.rotate(rot_deg)
        t.scale(local_scale_x, 1.0)
        local_rect = QRectF(-tw / 2.0, -th / 2.0, tw, th)
        mapped = t.mapRect(local_rect)
        bounds = mapped if bounds.isNull() else bounds.united(mapped)

    painter.restore()
    return bounds


def _render_horiz_text(
    painter: QPainter,
    elem: HorizTextElement,
    color: QColor,
    px_per_mm: float,
    cx: float,
    cy: float,
) -> QRectF:
    if not elem.text:
        return QRectF()

    font_px = elem.font_size_mm * px_per_mm
    font = _make_qfont(elem.font_family, font_px, elem.bold)
    metrics = QFontMetricsF(font)
    tx = cx + elem.x_mm * px_per_mm
    ty = cy + elem.y_mm * px_per_mm

    lines = elem.text.splitlines() or [elem.text]
    ascent = metrics.ascent()
    descent = metrics.descent()
    char_h = ascent + descent
    baseline_offset = (ascent - descent) / 2.0
    spacing_px = elem.letter_spacing_mm * px_per_mm

    painter.save()
    painter.setFont(font)
    painter.setPen(color)

    bounds = QRectF()

    if elem.vertical:
        if _has_mongolian(elem.text):
            # Mongolian script flows top-to-bottom by rotating horizontal glyphs 90 deg clockwise
            col_step = font_px * max(0.8, elem.line_spacing_ratio)
            total_w = col_step * len(lines)
            for idx, line in enumerate(lines):
                col_x = tx - total_w / 2.0 + (idx + 0.5) * col_step
                tw = metrics.horizontalAdvance(line)
                if tw <= 0.5:
                    tw = max(metrics.boundingRect(line).width(), font_px * max(1, len(line)) * 0.45)
                painter.save()
                painter.translate(col_x, ty)
                painter.rotate(90.0)
                painter.scale(max(0.1, elem.scale_x), 1.0)
                painter.drawText(QPointF(-tw / 2.0, baseline_offset), line)
                painter.restore()
                r = QRectF(col_x - char_h / 2.0, ty - (tw * elem.scale_x) / 2.0, char_h, tw * elem.scale_x)
                bounds = r if bounds.isNull() else bounds.united(r)
        else:
            # Traditional CJK vertical seal columns (right-to-left if multi-line)
            col_step = font_px * max(0.9, elem.line_spacing_ratio)
            num_cols = len(lines)
            for idx, line in enumerate(lines):
                clusters = _split_grapheme_clusters(line)
                if not clusters:
                    continue
                col_offset = ((num_cols - 1) / 2.0 - idx) * col_step
                col_x = tx + col_offset
                step_y = font_px + spacing_px
                total_h = font_px + max(0, len(clusters) - 1) * step_y
                start_y = ty - total_h / 2.0 + font_px / 2.0
                for c_idx, cluster in enumerate(clusters):
                    cy_char = start_y + c_idx * step_y
                    cw = metrics.horizontalAdvance(cluster)
                    painter.save()
                    painter.translate(col_x, cy_char)
                    painter.scale(max(0.1, elem.scale_x), 1.0)
                    painter.drawText(QPointF(-cw / 2.0, baseline_offset), cluster)
                    painter.restore()
                    scaled_w = cw * max(0.1, elem.scale_x)
                    r = QRectF(col_x - scaled_w / 2.0, cy_char - char_h / 2.0, scaled_w, char_h)
                    bounds = r if bounds.isNull() else bounds.united(r)
    else:
        line_step = font_px * max(0.8, elem.line_spacing_ratio)
        total_h = char_h + max(0, len(lines) - 1) * line_step
        first_y = ty - total_h / 2.0 + char_h / 2.0
        max_w_px = elem.max_width_mm * px_per_mm if elem.max_width_mm > 0.0 else 0.0
        is_rtl = elem.rtl or _has_arabic_or_uyghur(elem.text)

        for l_idx, line in enumerate(lines):
            ly = first_y + l_idx * line_step
            if not line:
                continue
            if is_rtl:
                raw_w = metrics.horizontalAdvance(line)
                sx = max(0.1, elem.scale_x)
                if max_w_px > 0.0 and raw_w * sx > max_w_px:
                    sx = max_w_px / max(1.0, raw_w)
                painter.save()
                painter.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
                painter.translate(tx, ly)
                painter.scale(sx, 1.0)
                painter.drawText(QPointF(-raw_w / 2.0, baseline_offset), line)
                painter.restore()
                r = QRectF(tx - (raw_w * sx) / 2.0, ly - char_h / 2.0, raw_w * sx, char_h)
                bounds = r if bounds.isNull() else bounds.united(r)
            else:
                clusters = _split_grapheme_clusters(line)
                widths = [metrics.horizontalAdvance(c) for c in clusters]
                raw_w = sum(widths) + max(0, len(clusters) - 1) * spacing_px
                sx = max(0.1, elem.scale_x)
                if max_w_px > 0.0 and raw_w * sx > max_w_px:
                    sx = max_w_px / max(1.0, raw_w)

                painter.save()
                painter.translate(tx, ly)
                painter.scale(sx, 1.0)
                cursor_x = -raw_w / 2.0
                for cluster, cw in zip(clusters, widths):
                    painter.drawText(QPointF(cursor_x, baseline_offset), cluster)
                    cursor_x += cw + spacing_px
                painter.restore()

                r = QRectF(tx - (raw_w * sx) / 2.0, ly - char_h / 2.0, raw_w * sx, char_h)
                bounds = r if bounds.isNull() else bounds.united(r)

    painter.restore()
    return bounds


def _render_emblem(
    painter: QPainter,
    elem: EmblemElement,
    color_hex: str,
    px_per_mm: float,
    cx: float,
    cy: float,
) -> QRectF:
    if elem.emblem_type == "none" or elem.size_mm <= 0.0:
        return QRectF()

    ex = cx + elem.x_mm * px_per_mm
    ey = cy + elem.y_mm * px_per_mm
    sz = elem.size_mm * px_per_mm
    rect = QRectF(ex - sz / 2.0, ey - sz / 2.0, sz, sz)

    if elem.emblem_type == "star":
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color_hex))
        poly = _build_star_polygon(ex, ey, sz / 2.0, elem.rotation_deg)
        painter.drawPolygon(poly)
        painter.restore()
        return poly.boundingRect()

    if elem.emblem_type in ("icon", "custom_image") and elem.icon_path:
        qimg = _load_prepared_icon_qimage(elem.icon_path, color_hex, elem.tint_with_seal_color)
        if qimg is not None and not qimg.isNull():
            iw, ih = qimg.width(), qimg.height()
            if iw > 0 and ih > 0:
                aspect = iw / ih
                if aspect >= 1.0:
                    dw, dh = sz, sz / aspect
                else:
                    dw, dh = sz * aspect, sz
            else:
                dw, dh = sz, sz
            target = QRectF(-dw / 2.0, -dh / 2.0, dw, dh)
            painter.save()
            painter.translate(ex, ey)
            if elem.rotation_deg:
                painter.rotate(elem.rotation_deg)
            painter.drawImage(target, qimg)
            painter.restore()
            return QRectF(ex - dw / 2.0, ey - dh / 2.0, dw, dh)

    return rect


def _render_line(
    painter: QPainter,
    elem: LineElement,
    color: QColor,
    px_per_mm: float,
    cx: float,
    cy: float,
) -> QRectF:
    p1 = QPointF(cx + elem.x1_mm * px_per_mm, cy + elem.y1_mm * px_per_mm)
    p2 = QPointF(cx + elem.x2_mm * px_per_mm, cy + elem.y2_mm * px_per_mm)
    w_px = max(0.5, elem.width_mm * px_per_mm)

    painter.save()
    pen = QPen(color, w_px, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
    painter.setPen(pen)
    painter.drawLine(p1, p2)
    painter.restore()

    pad = max(4.0, w_px * 1.5)
    return QRectF(
        min(p1.x(), p2.x()) - pad,
        min(p1.y(), p2.y()) - pad,
        abs(p2.x() - p1.x()) + 2 * pad,
        abs(p2.y() - p1.y()) + 2 * pad,
    )


def _render_fallback_preview(
    painter: QPainter,
    doc: SealDocument,
    px_per_mm: float,
    cx: float,
    cy: float,
) -> None:
    if not doc.preview_png_b64:
        return
    try:
        raw = base64.b64decode(doc.preview_png_b64)
        qimg = QImage.fromData(raw)
        if qimg.isNull():
            return
        max_w = doc.width_mm * px_per_mm
        max_h = doc.height_mm * px_per_mm
        aspect = qimg.width() / max(1, qimg.height())
        if max_w / max(1.0, max_h) > aspect:
            dh = max_h
            dw = dh * aspect
        else:
            dw = max_w
            dh = dw / max(1e-6, aspect)
        painter.drawImage(QRectF(cx - dw / 2.0, cy - dh / 2.0, dw, dh), qimg)
    except Exception:
        return


# ---------------------------------------------------------------------------
# Public QPainter Entry Point
# ---------------------------------------------------------------------------

def _compute_anti_counterfeit_notches_mm(
    doc: SealDocument,
) -> list[tuple[float, float, float, float, float]]:
    """Return deterministic outer-border micro-notches as (x_mm, y_mm, angle_deg, width_mm, depth_mm).

    Coordinates are relative to seal center (0, 0). ``angle_deg`` is the outward
    normal orientation (0 deg = +X right, clockwise positive).
    """
    if not doc.aging.anti_counterfeit or doc.border_width_mm <= 0.0:
        return []

    count = max(3, min(40, int(doc.aging.anti_counterfeit_count)))
    base_w = max(0.15, min(2.0, float(doc.aging.anti_counterfeit_width_mm)))
    depth = max(doc.border_width_mm * 2.0, 1.8)
    rng = np.random.default_rng(int(doc.aging.anti_counterfeit_seed))

    iw = max(1.0, doc.width_mm - doc.border_width_mm)
    ih = max(1.0, doc.height_mm - doc.border_width_mm)
    notches: list[tuple[float, float, float, float, float]] = []

    if doc.shape in (SealShape.CIRCLE, SealShape.OVAL):
        rx = min(iw, ih) / 2.0 if doc.shape == SealShape.CIRCLE else iw / 2.0
        ry = min(iw, ih) / 2.0 if doc.shape == SealShape.CIRCLE else ih / 2.0
        for i in range(count):
            frac = (i + float(rng.uniform(0.18, 0.82))) / count
            theta = 2.0 * math.pi * frac
            x_mm = rx * math.cos(theta)
            y_mm = ry * math.sin(theta)
            # Outward normal of ellipse (x/rx^2, y/ry^2)
            nx = math.cos(theta) / max(1e-4, rx)
            ny = math.sin(theta) / max(1e-4, ry)
            normal_deg = math.degrees(math.atan2(ny, nx)) + float(rng.uniform(-10.0, 10.0))
            w_mm = base_w * float(rng.uniform(0.82, 1.22))
            notches.append((x_mm, y_mm, normal_deg, w_mm, depth))
        return notches

    # Polygon perimeter sampling for SQUARE, RECTANGLE, STRIP, DIAMOND, TRIANGLE
    if doc.shape == SealShape.DIAMOND:
        verts = [(0.0, -ih / 2.0), (iw / 2.0, 0.0), (0.0, ih / 2.0), (-iw / 2.0, 0.0)]
    elif doc.shape == SealShape.TRIANGLE:
        verts = _inverted_triangle_vertices(0.0, 0.0, doc.width_mm, doc.height_mm, doc.border_width_mm / 2.0)
    else:
        verts = [(-iw / 2.0, -ih / 2.0), (iw / 2.0, -ih / 2.0), (iw / 2.0, ih / 2.0), (-iw / 2.0, ih / 2.0)]

    segs: list[tuple[tuple[float, float], tuple[float, float], float]] = []
    total_len = 0.0
    for idx in range(len(verts)):
        p0 = verts[idx]
        p1 = verts[(idx + 1) % len(verts)]
        seg_len = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        segs.append((p0, p1, seg_len))
        total_len += seg_len

    if total_len <= 1e-4:
        return []

    for i in range(count):
        dist = ((i + float(rng.uniform(0.18, 0.82))) / count) * total_len
        accum = 0.0
        for p0, p1, seg_len in segs:
            if dist <= accum + seg_len or seg_len <= 1e-6:
                local_t = (dist - accum) / max(1e-6, seg_len)
                # Keep slightly away from sharp vertices for clean corner joints
                local_t = max(0.08, min(0.92, local_t))
                x_mm = p0[0] + (p1[0] - p0[0]) * local_t
                y_mm = p0[1] + (p1[1] - p0[1]) * local_t
                dx = p1[0] - p0[0]
                dy = p1[1] - p0[1]
                # Outward normal for clockwise polygon vertices in screen (+Y down) coords is (dy, -dx)
                normal_deg = math.degrees(math.atan2(-dx, dy)) + float(rng.uniform(-8.0, 8.0))
                w_mm = base_w * float(rng.uniform(0.82, 1.22))
                notches.append((x_mm, y_mm, normal_deg, w_mm, depth))
                break
            accum += seg_len

    return notches


def _build_anti_counterfeit_clip_path(
    doc: SealDocument,
    px_per_mm: float,
    cx: float,
    cy: float,
) -> Optional[QPainterPath]:
    notches = _compute_anti_counterfeit_notches_mm(doc)
    if not notches:
        return None
    pad = max(doc.width_mm, doc.height_mm) * px_per_mm * 0.75 + 32.0
    clip = QPainterPath()
    clip.setFillRule(Qt.FillRule.OddEvenFill)
    clip.addRect(QRectF(cx - pad, cy - pad, pad * 2.0, pad * 2.0))
    for x_mm, y_mm, angle_deg, w_mm, d_mm in notches:
        nx = cx + x_mm * px_per_mm
        ny = cy + y_mm * px_per_mm
        # depth runs along outward normal (angle_deg), width runs tangential (perpendicular)
        half_d = (d_mm * px_per_mm) / 2.0
        half_w = (w_mm * px_per_mm) / 2.0
        t = QTransform()
        t.translate(nx, ny)
        t.rotate(angle_deg)
        poly = t.map(
            QPolygonF(
                [
                    QPointF(-half_d, -half_w),
                    QPointF(half_d, -half_w),
                    QPointF(half_d, half_w),
                    QPointF(-half_d, half_w),
                ]
            )
        )
        clip.addPolygon(poly)
        clip.closeSubpath()
    return clip


def render_seal_on_painter(
    painter: QPainter,
    doc: SealDocument,
    px_per_mm: float,
    center_x: float,
    center_y: float,
    selected_id: str | None = None,
    show_guides: bool = False,
) -> dict[str, QRectF]:
    """Render a SealDocument onto a QPainter and return {element.id: QRectF} hit boxes."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    if show_guides:
        _draw_guides(painter, doc, px_per_mm, center_x, center_y)

    # Fallback preview mode when a legacy file has no decoded vector elements
    if doc.preview_png_b64 and not doc.elements:
        _render_fallback_preview(painter, doc, px_per_mm, center_x, center_y)
        painter.restore()
        return {}

    seal_color = QColor(doc.color)
    w_px = doc.width_mm * px_per_mm
    h_px = doc.height_mm * px_per_mm
    border_px = doc.border_width_mm * px_per_mm
    corner_px = doc.corner_radius_mm * px_per_mm

    # Outer border (with optional border anti-counterfeit micro-notch cutouts)
    ac_clip = _build_anti_counterfeit_clip_path(doc, px_per_mm, center_x, center_y)
    if ac_clip is not None:
        painter.save()
        painter.setClipPath(ac_clip, Qt.ClipOperation.IntersectClip)
        _draw_seal_border(
            painter,
            doc.shape,
            center_x,
            center_y,
            w_px,
            h_px,
            border_px,
            seal_color,
            corner_px,
        )
        painter.restore()
    else:
        _draw_seal_border(
            painter,
            doc.shape,
            center_x,
            center_y,
            w_px,
            h_px,
            border_px,
            seal_color,
            corner_px,
        )

    # Optional inner border
    if doc.inner_border and doc.inner_border_width_mm > 0.0:
        inner_stroke_px = doc.inner_border_width_mm * px_per_mm
        if doc.shape == SealShape.TRIANGLE:
            tri_inset_px = (
                doc.border_width_mm + doc.inner_border_offset_mm + doc.inner_border_width_mm / 2.0
            ) * px_per_mm
            _draw_seal_border(
                painter,
                doc.shape,
                center_x,
                center_y,
                w_px,
                h_px,
                inner_stroke_px,
                seal_color,
                corner_px,
                triangle_perp_inset_px=tri_inset_px,
            )
        else:
            inset_total = 2.0 * (doc.border_width_mm + doc.inner_border_offset_mm) * px_per_mm
            inner_w = max(2.0, w_px - inset_total)
            inner_h = max(2.0, h_px - inset_total)
            inner_corner = max(0.0, corner_px - (doc.border_width_mm + doc.inner_border_offset_mm) * px_per_mm)
            _draw_seal_border(
                painter,
                doc.shape,
                center_x,
                center_y,
                inner_w,
                inner_h,
                inner_stroke_px,
                seal_color,
                inner_corner,
            )

    # Draw elements in order
    hit_boxes: dict[str, QRectF] = {}
    for elem in doc.elements:
        if not elem.visible:
            continue
        col_hex = doc.effective_color(elem)
        col = QColor(col_hex)

        if isinstance(elem, ArcTextElement):
            rect = _render_arc_text(painter, elem, col, px_per_mm, center_x, center_y)
        elif isinstance(elem, HorizTextElement):
            rect = _render_horiz_text(painter, elem, col, px_per_mm, center_x, center_y)
        elif isinstance(elem, EmblemElement):
            rect = _render_emblem(painter, elem, col_hex, px_per_mm, center_x, center_y)
        elif isinstance(elem, LineElement):
            rect = _render_line(painter, elem, col, px_per_mm, center_x, center_y)
        else:
            rect = QRectF()

        if not rect.isNull():
            hit_boxes[elem.id] = rect

    # Optional subtle selection highlight when requested directly via renderer
    if selected_id and selected_id in hit_boxes:
        sel_rect = hit_boxes[selected_id].adjusted(-3.0, -3.0, 3.0, 3.0)
        sel_pen = QPen(QColor(37, 99, 235, 190), 1.25, Qt.PenStyle.DashLine)
        sel_pen.setCosmetic(True)
        painter.setPen(sel_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(sel_rect)

    painter.restore()
    return hit_boxes


# ---------------------------------------------------------------------------
# Deterministic Realistic Ink Aging (NumPy + Pillow)
# ---------------------------------------------------------------------------

def _upsampled_noise(rng: np.random.Generator, w: int, h: int, scale: int) -> np.ndarray:
    gw = max(2, w // max(1, scale))
    gh = max(2, h // max(1, scale))
    grid = rng.random((gh, gw), dtype=np.float32)
    pil = Image.fromarray((grid * 255.0).astype(np.uint8), mode="L")
    up = pil.resize((w, h), resample=Image.Resampling.BILINEAR)
    return np.asarray(up, dtype=np.float32) / 255.0


def apply_ink_aging(pil_img: Image.Image, aging: AgingConfig) -> Image.Image:
    """Apply deterministic, multi-scale physical ink aging & paper-grain distress to an RGBA seal."""
    rgba = pil_img.convert("RGBA")
    if not aging.enabled or aging.intensity <= 0.0:
        return rgba.copy()

    w, h = rgba.size
    if w < 4 or h < 4:
        return rgba.copy()

    arr = np.asarray(rgba, dtype=np.float32).copy()
    alpha = arr[:, :, 3] / 255.0
    ink_mask = alpha > 0.01
    if not np.any(ink_mask):
        return rgba.copy()

    rng = np.random.default_rng(int(aging.seed))
    strength = float(np.clip(aging.intensity / 100.0, 0.0, 1.0))
    ref_dim = max(w, h)

    # 1. Edge bleed (subtle ink spreading into paper fibers along edges)
    bleed_amt = float(np.clip(aging.edge_bleed / 100.0, 0.0, 1.0)) * strength
    if bleed_amt > 0.01:
        blur_r = max(0.6, ref_dim * 0.0022 * (0.4 + bleed_amt))
        a_pil = Image.fromarray((alpha * 255.0).astype(np.uint8), mode="L")
        blurred_a = np.asarray(a_pil.filter(ImageFilter.GaussianBlur(radius=blur_r)), dtype=np.float32) / 255.0
        bleed_noise = _upsampled_noise(rng, w, h, max(3, ref_dim // 90))
        halo = np.clip((blurred_a - alpha) * (0.55 + 0.9 * bleed_noise) * bleed_amt * 1.6, 0.0, 0.65)

        # Fill RGB into newly bled halo pixels from blurred RGB
        rgb_blurred = np.asarray(
            rgba.convert("RGB").filter(ImageFilter.GaussianBlur(radius=max(1.0, blur_r * 1.4))),
            dtype=np.float32,
        )
        new_edge = (alpha < 0.25) & (halo > 0.01)
        arr[new_edge, :3] = rgb_blurred[new_edge]
        alpha = np.clip(alpha + halo, 0.0, 1.0)

    # 2. Multi-scale fractal paper grain (uneven transfer / fiber absorption)
    grain_amt = float(np.clip(aging.paper_grain / 100.0, 0.0, 1.0)) * strength
    if grain_amt > 0.01:
        n_coarse = _upsampled_noise(rng, w, h, max(8, ref_dim // 18))
        n_mid = _upsampled_noise(rng, w, h, max(4, ref_dim // 55))
        n_fine = _upsampled_noise(rng, w, h, max(2, ref_dim // 160))
        fbm = 0.45 * n_coarse + 0.35 * n_mid + 0.20 * n_fine

        # Carve organic lighter patches where fbm dips below threshold
        dropout = np.clip((0.52 - fbm) * 2.2, 0.0, 1.0)
        alpha = alpha * (1.0 - dropout * grain_amt * 0.82)

        # Subtle tonal variation inside ink (slightly darker/lighter ink density)
        tone = 1.0 + (fbm - 0.5) * 0.14 * grain_amt
        arr[:, :, :3] = np.clip(arr[:, :, :3] * tone[:, :, None], 0.0, 255.0)

    # 3. Micro-speckles (crisp paper pores / dry ink pinholes)
    speckle_amt = float(np.clip(aging.speckles / 100.0, 0.0, 1.0)) * strength
    if speckle_amt > 0.01:
        s_fine = _upsampled_noise(rng, w, h, max(1, ref_dim // 260))
        s_med = _upsampled_noise(rng, w, h, max(2, ref_dim // 130))
        thresh = 0.86 - 0.16 * speckle_amt
        holes = (s_fine > thresh) & (s_med > 0.45)
        alpha[holes] *= (1.0 - 0.78 * speckle_amt)

    # 4. Fine wear scratches (thin faint hairlines across impression)
    scratch_amt = float(np.clip(aging.scratches / 100.0, 0.0, 1.0)) * strength
    if scratch_amt > 0.01:
        scratch_mask = Image.new("L", (w, h), 0)
        draw = ImageDraw.Draw(scratch_mask)
        num_scratches = max(2, int(round(6 + 22 * scratch_amt)))
        line_w = max(1, int(round(ref_dim * 0.0018)))
        for _ in range(num_scratches):
            x0 = float(rng.uniform(0.05 * w, 0.95 * w))
            y0 = float(rng.uniform(0.05 * h, 0.95 * h))
            angle = float(rng.uniform(0, 2.0 * math.pi))
            length = float(rng.uniform(0.06 * ref_dim, 0.30 * ref_dim))
            xm = x0 + math.cos(angle) * length * 0.5 + float(rng.normal(0, ref_dim * 0.008))
            ym = y0 + math.sin(angle) * length * 0.5 + float(rng.normal(0, ref_dim * 0.008))
            x1 = x0 + math.cos(angle) * length
            y1 = y0 + math.sin(angle) * length
            val = int(rng.integers(120, 240))
            draw.line([(x0, y0), (xm, ym), (x1, y1)], fill=val, width=line_w)
        scratch_arr = (np.asarray(scratch_mask, dtype=np.float32) / 255.0) * (0.75 * scratch_amt)
        alpha = np.clip(alpha - scratch_arr, 0.0, 1.0)

    # Clean strictly transparent pixels so no invisible RGB artifacts remain
    out_alpha = np.clip(alpha * 255.0, 0.0, 255.0)
    arr[out_alpha < 1.0, :3] = 0.0
    arr[:, :, 3] = out_alpha
    return Image.fromarray(arr.astype(np.uint8), mode="RGBA")


# ---------------------------------------------------------------------------
# Offscreen QImage & Pillow Rendering
# ---------------------------------------------------------------------------

def _ensure_qt_gui_app() -> None:
    if QGuiApplication.instance() is None:
        QGuiApplication([])


def render_seal_qimage(
    doc: SealDocument,
    dpi: int | None = None,
    margin_mm: float = 2.0,
    apply_aging: bool = True,
) -> QImage:
    """Render a SealDocument to a transparent high-DPI RGBA8888 QImage."""
    _ensure_qt_gui_app()
    use_dpi = int(dpi or doc.dpi or 600)
    px_per_mm = use_dpi / 25.4
    total_w_mm = doc.width_mm + 2.0 * margin_mm
    total_h_mm = doc.height_mm + 2.0 * margin_mm
    w_px = max(16, int(round(total_w_mm * px_per_mm)))
    h_px = max(16, int(round(total_h_mm * px_per_mm)))

    qimg = QImage(w_px, h_px, QImage.Format.Format_RGBA8888)
    qimg.fill(Qt.GlobalColor.transparent)

    painter = QPainter(qimg)
    try:
        render_seal_on_painter(
            painter,
            doc,
            px_per_mm=px_per_mm,
            center_x=w_px / 2.0,
            center_y=h_px / 2.0,
            selected_id=None,
            show_guides=False,
        )
    finally:
        painter.end()

    if apply_aging and doc.aging.enabled:
        aged_pil = apply_ink_aging(_qimage_to_pil(qimg), doc.aging)
        qimg = _pil_to_qimage(aged_pil)

    return qimg


def render_seal_pil(
    doc: SealDocument,
    dpi: int | None = None,
    margin_mm: float = 2.0,
    apply_aging: bool = True,
) -> Image.Image:
    """Render a SealDocument to a transparent RGBA Pillow Image with exact DPI metadata."""
    use_dpi = int(dpi or doc.dpi or 600)
    qimg = render_seal_qimage(doc, dpi=use_dpi, margin_mm=margin_mm, apply_aging=apply_aging)
    pil_img = _qimage_to_pil(qimg)
    pil_img.info["dpi"] = (use_dpi, use_dpi)
    return pil_img


# ---------------------------------------------------------------------------
# Standalone Vector SVG Export (physical millimeter units)
# ---------------------------------------------------------------------------

def _svg_border_tag(
    shape: SealShape,
    cx: float,
    cy: float,
    w_mm: float,
    h_mm: float,
    stroke_mm: float,
    color: str,
    corner_r_mm: float,
    triangle_perp_inset_mm: Optional[float] = None,
) -> str:
    if stroke_mm <= 0.0:
        return ""
    iw = max(0.2, w_mm - stroke_mm)
    ih = max(0.2, h_mm - stroke_mm)
    if shape == SealShape.CIRCLE:
        r = min(iw, ih) / 2.0
        return f'  <circle cx="{cx:.3f}" cy="{cy:.3f}" r="{r:.3f}" fill="none" stroke="{color}" stroke-width="{stroke_mm:.3f}"/>'
    if shape == SealShape.OVAL:
        return f'  <ellipse cx="{cx:.3f}" cy="{cy:.3f}" rx="{iw / 2.0:.3f}" ry="{ih / 2.0:.3f}" fill="none" stroke="{color}" stroke-width="{stroke_mm:.3f}"/>'
    if shape == SealShape.DIAMOND:
        pts = f"{cx:.3f},{cy - ih / 2.0:.3f} {cx + iw / 2.0:.3f},{cy:.3f} {cx:.3f},{cy + ih / 2.0:.3f} {cx - iw / 2.0:.3f},{cy:.3f}"
        return f'  <polygon points="{pts}" fill="none" stroke="{color}" stroke-width="{stroke_mm:.3f}"/>'
    if shape == SealShape.TRIANGLE:
        perp = stroke_mm / 2.0 if triangle_perp_inset_mm is None else triangle_perp_inset_mm
        verts = _inverted_triangle_vertices(cx, cy, w_mm, h_mm, perp)
        pts = " ".join(f"{vx:.3f},{vy:.3f}" for vx, vy in verts)
        return f'  <polygon points="{pts}" fill="none" stroke="{color}" stroke-width="{stroke_mm:.3f}" stroke-linejoin="miter"/>'
    rx_attr = f' rx="{corner_r_mm:.3f}" ry="{corner_r_mm:.3f}"' if corner_r_mm > 0.05 else ""
    return (
        f'  <rect x="{cx - iw / 2.0:.3f}" y="{cy - ih / 2.0:.3f}" '
        f'width="{iw:.3f}" height="{ih:.3f}"{rx_attr} '
        f'fill="none" stroke="{color}" stroke-width="{stroke_mm:.3f}"/>'
    )


def export_svg_string(doc: SealDocument, margin_mm: float = 2.0) -> str:
    """Export a SealDocument as a clean standalone SVG with physical millimeter dimensions."""
    total_w = doc.width_mm + 2.0 * margin_mm
    total_h = doc.height_mm + 2.0 * margin_mm
    cx = total_w / 2.0
    cy = total_h / 2.0

    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{total_w:.3f}mm" height="{total_h:.3f}mm" '
            f'viewBox="0 0 {total_w:.3f} {total_h:.3f}">'
        ),
        f"  <title>{xml_escape(doc.name)}</title>",
    ]

    if doc.preview_png_b64 and not doc.elements:
        parts.append(
            f'  <image x="{margin_mm:.3f}" y="{margin_mm:.3f}" '
            f'width="{doc.width_mm:.3f}" height="{doc.height_mm:.3f}" '
            f'preserveAspectRatio="xMidYMid meet" '
            f'href="data:image/png;base64,{doc.preview_png_b64}"/>'
        )
        parts.append("</svg>")
        return "\n".join(parts)

    # Outer border (wrapped in SVG <mask> when border anti-counterfeit notches are enabled)
    ac_notches = _compute_anti_counterfeit_notches_mm(doc)
    if ac_notches:
        parts.append("  <defs>")
        parts.append('    <mask id="anti-counterfeit-mask">')
        parts.append(f'      <rect x="0" y="0" width="{total_w:.3f}" height="{total_h:.3f}" fill="white"/>')
        for x_mm, y_mm, angle_deg, w_mm, d_mm in ac_notches:
            nx = cx + x_mm
            ny = cy + y_mm
            parts.append(
                f'      <rect x="{-d_mm / 2.0:.3f}" y="{-w_mm / 2.0:.3f}" '
                f'width="{d_mm:.3f}" height="{w_mm:.3f}" fill="black" '
                f'transform="translate({nx:.3f},{ny:.3f}) rotate({angle_deg:.2f})"/>'
            )
        parts.append("    </mask>")
        parts.append("  </defs>")
        parts.append('  <g mask="url(#anti-counterfeit-mask)">')
        parts.append(
            "  "
            + _svg_border_tag(
                doc.shape, cx, cy, doc.width_mm, doc.height_mm, doc.border_width_mm, doc.color, doc.corner_radius_mm
            )
        )
        parts.append("  </g>")
    else:
        parts.append(
            _svg_border_tag(
                doc.shape, cx, cy, doc.width_mm, doc.height_mm, doc.border_width_mm, doc.color, doc.corner_radius_mm
            )
        )
    if doc.inner_border and doc.inner_border_width_mm > 0.0:
        if doc.shape == SealShape.TRIANGLE:
            tri_inset_mm = doc.border_width_mm + doc.inner_border_offset_mm + doc.inner_border_width_mm / 2.0
            parts.append(
                _svg_border_tag(
                    doc.shape,
                    cx,
                    cy,
                    doc.width_mm,
                    doc.height_mm,
                    doc.inner_border_width_mm,
                    doc.color,
                    doc.corner_radius_mm,
                    triangle_perp_inset_mm=tri_inset_mm,
                )
            )
        else:
            inset = 2.0 * (doc.border_width_mm + doc.inner_border_offset_mm)
            inner_r = max(0.0, doc.corner_radius_mm - doc.border_width_mm - doc.inner_border_offset_mm)
            parts.append(
                _svg_border_tag(
                    doc.shape,
                    cx,
                    cy,
                    max(1.0, doc.width_mm - inset),
                    max(1.0, doc.height_mm - inset),
                    doc.inner_border_width_mm,
                    doc.color,
                    inner_r,
                )
            )

    for elem in doc.elements:
        if not elem.visible:
            continue
        col = doc.effective_color(elem)

        if isinstance(elem, ArcTextElement) and elem.text:
            tokens, is_rtl = _split_arc_tokens(elem.text)
            n = len(tokens)
            mid = elem.start_angle_deg + elem.sweep_angle_deg / 2.0
            eff_sweep = elem.sweep_angle_deg * max(0.1, elem.char_spacing_ratio)
            a0 = mid - eff_sweep / 2.0
            a1 = mid + eff_sweep / 2.0
            r_avg_mm = max(1.0, (elem.radius_x_mm + elem.radius_y_mm) / 2.0)
            local_scale_x = max(0.1, elem.scale_x)
            if is_rtl:
                vis_tokens = list(reversed(tokens)) if elem.top_side else list(tokens)
                est_widths_mm = [max(elem.font_size_mm * 0.5, len(tok) * elem.font_size_mm * 0.42) for tok in vis_tokens]
                spans_deg = [math.degrees((w * local_scale_x) / r_avg_mm) for w in est_widths_mm]
                min_gap_deg = math.degrees((elem.font_size_mm * 0.25) / r_avg_mm)
                avail = max(12.0, eff_sweep - max(0, n - 1) * min_gap_deg)
                total_span = sum(spans_deg)
                if total_span > avail and total_span > 1e-6:
                    shrink = avail / total_span
                    local_scale_x *= shrink
                    spans_deg = [s * shrink for s in spans_deg]
                    total_span = sum(spans_deg)
                if n == 1:
                    placed_svg = [(vis_tokens[0], mid)]
                else:
                    gap = (eff_sweep - total_span) / (n - 1)
                    cursor = a0
                    placed_svg = []
                    for tok, sp in zip(vis_tokens, spans_deg):
                        placed_svg.append((tok, cursor + sp / 2.0))
                        cursor += sp + gap
            else:
                if n == 1:
                    angles = [mid]
                else:
                    step = eff_sweep / (n - 1)
                    angles = [a0 + i * step for i in range(n)] if elem.top_side else [a1 - i * step for i in range(n)]
                placed_svg = list(zip(tokens, angles))

            weight = "bold" if elem.bold else "normal"
            ff = xml_escape(elem.font_family)
            dir_attr = ' direction="rtl"' if is_rtl else ""
            parts.append(f'  <g id="{xml_escape(elem.id)}" fill="{col}" font-family="{ff}" font-size="{elem.font_size_mm:.3f}" font-weight="{weight}">')
            for token, angle_deg in placed_svg:
                rad = math.radians(angle_deg)
                px = cx + elem.radius_x_mm * math.sin(rad)
                py = cy - elem.radius_y_mm * math.cos(rad)
                tangent_deg = math.degrees(math.atan2(elem.radius_y_mm * math.sin(rad), elem.radius_x_mm * math.cos(rad)))
                rot_deg = tangent_deg + (180.0 if not elem.top_side else 0.0) + (180.0 if elem.inward else 0.0)
                parts.append(
                    f'    <text x="0" y="0" text-anchor="middle" dominant-baseline="central"{dir_attr} '
                    f'transform="translate({px:.3f},{py:.3f}) rotate({rot_deg:.2f}) scale({local_scale_x:.3f},1)">'
                    f"{xml_escape(token)}</text>"
                )
            parts.append("  </g>")

        elif isinstance(elem, HorizTextElement) and elem.text:
            tx = cx + elem.x_mm
            ty = cy + elem.y_mm
            weight = "bold" if elem.bold else "normal"
            ff = xml_escape(elem.font_family)
            lines = elem.text.splitlines() or [elem.text]
            parts.append(f'  <g id="{xml_escape(elem.id)}" fill="{col}" font-family="{ff}" font-size="{elem.font_size_mm:.3f}" font-weight="{weight}">')
            if elem.vertical:
                col_step = elem.font_size_mm * max(0.9, elem.line_spacing_ratio)
                for idx, line in enumerate(lines):
                    if _has_mongolian(elem.text):
                        col_x = tx - (col_step * len(lines)) / 2.0 + (idx + 0.5) * col_step
                        parts.append(
                            f'    <text x="0" y="0" text-anchor="middle" dominant-baseline="central" '
                            f'transform="translate({col_x:.3f},{ty:.3f}) rotate(90) scale({elem.scale_x:.3f},1)">'
                            f"{xml_escape(line)}</text>"
                        )
                    else:
                        clusters = _split_grapheme_clusters(line)
                        col_x = tx + ((len(lines) - 1) / 2.0 - idx) * col_step
                        step_y = elem.font_size_mm + elem.letter_spacing_mm
                        start_y = ty - (elem.font_size_mm + max(0, len(clusters) - 1) * step_y) / 2.0 + elem.font_size_mm / 2.0
                        for c_idx, ch in enumerate(clusters):
                            cy_ch = start_y + c_idx * step_y
                            parts.append(
                                f'    <text x="0" y="0" text-anchor="middle" dominant-baseline="central" '
                                f'transform="translate({col_x:.3f},{cy_ch:.3f}) scale({elem.scale_x:.3f},1)">'
                                f"{xml_escape(ch)}</text>"
                            )
            else:
                line_step = elem.font_size_mm * max(0.8, elem.line_spacing_ratio)
                first_y = ty - ((len(lines) - 1) * line_step) / 2.0
                dir_attr = ' direction="rtl"' if (elem.rtl or _has_arabic_or_uyghur(elem.text)) else ""
                ls_attr = f' letter-spacing="{elem.letter_spacing_mm:.3f}"' if elem.letter_spacing_mm else ""
                for l_idx, line in enumerate(lines):
                    ly = first_y + l_idx * line_step
                    parts.append(
                        f'    <text x="0" y="0" text-anchor="middle" dominant-baseline="central"{dir_attr}{ls_attr} '
                        f'transform="translate({tx:.3f},{ly:.3f}) scale({elem.scale_x:.3f},1)">'
                        f"{xml_escape(line)}</text>"
                    )
            parts.append("  </g>")

        elif isinstance(elem, EmblemElement) and elem.emblem_type != "none":
            ex = cx + elem.x_mm
            ey = cy + elem.y_mm
            if elem.emblem_type == "star":
                poly = _build_star_polygon(ex, ey, elem.size_mm / 2.0, elem.rotation_deg)
                pts_str = " ".join(f"{p.x():.3f},{p.y():.3f}" for p in poly)
                parts.append(f'  <polygon id="{xml_escape(elem.id)}" points="{pts_str}" fill="{col}"/>')
            elif elem.emblem_type in ("icon", "custom_image") and elem.icon_path:
                pil_icon = _load_prepared_icon_pil(elem.icon_path, col, elem.tint_with_seal_color)
                if pil_icon is not None:
                    buf = BytesIO()
                    pil_icon.save(buf, format="PNG")
                    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                    rot = f' transform="rotate({elem.rotation_deg:.2f} {ex:.3f} {ey:.3f})"' if elem.rotation_deg else ""
                    parts.append(
                        f'  <image id="{xml_escape(elem.id)}" x="{ex - elem.size_mm / 2.0:.3f}" '
                        f'y="{ey - elem.size_mm / 2.0:.3f}" width="{elem.size_mm:.3f}" height="{elem.size_mm:.3f}" '
                        f'preserveAspectRatio="xMidYMid meet"{rot} href="data:image/png;base64,{b64}"/>'
                    )

        elif isinstance(elem, LineElement):
            parts.append(
                f'  <line id="{xml_escape(elem.id)}" '
                f'x1="{cx + elem.x1_mm:.3f}" y1="{cy + elem.y1_mm:.3f}" '
                f'x2="{cx + elem.x2_mm:.3f}" y2="{cy + elem.y2_mm:.3f}" '
                f'stroke="{col}" stroke-width="{elem.width_mm:.3f}"/>'
            )

    parts.append("</svg>")
    return "\n".join(parts)
