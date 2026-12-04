"""Preferences & onboarding reset dialog for NetSeal-Next."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.theme import make_svg_icon

if TYPE_CHECKING:
    from core.settings import AppSettings


_DPI_CHOICES: tuple[tuple[int, str], ...] = (
    (300, "300 dpi（常规办公 / 屏幕查看）"),
    (600, "600 dpi（高清推荐 · Word/WPS 精准毫米）"),
    (1200, "1200 dpi（印刷级超清）"),
)


class SettingsDialog(QDialog):
    """Studio preferences dialog with startup, onboarding reset, export defaults, and recent files."""

    restartOnboardingRequested = Signal()

    def __init__(
        self,
        settings: "AppSettings",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self.setWindowTitle("偏好设置")
        self.setMinimumWidth(460)
        self.setAccessibleName("偏好设置对话框")

        self._build_ui()
        self._load_from_settings()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # --- Section 1: Startup & Onboarding ---
        startup_group = QGroupBox("启动与新手引导", self)
        startup_layout = QVBoxLayout(startup_group)
        startup_layout.setSpacing(10)

        self.show_welcome_cb = QCheckBox("启动时显示「快速开始模板墙」", startup_group)
        self.show_welcome_cb.setAccessibleName("启动时显示快速开始模板墙")
        startup_layout.addWidget(self.show_welcome_cb)

        tour_row = QHBoxLayout()
        tour_row.setSpacing(10)
        self.onboarding_status_lbl = QLabel("", startup_group)
        self.onboarding_status_lbl.setProperty("role", "muted")
        tour_row.addWidget(self.onboarding_status_lbl, 1)

        self.restart_tour_btn = QPushButton("重新开启新手引导", startup_group)
        self.restart_tour_btn.setIcon(make_svg_icon("help", "#B91C1C", 16))
        self.restart_tour_btn.setProperty("variant", "soft")
        self.restart_tour_btn.setAccessibleName("重新开启新手引导")
        self.restart_tour_btn.setToolTip("重置引导状态并立即在工作区启动 5 步交互式新手引导")
        self.restart_tour_btn.clicked.connect(self._on_restart_onboarding)
        tour_row.addWidget(self.restart_tour_btn)
        startup_layout.addLayout(tour_row)

        root.addWidget(startup_group)

        # --- Section 2: Export Defaults ---
        export_group = QGroupBox("导出默认参数", self)
        export_form = QFormLayout(export_group)
        export_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        export_form.setSpacing(10)

        self.default_dpi_combo = QComboBox(export_group)
        self.default_dpi_combo.setAccessibleName("默认导出分辨率 DPI")
        for dpi_val, label in _DPI_CHOICES:
            self.default_dpi_combo.addItem(label, dpi_val)
        export_form.addRow("默认导出 DPI：", self.default_dpi_combo)

        self.default_transparent_cb = QCheckBox(
            "默认导出透明背景 PNG（推荐用于 Word/WPS）",
            export_group,
        )
        self.default_transparent_cb.setAccessibleName("默认导出透明背景 PNG")
        export_form.addRow("", self.default_transparent_cb)

        root.addWidget(export_group)

        # --- Section 3: Recent Files ---
        recent_group = QGroupBox("最近打开记录", self)
        recent_row = QHBoxLayout(recent_group)
        recent_row.setSpacing(10)

        self.recent_count_lbl = QLabel("", recent_group)
        self.recent_count_lbl.setProperty("role", "muted")
        recent_row.addWidget(self.recent_count_lbl, 1)

        self.clear_recent_btn = QPushButton("清空最近记录", recent_group)
        self.clear_recent_btn.setIcon(make_svg_icon("trash", "#334155", 16))
        self.clear_recent_btn.setAccessibleName("清空最近打开记录")
        self.clear_recent_btn.clicked.connect(self._on_clear_recent)
        recent_row.addWidget(self.clear_recent_btn)

        root.addWidget(recent_group)

        root.addStretch(1)

        # --- Dialog Footer ---
        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addStretch(1)

        self.cancel_btn = QPushButton("取消", self)
        self.cancel_btn.setAccessibleName("取消设置")
        self.cancel_btn.clicked.connect(self.reject)
        footer.addWidget(self.cancel_btn)

        self.ok_btn = QPushButton("确定", self)
        self.ok_btn.setProperty("variant", "primary")
        self.ok_btn.setDefault(True)
        self.ok_btn.setAccessibleName("保存并应用偏好设置")
        self.ok_btn.clicked.connect(self.accept)
        footer.addWidget(self.ok_btn)

        root.addLayout(footer)

    def _load_from_settings(self) -> None:
        self.show_welcome_cb.setChecked(bool(self._settings.show_welcome_on_startup))

        completed = bool(self._settings.onboarding_completed)
        self.onboarding_status_lbl.setText(
            "新手引导状态：已完成" if completed else "新手引导状态：下次进入画布自动开启"
        )

        target_dpi = int(self._settings.default_export_dpi)
        matched_idx = 1  # default 600 dpi
        for i in range(self.default_dpi_combo.count()):
            if int(self.default_dpi_combo.itemData(i)) == target_dpi:
                matched_idx = i
                break
        self.default_dpi_combo.setCurrentIndex(matched_idx)

        self.default_transparent_cb.setChecked(bool(self._settings.default_transparent_png))
        self._refresh_recent_label()

    def _refresh_recent_label(self) -> None:
        count = len(self._settings.recent_files)
        self.recent_count_lbl.setText(f"当前已保存 {count} 条最近打开文件记录")
        self.clear_recent_btn.setEnabled(count > 0)

    def _save_to_settings(self) -> None:
        self._settings.show_welcome_on_startup = self.show_welcome_cb.isChecked()
        dpi_val = self.default_dpi_combo.currentData()
        if dpi_val is not None:
            self._settings.default_export_dpi = int(dpi_val)
        self._settings.default_transparent_png = self.default_transparent_cb.isChecked()
        self._settings.sync()

    def _on_clear_recent(self) -> None:
        self._settings.clear_recent_files()
        self._settings.sync()
        self._refresh_recent_label()

    def _on_restart_onboarding(self) -> None:
        self._save_to_settings()
        self._settings.reset_onboarding()
        self._settings.sync()
        self.restartOnboardingRequested.emit()
        super().accept()

    def accept(self) -> None:
        self._save_to_settings()
        super().accept()
