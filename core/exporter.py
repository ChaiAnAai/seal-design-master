"""High-DPI PNG/SVG export, cross-platform transparent PNG clipboard, and Word/WPS 1-click insertion."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import struct
import sys
import tempfile
import time
from typing import Any

from PIL import Image

from .models import SealDocument
from .renderer import export_svg_string, render_seal_pil


def _prepare_export_image(
    doc: SealDocument,
    dpi: int | None = None,
    transparent: bool = True,
    margin_mm: float = 2.0,
) -> tuple[Image.Image, int, float, float]:
    use_dpi = int(dpi or doc.dpi or 600)
    rgba = render_seal_pil(doc, dpi=use_dpi, margin_mm=margin_mm, apply_aging=True)
    if transparent:
        out_img = rgba
    else:
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        bg.alpha_composite(rgba)
        out_img = bg.convert("RGB")
    out_img.info["dpi"] = (use_dpi, use_dpi)
    total_w_mm = doc.width_mm + 2.0 * margin_mm
    total_h_mm = doc.height_mm + 2.0 * margin_mm
    return out_img, use_dpi, total_w_mm, total_h_mm


def export_png(
    doc: SealDocument,
    output_path: Path | str,
    dpi: int | None = None,
    transparent: bool = True,
    margin_mm: float = 2.0,
) -> dict[str, Any]:
    """Export seal to PNG with exact physical DPI (`pHYs` chunk)."""
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img, use_dpi, total_w_mm, total_h_mm = _prepare_export_image(
        doc, dpi=dpi, transparent=transparent, margin_mm=margin_mm
    )
    img.save(out_path, format="PNG", dpi=(use_dpi, use_dpi))
    return {
        "path": str(out_path),
        "width_px": img.width,
        "height_px": img.height,
        "width_mm": round(total_w_mm, 3),
        "height_mm": round(total_h_mm, 3),
        "dpi": use_dpi,
    }


def export_svg(
    doc: SealDocument,
    output_path: Path | str,
    margin_mm: float = 2.0,
) -> dict[str, Any]:
    """Export seal to standalone physical-mm SVG file."""
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    svg_text = export_svg_string(doc, margin_mm=margin_mm)
    out_path.write_text(svg_text, encoding="utf-8")
    return {
        "path": str(out_path),
        "width_mm": round(doc.width_mm + 2.0 * margin_mm, 3),
        "height_mm": round(doc.height_mm + 2.0 * margin_mm, 3),
    }


def _build_dib_bytes(img: Image.Image) -> bytes:
    """Build standard CF_DIB (opaque white background) bytes for legacy clipboard consumers."""
    if img.mode == "RGBA":
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        bg.alpha_composite(img)
        rgb = bg.convert("RGB")
    else:
        rgb = img.convert("RGB")
    buf = BytesIO()
    rgb.save(buf, format="BMP")
    # Strip 14-byte BITMAPFILEHEADER -> CF_DIB starts at BITMAPINFOHEADER
    return buf.getvalue()[14:]


def _build_dibv5_bytes(img: Image.Image, dpi: int) -> bytes:
    """Build 32-bit BGRA CF_DIBV5 bytes preserving transparency and physical ppm resolution."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    ppm = int(round(dpi / 0.0254))
    # Bottom-up BGRA scanlines
    r, g, b, a = rgba.split()
    bgra = Image.merge("RGBA", (b, g, r, a)).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    pixels = bgra.tobytes()

    # BITMAPV5HEADER (124 bytes)
    # biSize=124, biWidth=w, biHeight=h (positive=bottom-up), biPlanes=1, biBitCount=32,
    # biCompression=3 (BI_BITFIELDS), biSizeImage=len(pixels), biXPelsPerMeter=ppm, biYPelsPerMeter=ppm
    header = struct.pack(
        "<IiiHHIIiiII",
        124,
        w,
        h,
        1,
        32,
        3,  # BI_BITFIELDS
        len(pixels),
        ppm,
        ppm,
        0,
        0,
    )
    # Masks: R=0x00FF0000, G=0x0000FF00, B=0x000000FF, A=0xFF000000, CSType=LCS_sRGB (0x73524742)
    masks_and_cs = struct.pack(
        "<IIIII",
        0x00FF0000,
        0x0000FF00,
        0x000000FF,
        0xFF000000,
        0x73524742,
    )
    # CIEXYZTRIPLE (36 bytes) + GammaRGB (12 bytes) + Intent(4) + ProfileData(4) + ProfileSize(4) + Reserved(4) = 64 bytes
    tail = b"\x00" * 64
    return header + masks_and_cs + tail + pixels


