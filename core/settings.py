"""Persistent user preferences backed by Qt QSettings for NetSeal-Next."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSettings


MAX_RECENT_FILES = 8
AGREEMENT_VERSION = "1.0"


class AppSettings:
    """Thin typed wrapper over QSettings for startup, onboarding, export defaults, and recent files."""

    ORG_NAME = "NetSeal-Next"
    APP_NAME = "SealStudio"

    KEY_ONBOARDING_COMPLETED = "onboarding/completed"
    KEY_SHOW_WELCOME = "startup/show_welcome_gallery"
    KEY_DEFAULT_DPI = "export/default_dpi"
    KEY_DEFAULT_TRANSPARENT = "export/default_transparent_png"
    KEY_RECENT_FILES = "files/recent"
    KEY_AGREEMENT_VERSION = "legal/agreement_accepted_version"
    KEY_AGREEMENT_ACCEPTED_AT = "legal/agreement_accepted_at"

    def __init__(self, qsettings: Optional[QSettings] = None) -> None:
        self._qs: QSettings = (
            qsettings
            if qsettings is not None
            else QSettings(self.ORG_NAME, self.APP_NAME)
        )

    @staticmethod
    def _parse_bool(value: object, default: bool) -> bool:
        if isinstance(value, bool):
            return value
        if value is None:
            return default
        if isinstance(value, (int, float)):
            return bool(value)
        text = str(value).strip().lower()
        if text in ("1", "true", "yes", "on"):
            return True
        if text in ("0", "false", "no", "off"):
            return False
        return default

    @property
    def onboarding_completed(self) -> bool:
        return self._parse_bool(
            self._qs.value(self.KEY_ONBOARDING_COMPLETED, False), False
        )

    @onboarding_completed.setter
    def onboarding_completed(self, value: bool) -> None:
        self._qs.setValue(self.KEY_ONBOARDING_COMPLETED, bool(value))
        self.sync()

    @property
    def show_welcome_on_startup(self) -> bool:
        return self._parse_bool(
            self._qs.value(self.KEY_SHOW_WELCOME, True), True
        )

    @show_welcome_on_startup.setter
    def show_welcome_on_startup(self, value: bool) -> None:
        self._qs.setValue(self.KEY_SHOW_WELCOME, bool(value))
        self.sync()

    @property
    def default_export_dpi(self) -> int:
        raw = self._qs.value(self.KEY_DEFAULT_DPI, 600)
        try:
            dpi = int(raw)
        except (TypeError, ValueError):
            dpi = 600
        return max(72, min(2400, dpi))

    @default_export_dpi.setter
    def default_export_dpi(self, value: int) -> None:
        dpi = max(72, min(2400, int(value)))
        self._qs.setValue(self.KEY_DEFAULT_DPI, dpi)
        self.sync()

    @property
    def default_transparent_png(self) -> bool:
        return self._parse_bool(
            self._qs.value(self.KEY_DEFAULT_TRANSPARENT, True), True
        )

    @default_transparent_png.setter
    def default_transparent_png(self, value: bool) -> None:
        self._qs.setValue(self.KEY_DEFAULT_TRANSPARENT, bool(value))
        self.sync()

    @property
    def recent_files(self) -> list[str]:
        raw = self._qs.value(self.KEY_RECENT_FILES, [])
        if raw is None:
            return []
        if isinstance(raw, str):
            items = [raw] if raw.strip() else []
        elif isinstance(raw, (list, tuple)):
            items = [str(x).strip() for x in raw if str(x).strip()]
        else:
            items = []
        return items[:MAX_RECENT_FILES]

    @recent_files.setter
    def recent_files(self, paths: list[str]) -> None:
        cleaned: list[str] = []
        seen_norm: set[str] = set()
        for item in paths:
            s = str(item).strip()
            if not s:
                continue
            norm = s.lower()
            if norm in seen_norm:
                continue
            seen_norm.add(norm)
            cleaned.append(s)
            if len(cleaned) >= MAX_RECENT_FILES:
                break
        self._qs.setValue(self.KEY_RECENT_FILES, cleaned)
        self.sync()

    def add_recent_file(self, path: str | Path) -> None:
        p_str = str(path).strip()
        if not p_str:
            return
        current = [x for x in self.recent_files if x.lower() != p_str.lower()]
        current.insert(0, p_str)
        self.recent_files = current[:MAX_RECENT_FILES]

    def clear_recent_files(self) -> None:
        self._qs.setValue(self.KEY_RECENT_FILES, [])
        self.sync()

    def reset_onboarding(self) -> None:
        self.onboarding_completed = False

    @property
    def agreement_accepted_version(self) -> str:
        raw = self._qs.value(self.KEY_AGREEMENT_VERSION, "")
        return str(raw).strip() if raw is not None else ""

    @property
    def agreement_accepted_at(self) -> str:
        raw = self._qs.value(self.KEY_AGREEMENT_ACCEPTED_AT, "")
        return str(raw).strip() if raw is not None else ""

    def has_accepted_agreement(self, version: str = AGREEMENT_VERSION) -> bool:
        return self.agreement_accepted_version == str(version).strip()

    def accept_agreement(self, version: str = AGREEMENT_VERSION) -> None:
        self._qs.setValue(self.KEY_AGREEMENT_VERSION, str(version).strip())
        self._qs.setValue(
            self.KEY_AGREEMENT_ACCEPTED_AT,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
        self.sync()

    def reset_agreement(self) -> None:
        self._qs.setValue(self.KEY_AGREEMENT_VERSION, "")
        self._qs.setValue(self.KEY_AGREEMENT_ACCEPTED_AT, "")
        self.sync()

    def sync(self) -> None:
        self._qs.sync()
