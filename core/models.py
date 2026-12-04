"""Canonical document, element, aging, and preset models for NetSeal-Next.

Coordinate & angle conventions (shared by render engine, canvas UI, and parsers):
- Origin (0, 0) is the geometric center of the seal, measured in millimeters (mm).
- +X points right, +Y points down (standard Qt / Pillow screen axes).
- Angles for ArcTextElement:
  * 0 deg is 12 o'clock (top, (0, -R)), increasing clockwise
    (90 deg = 3 o'clock, 180 deg = 6 o'clock, -90/270 deg = 9 o'clock).
  * The arc occupies the angular span [start_angle_deg, start_angle_deg + sweep_angle_deg].
  * When top_side=True: characters flow clockwise from start_angle_deg to
    start_angle_deg + sweep_angle_deg (reading left-to-right across the top).
  * When top_side=False: characters flow counter-clockwise from
    start_angle_deg + sweep_angle_deg to start_angle_deg (reading left-to-right
    upright along the bottom rim; e.g. start=140, sweep=80 spans 220 -> 140 deg
    centered symmetrically around 180 deg / 6 o'clock).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import json
from typing import Any, Optional
import uuid


def _new_id() -> str:
    return uuid.uuid4().hex[:8]


class SealShape(str, Enum):
    CIRCLE = "circle"
    OVAL = "oval"
    SQUARE = "square"
    RECTANGLE = "rectangle"
    DIAMOND = "diamond"
    TRIANGLE = "triangle"
    STRIP = "strip"

    @classmethod
    def from_value(cls, value: str | "SealShape") -> "SealShape":
        if isinstance(value, cls):
            return value
        normalized = str(value).strip().lower()
        for member in cls:
            if member.value == normalized or member.name.lower() == normalized:
                return member
        raise ValueError(f"Unknown SealShape: {value!r}")


@dataclass
class AgingConfig:
    """Ink aging / vintage stamp simulation & border anti-counterfeit notch parameters.

    Toggling ``enabled = True`` works in a single click with sensible defaults
    (intensity=38) and has zero hidden prerequisites.
    ``anti_counterfeit`` works independently of ``enabled`` or combined with it.
    """

    enabled: bool = False
    intensity: float = 38.0
    seed: int = 42
    edge_bleed: float = 28.0
    paper_grain: float = 45.0
    speckles: float = 35.0
    scratches: float = 22.0
    anti_counterfeit: bool = False
    anti_counterfeit_count: int = 10
    anti_counterfeit_width_mm: float = 0.45
    anti_counterfeit_seed: int = 101

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "intensity": float(self.intensity),
            "seed": int(self.seed),
            "edge_bleed": float(self.edge_bleed),
            "paper_grain": float(self.paper_grain),
            "speckles": float(self.speckles),
            "scratches": float(self.scratches),
            "anti_counterfeit": bool(self.anti_counterfeit),
            "anti_counterfeit_count": int(self.anti_counterfeit_count),
            "anti_counterfeit_width_mm": float(self.anti_counterfeit_width_mm),
            "anti_counterfeit_seed": int(self.anti_counterfeit_seed),
        }

    @classmethod
    def from_dict(cls, data: Optional[dict[str, Any]]) -> "AgingConfig":
        if not data:
            return cls()
        return cls(
            enabled=bool(data.get("enabled", False)),
            intensity=float(data.get("intensity", 38.0)),
            seed=int(data.get("seed", 42)),
            edge_bleed=float(data.get("edge_bleed", 28.0)),
            paper_grain=float(data.get("paper_grain", 45.0)),
            speckles=float(data.get("speckles", 35.0)),
            scratches=float(data.get("scratches", 22.0)),
            anti_counterfeit=bool(data.get("anti_counterfeit", False)),
            anti_counterfeit_count=max(3, min(40, int(data.get("anti_counterfeit_count", 10)))),
            anti_counterfeit_width_mm=float(data.get("anti_counterfeit_width_mm", 0.45)),
            anti_counterfeit_seed=int(data.get("anti_counterfeit_seed", 101)),
        )


@dataclass
class SealElement:
    """Base class for all drawable elements inside a SealDocument."""

    id: str = field(default_factory=_new_id)
    kind: str = "element"
    visible: bool = True
    locked: bool = False
    color: Optional[str] = None
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "visible": bool(self.visible),
            "locked": bool(self.locked),
            "color": self.color,
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SealElement":
        return element_from_dict(data)


@dataclass
class ArcTextElement(SealElement):
    """Curved text arranged along a circular or elliptical arc."""

    kind: str = "arc_text"
    text: str = ""
    font_family: str = "SimSun"
    font_size_mm: float = 4.6
    bold: bool = True
    radius_x_mm: float = 15.0
    radius_y_mm: float = 15.0
    start_angle_deg: float = -120.0
    sweep_angle_deg: float = 240.0
    char_spacing_ratio: float = 1.0
    scale_x: float = 0.80
    top_side: bool = True
    inward: bool = False

    def to_dict(self) -> dict[str, Any]:
        base = super().to_dict()
        base.update(
            {
                "kind": "arc_text",
                "text": self.text,
                "font_family": self.font_family,
                "font_size_mm": float(self.font_size_mm),
                "bold": bool(self.bold),
                "radius_x_mm": float(self.radius_x_mm),
                "radius_y_mm": float(self.radius_y_mm),
                "start_angle_deg": float(self.start_angle_deg),
                "sweep_angle_deg": float(self.sweep_angle_deg),
                "char_spacing_ratio": float(self.char_spacing_ratio),
                "scale_x": float(self.scale_x),
                "top_side": bool(self.top_side),
                "inward": bool(self.inward),
            }
        )
        return base

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ArcTextElement":
        return cls(
            id=str(data.get("id") or _new_id()),
            kind="arc_text",
            visible=bool(data.get("visible", True)),
            locked=bool(data.get("locked", False)),
            color=data.get("color"),
            label=str(data.get("label", "")),
            text=str(data.get("text", "")),
            font_family=str(data.get("font_family", "SimSun")),
            font_size_mm=float(data.get("font_size_mm", 4.6)),
            bold=bool(data.get("bold", True)),
            radius_x_mm=float(data.get("radius_x_mm", 15.0)),
            radius_y_mm=float(data.get("radius_y_mm", 15.0)),
            start_angle_deg=float(data.get("start_angle_deg", -120.0)),
            sweep_angle_deg=float(data.get("sweep_angle_deg", 240.0)),
            char_spacing_ratio=float(data.get("char_spacing_ratio", 1.0)),
            scale_x=float(data.get("scale_x", 0.80)),
            top_side=bool(data.get("top_side", True)),
            inward=bool(data.get("inward", False)),
        )


@dataclass
class HorizTextElement(SealElement):
    """Straight horizontal, multi-line, vertical (Mongolian/seal), or RTL (Uyghur) text."""

    kind: str = "horiz_text"
    text: str = ""
    font_family: str = "SimSun"
    font_size_mm: float = 4.0
    bold: bool = True
    x_mm: float = 0.0
    y_mm: float = 0.0
    letter_spacing_mm: float = 0.4
    line_spacing_ratio: float = 1.25
    scale_x: float = 0.85
    max_width_mm: float = 0.0
    vertical: bool = False
    rtl: bool = False

    def to_dict(self) -> dict[str, Any]:
        base = super().to_dict()
        base.update(
            {
                "kind": "horiz_text",
                "text": self.text,
                "font_family": self.font_family,
                "font_size_mm": float(self.font_size_mm),
                "bold": bool(self.bold),
                "x_mm": float(self.x_mm),
                "y_mm": float(self.y_mm),
                "letter_spacing_mm": float(self.letter_spacing_mm),
                "line_spacing_ratio": float(self.line_spacing_ratio),
                "scale_x": float(self.scale_x),
                "max_width_mm": float(self.max_width_mm),
                "vertical": bool(self.vertical),
                "rtl": bool(self.rtl),
            }
        )
        return base

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HorizTextElement":
        return cls(
            id=str(data.get("id") or _new_id()),
            kind="horiz_text",
            visible=bool(data.get("visible", True)),
            locked=bool(data.get("locked", False)),
            color=data.get("color"),
            label=str(data.get("label", "")),
            text=str(data.get("text", "")),
            font_family=str(data.get("font_family", "SimSun")),
            font_size_mm=float(data.get("font_size_mm", 4.0)),
            bold=bool(data.get("bold", True)),
            x_mm=float(data.get("x_mm", 0.0)),
            y_mm=float(data.get("y_mm", 0.0)),
            letter_spacing_mm=float(data.get("letter_spacing_mm", 0.4)),
            line_spacing_ratio=float(data.get("line_spacing_ratio", 1.25)),
            scale_x=float(data.get("scale_x", 0.85)),
            max_width_mm=float(data.get("max_width_mm", 0.0)),
            vertical=bool(data.get("vertical", False)),
            rtl=bool(data.get("rtl", False)),
        )


@dataclass
class EmblemElement(SealElement):
    """Center or decorative emblem: vector star, SealIcon PNG, custom image, or none."""

    kind: str = "emblem"
    emblem_type: str = "star"  # "star" | "icon" | "custom_image" | "none"
    icon_path: str = ""
    x_mm: float = 0.0
    y_mm: float = 0.0
    size_mm: float = 13.0
    rotation_deg: float = 0.0
    tint_with_seal_color: bool = True

    def to_dict(self) -> dict[str, Any]:
        base = super().to_dict()
        base.update(
            {
                "kind": "emblem",
                "emblem_type": self.emblem_type,
                "icon_path": self.icon_path,
                "x_mm": float(self.x_mm),
                "y_mm": float(self.y_mm),
                "size_mm": float(self.size_mm),
                "rotation_deg": float(self.rotation_deg),
                "tint_with_seal_color": bool(self.tint_with_seal_color),
            }
        )
        return base

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EmblemElement":
        return cls(
            id=str(data.get("id") or _new_id()),
            kind="emblem",
            visible=bool(data.get("visible", True)),
            locked=bool(data.get("locked", False)),
            color=data.get("color"),
            label=str(data.get("label", "")),
            emblem_type=str(data.get("emblem_type", "star")),
            icon_path=str(data.get("icon_path", "")),
            x_mm=float(data.get("x_mm", 0.0)),
            y_mm=float(data.get("y_mm", 0.0)),
            size_mm=float(data.get("size_mm", 13.0)),
            rotation_deg=float(data.get("rotation_deg", 0.0)),
            tint_with_seal_color=bool(data.get("tint_with_seal_color", True)),
        )


@dataclass
class LineElement(SealElement):
    """Straight divider line (used in strip, square, invoice, and table seals)."""

    kind: str = "line"
    x1_mm: float = -15.0
    y1_mm: float = 0.0
    x2_mm: float = 15.0
    y2_mm: float = 0.0
    width_mm: float = 0.6

    def to_dict(self) -> dict[str, Any]:
        base = super().to_dict()
        base.update(
            {
                "kind": "line",
                "x1_mm": float(self.x1_mm),
                "y1_mm": float(self.y1_mm),
                "x2_mm": float(self.x2_mm),
                "y2_mm": float(self.y2_mm),
                "width_mm": float(self.width_mm),
            }
        )
        return base

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LineElement":
        return cls(
            id=str(data.get("id") or _new_id()),
            kind="line",
            visible=bool(data.get("visible", True)),
            locked=bool(data.get("locked", False)),
            color=data.get("color"),
            label=str(data.get("label", "")),
            x1_mm=float(data.get("x1_mm", -15.0)),
            y1_mm=float(data.get("y1_mm", 0.0)),
            x2_mm=float(data.get("x2_mm", 15.0)),
            y2_mm=float(data.get("y2_mm", 0.0)),
            width_mm=float(data.get("width_mm", 0.6)),
        )


_ELEMENT_TYPES: dict[str, type[SealElement]] = {
    "arc_text": ArcTextElement,
    "horiz_text": HorizTextElement,
    "emblem": EmblemElement,
    "line": LineElement,
}


def element_from_dict(data: dict[str, Any]) -> SealElement:
    kind = str(data.get("kind", "")).strip().lower()
    cls = _ELEMENT_TYPES.get(kind)
    if cls is None:
        raise ValueError(f"Unknown SealElement kind: {kind!r}")
    return cls.from_dict(data)


@dataclass
class SealDocument:
    """Complete parametric seal specification with JSON serialization."""

    name: str = "圆形公章"
    shape: SealShape = SealShape.CIRCLE
    width_mm: float = 42.0
    height_mm: float = 42.0
    color: str = "#D92626"
    border_width_mm: float = 1.2
    inner_border: bool = False
    inner_border_width_mm: float = 0.45
    inner_border_offset_mm: float = 1.2
    dpi: int = 600
    aging: AgingConfig = field(default_factory=AgingConfig)
    elements: list[SealElement] = field(default_factory=list)
    corner_radius_mm: float = 0.0
    preview_png_b64: Optional[str] = None

    def effective_color(self, element: SealElement) -> str:
        return element.color or self.color

    def get_element(self, element_id: str) -> Optional[SealElement]:
        for elem in self.elements:
            if elem.id == element_id:
                return elem
        return None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": 1,
            "name": self.name,
            "shape": self.shape.value if isinstance(self.shape, SealShape) else str(self.shape),
            "width_mm": float(self.width_mm),
            "height_mm": float(self.height_mm),
            "color": self.color,
            "border_width_mm": float(self.border_width_mm),
            "inner_border": bool(self.inner_border),
            "inner_border_width_mm": float(self.inner_border_width_mm),
            "inner_border_offset_mm": float(self.inner_border_offset_mm),
            "dpi": int(self.dpi),
            "aging": self.aging.to_dict(),
            "elements": [elem.to_dict() for elem in self.elements],
            "corner_radius_mm": float(self.corner_radius_mm),
        }
        if self.preview_png_b64 is not None:
            payload["preview_png_b64"] = self.preview_png_b64
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SealDocument":
        return cls(
            name=str(data.get("name", "未命名印章")),
            shape=SealShape.from_value(data.get("shape", SealShape.CIRCLE)),
            width_mm=float(data.get("width_mm", 42.0)),
            height_mm=float(data.get("height_mm", 42.0)),
            color=str(data.get("color", "#D92626")),
            border_width_mm=float(data.get("border_width_mm", 1.2)),
            inner_border=bool(data.get("inner_border", False)),
            inner_border_width_mm=float(data.get("inner_border_width_mm", 0.45)),
            inner_border_offset_mm=float(data.get("inner_border_offset_mm", 1.2)),
            dpi=int(data.get("dpi", 600)),
            aging=AgingConfig.from_dict(data.get("aging")),
            elements=[element_from_dict(item) for item in data.get("elements", [])],
            corner_radius_mm=float(data.get("corner_radius_mm", 0.0)),
            preview_png_b64=data.get("preview_png_b64"),
        )

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, raw: str) -> "SealDocument":
        return cls.from_dict(json.loads(raw))

    def clone(self) -> "SealDocument":
        return SealDocument.from_dict(self.to_dict())


@dataclass(frozen=True)
class SealPreset:
    """Built-in curated seal preset with authentic physical millimeter dimensions."""

    id: str
    name: str
    category: str
    spec_label: str
    description: str
    tags: tuple[str, ...]
    document: SealDocument

    def create_document(self) -> SealDocument:
        return self.document.clone()


def _build_preset_library() -> list[SealPreset]:
    return [
        # 1. 圆形公章 (42mm)
        SealPreset(
            id="official_circle_42",
            name="圆形公章",
            category="常用公章",
            spec_label="Ø42mm",
            description="标准企业42mm圆形公章，居中五角星，宋体环绕单位名称。",
            tags=("公章", "圆章", "企业", "42mm", "五角星"),
            document=SealDocument(
                name="圆形公章",
                shape=SealShape.CIRCLE,
                width_mm=42.0,
                height_mm=42.0,
                color="#D92626",
                border_width_mm=1.2,
                elements=[
                    ArcTextElement(
                        id="arc_main",
                        label="环绕单位名称",
                        text="某某科技有限公司",
                        font_family="SimSun",
                        font_size_mm=5.0,
                        bold=True,
                        radius_x_mm=15.0,
                        radius_y_mm=15.0,
                        start_angle_deg=-118.0,
                        sweep_angle_deg=236.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.78,
                        top_side=True,
                    ),
                    EmblemElement(
                        id="emblem_star",
                        label="中心五角星",
                        emblem_type="star",
                        x_mm=0.0,
                        y_mm=0.0,
                        size_mm=13.5,
                    ),
                ],
            ),
        ),
        # 2. 圆形公章带防伪编码 (42mm)
        SealPreset(
            id="official_circle_coded_42",
            name="圆形公章（带防伪编码）",
            category="常用公章",
            spec_label="Ø42mm",
            description="符合公安备案规范的42mm圆形公章，底部带13位防伪编码。",
            tags=("公章", "防伪编码", "备案", "42mm", "圆章"),
            document=SealDocument(
                name="圆形公章（带防伪编码）",
                shape=SealShape.CIRCLE,
                width_mm=42.0,
                height_mm=42.0,
                color="#D92626",
                border_width_mm=1.2,
                elements=[
                    ArcTextElement(
                        id="arc_main",
                        label="环绕单位名称",
                        text="某某科技有限公司",
                        font_family="SimSun",
                        font_size_mm=4.9,
                        bold=True,
                        radius_x_mm=15.0,
                        radius_y_mm=15.0,
                        start_angle_deg=-124.0,
                        sweep_angle_deg=248.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.76,
                        top_side=True,
                    ),
                    EmblemElement(
                        id="emblem_star",
                        label="中心五角星",
                        emblem_type="star",
                        x_mm=0.0,
                        y_mm=0.0,
                        size_mm=13.0,
                    ),
                    ArcTextElement(
                        id="arc_code",
                        label="底部防伪编码",
                        text="1101080123456",
                        font_family="Arial",
                        font_size_mm=2.5,
                        bold=False,
                        radius_x_mm=16.8,
                        radius_y_mm=16.8,
                        start_angle_deg=142.0,
                        sweep_angle_deg=76.0,
                        char_spacing_ratio=1.05,
                        scale_x=0.90,
                        top_side=False,
                    ),
                ],
            ),
        ),
        # 3. 合同专用章 (42mm)
        SealPreset(
            id="contract_circle_42",
            name="合同专用章",
            category="专用印章",
            spec_label="Ø42mm",
            description="标准42mm圆形合同专用章，下方横排「合同专用章」。",
            tags=("合同", "合同专用章", "圆章", "42mm"),
            document=SealDocument(
                name="合同专用章",
                shape=SealShape.CIRCLE,
                width_mm=42.0,
                height_mm=42.0,
                color="#D92626",
                border_width_mm=1.2,
                elements=[
                    ArcTextElement(
                        id="arc_main",
                        label="环绕单位名称",
                        text="某某科技有限公司",
                        font_family="SimSun",
                        font_size_mm=4.8,
                        bold=True,
                        radius_x_mm=15.0,
                        radius_y_mm=15.0,
                        start_angle_deg=-116.0,
                        sweep_angle_deg=232.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.78,
                        top_side=True,
                    ),
                    EmblemElement(
                        id="emblem_star",
                        label="中心五角星",
                        emblem_type="star",
                        x_mm=0.0,
                        y_mm=-1.0,
                        size_mm=12.0,
                    ),
                    HorizTextElement(
                        id="horiz_title",
                        label="印章副标题",
                        text="合同专用章",
                        font_family="SimSun",
                        font_size_mm=4.2,
                        bold=True,
                        x_mm=0.0,
                        y_mm=10.8,
                        letter_spacing_mm=0.6,
                        scale_x=0.82,
                    ),
                ],
            ),
        ),
        # 4. 财务专用章 (38mm)
        SealPreset(
            id="finance_circle_38",
            name="财务专用章",
            category="专用印章",
            spec_label="Ø38mm",
            description="标准38mm圆形财务专用章，适合银行开户与财务凭证。",
            tags=("财务", "财务专用章", "圆章", "38mm"),
            document=SealDocument(
                name="财务专用章",
                shape=SealShape.CIRCLE,
                width_mm=38.0,
                height_mm=38.0,
                color="#D92626",
                border_width_mm=1.1,
                elements=[
                    ArcTextElement(
                        id="arc_main",
                        label="环绕单位名称",
                        text="某某科技有限公司",
                        font_family="SimSun",
                        font_size_mm=4.4,
                        bold=True,
                        radius_x_mm=13.5,
                        radius_y_mm=13.5,
                        start_angle_deg=-116.0,
                        sweep_angle_deg=232.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.78,
                        top_side=True,
                    ),
                    EmblemElement(
                        id="emblem_star",
                        label="中心五角星",
                        emblem_type="star",
                        x_mm=0.0,
                        y_mm=-0.8,
                        size_mm=10.5,
                    ),
                    HorizTextElement(
                        id="horiz_title",
                        label="印章副标题",
                        text="财务专用章",
                        font_family="SimSun",
                        font_size_mm=3.8,
                        bold=True,
                        x_mm=0.0,
                        y_mm=9.6,
                        letter_spacing_mm=0.5,
                        scale_x=0.82,
                    ),
                ],
            ),
        ),
        # 5. 发票专用章 (40×30mm 椭圆)
        SealPreset(
            id="invoice_oval_40x30",
            name="发票专用章",
            category="专用印章",
            spec_label="40×30mm",
            description="税务局标准40×30mm椭圆发票专用章，含18位统一社会信用代码。",
            tags=("发票", "发票专用章", "椭圆", "税号", "40x30mm"),
            document=SealDocument(
                name="发票专用章",
                shape=SealShape.OVAL,
                width_mm=40.0,
                height_mm=30.0,
                color="#D92626",
                border_width_mm=1.0,
                elements=[
                    ArcTextElement(
                        id="arc_company",
                        label="环绕单位名称",
                        text="某某科技有限公司",
                        font_family="SimSun",
                        font_size_mm=3.8,
                        bold=True,
                        radius_x_mm=15.0,
                        radius_y_mm=10.2,
                        start_angle_deg=-102.0,
                        sweep_angle_deg=204.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.78,
                        top_side=True,
                    ),
                    HorizTextElement(
                        id="horiz_tax_id",
                        label="纳税人识别号",
                        text="91110108MA0123456X",
                        font_family="Arial",
                        font_size_mm=2.6,
                        bold=True,
                        x_mm=0.0,
                        y_mm=0.4,
                        letter_spacing_mm=0.22,
                        scale_x=0.78,
                        max_width_mm=31.0,
                    ),
                    HorizTextElement(
                        id="horiz_title",
                        label="印章副标题",
                        text="发票专用章",
                        font_family="SimSun",
                        font_size_mm=3.8,
                        bold=True,
                        x_mm=0.0,
                        y_mm=7.2,
                        letter_spacing_mm=0.7,
                        scale_x=0.84,
                    ),
                ],
            ),
        ),
        # 6. 椭圆业务专用章 (45×30mm)
        SealPreset(
            id="business_oval_45x30",
            name="椭圆业务专用章",
            category="专用印章",
            spec_label="45×30mm",
            description="45×30mm双边椭圆业务专用章，适合报关、质检及外贸单据。",
            tags=("椭圆", "业务专用章", "双边", "45x30mm"),
            document=SealDocument(
                name="椭圆业务专用章",
                shape=SealShape.OVAL,
                width_mm=45.0,
                height_mm=30.0,
                color="#D92626",
                border_width_mm=1.1,
                inner_border=True,
                inner_border_width_mm=0.4,
                inner_border_offset_mm=1.1,
                elements=[
                    ArcTextElement(
                        id="arc_company",
                        label="环绕单位名称",
                        text="某某国际贸易有限公司",
                        font_family="SimSun",
                        font_size_mm=3.9,
                        bold=True,
                        radius_x_mm=16.8,
                        radius_y_mm=9.8,
                        start_angle_deg=-100.0,
                        sweep_angle_deg=200.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.78,
                        top_side=True,
                    ),
                    EmblemElement(
                        id="emblem_star",
                        label="中心五角星",
                        emblem_type="star",
                        x_mm=0.0,
                        y_mm=-1.0,
                        size_mm=6.8,
                    ),
                    HorizTextElement(
                        id="horiz_title",
                        label="印章副标题",
                        text="业务专用章",
                        font_family="SimSun",
                        font_size_mm=3.8,
                        bold=True,
                        x_mm=0.0,
                        y_mm=6.6,
                        letter_spacing_mm=0.9,
                        scale_x=0.85,
                    ),
                ],
            ),
        ),
        # 7. 中英文双语公章 (42mm)
        SealPreset(
            id="bilingual_cn_en_42",
            name="中英文双语公章",
            category="双语/涉外",
            spec_label="Ø42mm",
            description="外贸与涉外企业常用42mm双边中英文圆形公章。",
            tags=("中英文", "双语", "涉外", "外贸", "42mm"),
            document=SealDocument(
                name="中英文双语公章",
                shape=SealShape.CIRCLE,
                width_mm=42.0,
                height_mm=42.0,
                color="#D92626",
                border_width_mm=1.1,
                inner_border=True,
                inner_border_width_mm=0.45,
                inner_border_offset_mm=1.1,
                elements=[
                    ArcTextElement(
                        id="arc_cn",
                        label="中文环绕名称",
                        text="某某科技有限公司",
                        font_family="SimSun",
                        font_size_mm=4.3,
                        bold=True,
                        radius_x_mm=14.6,
                        radius_y_mm=14.6,
                        start_angle_deg=-94.0,
                        sweep_angle_deg=188.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.80,
                        top_side=True,
                    ),
                    ArcTextElement(
                        id="arc_en",
                        label="英文环绕名称",
                        text="MOUMOU TECHNOLOGY CO., LTD.",
                        font_family="Arial",
                        font_size_mm=2.2,
                        bold=True,
                        radius_x_mm=15.0,
                        radius_y_mm=15.0,
                        start_angle_deg=114.0,
                        sweep_angle_deg=132.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.86,
                        top_side=False,
                    ),
                    EmblemElement(
                        id="emblem_star",
                        label="中心五角星",
                        emblem_type="star",
                        x_mm=0.0,
                        y_mm=0.0,
                        size_mm=11.0,
                    ),
                ],
            ),
        ),
        # 8. 方形法人名章 (20×20mm 阳文/双线)
        SealPreset(
            id="legal_rep_square_20",
            name="方形法人名章",
            category="方形/名章",
            spec_label="20×20mm",
            description="20×20mm双线阳文方形法人名章，传统右起竖排两列。",
            tags=("法人", "名章", "私章", "方形", "20mm", "竖排"),
            document=SealDocument(
                name="方形法人名章",
                shape=SealShape.SQUARE,
                width_mm=20.0,
                height_mm=20.0,
                color="#D92626",
                border_width_mm=1.0,
                inner_border=True,
                inner_border_width_mm=0.4,
                inner_border_offset_mm=0.8,
                corner_radius_mm=0.6,
                elements=[
                    HorizTextElement(
                        id="vert_col_right",
                        label="右列姓名",
                        text="张伟",
                        font_family="SimSun",
                        font_size_mm=6.2,
                        bold=True,
                        x_mm=3.4,
                        y_mm=0.0,
                        letter_spacing_mm=0.6,
                        scale_x=0.92,
                        vertical=True,
                    ),
                    HorizTextElement(
                        id="vert_col_left",
                        label="左列印字",
                        text="之印",
                        font_family="SimSun",
                        font_size_mm=6.2,
                        bold=True,
                        x_mm=-3.4,
                        y_mm=0.0,
                        letter_spacing_mm=0.6,
                        scale_x=0.92,
                        vertical=True,
                    ),
                ],
            ),
        ),
        # 9. 方形财务/部门章 (30×30mm)
        SealPreset(
            id="finance_dept_square_30",
            name="方形财务/部门章",
            category="方形/名章",
            spec_label="30×30mm",
            description="30×30mm双线方形部门章，带横线分隔，适合财务核算与内部审批。",
            tags=("方形", "财务", "部门章", "30mm"),
            document=SealDocument(
                name="方形财务/部门章",
                shape=SealShape.SQUARE,
                width_mm=30.0,
                height_mm=30.0,
                color="#D92626",
                border_width_mm=1.1,
                inner_border=True,
                inner_border_width_mm=0.45,
                inner_border_offset_mm=1.0,
                elements=[
                    HorizTextElement(
                        id="horiz_top",
                        label="公司名称",
                        text="某某科技有限公司",
                        font_family="SimSun",
                        font_size_mm=3.2,
                        bold=True,
                        x_mm=0.0,
                        y_mm=-7.8,
                        letter_spacing_mm=0.2,
                        scale_x=0.80,
                        max_width_mm=22.5,
                    ),
                    LineElement(
                        id="line_top",
                        label="上分隔线",
                        x1_mm=-11.6,
                        y1_mm=-3.8,
                        x2_mm=11.6,
                        y2_mm=-3.8,
                        width_mm=0.5,
                    ),
                    HorizTextElement(
                        id="horiz_mid",
                        label="部门印章名",
                        text="财务部专用章",
                        font_family="SimSun",
                        font_size_mm=4.3,
                        bold=True,
                        x_mm=0.0,
                        y_mm=1.2,
                        letter_spacing_mm=0.35,
                        scale_x=0.82,
                        max_width_mm=22.5,
                    ),
                    LineElement(
                        id="line_bottom",
                        label="下分隔线",
                        x1_mm=-11.6,
                        y1_mm=6.2,
                        x2_mm=11.6,
                        y2_mm=6.2,
                        width_mm=0.5,
                    ),
                    HorizTextElement(
                        id="horiz_bottom",
                        label="编号栏",
                        text="NO. 001",
                        font_family="Arial",
                        font_size_mm=2.6,
                        bold=True,
                        x_mm=0.0,
                        y_mm=9.4,
                        letter_spacing_mm=0.4,
                        scale_x=0.90,
                    ),
                ],
            ),
        ),
        # 10. 条形受控/日期章 (50×18mm)
        SealPreset(
            id="strip_controlled_date_50x18",
            name="条形受控/日期章",
            category="条形/事务",
            spec_label="50×18mm",
            description="50×18mm双行条形受控文件及日期章，常用于ISO文控与收发登记。",
            tags=("条形", "受控", "日期", "文控", "50x18mm"),
            document=SealDocument(
                name="条形受控/日期章",
                shape=SealShape.STRIP,
                width_mm=50.0,
                height_mm=18.0,
                color="#D92626",
                border_width_mm=1.0,
                corner_radius_mm=0.8,
                elements=[
                    HorizTextElement(
                        id="horiz_top",
                        label="状态标题",
                        text="受控文件 CONTROLLED",
                        font_family="SimHei",
                        font_size_mm=3.5,
                        bold=True,
                        x_mm=0.0,
                        y_mm=-3.8,
                        letter_spacing_mm=0.35,
                        scale_x=0.88,
                        max_width_mm=44.0,
                    ),
                    LineElement(
                        id="line_mid",
                        label="中间分隔线",
                        x1_mm=-23.5,
                        y1_mm=0.2,
                        x2_mm=23.5,
                        y2_mm=0.2,
                        width_mm=0.5,
                    ),
                    HorizTextElement(
                        id="horiz_date",
                        label="日期文本",
                        text="2026 年 12 月 04 日",
                        font_family="SimSun",
                        font_size_mm=3.4,
                        bold=True,
                        x_mm=0.0,
                        y_mm=4.4,
                        letter_spacing_mm=0.45,
                        scale_x=0.92,
                    ),
                ],
            ),
        ),
        # 11. 维汉双语圆章 (42mm)
        SealPreset(
            id="bilingual_uyghur_cn_42",
            name="维汉双语圆章",
            category="民族文字",
            spec_label="Ø42mm",
            description="42mm维吾尔文与汉字双语圆形公章，自动使用内置 Microsoft Uighur 字体。",
            tags=("维语", "维汉", "双语", "少数民族", "新疆", "42mm"),
            document=SealDocument(
                name="维汉双语圆章",
                shape=SealShape.CIRCLE,
                width_mm=42.0,
                height_mm=42.0,
                color="#D92626",
                border_width_mm=1.2,
                inner_border=True,
                inner_border_width_mm=0.45,
                inner_border_offset_mm=1.1,
                elements=[
                    ArcTextElement(
                        id="arc_uyghur",
                        label="维文环绕名称",
                        text="شىنجاڭ پەن-تېخنىكا شىركىتى",
                        font_family="Microsoft Uighur",
                        font_size_mm=4.1,
                        bold=True,
                        radius_x_mm=15.0,
                        radius_y_mm=15.0,
                        start_angle_deg=-70.0,
                        sweep_angle_deg=140.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.92,
                        top_side=True,
                    ),
                    ArcTextElement(
                        id="arc_cn",
                        label="中文环绕名称",
                        text="新疆某某科技有限公司",
                        font_family="SimSun",
                        font_size_mm=3.6,
                        bold=True,
                        radius_x_mm=14.8,
                        radius_y_mm=14.8,
                        start_angle_deg=118.0,
                        sweep_angle_deg=124.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.80,
                        top_side=False,
                    ),
                    EmblemElement(
                        id="emblem_star",
                        label="中心五角星",
                        emblem_type="star",
                        x_mm=0.0,
                        y_mm=0.0,
                        size_mm=10.8,
                    ),
                ],
            ),
        ),
        # 12. 藏汉双语圆章 (42mm)
        SealPreset(
            id="bilingual_tibetan_cn_42",
            name="藏汉双语圆章",
            category="民族文字",
            spec_label="Ø42mm",
            description="42mm藏文与汉字双语圆形公章，自动使用 Unicode Microsoft Himalaya 藏文字体。",
            tags=("藏文", "藏汉", "双语", "少数民族", "西藏", "42mm"),
            document=SealDocument(
                name="藏汉双语圆章",
                shape=SealShape.CIRCLE,
                width_mm=42.0,
                height_mm=42.0,
                color="#D92626",
                border_width_mm=1.2,
                inner_border=True,
                inner_border_width_mm=0.45,
                inner_border_offset_mm=1.1,
                elements=[
                    ArcTextElement(
                        id="arc_tibetan",
                        label="藏文环绕名称",
                        text="བོད་ལྗོངས་ཚན་རྩལ་ཀུང་སི།",
                        font_family="Microsoft Himalaya",
                        font_size_mm=5.2,
                        bold=True,
                        radius_x_mm=15.0,
                        radius_y_mm=15.0,
                        start_angle_deg=-86.0,
                        sweep_angle_deg=172.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.92,
                        top_side=True,
                    ),
                    ArcTextElement(
                        id="arc_cn",
                        label="中文环绕名称",
                        text="西藏某某科技有限公司",
                        font_family="SimSun",
                        font_size_mm=3.6,
                        bold=True,
                        radius_x_mm=14.8,
                        radius_y_mm=14.8,
                        start_angle_deg=118.0,
                        sweep_angle_deg=124.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.80,
                        top_side=False,
                    ),
                    EmblemElement(
                        id="emblem_star",
                        label="中心五角星",
                        emblem_type="star",
                        x_mm=0.0,
                        y_mm=0.0,
                        size_mm=10.8,
                    ),
                ],
            ),
        ),
        # 13. 蒙汉双语圆章 (42mm)
        SealPreset(
            id="bilingual_mongolian_cn_42",
            name="蒙汉双语圆章",
            category="民族文字",
            spec_label="Ø42mm",
            description="42mm蒙古文（传统竖排）与汉字双语圆形公章，自动使用 Unicode Mongolian Baiti 字体。",
            tags=("蒙文", "蒙汉", "双语", "少数民族", "内蒙古", "竖排", "42mm"),
            document=SealDocument(
                name="蒙汉双语圆章",
                shape=SealShape.CIRCLE,
                width_mm=42.0,
                height_mm=42.0,
                color="#D92626",
                border_width_mm=1.2,
                inner_border=True,
                inner_border_width_mm=0.45,
                inner_border_offset_mm=1.1,
                elements=[
                    ArcTextElement(
                        id="arc_cn",
                        label="中文环绕名称",
                        text="内蒙古某某科技有限公司",
                        font_family="SimSun",
                        font_size_mm=4.2,
                        bold=True,
                        radius_x_mm=14.8,
                        radius_y_mm=14.8,
                        start_angle_deg=-116.0,
                        sweep_angle_deg=232.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.78,
                        top_side=True,
                    ),
                    HorizTextElement(
                        id="vert_mongolian",
                        label="蒙文竖排文字",
                        text="ᠥᠪᠥᠷ ᠮᠣᠩᠭᠣᠯ",
                        font_family="Mongolian Baiti",
                        font_size_mm=3.8,
                        bold=False,
                        x_mm=-4.8,
                        y_mm=1.5,
                        letter_spacing_mm=0.15,
                        scale_x=0.95,
                        vertical=True,
                    ),
                    EmblemElement(
                        id="emblem_star",
                        label="中心五角星",
                        emblem_type="star",
                        x_mm=3.6,
                        y_mm=1.2,
                        size_mm=9.2,
                    ),
                ],
            ),
        ),
        # 14. 防伪纹公章 (42mm)
        SealPreset(
            id="anti_counterfeit_round_42",
            name="防伪纹公章",
            category="公章与合同",
            spec_label="Ø42mm",
            description="带公安备案边线防伪纹与13位防伪编码的42mm圆形公章，防伪缺口支持自定义条数与随机分布。",
            tags=("公章", "防伪纹", "边线防伪纹", "防伪编码", "42mm", "做旧与防伪"),
            document=SealDocument(
                name="防伪纹公章",
                shape=SealShape.CIRCLE,
                width_mm=42.0,
                height_mm=42.0,
                color="#D92626",
                border_width_mm=1.25,
                aging=AgingConfig(
                    enabled=False,
                    anti_counterfeit=True,
                    anti_counterfeit_count=12,
                    anti_counterfeit_width_mm=0.45,
                    anti_counterfeit_seed=101,
                ),
                elements=[
                    ArcTextElement(
                        id="arc_main",
                        label="环绕单位名称",
                        text="某某科技有限公司",
                        font_family="SimSun",
                        font_size_mm=4.9,
                        bold=True,
                        radius_x_mm=15.0,
                        radius_y_mm=15.0,
                        start_angle_deg=-124.0,
                        sweep_angle_deg=248.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.76,
                        top_side=True,
                    ),
                    EmblemElement(
                        id="emblem_star",
                        label="中心五角星",
                        emblem_type="star",
                        x_mm=0.0,
                        y_mm=0.0,
                        size_mm=13.0,
                    ),
                    ArcTextElement(
                        id="arc_code",
                        label="底部防伪编码",
                        text="1101080123456",
                        font_family="Arial",
                        font_size_mm=2.5,
                        bold=False,
                        radius_x_mm=16.8,
                        radius_y_mm=16.8,
                        start_angle_deg=142.0,
                        sweep_angle_deg=76.0,
                        char_spacing_ratio=1.05,
                        scale_x=0.90,
                        top_side=False,
                    ),
                ],
            ),
        ),
        # 15. 做旧复古公章 (42mm)
        SealPreset(
            id="aged_official_round_42",
            name="做旧复古公章",
            category="做旧与防伪",
            spec_label="Ø42mm",
            description="预置逼真印泥渗墨、纸纹颗粒与微磨损效果的42mm圆形公章，适合电子合同拟真盖章。",
            tags=("公章", "做旧", "复古", "印泥", "仿真", "42mm", "做旧与防伪"),
            document=SealDocument(
                name="做旧复古公章",
                shape=SealShape.CIRCLE,
                width_mm=42.0,
                height_mm=42.0,
                color="#C82020",
                border_width_mm=1.2,
                aging=AgingConfig(
                    enabled=True,
                    intensity=42.0,
                    seed=77,
                    edge_bleed=30.0,
                    paper_grain=48.0,
                    speckles=38.0,
                    scratches=24.0,
                ),
                elements=[
                    ArcTextElement(
                        id="arc_main",
                        label="环绕单位名称",
                        text="某某科技有限公司",
                        font_family="SimSun",
                        font_size_mm=5.0,
                        bold=True,
                        radius_x_mm=15.0,
                        radius_y_mm=15.0,
                        start_angle_deg=-118.0,
                        sweep_angle_deg=236.0,
                        char_spacing_ratio=1.0,
                        scale_x=0.78,
                        top_side=True,
                    ),
                    EmblemElement(
                        id="emblem_star",
                        label="中心五角星",
                        emblem_type="star",
                        x_mm=0.0,
                        y_mm=0.0,
                        size_mm=13.5,
                    ),
                ],
            ),
        ),
    ]


PRESET_LIBRARY: list[SealPreset] = _build_preset_library()


def get_preset(preset_id: str) -> Optional[SealPreset]:
    for preset in PRESET_LIBRARY:
        if preset.id == preset_id:
            return preset
    return None


def create_default_document() -> SealDocument:
    """Return a fresh copy of the default 42mm official circular seal."""
    return PRESET_LIBRARY[0].create_document()
