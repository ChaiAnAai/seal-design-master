"""Comprehensive pytest suite for legacy .yzf/.lyz binary parser and read-only assets scanner."""

from __future__ import annotations

import base64
from pathlib import Path
import sys

import pytest

# Ensure NetSeal-Next package root is importable
APP_ROOT = Path(__file__).resolve().parent.parent
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from core import (
    ArcTextElement,
    EmblemElement,
    HorizTextElement,
    LegacyFormatError,
    LineElement,
    PRESET_LIBRARY,
    SealDocument,
    SealShape,
    extract_legacy_thumbnail,
    extract_lyz_thumbnail,
    get_bundled_font_files,
    get_icons_dir,
    get_legacy_root,
    get_my_seals_dir,
    get_templates_dir,
    is_valid_legacy_file,
    load_legacy_document,
    parse_legacy_file,
    resolve_bundled_font_path,
    scan_icons,
    scan_legacy_templates,
)

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

EXPECTED_CORRUPT_LYZ = {
    "中英文圆印章.lyz",
    "代开发票专用章.lyz",
    "代开发票专用章2.lyz",
    "发票专用章(横).lyz",
    "测绘资质章.lyz",
    "竣工图章.lyz",
    "贸易促进委员会证据章.lyz",
    "香港印章.lyz",
}


def _all_lyz_files() -> list[Path]:
    tdir = get_templates_dir()
    found = {p.resolve(): p for p in list(tdir.rglob("*.lyz")) + list(tdir.rglob("*.Lyz"))}
    return sorted(found.values(), key=lambda p: str(p).lower())


def _all_yzf_files() -> list[Path]:
    return sorted(get_my_seals_dir().glob("*.yzf"), key=lambda p: p.name.lower())


_HAS_LEGACY_CORPUS = get_my_seals_dir().is_dir() and get_templates_dir().is_dir()
_HAS_LEGACY_ICONS = get_icons_dir().is_dir()
_HAS_LEGACY_FONTS = bool(get_bundled_font_files())

_SKIP_NO_LEGACY_CORPUS = pytest.mark.skipif(
    not _HAS_LEGACY_CORPUS,
    reason="External legacy My Seals / Templates corpus not present in standalone checkout",
)


@_SKIP_NO_LEGACY_CORPUS
class TestLegacyBinaryParserCorpus:
    """Validate 100% corpus decoding across all 168 .yzf and 37 .lyz files."""

    def test_all_168_yzf_parse_to_exact_eof_and_roundtrip_json(self) -> None:
        yzf_files = _all_yzf_files()
        assert len(yzf_files) == 168, f"Expected 168 .yzf files, found {len(yzf_files)}"

        for fp in yzf_files:
            valid, reason = is_valid_legacy_file(fp)
            assert valid, f"{fp.name} unexpectedly invalid: {reason}"

            res = parse_legacy_file(fp)
            assert res.source_format == "yzf"
            assert res.trailing_bytes == 0, f"{fp.name} left {res.trailing_bytes} unread bytes"
            assert len(res.documents) >= 1
            assert res.document.width_mm > 0 and res.document.height_mm > 0

            # Verify JSON round-trip fidelity
            reloaded = SealDocument.from_json(res.document.to_json())
            assert reloaded.to_dict() == res.document.to_dict()

    def test_all_29_valid_lyz_parse_and_8_corrupt_rejected(self) -> None:
        lyz_files = _all_lyz_files()
        assert len(lyz_files) == 37, f"Expected 37 .lyz files, found {len(lyz_files)}"

        valid_count = 0
        corrupt_names: set[str] = set()

        for fp in lyz_files:
            valid, reason = is_valid_legacy_file(fp)
            if not valid:
                corrupt_names.add(fp.name)
                assert extract_lyz_thumbnail(fp) is None
                with pytest.raises(LegacyFormatError):
                    parse_legacy_file(fp)
                with pytest.raises(LegacyFormatError):
                    load_legacy_document(fp)
                continue

            valid_count += 1
            thumb = extract_lyz_thumbnail(fp)
            assert thumb is not None and thumb.startswith(PNG_MAGIC)

            res = parse_legacy_file(fp)
            assert res.source_format == "lyz"
            assert res.trailing_bytes == 0, f"{fp.name} left {res.trailing_bytes} unread bytes"
            assert res.preview_png == thumb
            assert res.document.preview_png_b64 is not None
            assert base64.b64decode(res.document.preview_png_b64) == thumb
            assert len(res.document.elements) >= 1

            reloaded = SealDocument.from_json(res.document.to_json())
            assert reloaded.to_dict() == res.document.to_dict()

        assert valid_count == 29
        assert corrupt_names == EXPECTED_CORRUPT_LYZ