def _copy_png_via_qt_clipboard(
    png_bytes: bytes,
    img: Image.Image,
    info: dict[str, Any],
) -> dict[str, Any]:
    """Cross-platform clipboard copy via Qt QMimeData (macOS / Linux / non-pywin32 fallback).

    Writes raw ``image/png`` bytes (preserving alpha channel + ``pHYs`` physical DPI)
    alongside a ``QImage`` fallback so macOS Word / WPS / Pages / Keynote paste cleanly.
    """
    try:
        from PySide6.QtCore import QByteArray, QMimeData
        from PySide6.QtGui import QGuiApplication, QImage

        app = QGuiApplication.instance()
        if app is None:
            info["error"] = "Qt QGuiApplication 尚未初始化，无法写入系统剪贴板。"
            return info

        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            info["error"] = "无法访问系统剪贴板。"
            return info

        mime = QMimeData()
        mime.setData("image/png", QByteArray(png_bytes))
        info["formats"].append("image/png")

        qimg = QImage.fromData(png_bytes, "PNG")
        if not qimg.isNull():
            mime.setImageData(qimg)
            info["formats"].append("QImage")

        clipboard.setMimeData(mime)
        info["ok"] = True
        return info
    except Exception as exc:
        info["error"] = f"Qt clipboard unavailable: {exc}"
        return info


def copy_seal_to_clipboard(
    doc: SealDocument,
    dpi: int | None = None,
    transparent: bool = True,
    margin_mm: float = 2.0,
) -> dict[str, Any]:
    """Copy transparent PNG (with pHYs physical DPI) to system clipboard on Windows, macOS, and Linux."""
    img, use_dpi, total_w_mm, total_h_mm = _prepare_export_image(
        doc, dpi=dpi, transparent=transparent, margin_mm=margin_mm
    )
    png_buf = BytesIO()
    img.save(png_buf, format="PNG", dpi=(use_dpi, use_dpi))
    png_bytes = png_buf.getvalue()

    info: dict[str, Any] = {
        "ok": False,
        "width_px": img.width,
        "height_px": img.height,
        "width_mm": round(total_w_mm, 3),
        "height_mm": round(total_h_mm, 3),
        "dpi": use_dpi,
        "formats": [],
    }

    if sys.platform != "win32":
        return _copy_png_via_qt_clipboard(png_bytes, img, info)

    try:
        import win32clipboard
    except Exception:
        return _copy_png_via_qt_clipboard(png_bytes, img, info)

    opened = False
    try:
        for _ in range(5):
            try:
                win32clipboard.OpenClipboard()
                opened = True
                break
            except Exception:
                time.sleep(0.04)
        if not opened:
            info["error"] = "剪贴板正被其他程序占用，请稍后重试。"
            return info

        win32clipboard.EmptyClipboard()

        # 1. Registered "PNG" format (transparent + physical pHYs DPI for Word/WPS)
        cf_png = win32clipboard.RegisterClipboardFormat("PNG")
        win32clipboard.SetClipboardData(cf_png, png_bytes)
        info["formats"].append("PNG")

        # 2. CF_DIBV5 (32-bit BGRA with alpha channel)
        try:
            cf_dibv5 = getattr(win32clipboard, "CF_DIBV5", 17)
            win32clipboard.SetClipboardData(cf_dibv5, _build_dibv5_bytes(img, use_dpi))
            info["formats"].append("CF_DIBV5")
        except Exception:
            pass

        # 3. CF_DIB fallback for legacy apps
        try:
            win32clipboard.SetClipboardData(win32clipboard.CF_DIB, _build_dib_bytes(img))
            info["formats"].append("CF_DIB")
        except Exception:
            pass

        info["ok"] = True
        return info
    except Exception as exc:
        info["error"] = str(exc)
        return info
    finally:
        if opened:
            try:
                win32clipboard.CloseClipboard()
            except Exception:
                pass


