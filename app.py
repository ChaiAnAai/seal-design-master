"""Application entry point for NetSeal-Next."""

from __future__ import annotations

import argparse
import ctypes
from pathlib import Path
import sys

# Ensure NetSeal-Next directory is importable regardless of working directory
_APP_ROOT = Path(__file__).resolve().parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="印章设计大师",
        description="印章设计大师 — 高清矢量印章设计工作室",
    )
    parser.add_argument(
        "--file",
        dest="file_path",
        default=None,
        help="启动时自动打开的 .json 项目或旧版 .yzf / .lyz 模板路径",
    )
    parser.add_argument(
        "positional_file",
        nargs="?",
        default=None,
        help="可选：直接传入要打开的文件路径",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    initial_file = args.file_path or args.positional_file

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtWidgets import QApplication

    # Bind explicit AppUserModelID so Windows taskbar uses our custom app icon
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "NetSealNext.SealStudio.1"
            )
        except Exception:
            pass

    # Must be set before constructing QApplication for crisp Windows HiDPI rendering
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("SealStudio")
    app.setApplicationDisplayName("印章设计大师")
    app.setOrganizationName("NetSeal-Next")

    base_dir = Path(getattr(sys, "_MEIPASS", _APP_ROOT))
    for icon_rel in ("assets/app_icon.ico", "assets/app_icon.png"):
        icon_file = base_dir / icon_rel
        if icon_file.is_file():
            app.setWindowIcon(QIcon(str(icon_file)))
            break

    from core.assets import load_bundled_fonts
    from core.settings import AGREEMENT_VERSION, AppSettings
    from ui.agreement_dialog import UserAgreementDialog
    from ui.main_window import MainWindow
    from ui.theme import apply_modern_theme

    bundled_fonts = load_bundled_fonts()
    apply_modern_theme(app)

    settings = AppSettings()
    if not settings.has_accepted_agreement(AGREEMENT_VERSION):
        agreement_dlg = UserAgreementDialog(settings=settings, read_only=False)
        if agreement_dlg.exec() != UserAgreementDialog.DialogCode.Accepted:
            return 0

    window = MainWindow(
        bundled_fonts=bundled_fonts,
        initial_file=initial_file,
        settings=settings,
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
