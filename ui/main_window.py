"""Main application window for NetSeal-Next."""

from __future__ import annotations

from pathlib import Path
import sys
import time
from typing import Callable, Optional

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence, QPixmap, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from core.exporter import copy_seal_to_clipboard, insert_into_word_or_wps
from core.legacy_parser import LegacyFormatError, parse_legacy_file
from core.models import (
    ArcTextElement,
    EmblemElement,
    HorizTextElement,
    LineElement,
    SealDocument,
    SealPreset,
    create_default_document,
)
from core.settings import AppSettings
from ui.agreement_dialog import UserAgreementDialog
from ui.asset_panel import AssetBrowserWidget
from ui.canvas import SealCanvasWidget
from ui.export_dialog import ExportDialog
from ui.inspector import SealInspectorWidget
from ui.minority_keyboard import MinorityKeyboardDialog
from ui.onboarding_tour import OnboardingTourOverlay, TourStep
from ui.settings_dialog import SettingsDialog
from ui.theme import make_svg_icon
from ui.welcome_gallery import WelcomeGalleryWidget


_COALESCE_PREFIXES = ("调整", "修改", "快速", "输入", "印泥", "移动", "旋转")


class DocumentSnapshotCommand(QUndoCommand):
    """Snapshot-based undo/redo command with optional short-window coalescing."""

    _MERGE_ID = 0x5E41
    _MERGE_WINDOW_SEC = 1.2

    def __init__(
        self,
        before_doc: SealDocument,
        after_doc: SealDocument,
        apply_fn: Callable[[SealDocument, Optional[str]], None],
        label: str,
        selected_before: Optional[str] = None,
        selected_after: Optional[str] = None,
        merge_key: Optional[str] = None,
        timestamp: Optional[float] = None,
    ) -> None:
        super().__init__(label)
        self._before = before_doc.clone()
        self._after = after_doc.clone()
        self._apply_fn = apply_fn
        self._selected_before = selected_before
        self._selected_after = selected_after
        self._merge_key = merge_key
        self.timestamp = time.monotonic() if timestamp is None else float(timestamp)

    def id(self) -> int:
        return self._MERGE_ID if self._merge_key else -1

    def mergeWith(self, other: QUndoCommand) -> bool:  # noqa: N802
        if not isinstance(other, DocumentSnapshotCommand):
            return False
        if not self._merge_key or self._merge_key != other._merge_key:
            return False
        if (other.timestamp - self.timestamp) > self._MERGE_WINDOW_SEC:
            return False
        self._after = other._after.clone()
        self._selected_after = other._selected_after
        self.timestamp = other.timestamp
        return True

    def redo(self) -> None:
        self._apply_fn(self._after.clone(), self._selected_after)

    def undo(self) -> None:
        self._apply_fn(self._before.clone(), self._selected_before)


