"""Unit & integration tests for NetSeal-Next rendering, ink aging, PNG pHYs DPI, SVG, and clipboard export."""

from __future__ import annotations

import base64
from io import BytesIO
import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PIL import Image
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.assets import get_script_display_labels, load_bundled_fonts
from core.exporter import copy_seal_to_clipboard, export_png, export_svg
from core.models import (
    AgingConfig,
    ArcTextElement,
    EmblemElement,
    HorizTextElement,
    PRESET_LIBRARY,
    SealDocument,
    SealShape,
    create_default_document,
    get_preset,
)
from core.renderer import (
    apply_ink_aging,
    export_svg_string,
    render_seal_on_painter,
    render_seal_pil,
    render_seal_qimage,
)
from core.settings import AppSettings


@pytest.fixture(scope="session", autouse=True)
def qt_app():
    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication([])
    return app


def test_render_all_13_presets():
    assert len(PRESET_LIBRARY) >= 12
    for preset in PRESET_LIBRARY:
        doc = preset.create_document()
        pil_img = render_seal_pil(doc, dpi=200, margin_mm=2.0, apply_aging=False)
        assert pil_img.mode == "RGBA"
        assert pil_img.info.get("dpi") == (200, 200)

        arr = np.asarray(pil_img)
        # Corners must stay completely transparent
        assert arr[0, 0, 3] == 0, f"Preset {preset.id} top-left corner not transparent"
        assert arr[-1, -1, 3] == 0, f"Preset {preset.id} bottom-right corner not transparent"
        # Must actually draw visible ink pixels
        ink_pixels = int(np.count_nonzero(arr[:, :, 3] > 32))
        assert ink_pixels > 500, f"Preset {preset.id} rendered too few ink pixels ({ink_pixels})"

        # Verify QPainter hit boxes returned for every visible element
        qimg = QImage(400, 400, QImage.Format.Format_RGBA8888)
        qimg.fill(Qt.GlobalColor.transparent)
        painter = QPainter(qimg)
        try:
            boxes = render_seal_on_painter(
                painter, doc, px_per_mm=6.0, center_x=200.0, center_y=200.0, show_guides=True
            )
        finally:
            painter.end()
        visible_ids = {e.id for e in doc.elements if e.visible}
        assert visible_ids.issubset(set(boxes.keys())), f"Missing hit boxes for {preset.id}"
        for elem_id, rect in boxes.items():
            assert rect.width() > 0 and rect.height() > 0, f"Empty rect for {preset.id}/{elem_id}"


def test_render_all_shapes_and_inner_border():
    for shape in SealShape:
        doc = SealDocument(
            name=f"shape_{shape.value}",
            shape=shape,
            width_mm=40.0,
            height_mm=30.0 if shape in (SealShape.OVAL, SealShape.RECTANGLE, SealShape.STRIP) else 40.0,
            border_width_mm=1.2,
            inner_border=True,
            inner_border_width_mm=0.5,
            inner_border_offset_mm=1.2,
            corner_radius_mm=1.5,
            elements=[HorizTextElement(id="t1", text="测试印章", font_size_mm=4.0)],
        )
        qimg = render_seal_qimage(doc, dpi=150, margin_mm=2.0, apply_aging=False)
        assert not qimg.isNull()
        assert qimg.width() > 100 and qimg.height() > 100


