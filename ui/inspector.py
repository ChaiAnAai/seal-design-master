"""Scrollable card-based property inspector for NetSeal-Next.

Fixes legacy NetSeal5 UX defects:
- Replaces cramped 113-DLU paginated tabs with a smooth scrollable inspector
  using collapsible sections.
- Keeps text content, font family (with minority scripts pinned at top), size,
  bold, horizontal scale, and geometry together in one cohesive card.
- Every numeric spinbox displays an explicit physical unit suffix (mm / ° / %).
- One-click ink aging switch produces immediate visual results with zero hidden
  prerequisites.
"""

from __future__ import annotations

from pathlib import Path
import random
from typing import Callable, Optional
import uuid

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.models import (
    ArcTextElement,
    EmblemElement,
    HorizTextElement,
    LineElement,
    SealDocument,
    SealElement,
    SealShape,
    element_from_dict,
)
from ui.theme import make_svg_icon


_SHAPE_OPTIONS: list[tuple[SealShape, str]] = [
    (SealShape.CIRCLE, "圆形"),
    (SealShape.OVAL, "椭圆"),
    (SealShape.SQUARE, "方形"),
    (SealShape.RECTANGLE, "矩形"),
    (SealShape.DIAMOND, "菱形"),
    *(
        [(getattr(SealShape, "TRIANGLE"), "三角形")]
        if hasattr(SealShape, "TRIANGLE")
        else []
    ),
    (SealShape.STRIP, "条形"),
]

_COLOR_SWATCHES: list[tuple[str, str]] = [
    ("#D92626", "标准朱红"),
    ("#A61C1C", "政务深红"),
    ("#1D4ED8", "财务靛蓝"),
    ("#1E293B", "商务墨黑"),
]

_EMBLEM_TYPES: list[tuple[str, str]] = [
    ("star", "标准五角星"),
    ("icon", "内置徽标图库"),
    ("custom_image", "自定义图片"),
    ("none", "无徽标"),
]

_COMMON_FONTS: list[tuple[str, str]] = [
    ("SimSun", "宋体"),
    ("FangSong", "仿宋"),
    ("KaiTi", "楷体"),
    ("SimHei", "黑体"),
    ("Microsoft YaHei", "微软雅黑"),
    ("NSimSun", "新宋体"),
    ("LiSu", "隶书"),
    ("YouYuan", "幼圆"),
    ("Arial", "数字与英文无衬线"),
    ("Times New Roman", "数字与英文衬线"),
]

_MINORITY_FONT_META: list[tuple[str, str, str, tuple[str, ...]]] = [
    ("mongolian", "蒙", "蒙古文", ("Mongolian Baiti", "蒙文图章体", "?????", "mongolian")),
    ("tibetan", "藏", "藏文", ("Microsoft Himalaya", "Tibetan Modern A", "藏文字体", "tibetan")),
    ("uyghur", "维", "维吾尔文", ("Microsoft Uighur", "维吾尔文字体", "uyghur")),
    ("yi", "彝", "彝文", ("SIL Yi", "彝文字体", "yi")),
]