class _MultiSealBar(QFrame):
    """Sleek hidden-by-default bar for switching seals inside multi-seal .yzf files."""

    sealIndexChanged = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("MultiSealBar")
        self.setVisible(False)
        self._syncing = False

        self.setStyleSheet(
            "QFrame#MultiSealBar {"
            "  background-color: #F8FAFC;"
            "  border: 1px solid #CBD5E1;"
            "  border-radius: 6px;"
            "  margin: 6px 8px 0 8px;"
            "}"
            "QFrame#MultiSealBar QLabel { color: #334155; font-size: 12px; font-weight: 600; }"
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(8)

        self._title_label = QLabel("多枚印章切换：")
        layout.addWidget(self._title_label)

        self.combo = QComboBox(self)
        self.combo.setMinimumWidth(240)
        self.combo.currentIndexChanged.connect(self._on_index_changed)
        layout.addWidget(self.combo, 1)

        self._count_label = QLabel("")
        self._count_label.setStyleSheet("color: #64748B; font-size: 12px; font-weight: 400;")
        layout.addWidget(self._count_label)

    def set_documents(
        self,
        source_name: str,
        docs: list[SealDocument],
        current_index: int = 0,
    ) -> None:
        if len(docs) <= 1:
            self.clear()
            return
        self._syncing = True
        try:
            self.combo.clear()
            total = len(docs)
            for idx, doc in enumerate(docs):
                label = f"第 {idx + 1}/{total} 枚：{doc.name}"
                self.combo.addItem(label, idx)
            self.combo.setCurrentIndex(max(0, min(current_index, total - 1)))
            self._title_label.setText(f"「{source_name}」包含多枚印章：")
            self._count_label.setText(f"共 {total} 枚")
            self.setVisible(True)
        finally:
            self._syncing = False

    def clear(self) -> None:
        self._syncing = True
        try:
            self.combo.clear()
            self.setVisible(False)
        finally:
            self._syncing = False

    def _on_index_changed(self, index: int) -> None:
        if not self._syncing and index >= 0:
            self.sealIndexChanged.emit(index)


class _NotificationBanner(QFrame):
    """Non-blocking top toast/banner for legacy import notices and quick feedback."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("NotificationBanner")
        self.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 8, 6)
        layout.setSpacing(8)

        self._label = QLabel("")
        self._label.setWordWrap(True)
        layout.addWidget(self._label, 1)

        close_btn = QPushButton("×")
        close_btn.setFixedSize(24, 24)
        close_btn.setFlat(True)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setToolTip("关闭提示")
        close_btn.clicked.connect(self.hide)
        layout.addWidget(close_btn)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, level: str = "info", timeout_ms: int = 7000) -> None:
        palettes = {
            "info": ("#EFF6FF", "#1E40AF", "#BFDBFE"),
            "success": ("#ECFDF5", "#065F46", "#A7F3D0"),
            "warning": ("#FFFBEB", "#92400E", "#FDE68A"),
            "error": ("#FEF2F2", "#991B1B", "#FECACA"),
        }
        bg, fg, border = palettes.get(level, palettes["info"])
        self.setStyleSheet(
            f"QFrame#NotificationBanner {{ background-color: {bg}; border: 1px solid {border};"
            f" border-radius: 6px; margin: 6px 8px 0 8px; }}"
            f"QFrame#NotificationBanner QLabel {{ color: {fg}; font-size: 12px; }}"
            f"QFrame#NotificationBanner QPushButton {{ color: {fg}; font-weight: bold; border: none;"
            f" padding: 0px; min-width: 24px; min-height: 24px; }}"
        )
        self._label.setText(text)
        self.setVisible(True)
        self._timer.stop()
        if timeout_ms > 0:
            self._timer.start(timeout_ms)


class MainWindow(QMainWindow):
    """NetSeal-Next primary studio window."""

    def __init__(
        self,
        bundled_fonts: Optional[dict[str, str]] = None,
        initial_file: Optional[str] = None,
        settings: Optional[AppSettings] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.bundled_fonts: dict[str, str] = dict(bundled_fonts or {})
        self.settings: AppSettings = settings if settings is not None else AppSettings()
        self.doc: SealDocument = create_default_document()
        self._selected_element_id: Optional[str] = (
            self.doc.elements[0].id if self.doc.elements else None
        )
        self._current_file: Optional[Path] = None
        self._multi_seal_docs: list[SealDocument] = []
        self._keyboard_dialog: Optional[MinorityKeyboardDialog] = None
        self.tour_overlay: Optional[OnboardingTourOverlay] = None
        self._syncing_actions: bool = False
        self._skip_close_prompt: bool = False

        self.undo_stack = QUndoStack(self)
        self.undo_stack.cleanChanged.connect(lambda _c: self._update_window_title())

        self.setWindowTitle("印章设计大师")
        app_icon = self._load_app_icon()
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)
        self.resize(1360, 840)
        self.setMinimumSize(1024, 660)

        self._build_central_workspace()
        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_status_bar()
        self._connect_signals()

        self._apply_document_state(self.doc, self._selected_element_id)
        self._rebuild_recent_menu()

        if initial_file:
            self.root_stack.setCurrentIndex(1)
            self.load_file(initial_file)
            self.undo_stack.setClean()
        elif self.settings.show_welcome_on_startup:
            self.root_stack.setCurrentIndex(0)
            self.welcome_gallery.refresh_recent_files(self.settings.recent_files)
            self.welcome_gallery.set_show_on_startup(self.settings.show_welcome_on_startup)
        else:
            self.root_stack.setCurrentIndex(1)
            if not self.settings.onboarding_completed:
                QTimer.singleShot(250, self._maybe_auto_start_onboarding)

        self.undo_stack.setClean()
        self._update_window_title()

    # ------------------------------------------------------------------
    # Layout construction
    # ------------------------------------------------------------------
    def _build_central_workspace(self) -> None:
        self.root_stack = QStackedWidget(self)
        self.root_stack.setObjectName("RootStack")

        # Index 0: Visual Start Screen Template Wall
        self.welcome_gallery = WelcomeGalleryWidget(settings=self.settings, parent=self.root_stack)
        self.root_stack.addWidget(self.welcome_gallery)

        # Index 1: 3-pane Seal Studio Editor
        self.editor_page = QWidget(self.root_stack)
        editor_layout = QVBoxLayout(self.editor_page)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self.editor_page)
        self.splitter.setChildrenCollapsible(False)

        self.asset_panel = AssetBrowserWidget(self.splitter)
        self.asset_panel.setMinimumWidth(240)

        center_container = QWidget(self.splitter)
        center_vbox = QVBoxLayout(center_container)
        center_vbox.setContentsMargins(0, 0, 0, 0)
        center_vbox.setSpacing(0)

        self.banner = _NotificationBanner(center_container)
        center_vbox.addWidget(self.banner)

        self.multi_seal_bar = _MultiSealBar(center_container)
        center_vbox.addWidget(self.multi_seal_bar)

        self.canvas = SealCanvasWidget(center_container)
        center_vbox.addWidget(self.canvas, 1)

        self.inspector = SealInspectorWidget(bundled_fonts=self.bundled_fonts, parent=self.splitter)
        self.inspector.setMinimumWidth(330)

        self.splitter.addWidget(self.asset_panel)
        self.splitter.addWidget(center_container)
        self.splitter.addWidget(self.inspector)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([270, 735, 355])

        editor_layout.addWidget(self.splitter, 1)
        self.root_stack.addWidget(self.editor_page)
        self.setCentralWidget(self.root_stack)

    def _build_actions(self) -> None:
        # File actions
        self.welcome_action = QAction(make_svg_icon("grid", "#334155"), "模板首页", self)
        self.welcome_action.setStatusTip("打开快速开始模板墙，一眼挑选印章样式")
        self.welcome_action.triggered.connect(self.show_welcome_gallery)

        self.open_welcome_menu_action = QAction(make_svg_icon("grid", "#334155"), "打开快速开始模板墙", self)
        self.open_welcome_menu_action.setStatusTip("返回可视化快速开始模板墙挑选印章预设")
        self.open_welcome_menu_action.triggered.connect(self.show_welcome_gallery)

        self.new_action = QAction(make_svg_icon("add", "#334155"), "新建标准公章", self)
        self.new_action.setShortcut(QKeySequence("Ctrl+N"))
        self.new_action.setStatusTip("新建一枚标准 42mm 圆形公章文档")
        self.new_action.triggered.connect(self.new_document)

        self.open_action = QAction(make_svg_icon("open", "#334155"), "打开项目或旧版模板…", self)
        self.open_action.setShortcut(QKeySequence("Ctrl+O"))
        self.open_action.setStatusTip("打开 .json 印章项目或旧版 .yzf / .lyz 印章模板")
        self.open_action.triggered.connect(self.open_file_dialog)

        self.save_action = QAction(make_svg_icon("save", "#334155"), "保存项目", self)
        self.save_action.setShortcut(QKeySequence("Ctrl+S"))
        self.save_action.setStatusTip("将当前印章保存为印章项目文件")
        self.save_action.triggered.connect(self.save_document)

        self.save_as_action = QAction("另存为…", self)
        self.save_as_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.save_as_action.setStatusTip("将当前印章另存为新的 JSON 项目文件")
        self.save_as_action.triggered.connect(self.save_document_as)

        self.export_action = QAction(make_svg_icon("export", "#334155"), "导出图片 / Word 插入…", self)
        self.export_action.setShortcut(QKeySequence("Ctrl+E"))
        self.export_action.setStatusTip("打开导出对话框，支持透明 PNG、矢量 SVG 与 Word/WPS 盖章")
        self.export_action.triggered.connect(self.open_export_dialog)

        self.copy_action = QAction(make_svg_icon("copy", "#D92626"), "复制透明图到 Word/WPS", self)
        self.copy_action.setShortcut(QKeySequence("Ctrl+Shift+C"))
        self.copy_action.setStatusTip("一键复制高分辨率透明背景 PNG 到剪贴板，在 Word/WPS 中按 Ctrl+V 粘贴")
        self.copy_action.triggered.connect(self.copy_transparent_to_clipboard)

        self.settings_action = QAction("偏好设置…", self)
        self.settings_action.setShortcut(QKeySequence("Ctrl+,"))
        self.settings_action.setStatusTip("配置启动模板墙、默认导出 DPI、透明背景与重新开启新手引导")
        self.settings_action.triggered.connect(self.open_settings_dialog)

        self.exit_action = QAction("退出", self)
        self.exit_action.setShortcut(QKeySequence("Ctrl+Q"))
        self.exit_action.setStatusTip("关闭印章设计大师")
        self.exit_action.triggered.connect(self.close)

        # Edit actions (keep toolbar labels concise; show detailed command name in tooltip & statusTip)
        self.undo_action = QAction(make_svg_icon("undo", "#334155"), "撤销", self)
        self.undo_action.setShortcut(QKeySequence("Ctrl+Z"))
        self.undo_action.setEnabled(False)
        self.undo_action.setToolTip("撤销 (Ctrl+Z)")
        self.undo_action.setStatusTip("撤销上一步印章编辑操作")
        self.undo_action.triggered.connect(self.undo_stack.undo)

        self.redo_action = QAction(make_svg_icon("redo", "#334155"), "重做", self)
        self.redo_action.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        self.redo_action.setEnabled(False)
        self.redo_action.setToolTip("重做 (Ctrl+Y)")
        self.redo_action.setStatusTip("重做已撤销的印章编辑操作")
        self.redo_action.triggered.connect(self.undo_stack.redo)

        self.undo_stack.canUndoChanged.connect(self._sync_undo_redo_actions)
        self.undo_stack.canRedoChanged.connect(self._sync_undo_redo_actions)
        self.undo_stack.undoTextChanged.connect(self._sync_undo_redo_actions)
        self.undo_stack.redoTextChanged.connect(self._sync_undo_redo_actions)

        self.add_arc_action = QAction(make_svg_icon("arc_text", "#334155"), "添加弧形文字", self)
        self.add_arc_action.setStatusTip("在印章中添加一条沿弧线环绕的文字元素")
        self.add_arc_action.triggered.connect(self._add_arc_text_element)

        self.add_horiz_action = QAction(make_svg_icon("text", "#334155"), "添加横排文字", self)
        self.add_horiz_action.setStatusTip("在印章中添加一条横排、多行或竖排文字元素")
        self.add_horiz_action.triggered.connect(self._add_horiz_text_element)

        self.add_emblem_action = QAction(make_svg_icon("star", "#334155"), "添加中心徽标", self)
        self.add_emblem_action.setStatusTip("添加五角星或图标徽标元素")
        self.add_emblem_action.triggered.connect(self._add_emblem_element)

        self.add_line_action = QAction(make_svg_icon("line", "#334155"), "添加分割线", self)
        self.add_line_action.setStatusTip("添加直线分割线元素")
        self.add_line_action.triggered.connect(self._add_line_element)

        self.delete_action = QAction(make_svg_icon("trash", "#DC2626"), "删除选中元素", self)
        self.delete_action.setShortcut(QKeySequence("Del"))
        self.delete_action.setStatusTip("删除当前选中的文字、徽标或分割线元素")
        self.delete_action.triggered.connect(self.delete_selected_element)

        # View actions
        self.zoom_in_action = QAction(make_svg_icon("zoom_in", "#334155"), "放大画布", self)
        self.zoom_in_action.setShortcut(QKeySequence("Ctrl+="))
        self.zoom_in_action.setStatusTip("放大画布视图以精细调整排版")
        self.zoom_in_action.triggered.connect(self.canvas.zoom_in)

        self.zoom_out_action = QAction(make_svg_icon("zoom_out", "#334155"), "缩小画布", self)
        self.zoom_out_action.setShortcut(QKeySequence("Ctrl+-"))
        self.zoom_out_action.setStatusTip("缩小画布视图查看整体比例")
        self.zoom_out_action.triggered.connect(self.canvas.zoom_out)

        self.zoom_fit_action = QAction(make_svg_icon("zoom_fit", "#334155"), "适合窗口", self)
        self.zoom_fit_action.setShortcut(QKeySequence("Ctrl+0"))
        self.zoom_fit_action.setStatusTip("自动缩放画布使整枚印章居中完整显示")
        self.zoom_fit_action.triggered.connect(self.canvas.zoom_fit)

        self.zoom_reset_action = QAction("实际比例 100%", self)
        self.zoom_reset_action.setShortcut(QKeySequence("Ctrl+1"))
        self.zoom_reset_action.setStatusTip("将画布重置为默认 100% 缩放比例")
        self.zoom_reset_action.triggered.connect(self.canvas.zoom_reset)

        self.show_rulers_action = QAction("显示毫米标尺", self)
        self.show_rulers_action.setCheckable(True)
        self.show_rulers_action.setChecked(True)
        self.show_rulers_action.setStatusTip("显示或隐藏画布顶部与左侧毫米刻度标尺")
        self.show_rulers_action.toggled.connect(self.canvas.set_show_rulers)

        self.show_guides_action = QAction("显示辅助参考线", self)
        self.show_guides_action.setCheckable(True)
        self.show_guides_action.setChecked(True)
        self.show_guides_action.setStatusTip("显示或隐藏印章中心十字线与文字轨道参考线")
        self.show_guides_action.toggled.connect(self.canvas.set_show_guides)

        self.load_reference_action = QAction(make_svg_icon("image", "#334155"), "导入临摹参考底图…", self)
        self.load_reference_action.setShortcut(QKeySequence("Ctrl+R"))
        self.load_reference_action.setStatusTip("选择一张图片垫在画布下方做半透明临摹比对（绝不参与导出）")
        self.load_reference_action.triggered.connect(self.open_reference_image_dialog)

        self.toggle_reference_action = QAction("显示参考底图", self)
        self.toggle_reference_action.setCheckable(True)
        self.toggle_reference_action.setChecked(False)
        self.toggle_reference_action.setEnabled(False)
        self.toggle_reference_action.setStatusTip("快速显示或隐藏当前画布参考底图，方便前后比对")
        self.toggle_reference_action.toggled.connect(self._on_toggle_reference_visible)

        self.clear_reference_action = QAction("清除参考底图", self)
        self.clear_reference_action.setEnabled(False)
        self.clear_reference_action.setStatusTip("移除当前画布中的临摹参考底图")
        self.clear_reference_action.triggered.connect(self.clear_reference_image)

        # Tool actions
        self.aging_action = QAction(make_svg_icon("aging", "#D92626"), "一键做旧", self)
        self.aging_action.setCheckable(True)
        self.aging_action.setChecked(False)
        self.aging_action.setStatusTip("一键开启或关闭逼真印泥渗墨与纸纹做旧仿真效果")
        self.aging_action.toggled.connect(self._on_aging_action_toggled)

        self.keyboard_action = QAction(make_svg_icon("keyboard", "#334155"), "民族文字软键盘", self)
        self.keyboard_action.setShortcut(QKeySequence("Ctrl+K"))
        self.keyboard_action.setStatusTip("打开维吾尔文、蒙古文、藏文、彝文浮动输入键盘")
        self.keyboard_action.triggered.connect(self.open_minority_keyboard)

        self.insert_word_action = QAction(make_svg_icon("word", "#1D4ED8"), "一键插入 Word / WPS", self)
        self.insert_word_action.setStatusTip("直接按物理毫米尺寸将透明印章浮于文字上方插入当前打开的 Word 或 WPS 文档")
        self.insert_word_action.triggered.connect(self.insert_to_word_or_wps)

        # Help actions
        self.restart_tour_action = QAction("重新开启新手引导", self)
        self.restart_tour_action.setStatusTip("重置并立即启动 5 步交互式聚光灯新手引导")
        self.restart_tour_action.triggered.connect(self.restart_onboarding_tour)

        self.help_welcome_action = QAction("快速开始模板墙", self)
        self.help_welcome_action.setStatusTip("切换回可视化快速开始模板墙")
        self.help_welcome_action.triggered.connect(self.show_welcome_gallery)

        self.help_action = QAction(make_svg_icon("help", "#334155"), "使用指南与快捷键", self)
        self.help_action.setShortcut(QKeySequence("F1"))
        self.help_action.setStatusTip("查看常用操作说明、快捷键及 Word/WPS 盖章技巧")
        self.help_action.triggered.connect(self.show_help_dialog)

        self.agreement_action = QAction("用户使用协议与合规声明", self)
        self.agreement_action.setStatusTip("重新查阅用户使用协议与合法合规使用承诺书")
        self.agreement_action.triggered.connect(self.show_agreement_dialog)

        self.about_action = QAction("关于印章设计大师", self)
        self.about_action.setStatusTip("查看软件版本与功能说明")
        self.about_action.triggered.connect(self.show_about_dialog)

    def _build_menus(self) -> None:
        mb = self.menuBar()

        # 1. 文件
        file_menu = mb.addMenu("文件")
        file_menu.addAction(self.open_welcome_menu_action)
        file_menu.addSeparator()
        file_menu.addAction(self.new_action)
        file_menu.addAction(self.open_action)
        self.recent_menu = QMenu("最近打开", file_menu)
        self.recent_menu.menuAction().setStatusTip("快速打开最近编辑或导入的印章文件")
        file_menu.addMenu(self.recent_menu)
        file_menu.addAction(self.save_action)
        file_menu.addAction(self.save_as_action)
        file_menu.addSeparator()
        file_menu.addAction(self.export_action)
        file_menu.addAction(self.copy_action)
        file_menu.addSeparator()
        file_menu.addAction(self.settings_action)
        file_menu.addSeparator()
        file_menu.addAction(self.exit_action)

        # 2. 编辑
        edit_menu = mb.addMenu("编辑")
        edit_menu.addAction(self.undo_action)
        edit_menu.addAction(self.redo_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.add_arc_action)
        edit_menu.addAction(self.add_horiz_action)
        edit_menu.addAction(self.add_emblem_action)
        edit_menu.addAction(self.add_line_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.delete_action)

        # 3. 视图
        view_menu = mb.addMenu("视图")
        view_menu.addAction(self.zoom_in_action)
        view_menu.addAction(self.zoom_out_action)
        view_menu.addAction(self.zoom_fit_action)
        view_menu.addAction(self.zoom_reset_action)
        view_menu.addSeparator()
        view_menu.addAction(self.show_rulers_action)
        view_menu.addAction(self.show_guides_action)
        view_menu.addSeparator()
        view_menu.addAction(self.load_reference_action)
        view_menu.addAction(self.toggle_reference_action)
        view_menu.addAction(self.clear_reference_action)

        # 4. 工具
        tools_menu = mb.addMenu("工具")
        tools_menu.addAction(self.aging_action)
        tools_menu.addAction(self.keyboard_action)
        tools_menu.addSeparator()
        tools_menu.addAction(self.insert_word_action)

        # 5. 帮助
        help_menu = mb.addMenu("帮助")
        help_menu.addAction(self.restart_tour_action)
        help_menu.addAction(self.help_welcome_action)
        help_menu.addSeparator()
        help_menu.addAction(self.help_action)
        help_menu.addAction(self.agreement_action)
        help_menu.addAction(self.about_action)

    def _build_toolbar(self) -> None:
        tb = QToolBar("主工具栏", self)
        tb.setObjectName("MainToolBar")
        tb.setMovable(False)
        tb.setIconSize(QSize(18, 18))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)

        tb.addAction(self.welcome_action)
        tb.addSeparator()
        tb.addAction(self.undo_action)
        tb.addAction(self.redo_action)
        tb.addSeparator()
        tb.addAction(self.aging_action)
        tb.addAction(self.keyboard_action)
        tb.addSeparator()
        tb.addAction(self.copy_action)
        tb.addAction(self.export_action)
        tb.addSeparator()
        tb.addAction(self.zoom_out_action)

        self.toolbar_zoom_label = QLabel(" 100% ")
        self.toolbar_zoom_label.setStyleSheet("color: #475569; font-weight: 600; min-width: 44px;")
        self.toolbar_zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tb.addWidget(self.toolbar_zoom_label)

        tb.addAction(self.zoom_in_action)
        tb.addAction(self.zoom_fit_action)

        self.toolbar = tb
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

    def _build_status_bar(self) -> None:
        sb = self.statusBar()
        sb.showMessage("就绪 · 双击画布文字可直接原位编辑，或拖拽 .yzf / .lyz / .json / 图片到画布")

        self.cursor_status_label = QLabel("光标: 0.0, 0.0 mm")
        self.size_status_label = QLabel("规格: 42.0 × 42.0 mm")
        self.zoom_status_label = QLabel("缩放: 100%")
        self.dpi_status_label = QLabel("600 DPI")

        for lbl in (
            self.cursor_status_label,
            self.size_status_label,
            self.zoom_status_label,
            self.dpi_status_label,
        ):
            lbl.setStyleSheet("color: #475569; padding: 0 8px; font-size: 12px;")
            sb.addPermanentWidget(lbl)

    def _connect_signals(self) -> None:
        self.canvas.elementSelected.connect(self._on_canvas_element_selected)
        self.canvas.documentModified.connect(self._on_document_modified)
        self.canvas.fileDropped.connect(self.load_file)
        self.canvas.zoomChanged.connect(self._on_zoom_changed)
        self.canvas.cursorMovedMm.connect(self._on_cursor_moved)

        self.inspector.documentEdited.connect(self._on_document_modified)
        self.inspector.elementSelected.connect(self._on_inspector_element_selected)
        self.inspector.referenceImageRequested.connect(self.open_reference_image_dialog)
        self.inspector.referenceImageCleared.connect(self.clear_reference_image)
        self.inspector.referenceOptionsChanged.connect(self._on_reference_options_changed)

        self.asset_panel.presetSelected.connect(self.apply_preset_document)
        self.asset_panel.legacyTemplateRequested.connect(self.load_file)
        self.asset_panel.iconSelected.connect(self.apply_emblem_icon)
        self.multi_seal_bar.sealIndexChanged.connect(self._on_multi_seal_index_changed)

        self.welcome_gallery.presetChosen.connect(self._on_welcome_preset_chosen)
        self.welcome_gallery.legacyFileChosen.connect(self._on_welcome_file_chosen)
        self.welcome_gallery.openFileRequested.connect(self.open_file_dialog)
        self.welcome_gallery.newBlankRequested.connect(self._on_welcome_new_blank)
        self.welcome_gallery.startOnboardingRequested.connect(self.restart_onboarding_tour)
        self.welcome_gallery.startupPreferenceChanged.connect(self._on_startup_pref_changed)

    # ------------------------------------------------------------------
    # Welcome Gallery, Onboarding Tour, Recent Files & Preferences
    # ------------------------------------------------------------------
    def show_welcome_gallery(self) -> None:
        self.welcome_gallery.refresh_recent_files(self.settings.recent_files)
        self.welcome_gallery.set_show_on_startup(self.settings.show_welcome_on_startup)
        self.root_stack.setCurrentIndex(0)

    def _enter_editor(self) -> None:
        self.root_stack.setCurrentIndex(1)

    def _on_startup_pref_changed(self, checked: bool) -> None:
        self.settings.show_welcome_on_startup = bool(checked)
        self.settings.sync()

    def _on_welcome_preset_chosen(self, preset_or_doc: object) -> None:
        if isinstance(preset_or_doc, SealPreset):
            doc = preset_or_doc.create_document()
        elif isinstance(preset_or_doc, SealDocument):
            doc = preset_or_doc.clone()
        else:
            return
        self._enter_editor()
        self._current_file = None
        self._multi_seal_docs = []
        self.multi_seal_bar.clear()
        self.undo_stack.clear()
        first_id = doc.elements[0].id if doc.elements else None
        self._apply_document_state(doc, first_id)
        self.undo_stack.setClean()
        self._update_window_title()
        if not self.settings.onboarding_completed:
            self.start_onboarding_tour()

    def _on_welcome_new_blank(self) -> None:
        self._on_welcome_preset_chosen(create_default_document())

    def _on_welcome_file_chosen(self, path_str: str) -> None:
        self._enter_editor()
        self.load_file(path_str)

    def _maybe_auto_start_onboarding(self) -> None:
        if self.root_stack.currentIndex() == 1 and not self.settings.onboarding_completed:
            self.start_onboarding_tour()

    def restart_onboarding_tour(self) -> None:
        self.settings.reset_onboarding()
        self.settings.sync()
        self.start_onboarding_tour()

    def start_onboarding_tour(self) -> None:
        self._enter_editor()
        self.asset_panel.show()
        self.inspector.show()
        self.inspector.quick_text_section.set_expanded(True)

        if self.tour_overlay is None:
            self.tour_overlay = OnboardingTourOverlay(self)
            self.tour_overlay.tourFinished.connect(self._on_tour_finished)

        steps = [
            TourStep(
                key="assets",
                title="1. 随时切换印章样式与徽标",
                description="15 套标准预设、197 个旧版模板与 147 个去白底徽标随点随用。",
                tip="单击左侧卡片立即套用样式，所有操作均可 Ctrl+Z 一键撤销。",
                target_getter=lambda: self.asset_panel,
            ),
            TourStep(
                key="canvas",
                title="2. 所见即所得画布，双击直接改字",
                description="双击画布上任意文字即可原地编辑，拖动绿点/手柄调位置和半径，滚轮自由缩放。",
                tip="也可以直接将本地 .yzf / .lyz / .json 或徽标图片拖拽到画布中。",
                target_getter=lambda: self.canvas,
            ),
            TourStep(
                key="quick_text",
                title="3. 极速改字与毫米级参数",
                description="最上方「极速改字」可 5 秒改完印章所有文字，下方统一调字体、毫米尺寸、颜色与图层顺序。",
                tip="所有数值均采用真实毫米 (mm) 与角度 (°)，精准对应物理印章规格。",
                target_getter=lambda: self.inspector.quick_text_section,
                on_enter=lambda: self.inspector.verticalScrollBar().setValue(0),
            ),
            TourStep(
                key="aging",
                title="4. 一键印泥做旧与边线防伪纹",
                description="点一下立即开启逼真印泥渗墨与磨损效果，右侧还可单独开启边线防伪纹。",
                tip="边线防伪纹可独立于做旧开关单独启用，轻松制作带防伪切口的专业公章。",
                target_getter=lambda: self.toolbar.widgetForAction(self.aging_action),
            ),
            TourStep(
                key="export",
                title="5. 一键透明盖章到 Word / WPS",
                description="按 Ctrl+Shift+C 复制高清透明印章，到 Word/WPS 里按 Ctrl+V 直接按真实毫米尺寸盖章！",
                tip="也可点击「导出图片」保存 600 DPI 透明 PNG 或无损矢量 SVG。",
                target_getter=lambda: self.toolbar.widgetForAction(self.copy_action)
                or self.toolbar.widgetForAction(self.export_action),
            ),
        ]
        self.tour_overlay.start(steps)

    def _on_tour_finished(self, _completed: bool) -> None:
        self.settings.onboarding_completed = True
        self.settings.sync()
        self.banner.show_message(
            "新手引导已完成！随时可在「帮助」或「偏好设置」中重新开启",
            level="success",
            timeout_ms=6000,
        )

    def open_settings_dialog(self) -> None:
        dlg = SettingsDialog(self.settings, parent=self)
        dlg.restartOnboardingRequested.connect(self.restart_onboarding_tour)
        dlg.exec()
        self.welcome_gallery.set_show_on_startup(self.settings.show_welcome_on_startup)
        self._rebuild_recent_menu()

    def _record_recent_file(self, path_str: str) -> None:
        self.settings.add_recent_file(path_str)
        self.settings.sync()
        self._rebuild_recent_menu()

    def _clear_recent_files(self) -> None:
        self.settings.clear_recent_files()
        self.settings.sync()
        self._rebuild_recent_menu()

    def _rebuild_recent_menu(self) -> None:
        self.recent_menu.clear()
        recents = self.settings.recent_files
        if not recents:
            empty_act = QAction("（暂无最近打开记录）", self.recent_menu)
            empty_act.setEnabled(False)
            empty_act.setStatusTip("打开或保存印章文件后会自动记录在此")
            self.recent_menu.addAction(empty_act)
        else:
            for path_str in recents:
                p = Path(path_str)
                act = QAction(p.name, self.recent_menu)
                act.setToolTip(path_str)
                act.setStatusTip(f"打开最近文件：{path_str}")
                act.triggered.connect(lambda _c=False, fp=path_str: self.load_file(fp))
                self.recent_menu.addAction(act)
            self.recent_menu.addSeparator()
            clear_act = QAction("清空最近打开记录", self.recent_menu)
            clear_act.setStatusTip("清空最近打开文件列表")
            clear_act.triggered.connect(self._clear_recent_files)
            self.recent_menu.addAction(clear_act)
        self.welcome_gallery.refresh_recent_files(recents)

    # ------------------------------------------------------------------
    # Document state & undo synchronization
    # ------------------------------------------------------------------
    def _apply_document_state(
        self,
        doc: SealDocument,
        selected_id: Optional[str] = None,
    ) -> None:
        self.doc = doc.clone()
        if selected_id and self.doc.get_element(selected_id) is not None:
            self._selected_element_id = selected_id
        elif self._selected_element_id and self.doc.get_element(self._selected_element_id) is not None:
            pass
        else:
            self._selected_element_id = None

        self.canvas.set_document(self.doc, preserve_selection=True)
        self.canvas.select_element(self._selected_element_id)
        self.inspector.set_document(self.doc, self._selected_element_id)

        self._syncing_actions = True
        try:
            self.aging_action.setChecked(bool(self.doc.aging.enabled))
        finally:
            self._syncing_actions = False

        self.size_status_label.setText(f"规格: {self.doc.width_mm:.1f} × {self.doc.height_mm:.1f} mm")
        self.dpi_status_label.setText(f"{self.doc.dpi} DPI")
        self._update_window_title()

    def _update_window_title(self) -> None:
        dirty_prefix = "* " if not self.undo_stack.isClean() else ""
        file_part = f" - {self._current_file.name}" if self._current_file else ""
        self.setWindowTitle(f"{dirty_prefix}{self.doc.name}{file_part} — 印章设计大师")

    def commit_document_change(
        self,
        new_doc: SealDocument,
        action_label: str,
        selected_after: Optional[str] = None,
        merge_key: Optional[str] = None,
    ) -> None:
        """Push an undoable document snapshot onto the QUndoStack."""
        target_sel = selected_after if selected_after is not None else self._selected_element_id
        if target_sel and new_doc.get_element(target_sel) is None:
            target_sel = new_doc.elements[0].id if new_doc.elements else None
        effective_merge_key = merge_key
        if effective_merge_key is None and any(
            action_label.startswith(prefix) for prefix in _COALESCE_PREFIXES
        ):
            effective_merge_key = f"{action_label}:{target_sel or ''}"
        cmd = DocumentSnapshotCommand(
            before_doc=self.doc,
            after_doc=new_doc,
            apply_fn=self._apply_document_state,
            label=action_label,
            selected_before=self._selected_element_id,
            selected_after=target_sel,
            merge_key=effective_merge_key,
        )
        self.undo_stack.push(cmd)

    def _sync_undo_redo_actions(self, *_args) -> None:
        """Keep toolbar Undo/Redo labels concise while exposing full descriptions in tooltips."""
        can_undo = self.undo_stack.canUndo()
        can_redo = self.undo_stack.canRedo()
        undo_txt = self.undo_stack.undoText().strip()
        redo_txt = self.undo_stack.redoText().strip()

        self.undo_action.setText("撤销")
        self.undo_action.setEnabled(can_undo)
        if can_undo and undo_txt:
            self.undo_action.setToolTip(f"撤销：{undo_txt} (Ctrl+Z)")
            self.undo_action.setStatusTip(f"撤销：{undo_txt}")
        else:
            self.undo_action.setToolTip("撤销 (Ctrl+Z)")
            self.undo_action.setStatusTip("撤销上一步印章编辑操作")

        self.redo_action.setText("重做")
        self.redo_action.setEnabled(can_redo)
        if can_redo and redo_txt:
            self.redo_action.setToolTip(f"重做：{redo_txt} (Ctrl+Y)")
            self.redo_action.setStatusTip(f"重做：{redo_txt}")
        else:
            self.redo_action.setToolTip("重做 (Ctrl+Y)")
            self.redo_action.setStatusTip("重做已撤销的印章编辑操作")

    def _on_document_modified(self, new_doc: object, action_label: str) -> None:
        if not isinstance(new_doc, SealDocument):
            return
        self.commit_document_change(new_doc, action_label)

    def _on_canvas_element_selected(self, elem_id: str) -> None:
        self._selected_element_id = elem_id or None
        self.inspector.set_selected_element(self._selected_element_id)

    def _on_inspector_element_selected(self, elem_id: str) -> None:
        self._selected_element_id = elem_id or None
        self.canvas.select_element(self._selected_element_id)

    def _on_zoom_changed(self, zoom: float) -> None:
        pct = f"{int(round(zoom * 100))}%"
        self.toolbar_zoom_label.setText(f" {pct} ")
        self.zoom_status_label.setText(f"缩放: {pct}")

    def _on_cursor_moved(self, x_mm: float, y_mm: float) -> None:
        self.cursor_status_label.setText(f"光标: {x_mm:.1f}, {y_mm:.1f} mm")

    # ------------------------------------------------------------------
    # Element & asset operations
    # ------------------------------------------------------------------
    def apply_preset_document(self, preset_doc: object) -> None:
        if not isinstance(preset_doc, SealDocument):
            return
        self._current_file = None
        self._multi_seal_docs = []
        self.multi_seal_bar.clear()
        first_id = preset_doc.elements[0].id if preset_doc.elements else None
        self.commit_document_change(preset_doc, f"应用预设：{preset_doc.name}", selected_after=first_id)
        self.statusBar().showMessage(f"已切换为预设：{preset_doc.name}（{preset_doc.width_mm:.0f}×{preset_doc.height_mm:.0f} mm）", 4000)

    def _on_multi_seal_index_changed(self, index: int) -> None:
        if not (0 <= index < len(self._multi_seal_docs)):
            return
        chosen = self._multi_seal_docs[index].clone()
        first_id = chosen.elements[0].id if chosen.elements else None
        self.commit_document_change(
            chosen,
            f"切换印章：第 {index + 1}/{len(self._multi_seal_docs)} 枚",
            selected_after=first_id,
        )

    def apply_emblem_icon(self, image_path: str, is_custom: bool = False) -> None:
        new_doc = self.doc.clone()
        emblem: Optional[EmblemElement] = None
        if self._selected_element_id:
            sel = new_doc.get_element(self._selected_element_id)
            if isinstance(sel, EmblemElement):
                emblem = sel
        if emblem is None:
            for elem in new_doc.elements:
                if isinstance(elem, EmblemElement):
                    emblem = elem
                    break

        kind_val = "custom_image" if is_custom else "icon"
        if emblem is not None:
            emblem.emblem_type = kind_val
            emblem.icon_path = image_path
            emblem.visible = True
            target_id = emblem.id
        else:
            emblem = EmblemElement(
                label="中心徽标",
                emblem_type=kind_val,
                icon_path=image_path,
                x_mm=0.0,
                y_mm=0.0,
                size_mm=round(min(new_doc.width_mm, new_doc.height_mm) * 0.30, 1),
            )
            new_doc.elements.append(emblem)
            target_id = emblem.id

        self.commit_document_change(
            new_doc,
            "更换自定义徽标" if is_custom else "更换中心徽标",
            selected_after=target_id,
        )
        self.statusBar().showMessage(f"已应用徽标：{Path(image_path).name}", 3500)

    def _add_arc_text_element(self) -> None:
        new_doc = self.doc.clone()
        elem = ArcTextElement(
            label="弧形文字",
            text="新增弧形文字",
            radius_x_mm=max(6.0, round(new_doc.width_mm / 2.0 - 6.0, 1)),
            radius_y_mm=max(6.0, round(new_doc.height_mm / 2.0 - 6.0, 1)),
        )
        new_doc.elements.append(elem)
        self.commit_document_change(new_doc, "添加弧形文字", selected_after=elem.id)

    def _add_horiz_text_element(self) -> None:
        new_doc = self.doc.clone()
        elem = HorizTextElement(label="横排文字", text="专用章", x_mm=0.0, y_mm=8.0)
        new_doc.elements.append(elem)
        self.commit_document_change(new_doc, "添加横排文字", selected_after=elem.id)

    def _add_emblem_element(self) -> None:
        new_doc = self.doc.clone()
        elem = EmblemElement(label="中心徽标", emblem_type="star", x_mm=0.0, y_mm=0.0, size_mm=11.0)
        new_doc.elements.append(elem)
        self.commit_document_change(new_doc, "添加中心徽标", selected_after=elem.id)

    def _add_line_element(self) -> None:
        new_doc = self.doc.clone()
        half = max(4.0, round(new_doc.width_mm * 0.38, 1))
        elem = LineElement(label="分割线", x1_mm=-half, y1_mm=0.0, x2_mm=half, y2_mm=0.0, width_mm=0.6)
        new_doc.elements.append(elem)
        self.commit_document_change(new_doc, "添加分割线", selected_after=elem.id)

    def delete_selected_element(self) -> None:
        if not self._selected_element_id:
            return
        if self.doc.get_element(self._selected_element_id) is None:
            return
        new_doc = self.doc.clone()
        new_doc.elements = [e for e in new_doc.elements if e.id != self._selected_element_id]
        self.commit_document_change(new_doc, "删除选中元素", selected_after="")

    def _on_aging_action_toggled(self, checked: bool) -> None:
        if self._syncing_actions:
            return
        new_doc = self.doc.clone()
        new_doc.aging.enabled = bool(checked)
        if checked and new_doc.aging.intensity <= 0.0:
            new_doc.aging.intensity = 38.0
        self.commit_document_change(
            new_doc,
            "开启一键印泥做旧" if checked else "关闭印泥做旧",
        )

    # ------------------------------------------------------------------
    # File I/O & Drag-and-Drop
    # ------------------------------------------------------------------
    def new_document(self) -> None:
        self._enter_editor()
        self._current_file = None
        self._multi_seal_docs = []
        self.multi_seal_bar.clear()
        fresh = create_default_document()
        first_id = fresh.elements[0].id if fresh.elements else None
        self.commit_document_change(fresh, "新建标准公章", selected_after=first_id)
        self.banner.hide()

    def open_file_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "打开印章项目或旧版模板",
            "",
            "所有支持格式 (*.json *.yzf *.lyz *.png *.jpg *.jpeg *.svg);;"
            "印章项目 (*.json);;"
            "旧版印章模板 (*.yzf *.lyz);;"
            "徽标图片 (*.png *.jpg *.jpeg *.bmp *.webp *.svg)",
        )
        if path:
            self.load_file(path)

    def load_file(self, path_str: str) -> None:
        path = Path(path_str)
        if not path.is_file():
            self.banner.show_message(f"无法打开文件（不存在）：{path}", level="error")
            return

        ext = path.suffix.lower()
        if ext == ".json":
            try:
                raw = path.read_text(encoding="utf-8")
                loaded = SealDocument.from_json(raw)
                self._enter_editor()
                self._current_file = path
                self._multi_seal_docs = []
                self.multi_seal_bar.clear()
                first_id = loaded.elements[0].id if loaded.elements else None
                self.commit_document_change(loaded, f"打开项目：{path.name}", selected_after=first_id)
                self.undo_stack.setClean()
                self._update_window_title()
                self._record_recent_file(str(path))
                self.banner.show_message(f"已打开项目：{path.name}", level="success", timeout_ms=4000)
            except Exception as exc:
                self.banner.show_message(f"读取 JSON 项目失败：{exc}", level="error")
            return

        if ext in {".yzf", ".lyz"}:
            try:
                result = parse_legacy_file(path)
            except LegacyFormatError as exc:
                self.banner.show_message(f"旧版模板解析失败：{exc}", level="warning", timeout_ms=9000)
                return
            except Exception as exc:
                self.banner.show_message(f"打开旧版模板出错：{exc}", level="error", timeout_ms=9000)
                return

            self._enter_editor()
            # Never let subsequent Ctrl+S overwrite a previously opened .json project
            self._current_file = None
            docs = list(getattr(result, "documents", None) or [result.document])
            self._multi_seal_docs = [d.clone() for d in docs]
            if len(self._multi_seal_docs) > 1:
                self.multi_seal_bar.set_documents(path.name, self._multi_seal_docs, 0)
            else:
                self.multi_seal_bar.clear()

            first_id = result.document.elements[0].id if result.document.elements else None
            self.commit_document_change(
                result.document,
                f"导入旧版模板：{path.name}",
                selected_after=first_id,
            )
            self._record_recent_file(str(path))
            level = getattr(
                result,
                "editable_level",
                "full"
                if getattr(result, "decoded_element_count", 0) > 0
                and not getattr(result, "unsupported_classes", None)
                else ("partial" if getattr(result, "decoded_element_count", 0) > 0 else "preview_only"),
            )
            fmt = getattr(result, "format_type", getattr(result, "source_format", "legacy"))
            level_labels = {
                "full": "已完整解析为可编辑矢量元素",
                "partial": "已解析主要文字与尺寸（部分旧版特效已近似转换，可自由微调）",
                "preview_only": "已提取旧版高保真预览图（可继续叠加新文字或切换预设重新排版）",
            }
            summary = level_labels.get(level, f"已加载旧版文件 ({fmt})")
            if result.warnings:
                summary += " · " + "；".join(result.warnings[:2])
            banner_level = "success" if level == "full" and not result.warnings else "warning"
            self.banner.show_message(f"旧版模板「{path.name}」：{summary}", level=banner_level, timeout_ms=9000)
            return

        if ext in {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".svg"}:
            self.apply_emblem_icon(str(path), is_custom=True)
            self.banner.show_message(f"已将「{path.name}」应用为中心徽标图片", level="success", timeout_ms=4500)
            return

        self.banner.show_message(f"暂不支持的文件类型：{ext}", level="warning", timeout_ms=5000)

    def save_document(self) -> None:
        if self._current_file is None:
            self.save_document_as()
            return
        try:
            self._current_file.write_text(self.doc.to_json(indent=2), encoding="utf-8")
            self.undo_stack.setClean()
            self._record_recent_file(str(self._current_file))
            self.statusBar().showMessage(f"已保存：{self._current_file.name}", 4000)
            self._update_window_title()
        except Exception as exc:
            self.banner.show_message(f"保存失败：{exc}", level="error")

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self.undo_stack.isClean() and not getattr(self, "_skip_close_prompt", False):
            box = QMessageBox(self)
            box.setWindowTitle("未保存的更改")
            box.setIcon(QMessageBox.Icon.Question)
            box.setText(f"印章「{self.doc.name}」有尚未保存的修改，关闭前是否保存？")
            save_btn = box.addButton("保存", QMessageBox.ButtonRole.AcceptRole)
            discard_btn = box.addButton("不保存", QMessageBox.ButtonRole.DestructiveRole)
            cancel_btn = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(save_btn)
            box.exec()
            clicked = box.clickedButton()
            if clicked is cancel_btn:
                event.ignore()
                return
            if clicked is save_btn:
                self.save_document()
                if not self.undo_stack.isClean():
                    event.ignore()
                    return
            elif clicked is not discard_btn:
                event.ignore()
                return
        super().closeEvent(event)

    def save_document_as(self) -> None:
        default_name = f"{self.doc.name or '印章'}.json"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "另存为印章项目",
            default_name,
            "印章项目 (*.json)",
        )
        if not path:
            return
        self._current_file = Path(path)
        self.save_document()

    # ------------------------------------------------------------------
    # Export / Clipboard / Word / Minority Keyboard / Help
    # ------------------------------------------------------------------
    def open_export_dialog(self) -> None:
        dlg = ExportDialog(
            self.doc,
            self,
            default_dpi=self.settings.default_export_dpi,
            default_transparent=self.settings.default_transparent_png,
        )
        dlg.exec()

    def copy_transparent_to_clipboard(self) -> None:
        try:
            info = copy_seal_to_clipboard(self.doc, dpi=self.doc.dpi, transparent=True, margin_mm=2.0)
            self.banner.show_message(
                f"已复制透明背景印章到剪贴板（{info.get('width_px', '?')}×{info.get('height_px', '?')} px @ {self.doc.dpi} DPI），"
                f"切换到 Word / WPS 按 Ctrl+V 即可按真实毫米尺寸粘贴！",
                level="success",
                timeout_ms=6000,
            )
        except Exception as exc:
            self.banner.show_message(f"复制到剪贴板失败：{exc}", level="error")

    def insert_to_word_or_wps(self) -> None:
        try:
            ok, msg = insert_into_word_or_wps(self.doc, target="auto", dpi=self.doc.dpi)
            self.banner.show_message(msg, level="success" if ok else "info", timeout_ms=7000)
        except Exception as exc:
            self.banner.show_message(f"插入 Word / WPS 时出错：{exc}", level="error")

    def open_minority_keyboard(self) -> None:
        if self._keyboard_dialog is None:
            self._keyboard_dialog = MinorityKeyboardDialog(
                bundled_fonts=self.bundled_fonts,
                parent=self,
            )
            self._keyboard_dialog.characterClicked.connect(self._on_keyboard_char)
            self._keyboard_dialog.backspaceClicked.connect(self._on_keyboard_backspace)
            self._keyboard_dialog.spaceClicked.connect(lambda: self._on_keyboard_char(" "))
            self._keyboard_dialog.scriptFontRequested.connect(self._on_keyboard_font_requested)
        self._keyboard_dialog.show()
        self._keyboard_dialog.raise_()
        self._keyboard_dialog.activateWindow()

    def _ensure_text_element_selected(self) -> Optional[str]:
        if self._selected_element_id:
            elem = self.doc.get_element(self._selected_element_id)
            if isinstance(elem, (ArcTextElement, HorizTextElement)):
                return elem.id
        for elem in self.doc.elements:
            if isinstance(elem, (ArcTextElement, HorizTextElement)):
                self._selected_element_id = elem.id
                self.canvas.select_element(elem.id)
                self.inspector.set_selected_element(elem.id)
                return elem.id
        return None

    def _on_keyboard_char(self, ch: str) -> None:
        if self._ensure_text_element_selected() is None:
            self.banner.show_message("当前印章没有可编辑的文字元素，请先添加弧形文字或横排文字。", level="info")
            return
        self.canvas.insert_text_at_selected(ch)

    def _on_keyboard_backspace(self) -> None:
        if self._ensure_text_element_selected() is not None:
            self.canvas.backspace_at_selected()

    def _on_keyboard_font_requested(self, font_family: str) -> None:
        elem_id = self._ensure_text_element_selected()
        if elem_id is None:
            self.banner.show_message("请先选中一个文字元素再切换民族字体。", level="info")
            return
        new_doc = self.doc.clone()
        elem = new_doc.get_element(elem_id)
        if not isinstance(elem, (ArcTextElement, HorizTextElement)):
            return
        low = font_family.lower()
        elem.font_family = "蒙文图章体" if low == "?????" else font_family
        if isinstance(elem, HorizTextElement):
            if any(k in low for k in ("uighur", "uyghur", "维")):
                elem.rtl = True
            elif any(k in low for k in ("蒙", "mongol", "?????")):
                elem.vertical = True
        self.commit_document_change(new_doc, f"切换民族字体：{elem.font_family}", selected_after=elem_id)

    def build_help_dialog(self) -> QMessageBox:
        """Create the Help dialog with ONLY an OK button (no useless Cancel button)."""
        dlg = QMessageBox(self)
        dlg.setWindowTitle("使用指南与快捷键")
        dlg.setIcon(QMessageBox.Icon.Information)
        dlg.setText("<b>印章设计大师 快速上手</b>")
        dlg.setInformativeText(
            "• <b>原位编辑</b>：双击画布上的任意文字可直接修改；拖动元素可实时调整位置或环绕半径。<br>"
            "• <b>一键印泥做旧</b>：点击顶部「一键做旧」按钮即可立即查看真实渗墨与纸纹磨损效果。<br>"
            "• <b>透明盖章到 Word / WPS</b>：按 <b>Ctrl+Shift+C</b> 复制透明 PNG，到文档按 Ctrl+V 即可按真实毫米尺寸粘贴。<br>"
            "• <b>拖拽导入</b>：直接拖入 .json 项目、旧版 .yzf / .lyz 模板或 PNG 徽标图片。<br><br>"
            "<b>常用快捷键</b>：<br>"
            "Ctrl+N 新建 ｜ Ctrl+O 打开 ｜ Ctrl+S 保存 ｜ Ctrl+E 导出<br>"
            "Ctrl+Z 撤销 ｜ Ctrl+Y / Ctrl+Shift+Z 重做 ｜ Del 删除选中<br>"
            "Ctrl+Shift+C 复制透明图 ｜ Ctrl+K 民族软键盘 ｜ Ctrl+= / - / 0 / 1 缩放"
        )
        dlg.setStandardButtons(QMessageBox.StandardButton.Ok)
        dlg.button(QMessageBox.StandardButton.Ok).setText("确定")
        return dlg

    def show_help_dialog(self) -> None:
        self.build_help_dialog().exec()

    @staticmethod
    def _assets_dir() -> Path:
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        return base / "assets"

    @classmethod
    def _load_app_icon(cls) -> QIcon:
        assets_dir = cls._assets_dir()
        for name in ("app_icon.ico", "app_icon.png"):
            p = assets_dir / name
            if p.is_file():
                icon = QIcon(str(p))
                if not icon.isNull():
                    return icon
        return QIcon()

    def open_reference_image_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择临摹参考底图（仅画布比对，不导出）",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp);;所有文件 (*.*)",
        )
        if path:
            self.load_reference_image(path)

    def load_reference_image(self, path_str: str) -> bool:
        self.root_stack.setCurrentIndex(1)
        ok = self.canvas.set_reference_image(path_str)
        if not ok:
            self.banner.show_message(f"无法读取参考底图：{Path(path_str).name}", level="error")
            return False
        state = self.canvas.get_reference_state()
        self.inspector.sync_reference_state(state)
        self.toggle_reference_action.blockSignals(True)
        self.toggle_reference_action.setEnabled(True)
        self.toggle_reference_action.setChecked(True)
        self.toggle_reference_action.blockSignals(False)
        self.clear_reference_action.setEnabled(True)
        self.banner.show_message(
            f"已加载参考底图「{Path(path_str).name}」（仅用于画布比对，导出或复制到 Word 时不会包含底图）",
            level="info",
            timeout_ms=6500,
        )
        return True

    def clear_reference_image(self) -> None:
        self.canvas.clear_reference_image()
        state = self.canvas.get_reference_state()
        self.inspector.sync_reference_state(state)
        self.toggle_reference_action.blockSignals(True)
        self.toggle_reference_action.setChecked(False)
        self.toggle_reference_action.setEnabled(False)
        self.toggle_reference_action.blockSignals(False)
        self.clear_reference_action.setEnabled(False)
        self.statusBar().showMessage("已清除参考底图", 3000)

    def _on_toggle_reference_visible(self, visible: bool) -> None:
        self.canvas.set_reference_options(visible=bool(visible))
        self.inspector.sync_reference_state(self.canvas.get_reference_state())

    def _on_reference_options_changed(self, opts: dict) -> None:
        self.canvas.set_reference_options(
            visible=opts.get("visible"),
            opacity=opts.get("opacity"),
            scale_pct=opts.get("scale_pct"),
            offset_x_mm=opts.get("offset_x_mm"),
            offset_y_mm=opts.get("offset_y_mm"),
            rotation_deg=opts.get("rotation_deg"),
            on_top=opts.get("on_top"),
        )
        self.toggle_reference_action.blockSignals(True)
        self.toggle_reference_action.setChecked(bool(opts.get("visible", True)))
        self.toggle_reference_action.blockSignals(False)

    def show_agreement_dialog(self) -> None:
        dlg = UserAgreementDialog(settings=self.settings, read_only=True, parent=self)
        dlg.exec()

    def show_about_dialog(self) -> None:
        dlg = QMessageBox(self)
        dlg.setWindowTitle("关于印章设计大师")
        png_path = self._assets_dir() / "app_icon.png"
        if png_path.is_file():
            pix = QPixmap(str(png_path)).scaled(
                72,
                72,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            dlg.setIconPixmap(pix)
        else:
            dlg.setIcon(QMessageBox.Icon.Information)
        dlg.setText("<b>印章设计大师 v1.0</b>")
        dlg.setInformativeText(
            "现代化高清矢量印章设计工作室，面向学习排版与个人艺术章创作。<br>"
            "• 内置精选印章模板墙、去白底徽标图库与旧版印章模板兼容解析。<br>"
            "• 支持毫米级矢量排版、一键印泥做旧、边线防伪纹、蒙/藏/维/彝文字排版与透明图一键粘贴。"
        )
        dlg.setStandardButtons(QMessageBox.StandardButton.Ok)
        dlg.button(QMessageBox.StandardButton.Ok).setText("确定")
        dlg.exec()
