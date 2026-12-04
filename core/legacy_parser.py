"""Read-only binary parser for legacy NetSeal 3/5 ``.yzf`` and ``.lyz`` files.

Binary format specification (reverse-engineered from NetSeal5.map + 205 sample files):

1. ``.lyz`` (Template file):
   - ``uint32_le png_size``
   - ``png_bytes[png_size]``: embedded PNG thumbnail (starts with ``\\x89PNG\\r\\n\\x1a\\n``)
   - Remaining bytes: MFC ``CArchive`` body of a single ``CHuaBu`` seal (without the
     two 32-bit group/parent IDs that appear in ``.yzf``).
   - Corrupted stubs (e.g. 8 known broken files in ``Templates/B常规模板/``) are 4-byte
     all-zero files (``00 00 00 00``, ``png_size == 0``) with no payload.

2. ``.yzf`` (Document file, ``CNetSeal3Doc::Serialize``):
   - MFC ``CObList`` count (``u16``, or ``0xFFFF`` + ``u32``)
   - ``count`` polymorphic ``CObject*`` entries (``0x0000`` = NULL, ``0xFFFF`` = new
     MFC runtime class header, ``0x8000 | idx`` = repeat class reference).
   - Non-null entries are ``CHuaBu`` (schema=1) or ``CFilm`` (schema=1).
   - All physical dimensions and offsets are signed 32-bit integers in **0.01 mm**
     (100 units = 1.00 mm), centered at ``(0, 0)`` with ``+X`` right and ``+Y`` down.
   - Angles are signed 32-bit integers in **0.01 degrees** (100 units = 1.00 deg).
   - Colors are Win32 ``COLORREF`` (``0x00BBGGRR``).
   - Strings use standard MFC ``CArchive`` ``CString`` encoding (``FF FE FF`` prefix
     for UTF-16LE Unicode, otherwise ANSI/GBK).

This module is strictly read-only on all legacy files.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import struct
import tempfile
from typing import Any, Optional

from .models import (
    AgingConfig,
    ArcTextElement,
    EmblemElement,
    HorizTextElement,
    LineElement,
    SealDocument,
    SealElement,
    SealShape,
)

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

_FONT_ALIAS_MAP: dict[str, str] = {
    "宋体": "SimSun",
    "新宋体": "NSimSun",
    "黑体": "SimHei",
    "楷体": "KaiTi",
    "楷体_GB2312": "KaiTi",
    "仿宋": "FangSong",
    "仿宋_GB2312": "FangSong",
    "隶书": "LiSu",
    "幼圆": "YouYuan",
    "微软雅黑": "Microsoft YaHei",
    "华文行楷": "STXingkai",
    "华文新魏": "STXinwei",
    "华文隶书": "STLiti",
    "方正小标宋简体": "SimSun",
    "蒙文图章体": "蒙文图章体",
}


class LegacyFormatError(ValueError):
    """Raised when a legacy ``.yzf`` or ``.lyz`` file is corrupted or unreadable."""


@dataclass
class LegacyParseResult:
    """Structured result from parsing a legacy ``.yzf`` or ``.lyz`` file."""

    source_path: Path
    source_format: str  # "lyz" | "yzf"
    document: SealDocument
    documents: list[SealDocument] = field(default_factory=list)
    preview_png: Optional[bytes] = None
    decoded_element_count: int = 0
    total_raw_items: int = 0
    raw_classes: list[str] = field(default_factory=list)
    unsupported_classes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    trailing_bytes: int = 0

    @property
    def format_type(self) -> str:
        return self.source_format

    @property
    def thumbnail_png(self) -> Optional[bytes]:
        return self.preview_png

    @property
    def editable_level(self) -> str:
        if self.decoded_element_count > 0 and not self.unsupported_classes:
            return "full"
        if self.decoded_element_count > 0:
            return "partial"
        return "preview_only"


class _MFCArchiveReader:
    """Minimal, bounds-checked MFC ``CArchive`` binary stream reader."""

    def __init__(self, buf: bytes, pos: int = 0) -> None:
        self.buf = buf
        self.pos = pos
        self.class_map: dict[int, tuple[str, int]] = {}
        self.next_tag = 1

    def remaining(self) -> int:
        return len(self.buf) - self.pos

    def read_bytes(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.buf):
            raise LegacyFormatError(
                f"Unexpected EOF at 0x{self.pos:x}: need {n} bytes, only {self.remaining()} left"
            )
        out = self.buf[self.pos : self.pos + n]
        self.pos += n
        return out

    def u8(self) -> int:
        return self.read_bytes(1)[0]

    def u16(self) -> int:
        return struct.unpack("<H", self.read_bytes(2))[0]

    def u32(self) -> int:
        return struct.unpack("<I", self.read_bytes(4))[0]

    def i32(self) -> int:
        return struct.unpack("<i", self.read_bytes(4))[0]

    def read_count(self) -> int:
        c = self.u16()
        if c == 0xFFFF:
            c = self.u32()
        return c

    def read_cstring(self) -> str:
        if self.buf[self.pos : self.pos + 3] == b"\xff\xfe\xff":
            self.pos += 3
            n = self.u8()
            if n == 0xFF:
                n = self.u16()
                if n == 0xFFFF:
                    n = self.u32()
            raw = self.read_bytes(n * 2)
            return raw.decode("utf-16le", errors="replace")
        n = self.u8()
        if n == 0xFF:
            n = self.u16()
            if n == 0xFFFF:
                n = self.u32()
        raw = self.read_bytes(n)
        return raw.decode("gbk", errors="replace")

    def read_object_header(self) -> tuple[Optional[str], int]:
        tag = self.u16()
        if tag == 0:
            return None, 0
        if tag == 0xFFFF:
            schema = self.u16()
            nlen = self.u16()
            if nlen == 0 or nlen > 64:
                raise LegacyFormatError(f"Invalid MFC class name length {nlen} at 0x{self.pos:x}")
            name = self.read_bytes(nlen).decode("ascii", errors="strict")
            cls_idx = self.next_tag
            self.class_map[cls_idx] = (name, schema)
            self.next_tag += 2  # class tag + object tag
            return name, schema
        if tag & 0x8000:
            cls_idx = tag & 0x7FFF
            if cls_idx not in self.class_map:
                raise LegacyFormatError(
                    f"Unknown MFC class reference 0x{tag:04x} (idx={cls_idx}) at 0x{self.pos - 2:x}"
                )
            name, schema = self.class_map[cls_idx]
            self.next_tag += 1  # object tag
            return name, schema
        raise LegacyFormatError(f"Unexpected MFC object reference 0x{tag:04x} at 0x{self.pos - 2:x}")


def _colorref_to_hex(colorref: int) -> str:
    r = colorref & 0xFF
    g = (colorref >> 8) & 0xFF
    b = (colorref >> 16) & 0xFF
    return f"#{r:02X}{g:02X}{b:02X}"


def _contains_arabic_uyghur(text: str) -> bool:
    for ch in text:
        cp = ord(ch)
        if (0x0600 <= cp <= 0x06FF) or (0x0750 <= cp <= 0x077F) or (0xFB50 <= cp <= 0xFDFF) or (0xFE70 <= cp <= 0xFEFF):
            return True
    return False


def _contains_tibetan(text: str) -> bool:
    return any(0x0F00 <= ord(ch) <= 0x0FFF for ch in text)


def _contains_yi(text: str) -> bool:
    return any(0xA000 <= ord(ch) <= 0xA4CF for ch in text)


def _normalize_font(legacy_font: str, text: str) -> str:
    cleaned = legacy_font.strip()
    mapped = _FONT_ALIAS_MAP.get(cleaned, cleaned or "SimSun")
    # Legacy Uyghur/Tibetan/Yi templates often left font='宋体' and relied on GDI fallback
    if mapped == "SimSun":
        if _contains_arabic_uyghur(text):
            return "Microsoft Uighur"
        if _contains_tibetan(text):
            return "Tibetan Modern A"
        if _contains_yi(text):
            return "SIL Yi"
    return mapped


def _read_item_base_prefix(r: _MFCArchiveReader) -> dict[str, Any]:
    color = r.u32()
    tietu_zuose = r.i32()
    tietu_midu = r.i32()
    tietu_png_sz = r.u32()
    has_tietu = tietu_png_sz > 0
    if tietu_png_sz > 0:
        r.read_bytes(tietu_png_sz)
    offset_x = r.i32()
    offset_y = r.i32()
    line_width = r.i32()
    is_solid = r.i32()
    line_style = r.i32()
    return {
        "color": _colorref_to_hex(color),
        "offset_x_mm": offset_x / 100.0,
        "offset_y_mm": offset_y / 100.0,
        "line_width_mm": line_width / 100.0,
        "is_solid": bool(is_solid),
        "line_style": line_style,
        "has_tietu": has_tietu,
        "tietu_midu": tietu_midu,
        "tietu_zuose": tietu_zuose,
    }


def _read_mid_flags(r: _MFCArchiveReader) -> tuple[int, int, int, int, int]:
    return (r.i32(), r.i32(), r.u8(), r.i32(), r.u8())


def _read_edge_style_tail(r: _MFCArchiveReader) -> bytes:
    return r.read_bytes(38)


def _read_char_base(r: _MFCArchiveReader) -> dict[str, Any]:
    n_lines = r.read_count()
    lines = [r.read_cstring() for _ in range(n_lines)]
    font = r.read_cstring()
    a1, a2, a3, a4, a5 = struct.unpack("<iiiii", r.read_bytes(20))
    char_h = r.i32()
    char_w = r.i32()
    b1, b2, b3 = struct.unpack("<iii", r.read_bytes(12))
    n_chars = r.i32()
    if n_chars < 0 or n_chars > 10000:
        raise LegacyFormatError(f"Invalid CCharInfo count {n_chars} at 0x{r.pos:x}")
    r.read_bytes(n_chars * 30)
    return {
        "lines": lines,
        "text": "\n".join(lines),
        "font": font,
        "attrs": (a1, a2, a3, a4, a5),
        "bold": bool(a3 or a1),
        "char_h_mm": char_h / 100.0,
        "char_w_mm": char_w / 100.0,
        "extra": (b1, b2, b3),
    }


def _read_raw_item(r: _MFCArchiveReader) -> Optional[dict[str, Any]]:
    cls, schema = r.read_object_header()
    if cls is None:
        return None
    item: dict[str, Any] = {"class": cls, "schema": schema}
    item.update(_read_item_base_prefix(r))

    if cls in ("CEllipse", "CRectangle", "CPrism"):
        item["width_mm"] = r.i32() / 100.0
        item["height_mm"] = r.i32() / 100.0
        _read_mid_flags(r)
        _read_edge_style_tail(r)
    elif cls in ("CRoundRectangle", "CCutRectangle", "CTruncatEllipse"):
        item["width_mm"] = r.i32() / 100.0
        item["height_mm"] = r.i32() / 100.0
        _read_mid_flags(r)
        _read_edge_style_tail(r)
        item["extra_dim_mm"] = r.i32() / 100.0
    elif cls == "CPointOval":
        item["width_mm"] = r.i32() / 100.0
        item["height_mm"] = r.i32() / 100.0
        _read_mid_flags(r)
        _read_edge_style_tail(r)
        item["pt_w_mm"] = r.i32() / 100.0
        item["pt_h_mm"] = r.i32() / 100.0
    elif cls == "CTriangle":
        item["width_mm"] = r.i32() / 100.0
        item["height_mm"] = r.i32() / 100.0
        _read_mid_flags(r)
        _read_edge_style_tail(r)
        item["tri_mode"] = r.u16()
    elif cls == "CStar":
        _read_mid_flags(r)
        item["width_mm"] = r.i32() / 100.0
        item["height_mm"] = r.i32() / 100.0
    elif cls == "CCenterRoundWire":
        vals = struct.unpack("<iiHiiii", r.read_bytes(26))
        item["wire_vals"] = vals
    elif cls in ("CBrokenLine", "CBezier", "CSpline"):
        n_pts = r.read_count()
        pts = [(r.i32() / 100.0, r.i32() / 100.0) for _ in range(n_pts)]
        is_closed = r.i32()
        item["points_mm"] = pts
        item["is_closed"] = bool(is_closed)
    elif cls == "CRingText":
        _read_mid_flags(r)
        item.update(_read_char_base(r))
        item["ring_w_mm"] = r.i32() / 100.0
        item["ring_h_mm"] = r.i32() / 100.0
        item["wrap_angle_deg"] = r.i32() / 100.0
        item["def_angle_deg"] = r.i32() / 100.0
        item["half_rule"] = r.i32()
        item["ver_top"] = r.u16()
    elif cls == "CHoriVertText":
        _read_mid_flags(r)
        item.update(_read_char_base(r))
        item["box_w_mm"] = r.i32() / 100.0
        item["box_h_mm"] = r.i32() / 100.0
        item["is_hori"] = r.i32()
        item["is_right_to_left"] = r.i32()
    elif cls in ("CBrokenLineCharacter", "CSplineCharacter"):
        _read_mid_flags(r)
        item.update(_read_char_base(r))
        n_pts = r.read_count()
        pts = [(r.i32() / 100.0, r.i32() / 100.0) for _ in range(n_pts)]
        is_closed = r.i32()
        item["points_mm"] = pts
        item["is_closed"] = bool(is_closed)
    elif cls == "CImageItem":
        hdr = r.read_bytes(30)
        w, h = struct.unpack_from("<ii", hdr, 2)
        png_sz = r.u32()
        png_bytes = r.read_bytes(png_sz) if png_sz > 0 else b""
        item["width_mm"] = w / 100.0
        item["height_mm"] = h / 100.0
        item["png_bytes"] = png_bytes
    elif cls == "CCombinaLine":
        n_pts = r.read_count()
        pts = [(r.i32() / 100.0, r.i32() / 100.0) for _ in range(n_pts)]
        is_closed = r.i32()
        n_types = r.read_count()
        pt_types = list(r.read_bytes(n_types))
        item["points_mm"] = pts
        item["pt_types"] = pt_types
        item["is_closed"] = bool(is_closed)
    else:
        raise LegacyFormatError(f"Unsupported legacy MFC class {cls!r} (schema={schema}) at 0x{r.pos:x}")
    return item


def _read_huabu_raw(r: _MFCArchiveReader, *, is_lyz: bool, cls_name: str = "CHuaBu") -> dict[str, Any]:
    left, top, right, bottom = r.i32(), r.i32(), r.i32(), r.i32()
    locked = r.i32()
    if not is_lyz:
        _g1, _g2 = r.i32(), r.i32()
    if cls_name == "CFilm":
        # CFilm is a lightweight bounding marker with no child items or tietu block
        return {
            "class": cls_name,
            "width_mm": max(1.0, (right - left) / 100.0),
            "height_mm": max(1.0, (bottom - top) / 100.0),
            "locked": bool(locked),
            "has_tietu": False,
            "tietu_midu": 10,
            "items": [],
        }
    tietu_color = r.u32()
    _tietu_zuose = r.i32()
    tietu_midu = r.i32()
    tietu_png_sz = r.u32()
    has_tietu = tietu_png_sz > 0
    if tietu_png_sz > 0:
        r.read_bytes(tietu_png_sz)
    item_cnt = r.read_count()
    items: list[dict[str, Any]] = []
    for _ in range(item_cnt):
        it = _read_raw_item(r)
        if it is not None:
            items.append(it)
    if r.remaining() >= 4:
        _tail = r.i32()
    return {
        "class": cls_name,
        "width_mm": max(1.0, (right - left) / 100.0),
        "height_mm": max(1.0, (bottom - top) / 100.0),
        "locked": bool(locked),
        "tietu_color": _colorref_to_hex(tietu_color),
        "has_tietu": has_tietu,
        "tietu_midu": tietu_midu,
        "items": items,
    }


def _cache_embedded_png(png_bytes: bytes) -> str:
    """Persist an embedded ``CImageItem`` PNG to the OS temp directory (never legacy dirs)."""
    if not png_bytes or not png_bytes.startswith(PNG_MAGIC):
        return ""
    digest = hashlib.md5(png_bytes).hexdigest()
    cache_dir = Path(tempfile.gettempdir()) / "netseal_next_legacy_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"{digest}.png"
    if not target.exists():
        target.write_bytes(png_bytes)
    return str(target)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _infer_shape_and_borders(
    raw_seal: dict[str, Any],
) -> tuple[SealShape, float, float, float, bool, float, float, float, set[int]]:
    """Determine primary SealShape, dimensions, border/inner-border, and consumed item indices."""
    items = raw_seal["items"]
    shape_classes = (
        "CEllipse",
        "CRectangle",
        "CRoundRectangle",
        "CCutRectangle",
        "CPrism",
        "CTriangle",
        "CTruncatEllipse",
        "CPointOval",
    )
    candidates: list[tuple[int, dict[str, Any], float]] = []
    for idx, it in enumerate(items):
        if it["class"] in shape_classes and not it.get("is_solid", False):
            w = abs(float(it.get("width_mm", 0.0)))
            h = abs(float(it.get("height_mm", 0.0)))
            if w >= 4.0 and h >= 4.0:
                candidates.append((idx, it, w * h))

    consumed: set[int] = set()
    corner_radius_mm = 0.0
    inner_border = False
    inner_border_width_mm = 0.45
    inner_border_offset_mm = 1.2

    if not candidates:
        # Borderless seal (e.g. text-only strip or rubber stamp)
        w = max(8.0, float(raw_seal["width_mm"]))
        h = max(6.0, float(raw_seal["height_mm"]))
        if w / max(h, 0.1) >= 1.8:
            shape = SealShape.STRIP
        elif abs(w - h) <= 1.5:
            shape = SealShape.SQUARE
        else:
            shape = SealShape.RECTANGLE
        return shape, round(w, 2), round(h, 2), 0.0, False, 0.45, 1.2, 0.0, consumed

    candidates.sort(key=lambda t: t[2], reverse=True)
    outer_idx, outer, _ = candidates[0]
    consumed.add(outer_idx)

    w = max(6.0, abs(float(outer["width_mm"])))
    h = max(6.0, abs(float(outer["height_mm"])))
    bw = _clamp(float(outer.get("line_width_mm", 1.0)), 0.2, 4.0)
    cls = outer["class"]

    if cls in ("CEllipse", "CTruncatEllipse", "CPointOval"):
        # Legacy circle seals often use 42.0x41.0mm (1mm optical squish); treat <=5% diff as CIRCLE
        if abs(w - h) / max(w, h) <= 0.05:
            shape = SealShape.CIRCLE
            d = round(max(w, h), 2)
            w, h = d, d
        else:
            shape = SealShape.OVAL
    elif cls == "CPrism":
        shape = SealShape.DIAMOND
    elif cls == "CTriangle":
        shape = getattr(SealShape, "TRIANGLE", SealShape.RECTANGLE)
    elif cls in ("CRectangle", "CRoundRectangle", "CCutRectangle"):
        if cls == "CRoundRectangle":
            corner_radius_mm = _clamp(float(outer.get("extra_dim_mm", 1.5)), 0.0, min(w, h) / 2.0)
        if w / max(h, 0.1) >= 2.0:
            shape = SealShape.STRIP
        elif abs(w - h) / max(w, h) <= 0.08:
            shape = SealShape.SQUARE
        else:
            shape = SealShape.RECTANGLE
    else:
        shape = SealShape.CIRCLE if abs(w - h) <= 1.5 else SealShape.RECTANGLE

    # Detect a concentric inner border of the same shape family
    for idx, cand, _ in candidates[1:]:
        if cand["class"] == cls:
            cw = abs(float(cand["width_mm"]))
            ch = abs(float(cand["height_mm"]))
            ox = abs(float(cand.get("offset_x_mm", 0.0)))
            oy = abs(float(cand.get("offset_y_mm", 0.0)))
            if ox <= 1.5 and oy <= 1.5 and cw < w - 0.5 and ch < h - 0.5:
                offset = ((w - cw) + (h - ch)) / 4.0
                if 0.3 <= offset <= min(w, h) * 0.35:
                    inner_border = True
                    inner_border_width_mm = _clamp(float(cand.get("line_width_mm", 0.45)), 0.15, 3.0)
                    inner_border_offset_mm = round(offset, 2)
                    consumed.add(idx)
                    break

    return (
        shape,
        round(w, 2),
        round(h, 2),
        round(bw, 2),
        inner_border,
        round(inner_border_width_mm, 2),
        round(inner_border_offset_mm, 2),
        round(corner_radius_mm, 2),
        consumed,
    )


def _convert_raw_seal_to_document(
    raw_seal: dict[str, Any],
    name: str,
    preview_png: Optional[bytes] = None,
) -> tuple[SealDocument, int, list[str], list[str], list[str]]:
    """Convert a decoded raw ``CHuaBu`` dict into a canonical ``SealDocument``."""
    items = raw_seal["items"]
    raw_classes = [it["class"] for it in items]
    unsupported: list[str] = []
    warnings: list[str] = []

    (
        shape,
        width_mm,
        height_mm,
        border_width_mm,
        inner_border,
        inner_border_width_mm,
        inner_border_offset_mm,
        corner_radius_mm,
        consumed_borders,
    ) = _infer_shape_and_borders(raw_seal)

    # Determine dominant seal color (prefer first non-white/non-gray item color)
    seal_color = "#D92626"
    for it in items:
        c = it.get("color", "#FF0000")
        if c.upper() not in ("#FFFFFF", "#C0C0C0", "#000000"):
            seal_color = c
            break
    else:
        if items:
            seal_color = items[0].get("color", "#D92626")

    elements: list[SealElement] = []
    arc_idx = 0
    horiz_idx = 0
    emblem_idx = 0
    line_idx = 0

    for idx, it in enumerate(items):
        if idx in consumed_borders:
            continue
        cls = it["class"]
        item_color = it.get("color")
        elem_color = None if (not item_color or item_color.upper() == seal_color.upper()) else item_color

        if cls == "CRingText":
            text = str(it.get("text", "")).strip()
            if not text:
                continue
            arc_idx += 1
            char_h = max(1.0, float(it.get("char_h_mm", 5.0)))
            char_w = max(0.8, float(it.get("char_w_mm", 3.5)))
            ring_w = max(6.0, float(it.get("ring_w_mm", width_mm - 2.0)))
            ring_h = max(6.0, float(it.get("ring_h_mm", height_mm - 2.0)))
            wrap_deg = _clamp(abs(float(it.get("wrap_angle_deg", 240.0))), 12.0, 355.0)
            def_deg = float(it.get("def_angle_deg", 0.0))
            top_side = int(it.get("half_rule", 1)) != 0

            # Legacy tall seal glyphs have char_h=8..10mm, char_w=3..4.5mm.
            # Map to NetSeal-Next font_size_mm + scale_x so text fits inside ring cleanly.
            if char_h > 6.2:
                font_size_mm = round(_clamp(char_h * 0.58, 3.8, 7.5), 2)
                scale_x = round(_clamp(char_w / font_size_mm, 0.45, 1.25), 2)
            else:
                font_size_mm = round(_clamp(char_h, 1.8, 7.5), 2)
                scale_x = round(_clamp(char_w / max(char_h, 0.1), 0.45, 1.25), 2)

            # Centerline radius = outer ring radius minus half the visual glyph height
            eff_band_h = min(char_h, font_size_mm * 1.45)
            rx = round(_clamp((ring_w - eff_band_h) / 2.0, 3.0, width_mm / 2.0 - border_width_mm - 0.5), 2)
            ry = round(_clamp((ring_h - eff_band_h) / 2.0, 3.0, height_mm / 2.0 - border_width_mm - 0.5), 2)
            if shape == SealShape.CIRCLE:
                r_avg = round((rx + ry) / 2.0, 2)
                rx, ry = r_avg, r_avg

            if top_side:
                start_deg = round(-wrap_deg / 2.0 + def_deg, 2)
                label = "环绕文字" if arc_idx == 1 else f"环绕文字 {arc_idx}"
            else:
                start_deg = round(180.0 - wrap_deg / 2.0 + def_deg, 2)
                label = "底部弧形文字"

            elements.append(
                ArcTextElement(
                    id=f"legacy_arc_{arc_idx}",
                    label=label,
                    color=elem_color,
                    text=text,
                    font_family=_normalize_font(str(it.get("font", "")), text),
                    font_size_mm=font_size_mm,
                    bold=bool(it.get("bold", True)),
                    radius_x_mm=rx,
                    radius_y_mm=ry,
                    start_angle_deg=start_deg,
                    sweep_angle_deg=round(wrap_deg, 2),
                    char_spacing_ratio=1.0,
                    scale_x=scale_x,
                    top_side=top_side,
                    inward=False,
                )
            )

        elif cls == "CHoriVertText":
            raw_lines = [ln.strip() for ln in it.get("lines", []) if ln.strip()]
            text = "\n".join(raw_lines) if raw_lines else str(it.get("text", "")).strip()
            if not text:
                continue
            is_hori = int(it.get("is_hori", 1)) != 0
            vertical = not is_hori
            rtl_layout = int(it.get("is_right_to_left", 0)) != 0
            char_h = max(1.0, float(it.get("char_h_mm", 4.0)))
            char_w = max(0.8, float(it.get("char_w_mm", 3.5)))
            box_w = abs(float(it.get("box_w_mm", 0.0)))
            box_h = abs(float(it.get("box_h_mm", 0.0)))
            ox = float(it.get("offset_x_mm", 0.0))
            oy = float(it.get("offset_y_mm", 0.0))
            font_fam = _normalize_font(str(it.get("font", "")), text)
            bold_flag = bool(it.get("bold", True))
            inner_w = max(4.0, width_mm - 2.0 * border_width_mm - 0.8)
            inner_h = max(4.0, height_mm - 2.0 * border_width_mm - 0.8)

            # Square / personal name seals with 2 columns or 2 rows (e.g. 三字名章 A-D, 四字方名章)
            if (
                len(raw_lines) == 2
                and shape in (SealShape.SQUARE, SealShape.RECTANGLE)
                and box_w >= 8.0
                and box_h >= 8.0
                and box_w <= width_mm
                and box_h <= height_mm
                and max(len(raw_lines[0]), len(raw_lines[1])) <= 3
            ):
                eff_w = min(box_w, inner_w)
                eff_h = min(box_h, inner_h)
                if vertical:
                    # 2 vertical columns; rtl_layout=True puts line[0] on right, line[1] on left
                    col_xs = [eff_w * 0.25, -eff_w * 0.25] if rtl_layout else [-eff_w * 0.25, eff_w * 0.25]
                    col_w = eff_w * 0.46
                    for col_i, line_txt in enumerate(raw_lines):
                        horiz_idx += 1
                        n_ch = max(1, len(line_txt))
                        if n_ch == 1 and max(len(raw_lines[0]), len(raw_lines[1])) >= 2:
                            # Single char spans full column height (e.g. "印" in 三字名章)
                            fsize = round(_clamp(eff_h * 0.88, 3.0, inner_h), 2)
                            sx = round(_clamp(col_w / max(fsize, 0.1), 0.45, 1.0), 2)
                            lspace = 0.0
                        else:
                            cell_h = eff_h / n_ch
                            fsize = round(_clamp(min(char_h, cell_h * 0.94), 2.0, inner_h), 2)
                            sx = round(_clamp(col_w / max(fsize, 0.1), 0.55, 1.15), 2)
                            lspace = round(max(0.0, (eff_h - fsize * n_ch) / max(n_ch, 1) * 0.4), 2)
                        elements.append(
                            HorizTextElement(
                                id=f"legacy_txt_{horiz_idx}",
                                label=f"竖排文字 {horiz_idx}",
                                color=elem_color,
                                text=line_txt,
                                font_family=font_fam,
                                font_size_mm=fsize,
                                bold=bold_flag,
                                x_mm=round(ox + col_xs[col_i], 2),
                                y_mm=round(oy, 2),
                                letter_spacing_mm=lspace,
                                line_spacing_ratio=1.05,
                                scale_x=sx,
                                max_width_mm=0.0,
                                vertical=True,
                                rtl=False,
                            )
                        )
                else:
                    # 2 horizontal rows (e.g. 三字名章 C/D)
                    row_ys = [-eff_h * 0.25, eff_h * 0.25]
                    row_h = eff_h * 0.46
                    for row_i, line_txt in enumerate(raw_lines):
                        horiz_idx += 1
                        n_ch = max(1, len(line_txt))
                        fsize = round(_clamp(min(char_h, row_h * 0.94), 2.0, inner_h), 2)
                        if n_ch == 1 and max(len(raw_lines[0]), len(raw_lines[1])) >= 2:
                            sx = round(_clamp((eff_w * 0.82) / max(fsize, 0.1), 0.85, 1.8), 2)
                        else:
                            sx = round(_clamp((eff_w / n_ch) / max(fsize, 0.1), 0.55, 1.15), 2)
                        elements.append(
                            HorizTextElement(
                                id=f"legacy_txt_{horiz_idx}",
                                label=f"横排文字 {horiz_idx}",
                                color=elem_color,
                                text=line_txt,
                                font_family=font_fam,
                                font_size_mm=fsize,
                                bold=bold_flag,
                                x_mm=round(ox, 2),
                                y_mm=round(oy + row_ys[row_i], 2),
                                letter_spacing_mm=0.2,
                                line_spacing_ratio=1.1,
                                scale_x=sx,
                                max_width_mm=round(eff_w, 2),
                                vertical=False,
                                rtl=False,
                            )
                        )
                continue

            horiz_idx += 1
            max_font_cap = min(inner_h * 0.96, 18.5)
            if vertical:
                font_size_mm = round(_clamp(max(char_w, char_h) * 0.86, 1.8, max_font_cap), 2)
                scale_x = round(_clamp(min(char_w, char_h) / max(char_w, char_h, 0.1), 0.50, 1.25), 2)
                max_w = 0.0
            else:
                if char_h >= 12.0 and shape == SealShape.SQUARE:
                    # Tall single-row square name seals (e.g. 两字名章 20mm: char_h=18.9, char_w=8.4)
                    font_size_mm = round(_clamp(char_h * 0.90, 2.0, max_font_cap), 2)
                    scale_x = round(_clamp(char_w / max(font_size_mm, 0.1), 0.42, 1.25), 2)
                else:
                    font_size_mm = round(_clamp(char_h * (0.82 if char_h > 5.5 else 0.92), 1.8, max_font_cap), 2)
                    scale_x = round(_clamp(char_w / max(font_size_mm, 0.1), 0.45, 1.25), 2)
                max_w = round(box_w, 2) if (2.0 <= box_w <= width_mm * 0.95) else 0.0

            rtl = _contains_arabic_uyghur(text)
            elements.append(
                HorizTextElement(
                    id=f"legacy_txt_{horiz_idx}",
                    label=f"横排文字 {horiz_idx}" if not vertical else f"竖排文字 {horiz_idx}",
                    color=elem_color,
                    text=text,
                    font_family=font_fam,
                    font_size_mm=font_size_mm,
                    bold=bold_flag,
                    x_mm=round(ox, 2),
                    y_mm=round(oy, 2),
                    letter_spacing_mm=0.25,
                    line_spacing_ratio=1.2,
                    scale_x=scale_x,
                    max_width_mm=max_w,
                    vertical=vertical,
                    rtl=rtl,
                )
            )

        elif cls == "CStar":
            emblem_idx += 1
            sz = max(3.0, max(abs(float(it.get("width_mm", 12.0))), abs(float(it.get("height_mm", 12.0)))))
            elements.append(
                EmblemElement(
                    id=f"legacy_star_{emblem_idx}",
                    label="中心五角星" if emblem_idx == 1 else f"五角星 {emblem_idx}",
                    color=elem_color,
                    emblem_type="star",
                    x_mm=round(float(it.get("offset_x_mm", 0.0)), 2),
                    y_mm=round(float(it.get("offset_y_mm", 0.0)), 2),
                    size_mm=round(sz, 2),
                    rotation_deg=0.0,
                    tint_with_seal_color=True,
                )
            )

        elif cls == "CImageItem":
            emblem_idx += 1
            png_bytes = it.get("png_bytes", b"")
            icon_path = _cache_embedded_png(png_bytes) if png_bytes else ""
            sz = max(3.0, max(abs(float(it.get("width_mm", 10.0))), abs(float(it.get("height_mm", 10.0)))))
            elements.append(
                EmblemElement(
                    id=f"legacy_img_{emblem_idx}",
                    label=f"嵌入徽标 {emblem_idx}",
                    color=elem_color,
                    emblem_type="custom_image" if icon_path else "none",
                    icon_path=icon_path,
                    x_mm=round(float(it.get("offset_x_mm", 0.0)), 2),
                    y_mm=round(float(it.get("offset_y_mm", 0.0)), 2),
                    size_mm=round(sz, 2),
                    rotation_deg=0.0,
                    tint_with_seal_color=False,
                )
            )

        elif cls == "CCenterRoundWire":
            # Date-wheel box or divider wire:
            # wire_vals = (top_w, gap_h, wire_type, bot_w, box_w, vert_h, vert_lw) in 0.01mm
            top_w, gap_h, wire_type, bot_w, box_w, _vert_h, lw = it["wire_vals"]
            ox = float(it.get("offset_x_mm", 0.0))
            oy = float(it.get("offset_y_mm", 0.0))
            line_w = _clamp(lw / 100.0 if lw > 0 else float(it.get("line_width_mm", 0.5)), 0.2, 2.5)
            max_hw = max(2.0, width_mm / 2.0 - border_width_mm - 0.5)
            max_hh = max(2.0, height_mm / 2.0 - border_width_mm - 0.5)

            if wire_type == 1:
                # Single horizontal divider line
                half_w = _clamp(top_w / 200.0, 2.0, max_hw)
                line_idx += 1
                elements.append(
                    LineElement(
                        id=f"legacy_wire_{line_idx}",
                        label="横分割线",
                        color=elem_color,
                        x1_mm=round(ox - half_w, 2),
                        y1_mm=round(oy, 2),
                        x2_mm=round(ox + half_w, 2),
                        y2_mm=round(oy, 2),
                        width_mm=round(line_w, 2),
                    )
                )
            elif wire_type == 6:
                # Single vertical divider line
                half_h = _clamp(gap_h / 200.0, 2.0, max_hh)
                line_idx += 1
                elements.append(
                    LineElement(
                        id=f"legacy_wire_{line_idx}",
                        label="竖分割线",
                        color=elem_color,
                        x1_mm=round(ox, 2),
                        y1_mm=round(oy - half_h, 2),
                        x2_mm=round(ox, 2),
                        y2_mm=round(oy + half_h, 2),
                        width_mm=round(line_w, 2),
                    )
                )
            elif wire_type == 3:
                # Dual horizontal chord lines (e.g. 日本章)
                half_gap = _clamp(gap_h / 200.0, 1.0, max_hh)
                for sign, w_raw, lbl in ((-1.0, top_w, "上分割线"), (1.0, bot_w, "下分割线")):
                    y_pos = oy + sign * half_gap
                    hw = _clamp(w_raw / 200.0, 2.0, max_hw)
                    if shape in (SealShape.CIRCLE, SealShape.OVAL):
                        ry_in = max(1.0, height_mm / 2.0 - border_width_mm)
                        rx_in = max(1.0, width_mm / 2.0 - border_width_mm)
                        ratio = min(0.98, abs(y_pos) / ry_in)
                        chord_hw = rx_in * ((1.0 - ratio * ratio) ** 0.5)
                        hw = min(hw, max(2.0, chord_hw))
                    line_idx += 1
                    elements.append(
                        LineElement(
                            id=f"legacy_wire_{line_idx}",
                            label=lbl,
                            color=elem_color,
                            x1_mm=round(ox - hw, 2),
                            y1_mm=round(y_pos, 2),
                            x2_mm=round(ox + hw, 2),
                            y2_mm=round(y_pos, 2),
                            width_mm=round(line_w, 2),
                        )
                    )
            else:
                # Centered date-wheel box (wire_type == 0, e.g. 三角转轮/圆转轮/方转轮):
                # 4 LineElements forming the actual centered box (box_w x gap_h)
                bw_mm = (box_w / 100.0) if box_w > 0 else (min(top_w, bot_w) / 100.0)
                bh_mm = (gap_h / 100.0) if gap_h > 0 else 10.0
                half_w = _clamp(bw_mm / 2.0, 2.0, max_hw)
                half_h = _clamp(bh_mm / 2.0, 1.5, max_hh)
                # Clamp width inside triangle at box bottom y if triangular seal
                if shape == getattr(SealShape, "TRIANGLE", None):
                    # Top edge at y = -height_mm/2, apex at y = +height_mm/2
                    y_bot = oy + half_h
                    t = _clamp((y_bot + height_mm / 2.0) / max(height_mm, 1.0), 0.0, 0.95)
                    tri_hw = (width_mm / 2.0 - border_width_mm * 1.5) * (1.0 - t)
                    half_w = min(half_w, max(3.0, tri_hw))
                x1, x2 = round(ox - half_w, 2), round(ox + half_w, 2)
                y1, y2 = round(oy - half_h, 2), round(oy + half_h, 2)
                box_segments = (
                    (x1, y1, x2, y1, "转轮框上边"),
                    (x1, y2, x2, y2, "转轮框下边"),
                    (x1, y1, x1, y2, "转轮框左边"),
                    (x2, y1, x2, y2, "转轮框右边"),
                )
                for sx1, sy1, sx2, sy2, lbl in box_segments:
                    line_idx += 1
                    elements.append(
                        LineElement(
                            id=f"legacy_wire_{line_idx}",
                            label=lbl,
                            color=elem_color,
                            x1_mm=sx1,
                            y1_mm=sy1,
                            x2_mm=sx2,
                            y2_mm=sy2,
                            width_mm=round(line_w, 2),
                        )
                    )

        elif cls == "CBrokenLine":
            pts = it.get("points_mm", [])
            ox = float(it.get("offset_x_mm", 0.0))
            oy = float(it.get("offset_y_mm", 0.0))
            line_w = _clamp(float(it.get("line_width_mm", 0.6)), 0.2, 3.0)
            for p_i in range(len(pts) - 1):
                line_idx += 1
                x1, y1 = pts[p_i]
                x2, y2 = pts[p_i + 1]
                elements.append(
                    LineElement(
                        id=f"legacy_line_{line_idx}",
                        label=f"线段 {line_idx}",
                        color=elem_color,
                        x1_mm=round(ox + x1, 2),
                        y1_mm=round(oy + y1, 2),
                        x2_mm=round(ox + x2, 2),
                        y2_mm=round(oy + y2, 2),
                        width_mm=round(line_w, 2),
                    )
                )

        elif cls in ("CBrokenLineCharacter", "CSplineCharacter"):
            # Path-bound text -> decode readable text, orientation, and fitted bounds into editable element
            text = str(it.get("text", "")).strip()
            if text:
                horiz_idx += 1
                pts = it.get("points_mm", [])
                ox = float(it.get("offset_x_mm", 0.0))
                oy = float(it.get("offset_y_mm", 0.0))
                if len(pts) >= 2:
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    dx = abs(pts[-1][0] - pts[0][0])
                    dy = abs(pts[-1][1] - pts[0][1])
                    cx = (min(xs) + max(xs)) / 2.0
                    cy = (min(ys) + max(ys)) / 2.0
                    span_x = max(xs) - min(xs)
                    span_y = max(ys) - min(ys)
                else:
                    dx = dy = span_x = span_y = 0.0
                    cx = pts[0][0] if pts else 0.0
                    cy = pts[0][1] if pts else 0.0

                vertical = dy > dx * 1.5 and dy >= 3.0
                char_h = max(1.0, float(it.get("char_h_mm", 4.0)))
                char_w = max(0.8, float(it.get("char_w_mm", 3.5)))
                inner_w = max(4.0, width_mm - 2.0 * border_width_mm - 1.0)
                inner_h = max(4.0, height_mm - 2.0 * border_width_mm - 1.0)

                if vertical:
                    n_ch = max(1, len(text))
                    fit_h = (min(span_y, inner_h) / n_ch) if span_y >= 4.0 else char_h
                    fsize = round(_clamp(min(char_h, fit_h * 0.92), 1.8, inner_h * 0.8), 2)
                    sx = round(_clamp(char_w / max(fsize, 0.1), 0.50, 1.25), 2)
                    max_w = 0.0
                    # Shift slightly inward if path lies on column left edge
                    pos_x = _clamp(ox + cx + (fsize * 0.35 if cx < -inner_w * 0.35 else 0.0), -inner_w / 2.0, inner_w / 2.0)
                    pos_y = _clamp(oy + cy, -inner_h / 2.0, inner_h / 2.0)
                else:
                    fsize = round(_clamp(char_h * 0.85, 1.8, min(inner_h * 0.5, 9.0)), 2)
                    sx = round(_clamp(char_w / max(fsize, 0.1), 0.45, 1.25), 2)
                    max_w = round(_clamp(span_x, 4.0, inner_w), 2) if span_x >= 4.0 else 0.0
                    pos_x = _clamp(ox + cx, -inner_w / 2.0, inner_w / 2.0)
                    pos_y = _clamp(oy + cy, -inner_h / 2.0, inner_h / 2.0)

                elements.append(
                    HorizTextElement(
                        id=f"legacy_pathtxt_{horiz_idx}",
                        label=f"路径文字 {horiz_idx}",
                        color=elem_color,
                        text=text,
                        font_family=_normalize_font(str(it.get("font", "")), text),
                        font_size_mm=fsize,
                        bold=bool(it.get("bold", True)),
                        x_mm=round(pos_x, 2),
                        y_mm=round(pos_y, 2),
                        letter_spacing_mm=0.2,
                        line_spacing_ratio=1.15,
                        scale_x=sx,
                        max_width_mm=max_w,
                        vertical=vertical,
                        rtl=_contains_arabic_uyghur(text),
                    )
                )
                note = f"已将旧版路径文字 ({cls}) 转换为可编辑文字图层"
                if note not in warnings:
                    warnings.append(note)
            else:
                unsupported.append(cls)

        else:
            # Exotic vector primitives (CBezier, CSpline, CCombinaLine, extra shapes, etc.)
            unsupported.append(cls)

    if unsupported:
        uniq = sorted(set(unsupported))
        warnings.append(f"包含旧版扩展图元 ({', '.join(uniq)})，已保留可编辑核心文字与主体结构")

    aging = AgingConfig(enabled=bool(raw_seal.get("has_tietu", False)))
    if aging.enabled:
        aging.intensity = round(_clamp(float(raw_seal.get("tietu_midu", 35)), 15.0, 75.0), 1)

    preview_b64 = base64.b64encode(preview_png).decode("ascii") if preview_png else None
    doc = SealDocument(
        name=name,
        shape=shape,
        width_mm=width_mm,
        height_mm=height_mm,
        color=seal_color,
        border_width_mm=border_width_mm,
        inner_border=inner_border,
        inner_border_width_mm=inner_border_width_mm,
        inner_border_offset_mm=inner_border_offset_mm,
        dpi=600,
        aging=aging,
        elements=elements,
        corner_radius_mm=corner_radius_mm,
        preview_png_b64=preview_b64,
    )
    return doc, len(elements), raw_classes, sorted(set(unsupported)), warnings


def is_valid_legacy_file(path: str | Path) -> tuple[bool, str]:
    """Quickly validate a legacy ``.lyz`` or ``.yzf`` file without mutating it.

    Returns ``(True, "ok")`` for valid files, or ``(False, reason)`` for corrupted
    files (such as the 8 known 4-byte all-zero ``.lyz`` stubs).
    """
    p = Path(path)
    if not p.is_file():
        return False, "文件不存在"
    size = p.stat().st_size
    ext = p.suffix.lower()
    if ext == ".lyz":
        if size <= 16:
            return False, f"模板文件已损坏（仅 {size} 字节空桩）"
        head = p.read_bytes()[:12]
        png_size = struct.unpack_from("<I", head, 0)[0]
        if png_size == 0:
            return False, "模板文件头为全零（损坏的空模板）"
        if 4 + png_size >= size:
            return False, f"模板 PNG 长度越界 ({png_size} >= {size - 4})"
        if head[4:12] != PNG_MAGIC:
            return False, "缺少有效的内嵌 PNG 预览头"
        return True, "ok"
    if ext == ".yzf":
        if size < 16:
            return False, f"印章文件过小（{size} 字节）"
        head = p.read_bytes()[:64]
        if b"CHuaBu" not in head and b"CFilm" not in head:
            return False, "未找到有效的 MFC CHuaBu 序列化头"
        return True, "ok"
    return False, f"不支持的旧版文件扩展名: {ext}"


def extract_lyz_thumbnail(path: str | Path) -> Optional[bytes]:
    """Extract the embedded PNG preview bytes from a valid ``.lyz`` template file."""
    p = Path(path)
    if not p.is_file() or p.suffix.lower() != ".lyz":
        return None
    raw = p.read_bytes()
    if len(raw) < 16:
        return None
    png_size = struct.unpack_from("<I", raw, 0)[0]
    if png_size < 16 or 4 + png_size > len(raw):
        return None
    png = raw[4 : 4 + png_size]
    if not png.startswith(PNG_MAGIC):
        return None
    return png


extract_legacy_thumbnail = extract_lyz_thumbnail


def parse_legacy_file(path: str | Path) -> LegacyParseResult:
    """Parse a legacy ``.lyz`` or ``.yzf`` file into editable ``SealDocument`` object(s).

    Raises ``LegacyFormatError`` for corrupted/empty files (including 4-byte null ``.lyz`` stubs).
    """
    p = Path(path)
    valid, reason = is_valid_legacy_file(p)
    if not valid:
        raise LegacyFormatError(f"{p.name}: {reason}")

    raw = p.read_bytes()
    ext = p.suffix.lower()
    base_name = p.stem

    if ext == ".lyz":
        png_size = struct.unpack_from("<I", raw, 0)[0]
        preview_png = raw[4 : 4 + png_size]
        reader = _MFCArchiveReader(raw, pos=4 + png_size)
        raw_seal = _read_huabu_raw(reader, is_lyz=True)
        doc, decoded_cnt, raw_classes, unsupported, warnings = _convert_raw_seal_to_document(
            raw_seal, name=base_name, preview_png=preview_png
        )
        return LegacyParseResult(
            source_path=p,
            source_format="lyz",
            document=doc,
            documents=[doc],
            preview_png=preview_png,
            decoded_element_count=decoded_cnt,
            total_raw_items=len(raw_seal["items"]),
            raw_classes=raw_classes,
            unsupported_classes=unsupported,
            warnings=warnings,
            trailing_bytes=reader.remaining(),
        )

    # .yzf document (may contain 1..N seals)
    reader = _MFCArchiveReader(raw, pos=0)
    seal_count = reader.read_count()
    raw_seals: list[dict[str, Any]] = []
    for _ in range(seal_count):
        cls, _schema = reader.read_object_header()
        if cls is None:
            continue
        if cls not in ("CHuaBu", "CFilm"):
            raise LegacyFormatError(f"{p.name}: 预期 CHuaBu/CFilm，实际为 {cls!r}")
        raw_seals.append(_read_huabu_raw(reader, is_lyz=False, cls_name=cls))

    if not raw_seals:
        raise LegacyFormatError(f"{p.name}: 文件中未包含任何有效印章对象")

    documents: list[SealDocument] = []
    all_raw_classes: list[str] = []
    all_unsupported: set[str] = set()
    all_warnings: list[str] = []
    total_raw_items = 0

    non_empty_seals = [rs for rs in raw_seals if not (rs["class"] == "CFilm" and not rs["items"])]
    used_names: set[str] = set()
    for s_idx, rs in enumerate(non_empty_seals):
        if len(non_empty_seals) == 1:
            doc_name = base_name
        else:
            # Derive a clear distinct name from the seal's primary readable text
            cand_texts: list[str] = []
            for it in rs["items"]:
                if it["class"] in ("CRingText", "CHoriVertText", "CBrokenLineCharacter", "CSplineCharacter"):
                    txt = " ".join(str(it.get("text", "")).split()).strip()
                    if txt:
                        cand_texts.append(txt)
            # Prefer a non-numeric descriptive text over a bare serial number
            primary_txt = next((t for t in cand_texts if not t.replace("-", "").replace(" ", "").isdigit()), None)
            if primary_txt is None and cand_texts:
                primary_txt = cand_texts[0]
            if primary_txt:
                snippet = primary_txt[:14] + ("…" if len(primary_txt) > 14 else "")
                doc_name = snippet
                if doc_name in used_names:
                    doc_name = f"{snippet} #{s_idx + 1}"
            else:
                doc_name = f"{base_name} #{s_idx + 1}"
            if doc_name in used_names:
                doc_name = f"{base_name} #{s_idx + 1}"
            used_names.add(doc_name)
        doc, _dec, rcls, unsup, warns = _convert_raw_seal_to_document(rs, name=doc_name, preview_png=None)
        documents.append(doc)
        all_raw_classes.extend(rcls)
        all_unsupported.update(unsup)
        for w in warns:
            if w not in all_warnings:
                all_warnings.append(w)
        total_raw_items += len(rs["items"])

    if not documents:
        raise LegacyFormatError(f"{p.name}: 未解析出可显示的印章文档")

    # Prefer the first seal that has elements (some multi-seal docs start with an empty canvas)
    primary = next((d for d in documents if d.elements), documents[0])
    if len(documents) > 1:
        all_warnings.append(f"该 .yzf 文档包含 {len(documents)} 枚印章，默认载入第 1 枚（可通过 documents 访问全部）")

    return LegacyParseResult(
        source_path=p,
        source_format="yzf",
        document=primary,
        documents=documents,
        preview_png=None,
        decoded_element_count=len(primary.elements),
        total_raw_items=total_raw_items,
        raw_classes=all_raw_classes,
        unsupported_classes=sorted(all_unsupported),
        warnings=all_warnings,
        trailing_bytes=reader.remaining(),
    )


def load_legacy_document(path: str | Path, seal_index: int = 0) -> SealDocument:
    """Load a single editable ``SealDocument`` from a legacy ``.lyz`` or ``.yzf`` file."""
    res = parse_legacy_file(path)
    if seal_index == 0:
        return res.document
    if 0 <= seal_index < len(res.documents):
        return res.documents[seal_index]
    raise IndexError(f"seal_index={seal_index} out of range (total={len(res.documents)})")