@_SKIP_NO_LEGACY_CORPUS
class TestLegacySemanticAccuracy:
    """Spot-check decoded shapes, texts, fonts, angles, emblems, and minority scripts."""

    def test_round_official_seal_with_code_yzf(self) -> None:
        fp = get_my_seals_dir() / "1园公章40+数字.yzf"
        doc = load_legacy_document(fp)
        assert doc.shape == SealShape.CIRCLE
        assert doc.width_mm == pytest.approx(42.0, abs=0.5)
        assert doc.color.upper() == "#FF0000"

        arcs = [e for e in doc.elements if isinstance(e, ArcTextElement)]
        stars = [e for e in doc.elements if isinstance(e, EmblemElement) and e.emblem_type == "star"]
        assert len(arcs) == 2
        assert len(stars) == 1
        assert stars[0].size_mm == pytest.approx(12.0, abs=0.1)

        top_arc = next(a for a in arcs if a.top_side)
        bot_arc = next(a for a in arcs if not a.top_side)
        assert top_arc.text == "专业印章设计系统软件公司"
        assert top_arc.sweep_angle_deg == pytest.approx(260.0, abs=0.1)
        assert bot_arc.text == "1234567890"
        assert bot_arc.sweep_angle_deg == pytest.approx(75.0, abs=0.1)

    def test_oval_invoice_seal_yzf(self) -> None:
        fp = get_my_seals_dir() / "4发专用章4030.yzf"
        doc = load_legacy_document(fp)
        assert doc.shape == SealShape.OVAL
        assert doc.width_mm == pytest.approx(42.0, abs=0.5)
        assert doc.height_mm == pytest.approx(30.5, abs=0.5)

        texts = [e.text for e in doc.elements if isinstance(e, (ArcTextElement, HorizTextElement))]
        assert "专业印章设计系统软件公司" in texts
        assert "91371503MA3A97630C" in texts
        assert "发票专用章" in texts

    def test_square_vertical_finance_seal_yzf(self) -> None:
        fp = get_my_seals_dir() / "3方形财务章竖排.yzf"
        doc = load_legacy_document(fp)
        assert doc.shape == SealShape.SQUARE
        assert doc.width_mm == pytest.approx(25.0, abs=0.5)
        vtexts = [e for e in doc.elements if isinstance(e, HorizTextElement)]
        assert len(vtexts) == 3
        assert all(t.vertical for t in vtexts)
        assert {"有限公司", "广东某电子商务", "财务专用章"} == {t.text for t in vtexts}

    def test_uyghur_bilingual_seal_auto_rtl_and_font(self) -> None:
        fp = get_my_seals_dir() / "维文双语+横排+数字.yzf"
        doc = load_legacy_document(fp)
        uyghur_elems = [
            e
            for e in doc.elements
            if isinstance(e, (ArcTextElement, HorizTextElement)) and "شىنجاڭ" in e.text or (isinstance(e, HorizTextElement) and e.rtl)
        ]
        assert len(uyghur_elems) >= 2
        assert any(e.font_family == "Microsoft Uighur" for e in uyghur_elems)

    def test_embedded_image_item_yzf(self) -> None:
        fp = get_my_seals_dir() / "6一级注册结构工程师带图标.yzf"
        doc = load_legacy_document(fp)
        imgs = [e for e in doc.elements if isinstance(e, EmblemElement) and e.emblem_type == "custom_image"]
        assert len(imgs) >= 1
        img_path = Path(imgs[0].icon_path)
        assert img_path.is_file()
        assert img_path.read_bytes().startswith(PNG_MAGIC)
        # Ensure cached image is NOT inside legacy workspace
        assert get_legacy_root() not in img_path.parents

    def test_lyz_system_and_regular_templates(self) -> None:
        fp = get_templates_dir() / "B常规模板" / "A带编码公章.lyz"
        res = parse_legacy_file(fp)
        assert res.document.shape == SealShape.CIRCLE
        assert res.preview_png is not None
        assert res.thumbnail_png == res.preview_png
        assert res.format_type == "lyz"
        assert res.editable_level == "full"
        assert extract_legacy_thumbnail(fp) == res.preview_png
        arcs = [e for e in res.document.elements if isinstance(e, ArcTextElement)]
        assert len(arcs) == 2
        assert any("1234567890" in a.text for a in arcs)

    def test_multi_seal_yzf_documents(self) -> None:
        fp = get_my_seals_dir() / "example.yzf"
        res = parse_legacy_file(fp)
        assert len(res.documents) == 45
        assert res.trailing_bytes == 0
        # Every document in a multi-seal .yzf must have a distinct non-empty friendly name
        names = [d.name for d in res.documents]
        assert all(bool(n.strip()) for n in names)
        assert len(set(names)) == len(names)

    def test_triangle_seal_and_date_wheel_box(self) -> None:
        fp = get_templates_dir() / "A系统模板" / "三角转轮(54mm).lyz"
        res = parse_legacy_file(fp)
        expected_shape = getattr(SealShape, "TRIANGLE", SealShape.RECTANGLE)
        assert res.document.shape == expected_shape
        assert res.document.width_mm == pytest.approx(54.0, abs=0.5)
        lines = [e for e in res.document.elements if isinstance(e, LineElement)]
        # CCenterRoundWire wire_type=0 must emit a 4-segment centered rectangle box
        assert len(lines) == 4
        xs = [l.x1_mm for l in lines] + [l.x2_mm for l in lines]
        ys = [l.y1_mm for l in lines] + [l.y2_mm for l in lines]
        assert (max(xs) - min(xs)) == pytest.approx(24.0, abs=2.0)
        assert (max(ys) - min(ys)) == pytest.approx(10.5, abs=0.5)

        fp_round = get_templates_dir() / "A系统模板" / "圆转轮章(42mm_A).lyz"
        doc_round = load_legacy_document(fp_round)
        round_lines = [e for e in doc_round.elements if isinstance(e, LineElement)]
        assert len(round_lines) == 4

    def test_square_name_seals_proportions(self) -> None:
        # 三字名章(20mm_A): 2 vertical columns — right="姓名" (~8.4mm), left="印" full-height (>=14mm)
        fp_a = get_templates_dir() / "A系统模板" / "三字名章(20mm_A).Lyz"
        doc_a = load_legacy_document(fp_a)
        assert doc_a.shape == SealShape.SQUARE
        txts = [e for e in doc_a.elements if isinstance(e, HorizTextElement)]
        assert len(txts) == 2
        col_name = next(t for t in txts if t.text == "姓名")
        col_yin = next(t for t in txts if t.text == "印")
        assert col_name.vertical and col_yin.vertical
        assert col_name.x_mm > 0 and col_yin.x_mm < 0
        assert col_name.font_size_mm >= 7.5
        assert col_yin.font_size_mm >= 14.0

        # 5两字名章.yzf: tall full-height characters filling 20mm square frame
        fp_2 = get_my_seals_dir() / "5两字名章.yzf"
        doc_2 = load_legacy_document(fp_2)
        txts_2 = [e for e in doc_2.elements if isinstance(e, HorizTextElement)]
        assert len(txts_2) == 1
        assert txts_2[0].text == "姓名"
        assert txts_2[0].font_size_mm >= 14.0

    def test_broken_line_and_spline_text_decoded(self) -> None:
        fp = get_templates_dir() / "A系统模板" / "方财务章(28mm).lyz"
        res = parse_legacy_file(fp)
        assert res.trailing_bytes == 0
        txts = [e for e in res.document.elements if isinstance(e, HorizTextElement)]
        assert len(txts) == 3
        assert {t.text for t in txts} == {"财务专用章", "大鹏软件公司", "电脑辅助设计"}
        assert all(t.vertical for t in txts)
        assert res.editable_level == "full"
        assert any("路径文字" in w for w in res.warnings)

    def test_center_round_wire_maps_to_lines(self) -> None:
        fp = get_templates_dir() / "B常规模板" / "日本章.lyz"
        doc = load_legacy_document(fp)
        lines = [e for e in doc.elements if isinstance(e, LineElement)]
        assert len(lines) >= 2


