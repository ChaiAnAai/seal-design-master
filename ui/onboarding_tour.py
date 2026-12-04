"""Interactive spotlight onboarding tour overlay for NetSeal-Next."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


@dataclass
class TourStep:
    """Single step definition for the spotlight onboarding tour."""

    key: str
    title: str
    description: str
    tip: str = ""
    target_getter: Optional[Callable[[], Optional[QWidget]]] = None
    on_enter: Optional[Callable[[], None]] = None


class OnboardingTourOverlay(QWidget):
    """Dimmed spotlight coachmark overlay tracking live widget targets inside its parent."""

    tourFinished = Signal(bool)

    _CARD_WIDTH = 348
    _SPOTLIGHT_PAD = 6
    _EDGE_MARGIN = 16

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("OnboardingTourOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAutoFillBackground(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("新手引导蒙层")

        self._steps: list[TourStep] = []
        self._index: int = -1
        self._active: bool = False
        self._spotlight_rect: Optional[QRect] = None

        self._build_card()
        self.hide()

        if parent is not None:
            parent.installEventFilter(self)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self, steps: list[TourStep]) -> None:
        if not steps:
            self.finish(completed=True)
            return
        self._steps = list(steps)
        self._active = True
        self._index = 0
        self._sync_geometry_to_parent()
        self.show()
        self.raise_()
        self._apply_current_step()
        self.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def next_step(self) -> None:
        if not self._active:
            return
        if self._index + 1 >= len(self._steps):
            self.finish(completed=True)
            return
        self._index += 1
        self._apply_current_step()

    def prev_step(self) -> None:
        if not self._active:
            return
        if self._index > 0:
            self._index -= 1
            self._apply_current_step()

    def finish(self, completed: bool = True) -> None:
        was_active = self._active
        self._active = False
        self._spotlight_rect = None
        self.hide()
        if was_active:
            self.tourFinished.emit(bool(completed))

    def current_index(self) -> int:
        return self._index

    def is_active(self) -> bool:
        return self._active

    # ------------------------------------------------------------------
    # Card UI Construction
    # ------------------------------------------------------------------

    def _build_card(self) -> None:
        self._card = QFrame(self)
        self._card.setObjectName("OnboardingCoachCard")
        self._card.setFixedWidth(self._CARD_WIDTH)
        self._card.setStyleSheet(
            """
            QFrame#OnboardingCoachCard {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 12px;
            }
            """
        )

        shadow = QGraphicsDropShadowEffect(self._card)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(15, 23, 42, 72))
        self._card.setGraphicsEffect(shadow)

        vbox = QVBoxLayout(self._card)
        vbox.setContentsMargins(18, 16, 18, 16)
        vbox.setSpacing(10)

        # Header row: step pill + progress dots
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self._step_pill = QLabel("", self._card)
        self._step_pill.setStyleSheet(
            "background-color: #FEF2F2; color: #B91C1C; border: 1px solid #FECACA; "
            "border-radius: 10px; padding: 2px 10px; font-size: 8.5pt; font-weight: 600;"
        )
        top_row.addWidget(self._step_pill)
        top_row.addStretch(1)

        self._dots_host = QWidget(self._card)
        self._dots_host.setStyleSheet("background: transparent;")
        self._dots_layout = QHBoxLayout(self._dots_host)
        self._dots_layout.setContentsMargins(0, 0, 0, 0)
        self._dots_layout.setSpacing(5)
        top_row.addWidget(self._dots_host)
        vbox.addLayout(top_row)

        # Title
        self._title_lbl = QLabel("", self._card)
        self._title_lbl.setWordWrap(True)
        self._title_lbl.setStyleSheet(
            "font-size: 11.5pt; font-weight: 700; color: #0F172A; background: transparent;"
        )
        vbox.addWidget(self._title_lbl)

        # Description
        self._desc_lbl = QLabel("", self._card)
        self._desc_lbl.setWordWrap(True)
        self._desc_lbl.setStyleSheet(
            "font-size: 9.5pt; color: #334155; line-height: 1.45; background: transparent;"
        )
        vbox.addWidget(self._desc_lbl)

        # Optional tip box
        self._tip_lbl = QLabel("", self._card)
        self._tip_lbl.setWordWrap(True)
        self._tip_lbl.setStyleSheet(
            "background-color: #FFFBEB; color: #92400E; border: 1px solid #FDE68A; "
            "border-radius: 8px; padding: 7px 10px; font-size: 8.5pt;"
        )
        vbox.addWidget(self._tip_lbl)

        # Footer buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self._btn_skip = QPushButton("跳过引导", self._card)
        self._btn_skip.setProperty("variant", "ghost")
        self._btn_skip.setAccessibleName("跳过新手引导")
        self._btn_skip.clicked.connect(lambda: self.finish(completed=False))
        btn_row.addWidget(self._btn_skip)

        btn_row.addStretch(1)

        self._btn_prev = QPushButton("上一步", self._card)
        self._btn_prev.setAccessibleName("上一步")
        self._btn_prev.clicked.connect(self.prev_step)
        btn_row.addWidget(self._btn_prev)

        self._btn_next = QPushButton("下一步", self._card)
        self._btn_next.setProperty("variant", "primary")
        self._btn_next.setAccessibleName("下一步")
        self._btn_next.clicked.connect(self.next_step)
        btn_row.addWidget(self._btn_next)

        vbox.addLayout(btn_row)

    # ------------------------------------------------------------------
    # Step & Positioning Logic
    # ------------------------------------------------------------------

    def _sync_geometry_to_parent(self) -> None:
        parent = self.parentWidget()
        if parent is not None:
            self.setGeometry(parent.rect())

    def _apply_current_step(self) -> None:
        if not self._active or not (0 <= self._index < len(self._steps)):
            return
        step = self._steps[self._index]
        if step.on_enter is not None:
            try:
                step.on_enter()
            except Exception:
                pass

        total = len(self._steps)
        self._step_pill.setText(f"新手引导 · 第 {self._index + 1} / {total} 步")
        self._title_lbl.setText(step.title)
        self._desc_lbl.setText(step.description)

        if step.tip:
            self._tip_lbl.setText(f"小贴士：{step.tip}")
            self._tip_lbl.show()
        else:
            self._tip_lbl.hide()

        self._rebuild_dots(total, self._index)

        self._btn_prev.setEnabled(self._index > 0)
        self._btn_prev.setVisible(self._index > 0)

        is_last = self._index == total - 1
        self._btn_next.setText("开始制作 ✓" if is_last else "下一步")
        self._btn_next.setAccessibleName("完成新手引导并开始制作" if is_last else "下一步")

        self._update_spotlight_and_card()

    def _rebuild_dots(self, total: int, current: int) -> None:
        while self._dots_layout.count():
            item = self._dots_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        for i in range(total):
            dot = QLabel(self._dots_host)
            if i == current:
                dot.setFixedSize(16, 6)
                dot.setStyleSheet("background-color: #D92626; border-radius: 3px;")
            elif i < current:
                dot.setFixedSize(6, 6)
                dot.setStyleSheet("background-color: #FCA5A5; border-radius: 3px;")
            else:
                dot.setFixedSize(6, 6)
                dot.setStyleSheet("background-color: #CBD5E1; border-radius: 3px;")
            self._dots_layout.addWidget(dot)

    def _resolve_target_rect(self) -> Optional[QRect]:
        if not (0 <= self._index < len(self._steps)):
            return None
        getter = self._steps[self._index].target_getter
        if getter is None:
            return None
        try:
            target = getter()
        except Exception:
            return None
        if target is None:
            return None
        try:
            if not target.isVisible() or target.width() <= 2 or target.height() <= 2:
                return None
            top_left = self.mapFromGlobal(target.mapToGlobal(QPoint(0, 0)))
            raw = QRect(top_left, target.size())
        except RuntimeError:
            return None

        padded = raw.adjusted(
            -self._SPOTLIGHT_PAD,
            -self._SPOTLIGHT_PAD,
            self._SPOTLIGHT_PAD,
            self._SPOTLIGHT_PAD,
        )
        bounds = self.rect().adjusted(4, 4, -4, -4)
        clipped = padded.intersected(bounds)
        if clipped.isEmpty():
            return None
        return clipped

    def _update_spotlight_and_card(self) -> None:
        self._sync_geometry_to_parent()
        self._spotlight_rect = self._resolve_target_rect()

        self._card.adjustSize()
        card_w = self._card.width()
        card_h = max(self._card.height(), self._card.sizeHint().height())
        self._card.resize(card_w, card_h)

        margin = self._EDGE_MARGIN
        gap = 14
        pw = max(self.width(), card_w + 2 * margin)
        ph = max(self.height(), card_h + 2 * margin)

        if self._spotlight_rect is None:
            cx = (pw - card_w) // 2
            cy = (ph - card_h) // 2
        else:
            sr = self._spotlight_rect
            # Try right -> left -> below -> above -> center fallback
            if sr.right() + gap + card_w + margin <= pw:
                cx = sr.right() + gap
                cy = sr.center().y() - card_h // 2
            elif sr.left() - gap - card_w >= margin:
                cx = sr.left() - gap - card_w
                cy = sr.center().y() - card_h // 2
            elif sr.bottom() + gap + card_h + margin <= ph:
                cx = sr.center().x() - card_w // 2
                cy = sr.bottom() + gap
            elif sr.top() - gap - card_h >= margin:
                cx = sr.center().x() - card_w // 2
                cy = sr.top() - gap - card_h
            else:
                cx = (pw - card_w) // 2
                cy = (ph - card_h) // 2

        cx = max(margin, min(pw - card_w - margin, cx))
        cy = max(margin, min(ph - card_h - margin, cy))
        self._card.move(cx, cy)
        self.update()

    # ------------------------------------------------------------------
    # Qt Events & Painting
    # ------------------------------------------------------------------

    def eventFilter(self, watched, event: QEvent) -> bool:
        if watched is self.parentWidget() and self._active:
            if event.type() in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.LayoutRequest):
                self._update_spotlight_and_card()
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self._active:
            super().keyPressEvent(event)
            return
        if event.key() == Qt.Key.Key_Escape:
            self.finish(completed=False)
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Right, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.next_step()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Left:
            self.prev_step()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        if not self._active:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        backdrop_path = QPainterPath()
        backdrop_path.setFillRule(Qt.FillRule.OddEvenFill)
        backdrop_path.addRect(QRectF(self.rect()))

        if self._spotlight_rect is not None:
            spot_f = QRectF(self._spotlight_rect)
            backdrop_path.addRoundedRect(spot_f, 10.0, 10.0)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(15, 23, 42, 143))  # rgba(15, 23, 42, 0.56)
        painter.drawPath(backdrop_path)

        if self._spotlight_rect is not None:
            spot_f = QRectF(self._spotlight_rect)
            # Crisp white halo + crimson studio accent ring
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(255, 255, 255, 230), 3.0))
            painter.drawRoundedRect(spot_f, 10.0, 10.0)
            painter.setPen(QPen(QColor("#D92626"), 1.8))
            painter.drawRoundedRect(spot_f.adjusted(-1.0, -1.0, 1.0, 1.0), 11.0, 11.0)

        painter.end()