class CollapsibleSection(QFrame):
    """Modern collapsible card container for inspector parameter groups."""

    def __init__(
        self,
        title: str,
        expanded: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("InspectorCard")
        self.setFrameShape(QFrame.Shape.StyledPanel)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header_btn = QToolButton(self)
        self._header_btn.setObjectName("InspectorSectionHeader")
        self._header_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._header_btn.setCheckable(True)
        self._header_btn.setChecked(expanded)
        self._header_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._header_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._title = title
        self._header_btn.toggled.connect(self._on_toggled)
        root.addWidget(self._header_btn)

        self._body = QWidget(self)
        self._body.setObjectName("InspectorSectionBody")
        self.body_layout = QVBoxLayout(self._body)
        self.body_layout.setContentsMargins(12, 8, 12, 12)
        self.body_layout.setSpacing(8)
        root.addWidget(self._body)

        self._on_toggled(expanded)

    def _on_toggled(self, checked: bool) -> None:
        arrow = "▾" if checked else "▸"
        self._header_btn.setText(f"{arrow}  {self._title}")
        self._body.setVisible(checked)

    def set_expanded(self, expanded: bool) -> None:
        self._header_btn.setChecked(expanded)


def _make_dspin(
    minimum: float,
    maximum: float,
    step: float,
    suffix: str,
    decimals: int = 1,
) -> QDoubleSpinBox:
    sb = QDoubleSpinBox()
    sb.setRange(minimum, maximum)
    sb.setSingleStep(step)
    sb.setDecimals(decimals)
    sb.setSuffix(suffix)
    sb.setKeyboardTracking(False)
    sb.setMinimumWidth(64)
    sb.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return sb


def _make_spin(
    minimum: int,
    maximum: int,
    step: int,
    suffix: str,
) -> QSpinBox:
    sb = QSpinBox()
    sb.setRange(minimum, maximum)
    sb.setSingleStep(step)
    sb.setSuffix(suffix)
    sb.setKeyboardTracking(False)
    sb.setMinimumWidth(64)
    sb.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return sb


def _configure_form(form: QFormLayout) -> QFormLayout:
    form.setContentsMargins(0, 0, 0, 0)
    form.setSpacing(6)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
    return form


def _element_type_badge(elem: SealElement) -> str:
    if isinstance(elem, ArcTextElement):
        return "弧形字"
    if isinstance(elem, HorizTextElement):
        return "横排字"
    if isinstance(elem, EmblemElement):
        return "徽标"
    if isinstance(elem, LineElement):
        return "分割线"
    return "元素"


def _element_summary(elem: SealElement) -> str:
    badge = _element_type_badge(elem)
    label = elem.label.strip()
    detail = ""
    if isinstance(elem, (ArcTextElement, HorizTextElement)):
        snippet = elem.text.replace("\n", " ").strip()
        if len(snippet) > 14:
            snippet = snippet[:14] + "…"
        detail = snippet or "(空文本)"
    elif isinstance(elem, EmblemElement):
        type_map = {"star": "五角星", "icon": "图库图标", "custom_image": "自定义图", "none": "无"}
        detail = type_map.get(elem.emblem_type, elem.emblem_type)
    elif isinstance(elem, LineElement):
        detail = f"{elem.width_mm:.1f}mm"

    if label and detail:
        return f"[{badge}] {label} · {detail}"
    if label:
        return f"[{badge}] {label}"
    return f"[{badge}] {detail}"


def _quick_text_role_label(elem: SealElement, index: int) -> str:
    label = elem.label.strip()
    aliases = {
        "环绕单位名称": "主环文字",
        "中文环绕名称": "中文环绕",
        "英文环绕名称": "英文环绕",
        "印章副标题": "副标题",
        "底部防伪编码": "防伪编码",
        "纳税人识别号": "税号",
    }
    if label in aliases:
        return aliases[label]
    if label:
        return label[:8]
    if isinstance(elem, ArcTextElement):
        return "主环文字" if index == 1 else f"弧形字 {index}"
    return f"文字 {index}"


class SealInspectorWidget(QScrollArea):
    """Scrollable right-hand property inspector for seal specs, layers, element props, and ink aging."""

    documentEdited = Signal(object, str)
    elementSelected = Signal(str)
    referenceImageRequested = Signal()
    referenceImageCleared = Signal()
    referenceOptionsChanged = Signal(dict)

    def __init__(
        self,
        bundled_fonts: Optional[dict[str, str]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("SealInspector")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self._bundled_fonts: dict[str, str] = dict(bundled_fonts or {})
        self._doc: Optional[SealDocument] = None
        self._selected_id: Optional[str] = None
        self._updating: bool = False
        self._swatch_buttons: dict[str, QPushButton] = {}
        self._quick_text_edits: dict[str, QLineEdit] = {}
        self._quick_text_order: list[str] = []

        container = QWidget()
        container.setObjectName("InspectorContainer")
        self._main_layout = QVBoxLayout(container)
        self._main_layout.setContentsMargins(8, 8, 8, 12)
        self._main_layout.setSpacing(10)

        self._build_quick_text_section()
        self._build_spec_section()
        self._build_layers_section()
        self._build_element_section()
        self._build_aging_section()
        self._build_reference_section()
        self._main_layout.addStretch(1)

        self.setWidget(container)
        self._populate_font_combos()

    # ------------------------------------------------------------------
    # Section 0: 极速改字（一步改完所有文字）
    # ------------------------------------------------------------------
    def _build_quick_text_section(self) -> None:
        self.quick_text_section = CollapsibleSection("极速改字（一步改完所有文字）", expanded=True)
        self._quick_text_form = _configure_form(QFormLayout())
        self.quick_text_section.body_layout.addLayout(self._quick_text_form)
        self._quick_text_empty_label = QLabel("当前印章暂无文字元素，可在下方「元素图层」添加。")
        self._quick_text_empty_label.setWordWrap(True)
        self._quick_text_empty_label.setStyleSheet("color: #64748B; font-size: 12px;")
        self._quick_text_empty_label.setVisible(False)
        self.quick_text_section.body_layout.addWidget(self._quick_text_empty_label)
        self._main_layout.addWidget(self.quick_text_section)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def set_bundled_fonts(self, bundled_fonts: dict[str, str]) -> None:
        self._bundled_fonts = dict(bundled_fonts or {})
        self._populate_font_combos()
        if self._doc is not None:
            self._sync_selected_element_panel()

    def set_document(
        self,
        doc: SealDocument,
        selected_id: Optional[str] = None,
    ) -> None:
        self._doc = doc.clone()
        if selected_id is not None:
            self._selected_id = selected_id if self._doc.get_element(selected_id) else None
        elif self._selected_id and not self._doc.get_element(self._selected_id):
            self._selected_id = None
        self._sync_all_from_doc()

    def set_selected_element(self, elem_id: Optional[str]) -> None:
        if self._doc is None:
            self._selected_id = None
            return
        if elem_id and self._doc.get_element(elem_id) is not None:
            self._selected_id = elem_id
        else:
            self._selected_id = None
        self._updating = True
        try:
            self._sync_layer_selection()
            self._sync_selected_element_panel()
        finally:
            self._updating = False

    # ------------------------------------------------------------------
    # Section 1: 印章规格与边框
    # ------------------------------------------------------------------
    def _build_spec_section(self) -> None:
        sec = CollapsibleSection("印章规格与边框", expanded=True)
        form = _configure_form(QFormLayout())

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("例如：圆形公章")
        self.name_edit.editingFinished.connect(self._on_name_changed)
        form.addRow("印章名称", self.name_edit)

        self.shape_combo = QComboBox()
        for shape_enum, label in _SHAPE_OPTIONS:
            self.shape_combo.addItem(label, shape_enum.value)
        self.shape_combo.currentIndexChanged.connect(self._on_shape_changed)
        form.addRow("印章形状", self.shape_combo)

        size_row = QHBoxLayout()
        size_row.setSpacing(6)
        self.width_spin = _make_dspin(5.0, 120.0, 0.5, " mm", decimals=1)
        self.height_spin = _make_dspin(5.0, 120.0, 0.5, " mm", decimals=1)
        self.width_spin.valueChanged.connect(self._on_width_changed)
        self.height_spin.valueChanged.connect(self._on_height_changed)
        size_row.addWidget(self.width_spin)
        size_row.addWidget(QLabel("×"))
        size_row.addWidget(self.height_spin)
        form.addRow("物理尺寸", size_row)

        color_row = QHBoxLayout()
        color_row.setSpacing(6)
        for hex_color, tip in _COLOR_SWATCHES:
            btn = QPushButton()
            btn.setFixedSize(22, 22)
            btn.setToolTip(f"{tip} ({hex_color})")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("swatchColor", hex_color)
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_color}; border: 1px solid #CBD5E1; border-radius: 4px; }}"
                f"QPushButton:hover {{ border: 2px solid #0F172A; }}"
            )
            btn.clicked.connect(lambda _checked=False, c=hex_color: self._apply_seal_color(c))
            self._swatch_buttons[hex_color.upper()] = btn
            color_row.addWidget(btn)

        self.custom_color_btn = QPushButton("自定义…")
        self.custom_color_btn.setToolTip("打开取色器自定义印章颜色")
        self.custom_color_btn.clicked.connect(self._on_pick_custom_color)
        color_row.addWidget(self.custom_color_btn, 1)
        form.addRow("印章颜色", color_row)

        self.border_width_spin = _make_dspin(0.0, 6.0, 0.1, " mm", decimals=2)
        self.border_width_spin.valueChanged.connect(
            lambda v: self._edit_doc(lambda d: setattr(d, "border_width_mm", float(v)), "调整外框线宽")
        )
        form.addRow("外框线宽", self.border_width_spin)

        self.inner_border_cb = QCheckBox("启用内圈双线")
        self.inner_border_cb.toggled.connect(self._on_inner_border_toggled)
        form.addRow("双线边框", self.inner_border_cb)

        inner_row = QHBoxLayout()
        inner_row.setSpacing(6)
        self.inner_width_spin = _make_dspin(0.1, 4.0, 0.05, " mm", decimals=2)
        self.inner_offset_spin = _make_dspin(0.2, 8.0, 0.1, " mm", decimals=2)
        self.inner_width_spin.setToolTip("内圈线条宽度")
        self.inner_offset_spin.setToolTip("内圈与外框之间的间距")
        self.inner_width_spin.valueChanged.connect(
            lambda v: self._edit_doc(
                lambda d: setattr(d, "inner_border_width_mm", float(v)), "调整内线宽"
            )
        )
        self.inner_offset_spin.valueChanged.connect(
            lambda v: self._edit_doc(
                lambda d: setattr(d, "inner_border_offset_mm", float(v)), "调整内线间距"
            )
        )
        inner_row.addWidget(self.inner_width_spin)
        inner_row.addWidget(self.inner_offset_spin)
        form.addRow("内宽 / 间距", inner_row)

        self.corner_radius_spin = _make_dspin(0.0, 20.0, 0.5, " mm", decimals=1)
        self.corner_radius_spin.setToolTip("适用于方形、矩形、条形印章圆角")
        self.corner_radius_spin.valueChanged.connect(
            lambda v: self._edit_doc(
                lambda d: setattr(d, "corner_radius_mm", float(v)), "调整圆角半径"
            )
        )
        form.addRow("边框圆角", self.corner_radius_spin)

        sec.body_layout.addLayout(form)
        self._main_layout.addWidget(sec)

    # ------------------------------------------------------------------
    # Section 2: 元素图层
    # ------------------------------------------------------------------
    def _build_layers_section(self) -> None:
        sec = CollapsibleSection("元素图层", expanded=True)

        add_grid = QGridLayout()
        add_grid.setContentsMargins(0, 0, 0, 0)
        add_grid.setSpacing(6)
        add_specs = (
            ("添加弧形字", "arc_text", self._on_add_arc_text, 0, 0),
            ("添加横排字", "text", self._on_add_horiz_text, 0, 1),
            ("添加徽标", "star", self._on_add_emblem, 1, 0),
            ("添加分割线", "line", self._on_add_line, 1, 1),
        )
        for text, icon_name, slot, row, col in add_specs:
            btn = QPushButton(text)
            btn.setIcon(make_svg_icon(icon_name, "#334155", 14))
            btn.setToolTip(f"{text}元素")
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(slot)
            add_grid.addWidget(btn, row, col)
        add_grid.setColumnStretch(0, 1)
        add_grid.setColumnStretch(1, 1)
        sec.body_layout.addLayout(add_grid)

        self.layer_list = QListWidget()
        self.layer_list.setObjectName("LayerList")
        self.layer_list.setMinimumHeight(105)
        self.layer_list.setMaximumHeight(165)
        self.layer_list.currentItemChanged.connect(self._on_layer_current_changed)
        self.layer_list.itemChanged.connect(self._on_layer_item_changed)
        sec.body_layout.addWidget(self.layer_list)

        order_row = QHBoxLayout()
        order_row.setSpacing(6)
        self.move_up_btn = QPushButton("上移")
        self.move_up_btn.setToolTip("将选中图层上移一层")
        self.move_up_btn.clicked.connect(self._on_move_layer_up)

        self.move_down_btn = QPushButton("下移")
        self.move_down_btn.setToolTip("将选中图层下移一层")
        self.move_down_btn.clicked.connect(self._on_move_layer_down)

        self.duplicate_elem_btn = QPushButton("复制")
        self.duplicate_elem_btn.setIcon(make_svg_icon("copy", "#334155", 13))
        self.duplicate_elem_btn.setToolTip("复制当前选中元素")
        self.duplicate_elem_btn.clicked.connect(self._on_duplicate_selected_element)

        order_row.addWidget(self.move_up_btn)
        order_row.addWidget(self.move_down_btn)
        order_row.addWidget(self.duplicate_elem_btn)
        sec.body_layout.addLayout(order_row)

        ops_row = QHBoxLayout()
        ops_row.setSpacing(6)
        self.toggle_vis_btn = QPushButton("显隐切换")
        self.toggle_vis_btn.setIcon(make_svg_icon("eye", "#334155", 14))
        self.toggle_vis_btn.clicked.connect(self._on_toggle_selected_visibility)

        self.delete_elem_btn = QPushButton("删除选中")
        self.delete_elem_btn.setIcon(make_svg_icon("trash", "#DC2626", 14))
        self.delete_elem_btn.clicked.connect(self._on_delete_selected_element)

        ops_row.addWidget(self.toggle_vis_btn)
        ops_row.addWidget(self.delete_elem_btn)
        sec.body_layout.addLayout(ops_row)

        self._main_layout.addWidget(sec)

    # ------------------------------------------------------------------
    # Section 3: 选中元素属性
    # ------------------------------------------------------------------
    def _build_element_section(self) -> None:
        self.elem_section = CollapsibleSection("选中元素属性", expanded=True)
        self.elem_stack = QStackedWidget()

        # Page 0: empty state
        empty_page = QWidget()
        empty_layout = QVBoxLayout(empty_page)
        empty_layout.setContentsMargins(4, 6, 4, 6)
        hint = QLabel("点击画布上的任意元素或上方图层列表即可在此编辑属性。\n提示：双击画布文字可直接原位修改。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #64748B; font-size: 12px;")
        empty_layout.addWidget(hint)
        self.elem_stack.addWidget(empty_page)

        # Page 1: ArcTextElement
        arc_page = QWidget()
        arc_form = _configure_form(QFormLayout(arc_page))

        self.arc_text_edit = QLineEdit()
        self.arc_text_edit.setPlaceholderText("输入环绕单位名称或编码")
        self.arc_text_edit.editingFinished.connect(
            lambda: self._edit_selected(
                lambda e: setattr(e, "text", self.arc_text_edit.text()), "修改弧形文字"
            )
        )
        arc_form.addRow("文字内容", self.arc_text_edit)

        self.arc_font_combo = QComboBox()
        self.arc_font_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.arc_font_combo.setMinimumContentsLength(10)
        self.arc_font_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.arc_font_combo.currentIndexChanged.connect(
            lambda _i: self._on_font_combo_changed(self.arc_font_combo, "修改弧形字体")
        )
        arc_form.addRow("字体选择", self.arc_font_combo)

        arc_style_row = QHBoxLayout()
        arc_style_row.setContentsMargins(0, 0, 0, 0)
        arc_style_row.setSpacing(8)
        self.arc_size_spin = _make_dspin(1.0, 20.0, 0.2, " mm", decimals=1)
        self.arc_size_spin.valueChanged.connect(
            lambda v: self._edit_selected(lambda e: setattr(e, "font_size_mm", float(v)), "调整弧形字号")
        )
        self.arc_bold_cb = QCheckBox("粗体")
        self.arc_bold_cb.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.arc_bold_cb.toggled.connect(
            lambda b: self._edit_selected(lambda e: setattr(e, "bold", bool(b)), "切换弧形粗体")
        )
        arc_style_row.addWidget(self.arc_size_spin, 1)
        arc_style_row.addWidget(self.arc_bold_cb, 0)
        arc_form.addRow("字号 / 粗细", arc_style_row)

        self.arc_scale_x_spin = _make_dspin(30.0, 200.0, 2.0, " %", decimals=0)
        self.arc_scale_x_spin.valueChanged.connect(
            lambda v: self._edit_selected(
                lambda e: setattr(e, "scale_x", float(v) / 100.0), "调整水平缩放"
            )
        )
        arc_form.addRow("水平缩放", self.arc_scale_x_spin)

        rad_row = QHBoxLayout()
        rad_row.setSpacing(6)
        self.arc_rx_spin = _make_dspin(2.0, 60.0, 0.5, " mm", decimals=1)
        self.arc_ry_spin = _make_dspin(2.0, 60.0, 0.5, " mm", decimals=1)
        self.arc_rx_spin.valueChanged.connect(self._on_arc_rx_changed)
        self.arc_ry_spin.valueChanged.connect(
            lambda v: self._edit_selected(lambda e: setattr(e, "radius_y_mm", float(v)), "调整弧形半径Y")
        )
        rad_row.addWidget(self.arc_rx_spin)
        rad_row.addWidget(self.arc_ry_spin)
        arc_form.addRow("半径 X / Y", rad_row)

        ang_row = QHBoxLayout()
        ang_row.setSpacing(6)
        self.arc_start_spin = _make_dspin(-360.0, 360.0, 2.0, " °", decimals=1)
        self.arc_sweep_spin = _make_dspin(10.0, 360.0, 4.0, " °", decimals=1)
        self.arc_start_spin.valueChanged.connect(
            lambda v: self._edit_selected(
                lambda e: setattr(e, "start_angle_deg", float(v)), "调整起始角"
            )
        )
        self.arc_sweep_spin.valueChanged.connect(
            lambda v: self._edit_selected(
                lambda e: setattr(e, "sweep_angle_deg", float(v)), "调整环绕角"
            )
        )
        ang_row.addWidget(self.arc_start_spin)
        ang_row.addWidget(self.arc_sweep_spin)
        arc_form.addRow("起始 / 环绕角", ang_row)

        self.arc_spacing_spin = _make_dspin(40.0, 250.0, 5.0, " %", decimals=0)
        self.arc_spacing_spin.valueChanged.connect(
            lambda v: self._edit_selected(
                lambda e: setattr(e, "char_spacing_ratio", float(v) / 100.0), "调整字距比例"
            )
        )
        arc_form.addRow("字距比例", self.arc_spacing_spin)

        arc_pos_row = QHBoxLayout()
        self.arc_side_combo = QComboBox()
        self.arc_side_combo.addItem("上弧（顺时针）", True)
        self.arc_side_combo.addItem("下弧（底边正向）", False)
        self.arc_side_combo.currentIndexChanged.connect(
            lambda _i: self._edit_selected(
                lambda e: setattr(e, "top_side", bool(self.arc_side_combo.currentData())),
                "切换上下弧排列",
            )
        )
        arc_pos_row.addWidget(self.arc_side_combo)
        arc_form.addRow("弧线位置", arc_pos_row)

        self.arc_inward_cb = QCheckBox("文字朝向翻转 (向内/向外)")
        self.arc_inward_cb.setToolTip("翻转弧形文字字头方向（默认朝外，勾选后朝向圆心）")
        self.arc_inward_cb.toggled.connect(
            lambda b: self._edit_selected(lambda e: setattr(e, "inward", bool(b)), "翻转弧形文字朝向")
        )
        arc_form.addRow("字头朝向", self.arc_inward_cb)

        self.elem_stack.addWidget(arc_page)

        # Page 2: HorizTextElement
        horiz_page = QWidget()
        horiz_form = _configure_form(QFormLayout(horiz_page))

        self.horiz_text_edit = QPlainTextEdit()
        self.horiz_text_edit.setPlaceholderText("输入横排或多行文字（支持回车换行）")
        self.horiz_text_edit.setFixedHeight(64)
        self.horiz_text_edit.textChanged.connect(self._on_horiz_text_changed)
        horiz_form.addRow("文字内容", self.horiz_text_edit)

        self.horiz_font_combo = QComboBox()
        self.horiz_font_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.horiz_font_combo.setMinimumContentsLength(10)
        self.horiz_font_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.horiz_font_combo.currentIndexChanged.connect(
            lambda _i: self._on_font_combo_changed(self.horiz_font_combo, "修改横排字体")
        )
        horiz_form.addRow("字体选择", self.horiz_font_combo)

        horiz_style_row = QHBoxLayout()
        horiz_style_row.setContentsMargins(0, 0, 0, 0)
        horiz_style_row.setSpacing(8)
        self.horiz_size_spin = _make_dspin(1.0, 24.0, 0.2, " mm", decimals=1)
        self.horiz_size_spin.valueChanged.connect(
            lambda v: self._edit_selected(
                lambda e: setattr(e, "font_size_mm", float(v)), "调整横排字号"
            )
        )
        self.horiz_bold_cb = QCheckBox("粗体")
        self.horiz_bold_cb.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.horiz_bold_cb.toggled.connect(
            lambda b: self._edit_selected(lambda e: setattr(e, "bold", bool(b)), "切换横排粗体")
        )
        horiz_style_row.addWidget(self.horiz_size_spin, 1)
        horiz_style_row.addWidget(self.horiz_bold_cb, 0)
        horiz_form.addRow("字号 / 粗细", horiz_style_row)

        self.horiz_scale_x_spin = _make_dspin(30.0, 200.0, 2.0, " %", decimals=0)
        self.horiz_scale_x_spin.valueChanged.connect(
            lambda v: self._edit_selected(
                lambda e: setattr(e, "scale_x", float(v) / 100.0), "调整横排水平缩放"
            )
        )
        horiz_form.addRow("水平缩放", self.horiz_scale_x_spin)

        xy_row = QHBoxLayout()
        xy_row.setSpacing(6)
        self.horiz_x_spin = _make_dspin(-60.0, 60.0, 0.5, " mm", decimals=1)
        self.horiz_y_spin = _make_dspin(-60.0, 60.0, 0.5, " mm", decimals=1)
        self.horiz_x_spin.valueChanged.connect(
            lambda v: self._edit_selected(lambda e: setattr(e, "x_mm", float(v)), "移动横排文字X")
        )
        self.horiz_y_spin.valueChanged.connect(
            lambda v: self._edit_selected(lambda e: setattr(e, "y_mm", float(v)), "移动横排文字Y")
        )
        xy_row.addWidget(self.horiz_x_spin)
        xy_row.addWidget(self.horiz_y_spin)
        horiz_form.addRow("位置 X / Y", xy_row)

        sp_row = QHBoxLayout()
        sp_row.setSpacing(6)
        self.horiz_letter_spin = _make_dspin(-2.0, 10.0, 0.1, " mm", decimals=2)
        self.horiz_line_spin = _make_dspin(70.0, 260.0, 5.0, " %", decimals=0)
        self.horiz_letter_spin.valueChanged.connect(
            lambda v: self._edit_selected(
                lambda e: setattr(e, "letter_spacing_mm", float(v)), "调整字距"
            )
        )
        self.horiz_line_spin.valueChanged.connect(
            lambda v: self._edit_selected(
                lambda e: setattr(e, "line_spacing_ratio", float(v) / 100.0), "调整行距"
            )
        )
        sp_row.addWidget(self.horiz_letter_spin)
        sp_row.addWidget(self.horiz_line_spin)
        horiz_form.addRow("字距 / 行距", sp_row)

        self.horiz_max_width_spin = _make_dspin(0.0, 100.0, 0.5, " mm", decimals=1)
        self.horiz_max_width_spin.setToolTip("0.0 mm 表示自动不限宽度；设置大于 0 后超出宽度时自动水平收紧")
        self.horiz_max_width_spin.valueChanged.connect(
            lambda v: self._edit_selected(
                lambda e: setattr(e, "max_width_mm", float(v)), "调整最大宽度限制"
            )
        )
        horiz_form.addRow("最大宽度限制", self.horiz_max_width_spin)

        dir_row = QVBoxLayout()
        dir_row.setContentsMargins(0, 0, 0, 0)
        dir_row.setSpacing(4)
        self.horiz_vertical_cb = QCheckBox("竖排（蒙文 / 篆书）")
        self.horiz_rtl_cb = QCheckBox("从右向左书写")
        self.horiz_vertical_cb.toggled.connect(
            lambda b: self._edit_selected(lambda e: setattr(e, "vertical", bool(b)), "切换竖排模式")
        )
        self.horiz_rtl_cb.toggled.connect(
            lambda b: self._edit_selected(lambda e: setattr(e, "rtl", bool(b)), "切换RTL方向")
        )
        dir_row.addWidget(self.horiz_vertical_cb)
        dir_row.addWidget(self.horiz_rtl_cb)
        horiz_form.addRow("排版方向", dir_row)

        self.elem_stack.addWidget(horiz_page)

        # Page 3: EmblemElement
        emblem_page = QWidget()
        emblem_form = _configure_form(QFormLayout(emblem_page))

        self.emblem_type_combo = QComboBox()
        for key, label in _EMBLEM_TYPES:
            self.emblem_type_combo.addItem(label, key)
        self.emblem_type_combo.currentIndexChanged.connect(self._on_emblem_type_changed)
        emblem_form.addRow("徽标类型", self.emblem_type_combo)

        self.emblem_pick_btn = QPushButton("选择自定义图片…")
        self.emblem_pick_btn.clicked.connect(self._on_pick_emblem_image)
        emblem_form.addRow("图片素材", self.emblem_pick_btn)

        self.emblem_size_spin = _make_dspin(1.0, 50.0, 0.5, " mm", decimals=1)
        self.emblem_size_spin.valueChanged.connect(
            lambda v: self._edit_selected(lambda e: setattr(e, "size_mm", float(v)), "调整徽标尺寸")
        )
        emblem_form.addRow("徽标尺寸", self.emblem_size_spin)

        emb_xy = QHBoxLayout()
        emb_xy.setSpacing(6)
        self.emblem_x_spin = _make_dspin(-60.0, 60.0, 0.5, " mm", decimals=1)
        self.emblem_y_spin = _make_dspin(-60.0, 60.0, 0.5, " mm", decimals=1)
        self.emblem_x_spin.valueChanged.connect(
            lambda v: self._edit_selected(lambda e: setattr(e, "x_mm", float(v)), "移动徽标X")
        )
        self.emblem_y_spin.valueChanged.connect(
            lambda v: self._edit_selected(lambda e: setattr(e, "y_mm", float(v)), "移动徽标Y")
        )
        emb_xy.addWidget(self.emblem_x_spin)
        emb_xy.addWidget(self.emblem_y_spin)
        emblem_form.addRow("位置 X / Y", emb_xy)

        self.emblem_rot_spin = _make_dspin(-180.0, 180.0, 5.0, " °", decimals=1)
        self.emblem_rot_spin.valueChanged.connect(
            lambda v: self._edit_selected(
                lambda e: setattr(e, "rotation_deg", float(v)), "旋转徽标"
            )
        )
        emblem_form.addRow("旋转角度", self.emblem_rot_spin)

        self.emblem_tint_cb = QCheckBox("随印章颜色自动着色")
        self.emblem_tint_cb.toggled.connect(
            lambda b: self._edit_selected(
                lambda e: setattr(e, "tint_with_seal_color", bool(b)), "切换徽标着色"
            )
        )
        emblem_form.addRow("颜色同步", self.emblem_tint_cb)

        self.elem_stack.addWidget(emblem_page)

        # Page 4: LineElement
        line_page = QWidget()
        line_form = _configure_form(QFormLayout(line_page))

        p1_row = QHBoxLayout()
        self.line_x1_spin = _make_dspin(-60.0, 60.0, 0.5, " mm", decimals=1)
        self.line_y1_spin = _make_dspin(-60.0, 60.0, 0.5, " mm", decimals=1)
        self.line_x1_spin.valueChanged.connect(
            lambda v: self._edit_selected(lambda e: setattr(e, "x1_mm", float(v)), "调整分割线起点X")
        )
        self.line_y1_spin.valueChanged.connect(
            lambda v: self._edit_selected(lambda e: setattr(e, "y1_mm", float(v)), "调整分割线起点Y")
        )
        p1_row.addWidget(self.line_x1_spin)
        p1_row.addWidget(self.line_y1_spin)
        line_form.addRow("起点 X / Y", p1_row)

        p2_row = QHBoxLayout()
        self.line_x2_spin = _make_dspin(-60.0, 60.0, 0.5, " mm", decimals=1)
        self.line_y2_spin = _make_dspin(-60.0, 60.0, 0.5, " mm", decimals=1)
        self.line_x2_spin.valueChanged.connect(
            lambda v: self._edit_selected(lambda e: setattr(e, "x2_mm", float(v)), "调整分割线终点X")
        )
        self.line_y2_spin.valueChanged.connect(
            lambda v: self._edit_selected(lambda e: setattr(e, "y2_mm", float(v)), "调整分割线终点Y")
        )
        p2_row.addWidget(self.line_x2_spin)
        p2_row.addWidget(self.line_y2_spin)
        line_form.addRow("终点 X / Y", p2_row)

        self.line_width_spin = _make_dspin(0.1, 5.0, 0.1, " mm", decimals=2)
        self.line_width_spin.valueChanged.connect(
            lambda v: self._edit_selected(lambda e: setattr(e, "width_mm", float(v)), "调整分割线宽度")
        )
        line_form.addRow("线条宽度", self.line_width_spin)

        self.elem_stack.addWidget(line_page)

        self.elem_section.body_layout.addWidget(self.elem_stack)
        self._main_layout.addWidget(self.elem_section)

    # ------------------------------------------------------------------
    # Section 4: 一键印泥做旧仿真
    # ------------------------------------------------------------------
    def _build_aging_section(self) -> None:
        sec = CollapsibleSection("一键印泥做旧仿真", expanded=True)

        self.aging_enabled_cb = QCheckBox("启用印泥做旧效果")
        self.aging_enabled_cb.setToolTip("勾选后立即生效，无需额外前置贴图设置")
        self.aging_enabled_cb.toggled.connect(self._on_aging_toggled)
        sec.body_layout.addWidget(self.aging_enabled_cb)

        self._aging_params_widget = QWidget()
        form = QFormLayout(self._aging_params_widget)
        form.setContentsMargins(0, 4, 0, 0)
        form.setSpacing(6)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.aging_intensity_spin = _make_dspin(0.0, 100.0, 5.0, " %", decimals=0)
        self.aging_bleed_spin = _make_dspin(0.0, 100.0, 5.0, " %", decimals=0)
        self.aging_grain_spin = _make_dspin(0.0, 100.0, 5.0, " %", decimals=0)
        self.aging_speckles_spin = _make_dspin(0.0, 100.0, 5.0, " %", decimals=0)
        self.aging_scratches_spin = _make_dspin(0.0, 100.0, 5.0, " %", decimals=0)

        self.aging_intensity_spin.valueChanged.connect(
            lambda v: self._edit_aging("intensity", float(v), "调整做旧强度")
        )
        self.aging_bleed_spin.valueChanged.connect(
            lambda v: self._edit_aging("edge_bleed", float(v), "调整边缘渗墨")
        )
        self.aging_grain_spin.valueChanged.connect(
            lambda v: self._edit_aging("paper_grain", float(v), "调整纸纹颗粒")
        )
        self.aging_speckles_spin.valueChanged.connect(
            lambda v: self._edit_aging("speckles", float(v), "调整印泥斑点")
        )
        self.aging_scratches_spin.valueChanged.connect(
            lambda v: self._edit_aging("scratches", float(v), "调整磨损划痕")
        )

        form.addRow("做旧强度", self.aging_intensity_spin)
        form.addRow("边缘渗墨", self.aging_bleed_spin)
        form.addRow("纸纹颗粒", self.aging_grain_spin)
        form.addRow("印泥斑点", self.aging_speckles_spin)
        form.addRow("磨损划痕", self.aging_scratches_spin)

        self.aging_random_btn = QPushButton("换一组随机纹理")
        self.aging_random_btn.setIcon(make_svg_icon("reset", "#334155", 14))
        self.aging_random_btn.clicked.connect(self._on_randomize_aging_seed)
        form.addRow("", self.aging_random_btn)

        sec.body_layout.addWidget(self._aging_params_widget)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFrameShadow(QFrame.Shadow.Sunken)
        sep.setStyleSheet("color: #E2E8F0; margin: 4px 0;")
        sec.body_layout.addWidget(sep)

        self.anti_counterfeit_cb = QCheckBox("启用边线防伪纹")
        self.anti_counterfeit_cb.setToolTip("在印章外框生成逼真的边线防伪细纹切口，可独立于做旧单独开启")
        self.anti_counterfeit_cb.toggled.connect(self._on_anti_counterfeit_toggled)
        sec.body_layout.addWidget(self.anti_counterfeit_cb)

        ac_form = _configure_form(QFormLayout())
        self.anti_counterfeit_count_spin = _make_spin(3, 40, 1, " 条")
        self.anti_counterfeit_count_spin.setToolTip("印章外框防伪纹切口数量（3–40 条）")
        self.anti_counterfeit_count_spin.valueChanged.connect(
            lambda v: self._edit_aging("anti_counterfeit_count", int(v), "调整防伪纹数量")
        )
        ac_form.addRow("防伪纹数量", self.anti_counterfeit_count_spin)
        sec.body_layout.addLayout(ac_form)

        self._main_layout.addWidget(sec)

    # ------------------------------------------------------------------
    # Section 5: 临摹参考底图（仅画布比对，不参与导出）
    # ------------------------------------------------------------------
    def _build_reference_section(self) -> None:
        self.reference_section = CollapsibleSection("临摹参考底图（仅比对，不导出）", expanded=False)
        body = self.reference_section.body_layout

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.ref_load_btn = QPushButton("选择参考图…")
        self.ref_load_btn.setIcon(make_svg_icon("image", "#334155", 14))
        self.ref_load_btn.clicked.connect(self.referenceImageRequested.emit)

        self.ref_clear_btn = QPushButton("清除")
        self.ref_clear_btn.setIcon(make_svg_icon("trash", "#DC2626", 14))
        self.ref_clear_btn.setEnabled(False)
        self.ref_clear_btn.clicked.connect(self.referenceImageCleared.emit)

        btn_row.addWidget(self.ref_load_btn, 1)
        btn_row.addWidget(self.ref_clear_btn, 0)
        body.addLayout(btn_row)

        self.ref_status_label = QLabel("未加载参考底图（支持 PNG / JPG / WebP，仅画布比对绝不导出）")
        self.ref_status_label.setWordWrap(True)
        self.ref_status_label.setStyleSheet("color: #64748B; font-size: 11.5px;")
        body.addWidget(self.ref_status_label)

        self._ref_controls_widget = QWidget()
        ref_vbox = QVBoxLayout(self._ref_controls_widget)
        ref_vbox.setContentsMargins(0, 2, 0, 0)
        ref_vbox.setSpacing(6)

        self.ref_visible_cb = QCheckBox("显示参考底图")
        self.ref_visible_cb.setChecked(True)
        self.ref_visible_cb.toggled.connect(self._emit_reference_options)
        ref_vbox.addWidget(self.ref_visible_cb)

        self.ref_on_top_cb = QCheckBox("置于印章上方半透明叠看")
        self.ref_on_top_cb.setChecked(False)
        self.ref_on_top_cb.setToolTip("默认垫在印章下方作为临摹底图；勾选后半透明覆盖在印章上方便于细节对齐")
        self.ref_on_top_cb.toggled.connect(self._emit_reference_options)
        ref_vbox.addWidget(self.ref_on_top_cb)

        ref_form = _configure_form(QFormLayout())
        self.ref_opacity_spin = _make_spin(5, 100, 5, " %")
        self.ref_opacity_spin.setValue(40)
        self.ref_opacity_spin.valueChanged.connect(self._emit_reference_options)
        ref_form.addRow("不透明度", self.ref_opacity_spin)

        self.ref_scale_spin = _make_dspin(10.0, 400.0, 5.0, " %", decimals=0)
        self.ref_scale_spin.setValue(100.0)
        self.ref_scale_spin.valueChanged.connect(self._emit_reference_options)
        ref_form.addRow("缩放比例", self.ref_scale_spin)

        self.ref_offset_x_spin = _make_dspin(-60.0, 60.0, 0.5, " mm", decimals=1)
        self.ref_offset_x_spin.setValue(0.0)
        self.ref_offset_x_spin.valueChanged.connect(self._emit_reference_options)
        ref_form.addRow("水平偏移", self.ref_offset_x_spin)

        self.ref_offset_y_spin = _make_dspin(-60.0, 60.0, 0.5, " mm", decimals=1)
        self.ref_offset_y_spin.setValue(0.0)
        self.ref_offset_y_spin.valueChanged.connect(self._emit_reference_options)
        ref_form.addRow("垂直偏移", self.ref_offset_y_spin)

        self.ref_rot_spin = _make_dspin(-180.0, 180.0, 1.0, " °", decimals=1)
        self.ref_rot_spin.setValue(0.0)
        self.ref_rot_spin.valueChanged.connect(self._emit_reference_options)
        ref_form.addRow("旋转角度", self.ref_rot_spin)

        self.ref_reset_btn = QPushButton("重置对齐位置")
        self.ref_reset_btn.setIcon(make_svg_icon("reset", "#334155", 14))
        self.ref_reset_btn.clicked.connect(self._on_reset_reference_transform)
        ref_form.addRow("", self.ref_reset_btn)

        ref_vbox.addLayout(ref_form)
        self._ref_controls_widget.setEnabled(False)
        body.addWidget(self._ref_controls_widget)

        self._main_layout.addWidget(self.reference_section)

    def sync_reference_state(self, state: dict[str, object]) -> None:
        loaded = bool(state.get("loaded", False))
        path = str(state.get("path", "") or "")
        self._updating = True
        try:
            self.ref_clear_btn.setEnabled(loaded)
            self._ref_controls_widget.setEnabled(loaded)
            if loaded and path:
                self.ref_status_label.setText(f"当前底图：{Path(path).name}（仅画布显示，导出时自动忽略）")
                self.ref_status_label.setStyleSheet("color: #059669; font-size: 11.5px; font-weight: 600;")
                self.reference_section.set_expanded(True)
            else:
                self.ref_status_label.setText("未加载参考底图（支持 PNG / JPG / WebP，仅画布比对绝不导出）")
                self.ref_status_label.setStyleSheet("color: #64748B; font-size: 11.5px;")
            self.ref_visible_cb.setChecked(bool(state.get("visible", True)))
            self.ref_on_top_cb.setChecked(bool(state.get("on_top", False)))
            self.ref_opacity_spin.setValue(int(round(float(state.get("opacity", 0.40)) * 100.0)))
            self.ref_scale_spin.setValue(float(state.get("scale_pct", 100.0)))
            self.ref_offset_x_spin.setValue(float(state.get("offset_x_mm", 0.0)))
            self.ref_offset_y_spin.setValue(float(state.get("offset_y_mm", 0.0)))
            self.ref_rot_spin.setValue(float(state.get("rotation_deg", 0.0)))
        finally:
            self._updating = False

    def _emit_reference_options(self) -> None:
        if self._updating:
            return
        self.referenceOptionsChanged.emit(
            {
                "visible": self.ref_visible_cb.isChecked(),
                "on_top": self.ref_on_top_cb.isChecked(),
                "opacity": self.ref_opacity_spin.value() / 100.0,
                "scale_pct": float(self.ref_scale_spin.value()),
                "offset_x_mm": float(self.ref_offset_x_spin.value()),
                "offset_y_mm": float(self.ref_offset_y_spin.value()),
                "rotation_deg": float(self.ref_rot_spin.value()),
            }
        )

    def _on_reset_reference_transform(self) -> None:
        self._updating = True
        try:
            self.ref_scale_spin.setValue(100.0)
            self.ref_offset_x_spin.setValue(0.0)
            self.ref_offset_y_spin.setValue(0.0)
            self.ref_rot_spin.setValue(0.0)
        finally:
            self._updating = False
        self._emit_reference_options()

    # ------------------------------------------------------------------
    # Font dropdown population (minority scripts pinned at top)
    # ------------------------------------------------------------------
    def _populate_font_combos(self) -> None:
        self._updating = True
        try:
            for combo in (self.arc_font_combo, self.horiz_font_combo):
                combo.clear()
                # Minority bundled scripts pinned at top with explicit script tag
                for script_key, tag, display, aliases in _MINORITY_FONT_META:
                    family_value = self._bundled_fonts.get(script_key) or aliases[0]
                    # Never expose raw legacy '?????' name in UI or saved presets
                    if script_key == "mongolian" and family_value in ("?????", ""):
                        family_value = "Mongolian Baiti"
                    elif script_key == "tibetan" and family_value in ("?????", ""):
                        family_value = "Microsoft Himalaya"
                    combo.addItem(f"[{tag}] {display}", family_value)

                combo.insertSeparator(combo.count())

                for fam, label in _COMMON_FONTS:
                    combo.addItem(label, fam)
        finally:
            self._updating = False

    def _select_font_in_combo(self, combo: QComboBox, family: str) -> None:
        target = (family or "SimSun").strip()
        target_low = target.lower()

        # Check direct data match
        for idx in range(combo.count()):
            data = combo.itemData(idx)
            if isinstance(data, str) and data.lower() == target_low:
                combo.setCurrentIndex(idx)
                return

        # Check minority aliases
        for script_key, _tag, _display, aliases in _MINORITY_FONT_META:
            alias_lows = {a.lower() for a in aliases}
            loaded_fam = self._bundled_fonts.get(script_key)
            if loaded_fam:
                alias_lows.add(loaded_fam.lower())
            if target_low in alias_lows:
                for idx in range(combo.count()):
                    data = combo.itemData(idx)
                    if isinstance(data, str) and data.lower() in alias_lows:
                        combo.setCurrentIndex(idx)
                        return

        # Append unknown custom font so user selection is never lost
        combo.addItem(target, target)
        combo.setCurrentIndex(combo.count() - 1)

    # ------------------------------------------------------------------
    # Sync UI from document
    # ------------------------------------------------------------------
    def _sync_all_from_doc(self) -> None:
        if self._doc is None:
            return
        self._updating = True
        try:
            doc = self._doc
            self._sync_quick_text_section()
            self.name_edit.setText(doc.name)
            shape_idx = self.shape_combo.findData(doc.shape.value)
            if shape_idx >= 0:
                self.shape_combo.setCurrentIndex(shape_idx)
            self.width_spin.setValue(doc.width_mm)
            self.height_spin.setValue(doc.height_mm)
            self._update_color_ui(doc.color)
            self.border_width_spin.setValue(doc.border_width_mm)
            self.inner_border_cb.setChecked(doc.inner_border)
            self.inner_width_spin.setValue(doc.inner_border_width_mm)
            self.inner_offset_spin.setValue(doc.inner_border_offset_mm)
            self.inner_width_spin.setEnabled(doc.inner_border)
            self.inner_offset_spin.setEnabled(doc.inner_border)
            self.corner_radius_spin.setValue(doc.corner_radius_mm)

            # Layers
            self.layer_list.clear()
            for elem in doc.elements:
                item = QListWidgetItem(_element_summary(elem))
                item.setData(Qt.ItemDataRole.UserRole, elem.id)
                item.setFlags(
                    item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable
                )
                item.setCheckState(
                    Qt.CheckState.Checked if elem.visible else Qt.CheckState.Unchecked
                )
                self.layer_list.addItem(item)
            self._sync_layer_selection()

            # Element panel
            self._sync_selected_element_panel()

            # Aging & anti-counterfeit panel
            ag = doc.aging
            self.aging_enabled_cb.setChecked(ag.enabled)
            self._aging_params_widget.setEnabled(ag.enabled)
            self.aging_intensity_spin.setValue(ag.intensity)
            self.aging_bleed_spin.setValue(ag.edge_bleed)
            self.aging_grain_spin.setValue(ag.paper_grain)
            self.aging_speckles_spin.setValue(ag.speckles)
            self.aging_scratches_spin.setValue(ag.scratches)

            ac_enabled = bool(getattr(ag, "anti_counterfeit", False))
            ac_count = int(getattr(ag, "anti_counterfeit_count", 10))
            self.anti_counterfeit_cb.setChecked(ac_enabled)
            self.anti_counterfeit_count_spin.setValue(ac_count)
            self.anti_counterfeit_count_spin.setEnabled(ac_enabled)
        finally:
            self._updating = False

    def _sync_quick_text_section(self) -> None:
        if self._doc is None:
            return
        text_elems = [
            e for e in self._doc.elements if isinstance(e, (ArcTextElement, HorizTextElement))
        ]
        order = [e.id for e in text_elems]
        self._quick_text_empty_label.setVisible(len(text_elems) == 0)

        if order == self._quick_text_order:
            for elem in text_elems:
                edit = self._quick_text_edits.get(elem.id)
                if edit is not None:
                    single_line = elem.text.replace("\n", " ")
                    if edit.text() != single_line and not edit.hasFocus():
                        edit.setText(single_line)
            return

        # Rebuild rows when the set/order of text elements changed
        while self._quick_text_form.rowCount() > 0:
            self._quick_text_form.removeRow(0)
        self._quick_text_edits.clear()
        self._quick_text_order = order

        for idx, elem in enumerate(text_elems, start=1):
            role = _quick_text_role_label(elem, idx)
            edit = QLineEdit()
            edit.setText(elem.text.replace("\n", " "))
            edit.setPlaceholderText(f"输入{role}")
            edit.textChanged.connect(
                lambda txt, eid=elem.id: self._on_quick_text_edited(eid, txt)
            )
            self._quick_text_edits[elem.id] = edit
            self._quick_text_form.addRow(role, edit)

    def _on_quick_text_edited(self, elem_id: str, new_text: str) -> None:
        if self._updating or self._doc is None:
            return
        elem = self._doc.get_element(elem_id)
        if not isinstance(elem, (ArcTextElement, HorizTextElement)):
            return
        if elem.text == new_text:
            return
        self._selected_id = elem_id

        def _mutate(d: SealDocument) -> None:
            target = d.get_element(elem_id)
            if isinstance(target, (ArcTextElement, HorizTextElement)):
                target.text = new_text

        self._edit_doc(_mutate, "快速修改文字")

    def _sync_layer_selection(self) -> None:
        if not self._selected_id:
            self.layer_list.clearSelection()
            self.layer_list.setCurrentRow(-1)
            return
        for row in range(self.layer_list.count()):
            item = self.layer_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == self._selected_id:
                self.layer_list.setCurrentRow(row)
                return

    def _sync_selected_element_panel(self) -> None:
        elem = self._doc.get_element(self._selected_id) if (self._doc and self._selected_id) else None
        has_elem = elem is not None
        idx = -1
        total = len(self._doc.elements) if self._doc is not None else 0
        if has_elem and self._doc is not None:
            for i, e in enumerate(self._doc.elements):
                if e.id == self._selected_id:
                    idx = i
                    break

        self.move_up_btn.setEnabled(idx > 0)
        self.move_down_btn.setEnabled(0 <= idx < total - 1)
        self.duplicate_elem_btn.setEnabled(has_elem)
        self.toggle_vis_btn.setEnabled(has_elem)
        self.delete_elem_btn.setEnabled(has_elem)

        if elem is None:
            self.elem_stack.setCurrentIndex(0)
            return

        if isinstance(elem, ArcTextElement):
            self.elem_stack.setCurrentIndex(1)
            self.arc_text_edit.setText(elem.text)
            self._select_font_in_combo(self.arc_font_combo, elem.font_family)
            self.arc_size_spin.setValue(elem.font_size_mm)
            self.arc_bold_cb.setChecked(elem.bold)
            self.arc_scale_x_spin.setValue(round(elem.scale_x * 100.0))
            self.arc_rx_spin.setValue(elem.radius_x_mm)
            self.arc_ry_spin.setValue(elem.radius_y_mm)
            self.arc_start_spin.setValue(elem.start_angle_deg)
            self.arc_sweep_spin.setValue(elem.sweep_angle_deg)
            self.arc_spacing_spin.setValue(round(elem.char_spacing_ratio * 100.0))
            side_idx = self.arc_side_combo.findData(bool(elem.top_side))
            if side_idx >= 0:
                self.arc_side_combo.setCurrentIndex(side_idx)
            self.arc_inward_cb.setChecked(bool(elem.inward))
        elif isinstance(elem, HorizTextElement):
            self.elem_stack.setCurrentIndex(2)
            if self.horiz_text_edit.toPlainText() != elem.text:
                self.horiz_text_edit.setPlainText(elem.text)
            self._select_font_in_combo(self.horiz_font_combo, elem.font_family)
            self.horiz_size_spin.setValue(elem.font_size_mm)
            self.horiz_bold_cb.setChecked(elem.bold)
            self.horiz_scale_x_spin.setValue(round(elem.scale_x * 100.0))
            self.horiz_x_spin.setValue(elem.x_mm)
            self.horiz_y_spin.setValue(elem.y_mm)
            self.horiz_letter_spin.setValue(elem.letter_spacing_mm)
            self.horiz_line_spin.setValue(round(elem.line_spacing_ratio * 100.0))
            self.horiz_max_width_spin.setValue(float(elem.max_width_mm))
            self.horiz_vertical_cb.setChecked(elem.vertical)
            self.horiz_rtl_cb.setChecked(elem.rtl)
        elif isinstance(elem, EmblemElement):
            self.elem_stack.setCurrentIndex(3)
            idx = self.emblem_type_combo.findData(elem.emblem_type)
            if idx >= 0:
                self.emblem_type_combo.setCurrentIndex(idx)
            self.emblem_size_spin.setValue(elem.size_mm)
            self.emblem_x_spin.setValue(elem.x_mm)
            self.emblem_y_spin.setValue(elem.y_mm)
            self.emblem_rot_spin.setValue(elem.rotation_deg)
            self.emblem_tint_cb.setChecked(elem.tint_with_seal_color)
        elif isinstance(elem, LineElement):
            self.elem_stack.setCurrentIndex(4)
            self.line_x1_spin.setValue(elem.x1_mm)
            self.line_y1_spin.setValue(elem.y1_mm)
            self.line_x2_spin.setValue(elem.x2_mm)
            self.line_y2_spin.setValue(elem.y2_mm)
            self.line_width_spin.setValue(elem.width_mm)
        else:
            self.elem_stack.setCurrentIndex(0)

    def _update_color_ui(self, hex_color: str) -> None:
        upper = hex_color.upper()
        for c, btn in self._swatch_buttons.items():
            if c == upper:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {c}; border: 2px solid #0F172A; border-radius: 4px; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {c}; border: 1px solid #CBD5E1; border-radius: 4px; }}"
                    f"QPushButton:hover {{ border: 2px solid #0F172A; }}"
                )
        self.custom_color_btn.setText(upper)

    # ------------------------------------------------------------------
    # Edit helpers
    # ------------------------------------------------------------------
    def _edit_doc(self, mutator: Callable[[SealDocument], None], action_label: str) -> None:
        if self._updating or self._doc is None:
            return
        new_doc = self._doc.clone()
        mutator(new_doc)
        self._doc = new_doc
        self.documentEdited.emit(new_doc, action_label)

    def _edit_selected(self, mutator: Callable[[SealElement], None], action_label: str) -> None:
        if self._updating or self._doc is None or not self._selected_id:
            return
        new_doc = self._doc.clone()
        elem = new_doc.get_element(self._selected_id)
        if elem is None:
            return
        mutator(elem)
        self._doc = new_doc
        self.documentEdited.emit(new_doc, action_label)

    # ------------------------------------------------------------------
    # Signal handlers
    # ------------------------------------------------------------------
    def _on_name_changed(self) -> None:
        if self._updating or self._doc is None:
            return
        text = self.name_edit.text().strip() or "未命名印章"
        if text != self._doc.name:
            self._edit_doc(lambda d: setattr(d, "name", text), "重命名印章")

    def _on_shape_changed(self, _index: int) -> None:
        if self._updating or self._doc is None:
            return
        shape_val = self.shape_combo.currentData()
        if not shape_val:
            return
        shape = SealShape.from_value(shape_val)

        def _mutate(d: SealDocument) -> None:
            d.shape = shape
            if shape in (SealShape.CIRCLE, SealShape.SQUARE):
                d.height_mm = d.width_mm

        self._edit_doc(_mutate, f"切换形状为{self.shape_combo.currentText()}")

    def _on_width_changed(self, value: float) -> None:
        if self._updating or self._doc is None:
            return

        def _mutate(d: SealDocument) -> None:
            d.width_mm = float(value)
            if d.shape in (SealShape.CIRCLE, SealShape.SQUARE):
                d.height_mm = float(value)

        self._edit_doc(_mutate, "调整印章宽度")

    def _on_height_changed(self, value: float) -> None:
        if self._updating or self._doc is None:
            return

        def _mutate(d: SealDocument) -> None:
            d.height_mm = float(value)
            if d.shape in (SealShape.CIRCLE, SealShape.SQUARE):
                d.width_mm = float(value)

        self._edit_doc(_mutate, "调整印章高度")

    def _apply_seal_color(self, hex_color: str) -> None:
        if self._doc is None:
            return
        self._update_color_ui(hex_color)
        self._edit_doc(lambda d: setattr(d, "color", hex_color), "更改印章颜色")

    def _on_pick_custom_color(self) -> None:
        if self._doc is None:
            return
        chosen = QColorDialog.getColor(QColor(self._doc.color), self, "选择印章颜色")
        if chosen.isValid():
            self._apply_seal_color(chosen.name().upper())

    def _on_inner_border_toggled(self, checked: bool) -> None:
        self.inner_width_spin.setEnabled(checked)
        self.inner_offset_spin.setEnabled(checked)
        if not self._updating:
            self._edit_doc(lambda d: setattr(d, "inner_border", bool(checked)), "切换内圈双线")

    def _on_layer_current_changed(
        self,
        current: Optional[QListWidgetItem],
        _previous: Optional[QListWidgetItem],
    ) -> None:
        if self._updating:
            return
        elem_id = current.data(Qt.ItemDataRole.UserRole) if current is not None else ""
        self._selected_id = elem_id or None
        self._updating = True
        try:
            self._sync_selected_element_panel()
        finally:
            self._updating = False
        self.elementSelected.emit(elem_id or "")

    def _on_layer_item_changed(self, item: QListWidgetItem) -> None:
        if self._updating or self._doc is None:
            return
        elem_id = item.data(Qt.ItemDataRole.UserRole)
        visible = item.checkState() == Qt.CheckState.Checked
        elem = self._doc.get_element(elem_id)
        if elem is None or elem.visible == visible:
            return

        def _mutate(d: SealDocument) -> None:
            target = d.get_element(elem_id)
            if target is not None:
                target.visible = visible

        self._edit_doc(_mutate, "切换元素可见性")

    def _on_move_layer_up(self) -> None:
        if self._doc is None or not self._selected_id:
            return
        idx = next((i for i, e in enumerate(self._doc.elements) if e.id == self._selected_id), -1)
        if idx <= 0:
            return

        def _mutate(d: SealDocument) -> None:
            d.elements[idx - 1], d.elements[idx] = d.elements[idx], d.elements[idx - 1]

        self._edit_doc(_mutate, "上移图层")

    def _on_move_layer_down(self) -> None:
        if self._doc is None or not self._selected_id:
            return
        idx = next((i for i, e in enumerate(self._doc.elements) if e.id == self._selected_id), -1)
        if idx < 0 or idx >= len(self._doc.elements) - 1:
            return

        def _mutate(d: SealDocument) -> None:
            d.elements[idx], d.elements[idx + 1] = d.elements[idx + 1], d.elements[idx]

        self._edit_doc(_mutate, "下移图层")

    def _on_duplicate_selected_element(self) -> None:
        if self._doc is None or not self._selected_id:
            return
        idx = next((i for i, e in enumerate(self._doc.elements) if e.id == self._selected_id), -1)
        if idx < 0:
            return
        orig = self._doc.elements[idx]
        payload = orig.to_dict()
        payload["id"] = uuid.uuid4().hex[:8]
        if payload.get("label"):
            payload["label"] = f"{payload['label']} 副本"
        cloned = element_from_dict(payload)
        if isinstance(cloned, (HorizTextElement, EmblemElement)):
            cloned.y_mm = round(cloned.y_mm + 2.0, 1)
        elif isinstance(cloned, LineElement):
            cloned.y1_mm = round(cloned.y1_mm + 2.0, 1)
            cloned.y2_mm = round(cloned.y2_mm + 2.0, 1)
        elif isinstance(cloned, ArcTextElement):
            cloned.radius_x_mm = max(2.0, round(cloned.radius_x_mm - 2.0, 1))
            cloned.radius_y_mm = max(2.0, round(cloned.radius_y_mm - 2.0, 1))

        self._selected_id = cloned.id
        self._edit_doc(lambda d: d.elements.insert(idx + 1, cloned), "复制元素")
        self.elementSelected.emit(cloned.id)

    def _on_toggle_selected_visibility(self) -> None:
        if self._doc is None or not self._selected_id:
            return
        self._edit_selected(lambda e: setattr(e, "visible", not e.visible), "切换元素可见性")

    def _on_delete_selected_element(self) -> None:
        if self._doc is None or not self._selected_id:
            return
        target_id = self._selected_id
        self._selected_id = None
        self._edit_doc(
            lambda d: setattr(d, "elements", [e for e in d.elements if e.id != target_id]),
            "删除元素",
        )
        self.elementSelected.emit("")

    def _add_new_element(self, elem: SealElement, action_label: str) -> None:
        if self._doc is None:
            return
        self._selected_id = elem.id
        self._edit_doc(lambda d: d.elements.append(elem), action_label)
        self.elementSelected.emit(elem.id)

    def _on_add_arc_text(self) -> None:
        if self._doc is None:
            return
        rx = max(6.0, self._doc.width_mm / 2.0 - 6.0)
        ry = max(6.0, self._doc.height_mm / 2.0 - 6.0)
        self._add_new_element(
            ArcTextElement(
                label="弧形文字",
                text="新增弧形文字",
                radius_x_mm=round(rx, 1),
                radius_y_mm=round(ry, 1),
            ),
            "添加弧形文字",
        )

    def _on_add_horiz_text(self) -> None:
        self._add_new_element(
            HorizTextElement(label="横排文字", text="专用章", x_mm=0.0, y_mm=8.0),
            "添加横排文字",
        )

    def _on_add_emblem(self) -> None:
        self._add_new_element(
            EmblemElement(label="中心徽标", emblem_type="star", x_mm=0.0, y_mm=0.0, size_mm=11.0),
            "添加徽标",
        )

    def _on_add_line(self) -> None:
        if self._doc is None:
            return
        half = max(4.0, round(self._doc.width_mm * 0.38, 1))
        self._add_new_element(
            LineElement(label="分割线", x1_mm=-half, y1_mm=0.0, x2_mm=half, y2_mm=0.0, width_mm=0.6),
            "添加分割线",
        )

    def _on_font_combo_changed(self, combo: QComboBox, action_label: str) -> None:
        if self._updating:
            return
        family = combo.currentData()
        if isinstance(family, str) and family:
            self._edit_selected(lambda e: setattr(e, "font_family", family), action_label)

    def _on_arc_rx_changed(self, value: float) -> None:
        if self._updating or self._doc is None:
            return

        def _mutate(e: SealElement) -> None:
            assert isinstance(e, ArcTextElement)
            e.radius_x_mm = float(value)
            if self._doc is not None and self._doc.shape == SealShape.CIRCLE:
                e.radius_y_mm = float(value)

        self._edit_selected(_mutate, "调整弧形半径")

    def _on_horiz_text_changed(self) -> None:
        if self._updating or self._doc is None or not self._selected_id:
            return
        elem = self._doc.get_element(self._selected_id)
        if not isinstance(elem, HorizTextElement):
            return
        new_text = self.horiz_text_edit.toPlainText()
        if new_text != elem.text:
            self._edit_selected(lambda e: setattr(e, "text", new_text), "修改横排文字")

    def _on_emblem_type_changed(self, _index: int) -> None:
        if self._updating:
            return
        emblem_type = self.emblem_type_combo.currentData()
        if isinstance(emblem_type, str):
            self._edit_selected(lambda e: setattr(e, "emblem_type", emblem_type), "切换徽标类型")

    def _on_pick_emblem_image(self) -> None:
        if self._doc is None or not self._selected_id:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择徽标图片",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp *.svg);;所有文件 (*.*)",
        )
        if not path:
            return

        def _mutate(e: SealElement) -> None:
            assert isinstance(e, EmblemElement)
            e.emblem_type = "custom_image"
            e.icon_path = path

        self._edit_selected(_mutate, "更换自定义徽标图片")

    def _on_aging_toggled(self, checked: bool) -> None:
        self._aging_params_widget.setEnabled(checked)
        if self._updating or self._doc is None:
            return

        def _mutate(d: SealDocument) -> None:
            d.aging.enabled = bool(checked)
            if checked and d.aging.intensity <= 0.0:
                d.aging.intensity = 38.0

        self._edit_doc(_mutate, "开启印泥做旧" if checked else "关闭印泥做旧")

    def _on_anti_counterfeit_toggled(self, checked: bool) -> None:
        self.anti_counterfeit_count_spin.setEnabled(checked)
        if self._updating or self._doc is None:
            return
        self._edit_doc(
            lambda d: setattr(d.aging, "anti_counterfeit", bool(checked)),
            "开启边线防伪纹" if checked else "关闭边线防伪纹",
        )

    def _edit_aging(self, attr: str, value: float | int, action_label: str) -> None:
        if self._updating or self._doc is None:
            return
        self._edit_doc(lambda d: setattr(d.aging, attr, value), action_label)

    def _on_randomize_aging_seed(self) -> None:
        if self._doc is None:
            return
        new_seed = random.randint(1, 99999)

        def _mutate(d: SealDocument) -> None:
            d.aging.enabled = True
            d.aging.seed = new_seed

        self._edit_doc(_mutate, "更换随机印泥纹理")