class TestAssetsAndModelsIntegration:
    """Verify assets.py scanning, deduplication, font resolution, and presets."""

    @pytest.mark.skipif(
        not _HAS_LEGACY_ICONS,
        reason="External legacy SealIcon library not present in standalone checkout",
    )
    def test_icons_scan_and_chinese_search(self) -> None:
        res = scan_icons()
        assert len(res.icons) == 147
        assert len(res.categories) == 9
        assert all(not c[0].isascii() for c in res.categories)  # A-I prefixes stripped
        assert len(res.skipped_duplicates) >= 1
        hits = res.search("五星")
        assert len(hits) > 0

    @_SKIP_NO_LEGACY_CORPUS
    def test_legacy_templates_scan_filters_broken_and_deduplicates(self) -> None:
        res = scan_legacy_templates()
        assert len(res.system_templates) == 29
        assert res.skipped_broken_count == 8
        assert res.skipped_duplicate_count >= 1
        # Every scanned asset must pass is_valid_legacy_file
        for asset in res.templates:
            valid, reason = is_valid_legacy_file(asset.file_path)
            assert valid, f"Scanner included invalid file {asset.file_path}: {reason}"
        # Typo cleanup in display_name only
        fixed = [a for a in res.my_seals if "园" in a.raw_name]
        assert len(fixed) > 0
        assert all("圆" in a.display_name and "园" not in a.display_name for a in fixed)
        assert all(a.file_path.exists() for a in fixed)

    @pytest.mark.skipif(
        not _HAS_LEGACY_FONTS,
        reason="External legacy Fonts directory not present in standalone checkout",
    )
    def test_bundled_fonts_resolve(self) -> None:
        fonts = get_bundled_font_files()
        assert set(fonts.keys()) == {"uyghur", "tibetan", "yi", "mongolian"}
        for p in fonts.values():
            assert p.is_file()
        assert resolve_bundled_font_path("Microsoft Uighur") is not None
        assert resolve_bundled_font_path("蒙文图章体") is not None
        assert resolve_bundled_font_path("Tibetan Modern A") is not None
        assert resolve_bundled_font_path("SIL Yi") is not None

    def test_preset_library_roundtrip(self) -> None:
        assert len(PRESET_LIBRARY) >= 12
        for preset in PRESET_LIBRARY:
            doc = preset.create_document()
            assert SealDocument.from_json(doc.to_json()).to_dict() == doc.to_dict()