def test_icon_white_bg_removal_and_color_tinting(tmp_path: Path):
    # Generate a self-contained white-background red icon PNG so test passes in standalone checkouts
    sample_icon = tmp_path / "sample_white_bg_icon.png"
    icon_img = Image.new("RGB", (128, 128), (255, 255, 255))
    # Paint a solid dark-red square emblem in the center (white background around it must become transparent)
    px = icon_img.load()
    for y in range(28, 100):
        for x in range(28, 100):
            px[x, y] = (200, 20, 20)
    icon_img.save(sample_icon, format="PNG")

    doc = SealDocument(
        name="icon_test",
        shape=SealShape.CIRCLE,
        width_mm=42.0,
        height_mm=42.0,
        color="#1E40AF",  # Blue seal to verify tinting
        elements=[
            EmblemElement(
                id="emblem_icon",
                emblem_type="icon",
                icon_path=str(sample_icon),
                size_mm=16.0,
                tint_with_seal_color=True,
            )
        ],
    )
    img = render_seal_pil(doc, dpi=200, margin_mm=2.0, apply_aging=False)
    arr = np.asarray(img)
    h, w, _ = arr.shape
    # Sample center region around the icon: should NOT contain opaque white pixels!
    crop = arr[h // 3 : 2 * h // 3, w // 3 : 2 * w // 3]
    opaque_white = (crop[:, :, 0] > 240) & (crop[:, :, 1] > 240) & (crop[:, :, 2] > 240) & (crop[:, :, 3] > 200)
    assert int(np.count_nonzero(opaque_white)) == 0, "Legacy white background leaked through!"

    # Visible icon ink pixels should be blue-tinted (B > R)
    ink = crop[crop[:, :, 3] > 180]
    assert len(ink) > 100
    assert float(ink[:, 2].mean()) > float(ink[:, 0].mean()) + 80.0


def test_fallback_preview_png_b64():
    sample = Image.new("RGBA", (64, 64), (217, 38, 38, 255))
    buf = BytesIO()
    sample.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    doc = SealDocument(name="preview_only", width_mm=30.0, height_mm=30.0, elements=[], preview_png_b64=b64)
    img = render_seal_pil(doc, dpi=150, margin_mm=2.0, apply_aging=False)
    arr = np.asarray(img)
    assert int(np.count_nonzero(arr[:, :, 3] > 200)) > 500


def test_ink_aging_effect_and_determinism():
    doc = create_default_document()
    base = render_seal_pil(doc, dpi=250, margin_mm=2.0, apply_aging=False)

    # Disabled aging must not alter pixels
    unchanged = apply_ink_aging(base, AgingConfig(enabled=False))
    assert np.array_equal(np.asarray(base), np.asarray(unchanged))

    # One-click enabled=True with default intensity=38 produces visible alpha distress
    cfg_a = AgingConfig(enabled=True, seed=42)
    aged_1 = apply_ink_aging(base, cfg_a)
    aged_2 = apply_ink_aging(base, cfg_a)
    aged_other_seed = apply_ink_aging(base, AgingConfig(enabled=True, seed=999))

    a_base = np.asarray(base, dtype=np.int16)[:, :, 3]
    a_aged1 = np.asarray(aged_1, dtype=np.int16)[:, :, 3]
    a_aged2 = np.asarray(aged_2, dtype=np.int16)[:, :, 3]
    a_other = np.asarray(aged_other_seed, dtype=np.int16)[:, :, 3]

    # Deterministic for same seed
    assert np.array_equal(a_aged1, a_aged2)
    # Different for different seed
    assert not np.array_equal(a_aged1, a_other)
    # Meaningful alpha modulation inside inked areas
    ink_mask = a_base > 200
    mean_alpha_diff = float(np.abs(a_base[ink_mask] - a_aged1[ink_mask]).mean())
    assert mean_alpha_diff > 5.0, f"Aging effect too weak: mean alpha diff={mean_alpha_diff:.2f}"
    # Outer corner stays transparent
    assert a_aged1[0, 0] == 0


def test_export_png_phys_dpi_and_mm_precision(tmp_path: Path):
    doc = create_default_document()  # 42x42mm
    out_png = tmp_path / "seal_600.png"
    meta = export_png(doc, out_png, dpi=600, transparent=True, margin_mm=2.0)

    assert out_png.is_file()
    assert meta["dpi"] == 600
    assert meta["width_mm"] == pytest.approx(46.0, abs=0.01)
    assert meta["height_mm"] == pytest.approx(46.0, abs=0.01)

    with Image.open(out_png) as reloaded:
        assert reloaded.mode == "RGBA"
        dpi_x, dpi_y = reloaded.info["dpi"]
        assert dpi_x == pytest.approx(600.0, abs=1.0)
        assert dpi_y == pytest.approx(600.0, abs=1.0)
        # Verify physical mm size from pixel count & pHYs DPI
        phys_w_mm = reloaded.width / dpi_x * 25.4
        phys_h_mm = reloaded.height / dpi_y * 25.4
        assert phys_w_mm == pytest.approx(46.0, abs=0.1)
        assert phys_h_mm == pytest.approx(46.0, abs=0.1)
        assert reloaded.getpixel((0, 0))[3] == 0

    # Non-transparent export
    out_opaque = tmp_path / "seal_white.png"
    export_png(doc, out_opaque, dpi=300, transparent=False, margin_mm=2.0)
    with Image.open(out_opaque) as opaque:
        assert opaque.mode == "RGB"
        assert opaque.getpixel((0, 0)) == (255, 255, 255)


def test_export_svg_all_presets(tmp_path: Path):
    for preset in PRESET_LIBRARY:
        doc = preset.create_document()
        svg_str = export_svg_string(doc, margin_mm=2.0)
        root = ET.fromstring(svg_str)
        assert root.tag.endswith("svg")
        expected_w = f"{doc.width_mm + 4.0:.3f}mm"
        expected_h = f"{doc.height_mm + 4.0:.3f}mm"
        assert root.attrib["width"] == expected_w
        assert root.attrib["height"] == expected_h

    out_svg = tmp_path / "official.svg"
    meta = export_svg(create_default_document(), out_svg, margin_mm=2.0)
    assert out_svg.is_file()
    assert meta["width_mm"] == pytest.approx(46.0, abs=0.01)


def test_bilingual_uyghur_top_and_bottom_arcs_do_not_collide():
    """Regression test: Uyghur RTL top arc must stay inside its sweep and never collide with bottom Chinese arc."""
    for preset_id, top_id, bot_id in [
        ("bilingual_uyghur_cn_42", "arc_uyghur", "arc_cn"),
        ("bilingual_tibetan_cn_42", "arc_tibetan", "arc_cn"),
        ("bilingual_cn_en_42", "arc_cn", "arc_en"),
    ]:
        preset = get_preset(preset_id)
        assert preset is not None
        doc = preset.create_document()

        # 1. Verify QPainter bounding boxes do not intersect
        qimg = QImage(500, 500, QImage.Format.Format_RGBA8888)
        qimg.fill(Qt.GlobalColor.transparent)
        painter = QPainter(qimg)
        try:
            boxes = render_seal_on_painter(
                painter, doc, px_per_mm=8.0, center_x=250.0, center_y=250.0
            )
        finally:
            painter.end()

        top_box = boxes[top_id]
        bot_box = boxes[bot_id]
        assert not top_box.intersects(bot_box), (
            f"{preset_id}: top arc {top_box} collides with bottom arc {bot_box}"
        )
        assert top_box.bottom() < bot_box.top(), (
            f"{preset_id}: expected vertical separation, got top.bottom={top_box.bottom():.1f} vs bot.top={bot_box.top():.1f}"
        )

        # 2. Verify zero pixel overlap when rendered onto separate layers
        doc_top = doc.clone()
        doc_top.border_width_mm = 0.0
        doc_top.inner_border = False
        doc_top.elements = [e for e in doc_top.elements if e.id == top_id]

        doc_bot = doc.clone()
        doc_bot.border_width_mm = 0.0
        doc_bot.inner_border = False
        doc_bot.elements = [e for e in doc_bot.elements if e.id == bot_id]

        a_top = np.asarray(render_seal_pil(doc_top, dpi=300, apply_aging=False))[:, :, 3]
        a_bot = np.asarray(render_seal_pil(doc_bot, dpi=300, apply_aging=False))[:, :, 3]
        overlap_px = int(np.count_nonzero((a_top > 16) & (a_bot > 16)))
        assert overlap_px == 0, f"{preset_id}: found {overlap_px} overlapping ink pixels between top and bottom arcs"


def test_triangle_shape_render_and_svg():
    doc = SealDocument(
        name="三角转轮章",
        shape=SealShape.TRIANGLE,
        width_mm=54.0,
        height_mm=46.8,
        border_width_mm=1.2,
        inner_border=True,
        inner_border_width_mm=0.45,
        inner_border_offset_mm=1.2,
        elements=[HorizTextElement(id="t1", text="现金收讫", font_size_mm=4.2, y_mm=-8.0)],
    )
    # JSON round-trip preserves triangle shape
    rt = SealDocument.from_json(doc.to_json())
    assert rt.shape == SealShape.TRIANGLE

    # Raster render: top horizontal edge has ink, bottom corners outside ▽ stay transparent
    img = render_seal_pil(doc, dpi=200, margin_mm=2.0, apply_aging=False)
    arr = np.asarray(img)
    h, w, _ = arr.shape
    assert arr[0, 0, 3] == 0
    assert arr[-1, 0, 3] == 0
    assert arr[-1, -1, 3] == 0
    # Lower-left and lower-right interior corners (outside inverted triangle) must be empty
    assert arr[int(h * 0.85), int(w * 0.12), 3] == 0
    assert arr[int(h * 0.85), int(w * 0.88), 3] == 0
    # Must draw substantial red border + text ink
    assert int(np.count_nonzero(arr[:, :, 3] > 64)) > 1500

    # SVG export contains two <polygon> elements (outer + concentric inner triangle)
    svg_str = export_svg_string(doc, margin_mm=2.0)
    root = ET.fromstring(svg_str)
    polygons = [el for el in root.iter() if el.tag.endswith("polygon")]
    assert len(polygons) == 2
    for poly in polygons:
        pts = poly.attrib["points"].split()
        assert len(pts) == 3
        coords = [tuple(float(v) for v in p.split(",")) for p in pts]
        # Top edge horizontal (y0 == y1), bottom apex below (y2 > y0)
        assert coords[0][1] == pytest.approx(coords[1][1], abs=0.05)
        assert coords[2][1] > coords[0][1] + 10.0


def test_mongolian_and_tibetan_unicode_fonts():
    from PySide6.QtGui import QFontDatabase

    fonts = load_bundled_fonts(QFontDatabase)
    if "uyghur" in fonts:
        assert fonts["uyghur"] == "Microsoft Uighur"
    if "yi" in fonts:
        assert fonts["yi"] == "SIL Yi"
    if sys.platform == "win32":
        # On Windows with system fonts present, Mongolian & Tibetan prefer Unicode-capable OS fonts
        assert fonts["mongolian"] == "Mongolian Baiti"
        assert fonts["tibetan"] == "Microsoft Himalaya"

    labels = get_script_display_labels(fonts)
    for script, lbl in labels.items():
        assert "?" not in lbl, f"Unexpected placeholder in label for {script}: {lbl}"

    mon_doc = get_preset("bilingual_mongolian_cn_42").create_document()
    tib_doc = get_preset("bilingual_tibetan_cn_42").create_document()
    assert any(getattr(e, "font_family", "") == "Mongolian Baiti" for e in mon_doc.elements)
    assert any(getattr(e, "font_family", "") == "Microsoft Himalaya" for e in tib_doc.elements)

    # Render both presets cleanly
    for doc in (mon_doc, tib_doc):
        img = render_seal_pil(doc, dpi=200, apply_aging=False)
        arr = np.asarray(img)
        assert int(np.count_nonzero(arr[:, :, 3] > 64)) > 1000


def test_app_settings_persistence_and_reset(tmp_path: Path):
    ini_path = tmp_path / "settings.ini"
    qs1 = QSettings(str(ini_path), QSettings.Format.IniFormat)
    s1 = AppSettings(qs1)

    # Defaults
    assert s1.onboarding_completed is False
    assert s1.show_welcome_on_startup is True
    assert s1.default_export_dpi == 600
    assert s1.default_transparent_png is True
    assert s1.recent_files == []

    # Mutate & persist
    s1.onboarding_completed = True
    s1.show_welcome_on_startup = False
    s1.default_export_dpi = 1200
    s1.default_transparent_png = False
    for idx in range(10):
        s1.add_recent_file(f"C:/seals/seal_{idx}.json")
    s1.add_recent_file("C:/seals/seal_5.json")  # promote existing to top

    # Reload from fresh QSettings instance
    qs2 = QSettings(str(ini_path), QSettings.Format.IniFormat)
    s2 = AppSettings(qs2)
    assert s2.onboarding_completed is True
    assert s2.show_welcome_on_startup is False
    assert s2.default_export_dpi == 1200
    assert s2.default_transparent_png is False
    assert len(s2.recent_files) == 8
    assert s2.recent_files[0] == "C:/seals/seal_5.json"

    # Reset onboarding & clear recent files
    s2.reset_onboarding()
    s2.clear_recent_files()
    assert s2.onboarding_completed is False
    assert s2.recent_files == []


def test_anti_counterfeit_border_notches_and_presets():
    # Backwards-compatible AgingConfig.from_dict with legacy JSON missing anti_counterfeit keys
    legacy_cfg = AgingConfig.from_dict({"enabled": False, "intensity": 38.0, "seed": 42})
    assert legacy_cfg.anti_counterfeit is False
    assert legacy_cfg.anti_counterfeit_count == 10
    assert legacy_cfg.anti_counterfeit_width_mm == pytest.approx(0.45)

    # Verify new showcase presets #14 & #15 exist
    assert len(PRESET_LIBRARY) >= 15
    ac_preset = get_preset("anti_counterfeit_round_42")
    aged_preset = get_preset("aged_official_round_42")
    assert ac_preset is not None and ac_preset.document.aging.anti_counterfeit is True
    assert ac_preset.document.aging.anti_counterfeit_count == 12
    assert aged_preset is not None and aged_preset.document.aging.enabled is True

    # Anti-counterfeit works independently of aging.enabled=False
    clean_doc = ac_preset.create_document()
    clean_doc.aging.anti_counterfeit = False
    ac_doc = ac_preset.create_document()
    assert ac_doc.aging.enabled is False and ac_doc.aging.anti_counterfeit is True

    a_clean = np.asarray(render_seal_pil(clean_doc, dpi=300, apply_aging=True))[:, :, 3]
    a_notched = np.asarray(render_seal_pil(ac_doc, dpi=300, apply_aging=True))[:, :, 3]

    # Notches must cleanly remove border ink pixels without adding stray pixels
    cut_pixels = int(np.count_nonzero((a_clean > 180) & (a_notched < 32)))
    assert cut_pixels > 120, f"Expected crisp transparent border notches, only {cut_pixels} px cut"
    assert a_notched[0, 0] == 0

    # SVG export embeds <mask id="anti-counterfeit-mask"> with 12 black notch rects + 1 white bg rect
    svg_str = export_svg_string(ac_doc, margin_mm=2.0)
    root = ET.fromstring(svg_str)
    masks = [el for el in root.iter() if el.tag.endswith("mask") and el.attrib.get("id") == "anti-counterfeit-mask"]
    assert len(masks) == 1
    black_rects = [r for r in masks[0] if r.tag.endswith("rect") and r.attrib.get("fill") == "black"]
    assert len(black_rects) == 12


def test_copy_seal_to_clipboard():
    doc = create_default_document()
    res = copy_seal_to_clipboard(doc, dpi=300, transparent=True, margin_mm=2.0)
    assert res["dpi"] == 300
    assert res["width_mm"] == pytest.approx(46.0, abs=0.01)
    if res["ok"]:
        if sys.platform == "win32":
            assert "PNG" in res["formats"]
            import time
            import win32clipboard

            opened = False
            for _ in range(5):
                try:
                    win32clipboard.OpenClipboard()
                    opened = True
                    break
                except Exception:
                    time.sleep(0.05)
            assert opened, "Could not open Windows clipboard for verification"
            try:
                cf_png = win32clipboard.RegisterClipboardFormat("PNG")
                data = win32clipboard.GetClipboardData(cf_png)
                assert isinstance(data, bytes) and data.startswith(b"\x89PNG\r\n\x1a\n")
            finally:
                win32clipboard.CloseClipboard()
        else:
            assert "image/png" in res["formats"]