def insert_into_word_or_wps(
    doc: SealDocument,
    target: str = "auto",
    dpi: int | None = None,
) -> tuple[bool, str]:
    """Insert a transparent physical-mm seal floating above text into an open Word or WPS document.

    If Word/WPS is not running or COM insertion fails, automatically copies the
    transparent PNG to the clipboard and returns ``(False, friendly_chinese_guidance)``.
    """
    use_dpi = int(dpi or doc.dpi or 600)
    margin_mm = 2.0
    temp_dir = Path(tempfile.gettempdir()) / "NetSeal-Next"
    temp_dir.mkdir(parents=True, exist_ok=True)
    tmp_png = temp_dir / f"seal_insert_{int(time.time() * 1000)}.png"
    meta = export_png(doc, tmp_png, dpi=use_dpi, transparent=True, margin_mm=margin_mm)

    width_pt = meta["width_mm"] * 72.0 / 25.4
    height_pt = meta["height_mm"] * 72.0 / 25.4

    target_norm = (target or "auto").strip().lower()
    if target_norm == "word":
        prog_ids = [("Microsoft Word", "Word.Application")]
    elif target_norm == "wps":
        prog_ids = [
            ("WPS 文字", "KWPS.Application"),
            ("WPS 文字", "WPS.Application"),
            ("WPS 表格", "Ket.Application"),
        ]
    else:
        prog_ids = [
            ("Microsoft Word", "Word.Application"),
            ("WPS 文字", "KWPS.Application"),
            ("WPS 文字", "WPS.Application"),
        ]

    if sys.platform == "darwin":
        clip = copy_seal_to_clipboard(doc, dpi=use_dpi, transparent=True, margin_mm=margin_mm)
        if clip.get("ok"):
            return (
                False,
                f"已自动复制透明高清印章到剪贴板（{meta['width_mm']:.1f}×{meta['height_mm']:.1f} mm @ {use_dpi} DPI），"
                "请在 macOS Word / WPS / Pages 文档中按 ⌘+V 粘贴并设为「浮于文字上方」。",
            )
        return (
            False,
            "macOS 环境请使用「导出 PNG 图片」后拖入 Word / WPS / Pages 文档并设为「浮于文字上方」。",
        )

    try:
        import win32com.client  # type: ignore
    except Exception:
        copy_seal_to_clipboard(doc, dpi=use_dpi, transparent=True, margin_mm=margin_mm)
        paste_key = "⌘+V" if sys.platform == "darwin" else "Ctrl+V"
        return (
            False,
            f"当前环境不支持 Word/WPS COM 自动连接，已自动复制透明高清印章到剪贴板，请直接按 {paste_key} 粘贴到文档并设为「浮于文字上方」。",
        )

    last_err = ""
    for app_label, prog_id in prog_ids:
        try:
            app = win32com.client.GetActiveObject(prog_id)
        except Exception as exc:
            last_err = str(exc)
            continue

        try:
            if app.Documents.Count == 0:
                last_err = f"{app_label} 已打开但没有活动文档"
                continue
            active_doc = app.ActiveDocument
            anchor = app.Selection.Range
            shape = active_doc.Shapes.AddPicture(
                FileName=str(tmp_png),
                LinkToFile=False,
                SaveWithDocument=True,
                Anchor=anchor,
            )
            try:
                shape.LockAspectRatio = -1  # msoTrue
            except Exception:
                pass
            shape.Width = width_pt
            shape.Height = height_pt
            # wdWrapFront = 3 (浮于文字上方)
            try:
                shape.WrapFormat.Type = 3
            except Exception:
                pass
            return (
                True,
                f"已成功插入 {app_label}（尺寸 {meta['width_mm']:.1f}×{meta['height_mm']:.1f} mm，已自动设为「浮于文字上方」）。",
            )
        except Exception as exc:
            last_err = str(exc)
            continue

    # Fallback: copy transparent PNG to clipboard so user can paste immediately with Ctrl+V
    clip = copy_seal_to_clipboard(doc, dpi=use_dpi, transparent=True, margin_mm=margin_mm)
    if clip.get("ok"):
        return (
            False,
            "未检测到正在编辑的 Word / WPS 文档（请先打开文档）。已自动将透明高清印章（含真实毫米尺寸）复制到剪贴板，切换到文档按 Ctrl+V 即可粘贴！",
        )
    return (
        False,
        f"未能连接到 Word / WPS（{last_err or '未运行'}），且剪贴板写入失败，请改用「导出 PNG 图片」后手动插入文档。",
    )
