"""Accessible non-modal minority-script virtual keyboard (Uyghur, Mongolian, Tibetan, Yi)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
import unicodedata

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


@dataclass(frozen=True)
class _ScriptMeta:
    key: str
    title: str
    default_font: str
    display_font_label: str
    hint: str
    rtl: bool = False
    columns: int = 10
    font_pt: int = 16


_SCRIPTS: tuple[_ScriptMeta, ...] = (
    _ScriptMeta(
        key="uyghur",
        title="维吾尔文",
        default_font="Microsoft Uighur",
        display_font_label="维吾尔文字体",
        hint="提示：维吾尔文为从右向左书写，建议在属性面板勾选「从右向左书写」。",
        rtl=True,
        columns=10,
        font_pt=17,
    ),
    _ScriptMeta(
        key="mongolian",
        title="蒙古文",
        default_font="Mongolian Baiti",
        display_font_label="蒙古文字体",
        hint="提示：传统蒙古文通常竖排书写，可在属性面板勾选「竖排文字」。",
        rtl=False,
        columns=10,
        font_pt=17,
    ),
    _ScriptMeta(
        key="tibetan",
        title="藏文",
        default_font="Microsoft Himalaya",
        display_font_label="藏文字体",
        hint="提示：藏文包含基字、元音符号与下加字，点击字符即可直接输入当前印章文字。",
        rtl=False,
        columns=10,
        font_pt=19,
    ),
    _ScriptMeta(
        key="yi",
        title="彝文",
        default_font="SIL Yi",
        display_font_label="彝文字体",
        hint="提示：已内置常用彝文音节，也可通过上方分组浏览全部 U+A000 彝文音节。",
        rtl=False,
        columns=10,
        font_pt=15,
    ),
)


# Complete Uyghur Arabic letters + punctuation + digits
_UYGHUR_CHARS: list[tuple[str, str]] = [
    ("ئ", "维文海姆宰 (Hamza)"),
    ("ا", "维文字母 A"),
    ("ە", "维文字母 E"),
    ("ب", "维文字母 B"),
    ("پ", "维文字母 P"),
    ("ت", "维文字母 T"),
    ("ج", "维文字母 J"),
    ("چ", "维文字母 Ch"),
    ("خ", "维文字母 X"),
    ("د", "维文字母 D"),
    ("ر", "维文字母 R"),
    ("ز", "维文字母 Z"),
    ("ژ", "维文字母 Zh"),
    ("س", "维文字母 S"),
    ("ش", "维文字母 Sh"),
    ("غ", "维文字母 Gh"),
    ("ف", "维文字母 F"),
    ("ق", "维文字母 Q"),
    ("ك", "维文字母 K"),
    ("گ", "维文字母 G"),
    ("ڭ", "维文字母 Ng"),
    ("ل", "维文字母 L"),
    ("م", "维文字母 M"),
    ("ن", "维文字母 N"),
    ("ھ", "维文字母 H"),
    ("و", "维文字母 O"),
    ("ۇ", "维文字母 U"),
    ("ۆ", "维文字母 Ö"),
    ("ۈ", "维文字母 Ü"),
    ("ۋ", "维文字母 W"),
    ("ې", "维文字母 É"),
    ("ى", "维文字母 I"),
    ("ي", "维文字母 Y"),
    ("،", "维文逗号"),
    ("؛", "维文分号"),
    ("؟", "维文问号"),
    ("-", "连字符"),
    ("«", "左双书名号"),
    ("»", "右双书名号"),
    ("ـ", "延长连接符"),
    ("٠", "阿拉伯数字 0"),
    ("١", "阿拉伯数字 1"),
    ("٢", "阿拉伯数字 2"),
    ("٣", "阿拉伯数字 3"),
    ("٤", "阿拉伯数字 4"),
    ("٥", "阿拉伯数字 5"),
    ("٦", "阿拉伯数字 6"),
    ("٧", "阿拉伯数字 7"),
    ("٨", "阿拉伯数字 8"),
    ("٩", "阿拉伯数字 9"),
]


def _build_mongolian_chars() -> list[tuple[str, str]]:
    """Traditional Mongolian punctuation, digits, basic letters, and extensions (U+1800..U+18AA)."""
    chars: list[tuple[str, str]] = []
    # Punctuation U+1800..U+180A
    for cp in range(0x1800, 0x180B):
        ch = chr(cp)
        chars.append((ch, unicodedata.name(ch, f"MONGOLIAN U+{cp:04X}")))
    # Digits U+1810..U+1819
    for cp in range(0x1810, 0x181A):
        ch = chr(cp)
        chars.append((ch, unicodedata.name(ch, f"MONGOLIAN DIGIT U+{cp:04X}")))
    # Basic letters U+1820..U+1842
    for cp in range(0x1820, 0x1843):
        ch = chr(cp)
        chars.append((ch, unicodedata.name(ch, f"MONGOLIAN LETTER U+{cp:04X}")))
    # Todo/Sibe/Manchu & Ali Gali extensions U+1843..U+1877, U+1880..U+18AA
    for cp in list(range(0x1843, 0x1878)) + list(range(0x1880, 0x18AB)):
        ch = chr(cp)
        name = unicodedata.name(ch, "")
        if name:
            chars.append((ch, name))
    return chars


def _build_tibetan_chars() -> list[tuple[str, str]]:
    """Tibetan consonants, vowels, punctuation, digits, and subjoined letters (U+0F00..U+0FBC)."""
    chars: list[tuple[str, str]] = []
    # Common Tibetan punctuation & symbols
    for cp in (0x0F04, 0x0F05, 0x0F08, 0x0F0B, 0x0F0C, 0x0F0D, 0x0F0E, 0x0F11, 0x0F14, 0x0F3C, 0x0F3D):
        ch = chr(cp)
        chars.append((ch, unicodedata.name(ch, f"TIBETAN U+{cp:04X}")))
    # Digits U+0F20..U+0F29
    for cp in range(0x0F20, 0x0F2A):
        ch = chr(cp)
        chars.append((ch, unicodedata.name(ch, f"TIBETAN DIGIT U+{cp:04X}")))
    # Consonants U+0F40..U+0F6C
    for cp in range(0x0F40, 0x0F6D):
        ch = chr(cp)
        name = unicodedata.name(ch, "")
        if name:
            chars.append((ch, name))
    # Vowels & marks U+0F71..U+0F84
    for cp in (0x0F71, 0x0F72, 0x0F74, 0x0F7A, 0x0F7B, 0x0F7C, 0x0F7D, 0x0F7E, 0x0F7F, 0x0F80, 0x0F84):
        ch = chr(cp)
        chars.append((ch, unicodedata.name(ch, f"TIBETAN VOWEL U+{cp:04X}")))
    # Subjoined letters U+0F90..U+0FBC
    for cp in range(0x0F90, 0x0FBD):
        ch = chr(cp)
        name = unicodedata.name(ch, "")
        if name:
            chars.append((ch, name))
    return chars


# Curated common Yi syllables + browseable full-range groups (U+A000..U+A48C)
_YI_GROUPS: list[tuple[str, list[int]]] = [
    (
        "常用音节 (印章/地名高频)",
        list(range(0xA000, 0xA050))
        + [
            0xA071, 0xA072, 0xA073, 0xA092, 0xA0B7, 0xA0DC, 0xA10A, 0xA11A,
            0xA140, 0xA150, 0xA16E, 0xA17B, 0xA190, 0xA1A2, 0xA1C0, 0xA1D6,
            0xA200, 0xA215, 0xA232, 0xA24E, 0xA268, 0xA284, 0xA2A0, 0xA2C2,
            0xA2E0, 0xA300, 0xA320, 0xA340, 0xA360, 0xA380, 0xA3A0, 0xA3C0,
            0xA3E0, 0xA400, 0xA420, 0xA440, 0xA460, 0xA470, 0xA480, 0xA48C,
        ],
    ),
    ("U+A000 – U+A07F (I / B / P)", list(range(0xA000, 0xA080))),
    ("U+A080 – U+A0FF (BB / NB / HM / M)", list(range(0xA080, 0xA100))),
    ("U+A100 – U+A17F (F / V / D / T)", list(range(0xA100, 0xA180))),
    ("U+A180 – U+A1FF (DD / ND / HN / N)", list(range(0xA180, 0xA200))),
    ("U+A200 – U+A27F (HL / L / G / K)", list(range(0xA200, 0xA280))),
    ("U+A280 – U+A2FF (GG / MG / HX / NG)", list(range(0xA280, 0xA300))),
    ("U+A300 – U+A37F (H / W / Z / C)", list(range(0xA300, 0xA380))),
    ("U+A380 – U+A3FF (ZZ / NZ / S / SS)", list(range(0xA380, 0xA400))),
    ("U+A400 – U+A48C (ZH / CH / RR / J / Q / Y)", list(range(0xA400, 0xA48D))),
]


def _format_key_display(ch: str) -> str:
    """Add dotted circle carrier for combining marks so the glyph renders visibly on keys."""
    if unicodedata.category(ch) in ("Mn", "Mc", "Me"):
        return f"\u25cc{ch}"
    return ch


def _build_key_button(
    ch: str,
    label_hint: str,
    key_font: QFont,
    on_click,
) -> QPushButton:
    cp = ord(ch)
    unicode_name = unicodedata.name(ch, label_hint or f"U+{cp:04X}")
    btn = QPushButton(_format_key_display(ch))
    btn.setFont(key_font)
    btn.setMinimumSize(44, 42)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setAccessibleName(f"{ch} {label_hint} ({unicode_name}, U+{cp:04X})")
    btn.setToolTip(
        f"<div style='font-size:11pt'><b>{ch}</b> &nbsp; <code>U+{cp:04X}</code></div>"
        f"<div style='margin-top:2px'>{label_hint}</div>"
        f"<div style='color:#94A3B8;font-size:8pt'>{unicode_name}</div>"
    )
    btn.setStyleSheet(
        """
        QPushButton {
            background-color: #FFFFFF;
            border: 1px solid #CBD5E1;
            border-radius: 6px;
            padding: 2px;
            color: #0F172A;
        }
        QPushButton:hover {
            background-color: #FEF2F2;
            border-color: #D92626;
            color: #B91C1C;
        }
        QPushButton:pressed {
            background-color: #FEE2E2;
        }
        """
    )
    btn.clicked.connect(lambda _checked=False, c=ch: on_click(c))
    return btn


class MinorityKeyboardDialog(QDialog):
    """Non-modal floating virtual keyboard for Uyghur, Mongolian, Tibetan, and Yi scripts."""

    characterClicked = Signal(str)
    backspaceClicked = Signal()
    spaceClicked = Signal()
    scriptFontRequested = Signal(str)

    def __init__(
        self,
        bundled_fonts: Optional[dict[str, str]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setModal(False)
        self.setWindowTitle("少数民族文字软键盘")
        self.setWindowFlag(Qt.WindowType.Tool, True)
        self.resize(620, 480)
        self.setMinimumSize(520, 400)
        self.setAccessibleName("少数民族文字软键盘对话框")

        self._bundled_fonts: dict[str, str] = self._resolve_fonts(bundled_fonts)
        self._yi_grid_container: Optional[QWidget] = None
        self._yi_grid_layout: Optional[QGridLayout] = None

        self._build_ui()
        self._on_tab_changed(0)

    @staticmethod
    def _resolve_fonts(bundled_fonts: Optional[dict[str, str]]) -> dict[str, str]:
        resolved: dict[str, str] = {
            meta.key: meta.default_font for meta in _SCRIPTS
        }
        source: dict[str, str] = {}
        if bundled_fonts is None:
            try:
                from core.assets import load_bundled_fonts

                source = load_bundled_fonts()
            except Exception:
                source = {}
        else:
            source = {k: str(v) for k, v in bundled_fonts.items() if v}

        for k, v in source.items():
            if v:
                resolved[k] = v

        # Prefer Unicode-capable Windows fonts over legacy ASCII/PUA TTFs for U+1800 / U+0F00 keys
        import os
        from pathlib import Path

        try:
            from PySide6.QtGui import QFontDatabase

            os_families = set(QFontDatabase.families())
        except Exception:
            os_families = set()

        win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        has_mongolian_baiti = (
            "Mongolian Baiti" in os_families or (win_fonts / "monbaiti.ttf").is_file()
        )
        has_microsoft_himalaya = (
            "Microsoft Himalaya" in os_families or (win_fonts / "himalaya.ttf").is_file()
        )

        legacy_mongolian = {"?????", "蒙文图章体", ""}
        if resolved.get("mongolian", "") in legacy_mongolian and has_mongolian_baiti:
            resolved["mongolian"] = "Mongolian Baiti"

        legacy_tibetan = {"Tibetan Modern A", "藏文字体", ""}
        if resolved.get("tibetan", "") in legacy_tibetan and has_microsoft_himalaya:
            resolved["tibetan"] = "Microsoft Himalaya"

        return resolved

    def _font_for_script(self, meta: _ScriptMeta, pt_size: Optional[int] = None) -> QFont:
        family = self._bundled_fonts.get(meta.key, meta.default_font)
        font = QFont(family, pt_size or meta.font_pt)
        return font

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # --- Top Preview & Quick-Insert Bar ---
        top_card = QFrame(self)
        top_card.setProperty("card", True)
        top_layout = QVBoxLayout(top_card)
        top_layout.setContentsMargins(10, 10, 10, 10)
        top_layout.setSpacing(8)

        preview_row = QHBoxLayout()
        preview_row.setSpacing(6)

        self._preview_edit = QLineEdit(self)
        self._preview_edit.setPlaceholderText("点击下方字符将立即输入当前文字，也可在此预览或整段插入…")
        self._preview_edit.setAccessibleName("民族文字预览输入框")
        self._preview_edit.setMinimumHeight(34)
        preview_row.addWidget(self._preview_edit, 1)

        self._btn_insert_all = QPushButton("插入整段", self)
        self._btn_insert_all.setProperty("variant", "primary")
        self._btn_insert_all.setAccessibleName("插入预览框中的全部文字到当前印章元素")
        self._btn_insert_all.setToolTip("将预览框内的整段文字插入当前选中的印章文字元素")
        self._btn_insert_all.clicked.connect(self._on_insert_preview_clicked)
        preview_row.addWidget(self._btn_insert_all)

        self._btn_clear_preview = QPushButton("清空", self)
        self._btn_clear_preview.setAccessibleName("清空预览框")
        self._btn_clear_preview.setToolTip("清空预览输入框内容")
        self._btn_clear_preview.clicked.connect(self._preview_edit.clear)
        preview_row.addWidget(self._btn_clear_preview)

        top_layout.addLayout(preview_row)

        action_row = QHBoxLayout()
        action_row.setSpacing(6)

        self._btn_switch_font = QPushButton("切换当前文字为对应民族字体", self)
        self._btn_switch_font.setProperty("variant", "soft")
        self._btn_switch_font.setAccessibleName("切换当前文字为对应民族字体")
        self._btn_switch_font.clicked.connect(self._on_switch_font_clicked)
        action_row.addWidget(self._btn_switch_font)

        action_row.addStretch(1)

        self._btn_space = QPushButton("空格", self)
        self._btn_space.setAccessibleName("输入空格")
        self._btn_space.setToolTip("插入一个空格字符")
        self._btn_space.clicked.connect(self._on_space_clicked)
        action_row.addWidget(self._btn_space)

        self._btn_backspace = QPushButton("退格 ⌫", self)
        self._btn_backspace.setAccessibleName("退格删除上一个字符")
        self._btn_backspace.setToolTip("删除当前文字元素的最后一个字符")
        self._btn_backspace.clicked.connect(self._on_backspace_clicked)
        action_row.addWidget(self._btn_backspace)

        top_layout.addLayout(action_row)
        root.addWidget(top_card)

        # --- Script Tabs ---
        self._tabs = QTabWidget(self)
        self._tabs.setAccessibleName("少数民族文字分类标签")

        self._tabs.addTab(
            self._build_static_script_tab(_SCRIPTS[0], _UYGHUR_CHARS),
            _SCRIPTS[0].title,
        )
        self._tabs.addTab(
            self._build_static_script_tab(_SCRIPTS[1], _build_mongolian_chars()),
            _SCRIPTS[1].title,
        )
        self._tabs.addTab(
            self._build_static_script_tab(_SCRIPTS[2], _build_tibetan_chars()),
            _SCRIPTS[2].title,
        )
        self._tabs.addTab(
            self._build_yi_script_tab(_SCRIPTS[3]),
            _SCRIPTS[3].title,
        )
        self._tabs.currentChanged.connect(self._on_tab_changed)
        root.addWidget(self._tabs, 1)

    def _build_script_hint_bar(self, meta: _ScriptMeta) -> QWidget:
        bar = QWidget(self)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(4, 4, 4, 2)
        layout.setSpacing(8)

        hint_lbl = QLabel(meta.hint, bar)
        hint_lbl.setProperty("role", "muted")
        hint_lbl.setWordWrap(True)
        layout.addWidget(hint_lbl, 1)

        family = self._bundled_fonts.get(meta.key, meta.default_font)
        font_badge = QLabel(f"字体：{meta.title} ({family})", bar)
        font_badge.setStyleSheet(
            "background:#F1F5F9;color:#334155;border:1px solid #E2E8F0;"
            "border-radius:4px;padding:2px 6px;font-size:8pt;"
        )
        font_badge.setToolTip(f"Qt 字体族名：{family}")
        layout.addWidget(font_badge)
        return bar

    def _build_static_script_tab(
        self, meta: _ScriptMeta, entries: list[tuple[str, str]]
    ) -> QWidget:
        page = QWidget(self)
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(8, 6, 8, 8)
        vbox.setSpacing(6)
        vbox.addWidget(self._build_script_hint_bar(meta))

        scroll = QScrollArea(page)
        scroll.setWidgetResizable(True)
        container = QWidget(scroll)
        grid = QGridLayout(container)
        grid.setContentsMargins(2, 2, 2, 2)
        grid.setSpacing(5)

        key_font = self._font_for_script(meta)
        for idx, (ch, desc) in enumerate(entries):
            btn = _build_key_button(ch, desc, key_font, self._on_char_clicked)
            row = idx // meta.columns
            col = idx % meta.columns
            grid.addWidget(btn, row, col)

        grid.setRowStretch((len(entries) // meta.columns) + 1, 1)
        scroll.setWidget(container)
        vbox.addWidget(scroll, 1)
        return page

    def _build_yi_script_tab(self, meta: _ScriptMeta) -> QWidget:
        page = QWidget(self)
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(8, 6, 8, 8)
        vbox.setSpacing(6)
        vbox.addWidget(self._build_script_hint_bar(meta))

        selector_row = QHBoxLayout()
        selector_row.setSpacing(6)
        group_lbl = QLabel("音节分组：", page)
        selector_row.addWidget(group_lbl)

        self._yi_group_combo = QComboBox(page)
        self._yi_group_combo.setAccessibleName("彝文音节分组选择")
        for group_name, _cps in _YI_GROUPS:
            self._yi_group_combo.addItem(group_name)
        self._yi_group_combo.currentIndexChanged.connect(self._populate_yi_grid)
        selector_row.addWidget(self._yi_group_combo, 1)
        vbox.addLayout(selector_row)

        scroll = QScrollArea(page)
        scroll.setWidgetResizable(True)
        self._yi_grid_container = QWidget(scroll)
        self._yi_grid_layout = QGridLayout(self._yi_grid_container)
        self._yi_grid_layout.setContentsMargins(2, 2, 2, 2)
        self._yi_grid_layout.setSpacing(5)
        scroll.setWidget(self._yi_grid_container)
        vbox.addWidget(scroll, 1)

        self._populate_yi_grid(0)
        return page

    def _populate_yi_grid(self, group_index: int) -> None:
        if self._yi_grid_layout is None:
            return
        while self._yi_grid_layout.count():
            item = self._yi_grid_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        idx_clamped = max(0, min(group_index, len(_YI_GROUPS) - 1))
        _name, codepoints = _YI_GROUPS[idx_clamped]
        meta = _SCRIPTS[3]
        key_font = self._font_for_script(meta)

        for idx, cp in enumerate(codepoints):
            ch = chr(cp)
            desc = unicodedata.name(ch, f"YI SYLLABLE U+{cp:04X}")
            btn = _build_key_button(ch, desc, key_font, self._on_char_clicked)
            self._yi_grid_layout.addWidget(btn, idx // meta.columns, idx % meta.columns)

    # ------------------------------------------------------------------
    # Slots & Public Helpers
    # ------------------------------------------------------------------

    def active_script_key(self) -> str:
        idx = max(0, min(self._tabs.currentIndex(), len(_SCRIPTS) - 1))
        return _SCRIPTS[idx].key

    def active_font_family(self) -> str:
        key = self.active_script_key()
        meta = _SCRIPTS[self._tabs.currentIndex()]
        return self._bundled_fonts.get(key, meta.default_font)

    def _on_tab_changed(self, index: int) -> None:
        if index < 0 or index >= len(_SCRIPTS):
            return
        meta = _SCRIPTS[index]
        self._preview_edit.setFont(self._font_for_script(meta, pt_size=14))
        self._preview_edit.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if meta.rtl else Qt.LayoutDirection.LeftToRight
        )
        family = self._bundled_fonts.get(meta.key, meta.default_font)
        self._btn_switch_font.setText(f"切换当前文字为{meta.title}字体")
        self._btn_switch_font.setToolTip(f"将当前选中印章文字的字体切换为：{meta.display_font_label} ({family})")

    def _on_char_clicked(self, ch: str) -> None:
        self._preview_edit.insert(ch)
        self.characterClicked.emit(ch)

    def _on_insert_preview_clicked(self) -> None:
        text = self._preview_edit.text()
        if text:
            self.characterClicked.emit(text)

    def _on_space_clicked(self) -> None:
        self._preview_edit.insert(" ")
        self.spaceClicked.emit()

    def _on_backspace_clicked(self) -> None:
        self._preview_edit.backspace()
        self.backspaceClicked.emit()

    def _on_switch_font_clicked(self) -> None:
        self.scriptFontRequested.emit(self.active_font_family())
