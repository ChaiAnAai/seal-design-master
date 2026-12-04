"""Mandatory first-launch User Agreement & Legal Compliance Gate with 30s active reading and scroll speed limit."""

from __future__ import annotations

import math
from pathlib import Path
import sys
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QKeyEvent, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from core.settings import AGREEMENT_VERSION, AppSettings

DEFAULT_REQUIRED_SECONDS = 30
_TICK_INTERVAL_MS = 100
_WHEEL_MAX_STEP_PX = 34
_KEY_MAX_STEP_PX = 36


AGREEMENT_HTML = """
<div style="font-family:'Microsoft YaHei UI','Segoe UI',sans-serif; color:#1E293B; line-height:1.78; font-size:13.5px;">

  <div style="background:#FEF2F2; border:1.5px solid #FCA5A5; border-left:5px solid #DC2626; border-radius:8px; padding:12px 14px; margin-bottom:16px;">
    <div style="color:#B91C1C; font-weight:700; font-size:14.5px; margin-bottom:6px;">
      ⚠ 核心合规红线提示（请务必认真阅读）
    </div>
    <ol style="margin:0; padding-left:18px; color:#7F1D1D;">
      <li style="margin-bottom:5px;"><b>合法用途限定</b>：本软件仅限用于<b>个人艺术章创作、书法篆刻/平面排版学习、个人藏书印/文创闲章设计</b>，以及取得书面合法授权的内部设计打样。</li>
      <li style="margin-bottom:5px;"><b>严禁伪造任何印章</b>：绝对禁止使用本软件伪造、变造任何国家机关、公司企业、事业单位、人民团体、金融机构、学校医院等组织的公章、合同章、财务章、发票章、法人章或其他具有法律效力的印章。</li>
      <li><b>自担全部法律责任</b>：伪造、变造印章属严重违法犯罪行为，最高可依据《中华人民共和国刑法》第 280 条追究刑事责任。一切违规使用所引发的民事、行政及刑事责任均由使用者本人独立承担。</li>
    </ol>
  </div>

  <h3 style="color:#0F172A; font-size:15px; margin:16px 0 6px 0; border-bottom:1px solid #E2E8F0; padding-bottom:4px;">
    一、软件定位与图形性质声明
  </h3>
  <p style="margin:6px 0;">
    1. <b>学习与个人艺术创作定位</b>：《印章设计大师》（以下简称“本软件”）是一款完全运行于用户本地设备的离线矢量图形排版工具，旨在辅助用户学习环形文字排版、传统印章美学构图、少数民族文字排布，以及进行个人艺术章、藏书印、个人闲章、教学演示图例等合法创作。
  </p>
  <p style="margin:6px 0;">
    2. <b>不具备法定电子签章效力</b>：本软件所导出的 PNG、SVG 等文件<b>仅为普通平面图形</b>，不具备《中华人民共和国电子签名法》规定的可靠电子签名法律效力，亦非经公安机关备案或经合法电子认证服务机构（CA）签发的有效电子印章，不得替代真实合法的实体印章或合规电子签章用于任何对外发生法律效力的文件。
  </p>

  <h3 style="color:#0F172A; font-size:15px; margin:16px 0 6px 0; border-bottom:1px solid #E2E8F0; padding-bottom:4px;">
    二、严格禁止的行为（合规红线）
  </h3>
  <p style="margin:6px 0;">使用本软件期间，您明确承诺<b>绝对不得</b>从事以下任何行为：</p>
  <ul style="margin:6px 0; padding-left:20px;">
    <li style="margin-bottom:6px;"><b>禁止伪造、变造国家机关与特定机构印章</b>：严禁制作、仿冒任何国家行政机关、司法机关、税务海关、市场监管、武装部队、公立院校、医疗卫生机构、检验检测鉴定机构或人民团体的印章及各类专用章。</li>
    <li style="margin-bottom:6px;"><b>禁止未经书面合法授权制作任何单位或他人印章</b>：严禁在未取得对应主体真实、合法、书面授权的情况下，擅自制作任何公司、企业、个体工商户、事业单位、社会组织的公章、合同专用章、财务专用章、发票专用章、业务章或法定代表人名章。</li>
    <li style="margin-bottom:6px;"><b>禁止用于虚假证明与非法欺诈活动</b>：严禁将本软件生成的任何图形用于伪造合同、虚开发票或收据、伪造证明/公文/学历/资信或体检报告、招投标造假、金融借贷诈骗、冒充官方或他人名义对外发布声明等一切违法违规或损害他人合法权益的活动。</li>
    <li style="margin-bottom:6px;"><b>禁止违规使用受保护标志及侵害第三方权利</b>：严禁违反《中华人民共和国国徽法》《中国共产党党徽党旗条例》等相关法律法规违规使用受保护标志；严禁侵害他人的商标权、著作权、企业名称权、姓名权或其他合法权益。</li>
  </ul>

  <h3 style="color:#0F172A; font-size:15px; margin:16px 0 6px 0; border-bottom:1px solid #E2E8F0; padding-bottom:4px;">
    三、法律后果明确告知
  </h3>
  <p style="margin:6px 0;">您已充分知悉并理解伪造、变造或非法使用印章的严重法律后果：</p>
  <ul style="margin:6px 0; padding-left:20px;">
    <li style="margin-bottom:6px;">依据《中华人民共和国治安管理处罚法》相关规定，伪造、变造或者买卖国家机关、人民团体、企业、事业单位或者其他组织的公文、证件、证明文件、印章的，公安机关可依法处以<b>行政拘留并处罚款</b>。</li>
    <li style="margin-bottom:6px;">依据《中华人民共和国刑法》第 280 条规定，伪造、变造、买卖国家机关印章的，处<b>三年以下有期徒刑、拘役、管制或者剥夺政治权利，并处罚金；情节严重的，处三年以上十年以下有期徒刑，并处罚金</b>；伪造公司、企业、事业单位、人民团体印章的，处<b>三年以下有期徒刑、拘役、管制或者剥夺政治权利，并处罚金</b>。</li>
    <li style="margin-bottom:6px;">如同时涉及诈骗、合同诈骗、虚开发票等其他违法犯罪行为的，还将依法从重处罚或数罪并罚。</li>
  </ul>

  <h3 style="color:#0F172A; font-size:15px; margin:16px 0 6px 0; border-bottom:1px solid #E2E8F0; padding-bottom:4px;">
    四、本地离线运行与责任归属
  </h3>
  <p style="margin:6px 0;">
    1. <b>本地离线运行</b>：本软件为纯本地离线桌面工具，不连接远程服务器，不收集、不上传、亦不审核您在本地输入的文字、导入的模板及导出的图像。
  </p>
  <p style="margin:6px 0;">
    2. <b>独立承担全部责任</b>：您是本软件全部操作及生成内容的唯一实施者与责任主体。因您违反本协议或国家法律法规使用本软件而引发的一切后果（包括但不限于刑事追责、行政处罚、民事赔偿及第三方索赔），<b>均由您本人独立承担全部责任</b>；软件作者及分发方不承担任何连带责任。
  </p>
  <p style="margin:6px 0;">
    3. <b>依法配合义务</b>：如发生涉嫌违法犯罪的使用情形，软件开发者及分发方将严格依法配合司法机关及监管部门的相关调查工作。
  </p>

  <h3 style="color:#0F172A; font-size:15px; margin:16px 0 6px 0; border-bottom:1px solid #E2E8F0; padding-bottom:4px;">
    五、协议确认与生效
  </h3>
  <p style="margin:6px 0;">
    1. 点击下方“同意并承诺合法使用”按钮，即表示您确认自己已年满 18 周岁（或已在法定监护人知情同意下使用），已逐条完整阅读并充分理解本协议全部条款，自愿作出合法合规使用承诺。
  </p>
  <p style="margin:6px 0;">
    2. 如您不同意本协议中的任何内容，请立即点击“拒绝并退出”，停止使用并自行删除本软件。本协议当前版本为 <b>v1.0</b>，如后续协议版本更新，软件将提示您重新阅读确认。
  </p>

  <div style="margin-top:14px; padding:10px 12px; background:#F8FAFC; border:1px dashed #CBD5E1; border-radius:6px; color:#475569; font-size:12.5px; text-align:center;">
    —— 协议全文已阅读完毕，请等待倒计时结束后勾选下方合规承诺 ——
  </div>
</div>
"""


class _RateLimitedAgreementBrowser(QTextBrowser):
    """QTextBrowser enforcing a smooth downward scroll speed ceiling while allowing free upward scroll."""

    scrollThrottled = Signal()
    reachedBottomChanged = Signal(bool)

    def __init__(
        self,
        *,
        rate_limited: bool = True,
        target_scroll_seconds: float = 26.0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._rate_limited: bool = bool(rate_limited)
        self._target_scroll_seconds: float = max(1.0, float(target_scroll_seconds))
        self._allowed_scroll_max: float = 0.0
        self._clamping: bool = False
        self._reached_bottom: bool = not self._rate_limited

        self.setReadOnly(True)
        self.setOpenExternalLinks(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.verticalScrollBar().valueChanged.connect(self._on_scrollbar_value_changed)

    @property
    def rate_limited(self) -> bool:
        return self._rate_limited

    @property
    def reached_bottom(self) -> bool:
        return self._reached_bottom

    @property
    def allowed_scroll_max(self) -> float:
        return self._allowed_scroll_max

    def max_downward_px_per_sec(self) -> float:
        sb_max = max(0, self.verticalScrollBar().maximum())
        if sb_max <= 0:
            return 30.0
        # Spread total scrollable distance cleanly across target_scroll_seconds (~26s for a 30s gate)
        return max(18.0, sb_max / self._target_scroll_seconds)

    def advance_allowed_scroll(self, delta_seconds: float) -> None:
        """Unlock additional downward scroll distance proportionally to active reading time."""
        if not self._rate_limited or delta_seconds <= 0.0:
            return
        sb = self.verticalScrollBar()
        sb_max = max(0, sb.maximum())
        if sb_max <= 0:
            self._set_reached_bottom(True)
            return
        increment = self.max_downward_px_per_sec() * float(delta_seconds)
        self._allowed_scroll_max = min(float(sb_max), self._allowed_scroll_max + increment)
        self._check_bottom_reached()

    def _set_reached_bottom(self, flag: bool) -> None:
        if flag != self._reached_bottom:
            self._reached_bottom = flag
            self.reachedBottomChanged.emit(flag)

    def _check_bottom_reached(self) -> None:
        sb = self.verticalScrollBar()
        sb_max = sb.maximum()
        if sb_max <= 0:
            self._set_reached_bottom(True)
            return
        if not self._rate_limited:
            if sb.value() >= sb_max - 4:
                self._set_reached_bottom(True)
            return
        # Must BOTH unlock frontier to bottom AND actually scroll scrollbar to bottom
        if self._allowed_scroll_max >= sb_max - 4 and sb.value() >= sb_max - 4:
            self._set_reached_bottom(True)

    def _clamp_downward(self, target_val: int) -> tuple[int, bool]:
        sb_max = max(0, self.verticalScrollBar().maximum())
        clamped = max(0, min(sb_max, int(target_val)))
        if not self._rate_limited:
            return clamped, False
        limit = int(math.floor(self._allowed_scroll_max))
        if clamped > limit:
            return limit, True
        return clamped, False

    def _on_scrollbar_value_changed(self, value: int) -> None:
        if self._clamping:
            return
        if self._rate_limited:
            limit = int(math.floor(self._allowed_scroll_max))
            if value > limit:
                self._clamping = True
                try:
                    self.verticalScrollBar().setValue(limit)
                finally:
                    self._clamping = False
                self.scrollThrottled.emit()
                return
        self._check_bottom_reached()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if not self._rate_limited:
            super().wheelEvent(event)
            return
        delta_y = event.angleDelta().y()
        if delta_y == 0:
            delta_y = event.pixelDelta().y()
        if delta_y > 0:
            # Upward scrolling is always free so users can re-read earlier clauses anytime
            super().wheelEvent(event)
            return
        if delta_y < 0:
            sb = self.verticalScrollBar()
            desired = sb.value() + _WHEEL_MAX_STEP_PX
            clamped, was_throttled = self._clamp_downward(desired)
            if clamped != sb.value():
                self._clamping = True
                try:
                    sb.setValue(clamped)
                finally:
                    self._clamping = False
                self._check_bottom_reached()
            if was_throttled:
                self.scrollThrottled.emit()
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self._rate_limited:
            super().keyPressEvent(event)
            return
        key = event.key()
        if key == Qt.Key.Key_End:
            # Block instant jump to bottom via End / Ctrl+End
            self.scrollThrottled.emit()
            event.accept()
            return
        if key in (Qt.Key.Key_PageDown, Qt.Key.Key_Space, Qt.Key.Key_Down):
            sb = self.verticalScrollBar()
            step = _KEY_MAX_STEP_PX if key in (Qt.Key.Key_PageDown, Qt.Key.Key_Space) else 22
            clamped, was_throttled = self._clamp_downward(sb.value() + step)
            if clamped != sb.value():
                self._clamping = True
                try:
                    sb.setValue(clamped)
                finally:
                    self._clamping = False
                self._check_bottom_reached()
            if was_throttled:
                self.scrollThrottled.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class UserAgreementDialog(QDialog):
    """Mandatory first-launch compliance gate requiring 30s active reading + rate-limited scroll to bottom + consent."""

    def __init__(
        self,
        settings: Optional[AppSettings] = None,
        *,
        read_only: bool = False,
        required_seconds: int = DEFAULT_REQUIRED_SECONDS,
        require_active_window: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._read_only = bool(read_only)
        self._required_seconds = max(1.0, float(required_seconds))
        self._require_active_window = bool(require_active_window)
        self._elapsed_seconds: float = self._required_seconds if self._read_only else 0.0
        self._paused_by_inactive: bool = False

        self.setObjectName("UserAgreementDialog")
        self.setModal(True)
        self.setWindowTitle(
            "用户使用协议与合法合规声明"
            if self._read_only
            else "首次使用必读 — 用户使用协议与合法合规承诺书"
        )
        self.resize(740, 660)
        self.setMinimumSize(640, 560)

        icon = self._load_app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)

        self._build_ui()

        self._timer = QTimer(self)
        self._timer.setInterval(_TICK_INTERVAL_MS)
        self._timer.timeout.connect(self._on_tick)

        self._throttle_hide_timer = QTimer(self)
        self._throttle_hide_timer.setSingleShot(True)
        self._throttle_hide_timer.setInterval(2600)
        self._throttle_hide_timer.timeout.connect(lambda: self.throttle_notice.setVisible(False))

        if not self._read_only:
            self._timer.start()

        self._update_gate_ui()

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
                ic = QIcon(str(p))
                if not ic.isNull():
                    return ic
        return QIcon()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        # Header
        header = QHBoxLayout()
        header.setSpacing(12)

        logo_lbl = QLabel()
        png_path = self._assets_dir() / "app_icon.png"
        if png_path.is_file():
            pix = QPixmap(str(png_path)).scaled(
                44,
                44,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo_lbl.setPixmap(pix)
        header.addWidget(logo_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QLabel("《印章设计大师 用户使用协议与合法合规承诺书》")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: 700; color: #0F172A;")
        title_col.addWidget(title_lbl)

        if self._read_only:
            accepted_at = self._settings.agreement_accepted_at if self._settings else ""
            sub_txt = (
                f"当前已签署版本：v{AGREEMENT_VERSION}"
                + (f"（签署时间：{accepted_at}）" if accepted_at else "")
            )
            badge_color = ("#EFF6FF", "#1D4ED8", "#BFDBFE")
        else:
            sub_txt = (
                f"首次使用必读 · 需停留阅读满 {int(self._required_seconds)} 秒、"
                "按限速完整滑动至文末并勾选合法承诺"
            )
            badge_color = ("#FEF2F2", "#B91C1C", "#FECACA")

        sub_lbl = QLabel(sub_txt)
        sub_lbl.setStyleSheet(
            f"background: {badge_color[0]}; color: {badge_color[1]}; "
            f"border: 1px solid {badge_color[2]}; border-radius: 5px; "
            "padding: 3px 8px; font-size: 12px; font-weight: 600;"
        )
        sub_lbl.setWordWrap(True)
        title_col.addWidget(sub_lbl)
        header.addLayout(title_col, 1)
        root.addLayout(header)

        # Reading progress + 3-condition live status pills (hidden in read-only mode)
        self.status_frame = QFrame()
        self.status_frame.setStyleSheet(
            "QFrame { background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 8px; }"
        )
        sf_vbox = QVBoxLayout(self.status_frame)
        sf_vbox.setContentsMargins(12, 8, 12, 8)
        sf_vbox.setSpacing(6)

        pill_row = QHBoxLayout()
        pill_row.setSpacing(10)
        self.timer_pill = QLabel()
        self.scroll_pill = QLabel()
        self.check_pill = QLabel()
        for p in (self.timer_pill, self.scroll_pill, self.check_pill):
            p.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569; border: none;")
            pill_row.addWidget(p)
        pill_row.addStretch(1)
        sf_vbox.addLayout(pill_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setStyleSheet(
            "QProgressBar { background: #E2E8F0; border: none; border-radius: 3px; }"
            "QProgressBar::chunk { background: #D92626; border-radius: 3px; }"
        )
        sf_vbox.addWidget(self.progress_bar)
        self.status_frame.setVisible(not self._read_only)
        root.addWidget(self.status_frame)

        # Agreement text browser inside bordered card
        browser_card = QFrame()
        browser_card.setStyleSheet(
            "QFrame { background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 8px; }"
        )
        bc_lay = QVBoxLayout(browser_card)
        bc_lay.setContentsMargins(6, 6, 6, 6)

        self.browser = _RateLimitedAgreementBrowser(
            rate_limited=not self._read_only,
            target_scroll_seconds=max(1.0, self._required_seconds - 4.0),
            parent=browser_card,
        )
        self.browser.setHtml(AGREEMENT_HTML)
        self.browser.scrollThrottled.connect(self._on_scroll_throttled)
        self.browser.reachedBottomChanged.connect(lambda _: self._update_gate_ui())
        bc_lay.addWidget(self.browser, 1)
        root.addWidget(browser_card, 1)

        # Rate-limit notice banner
        self.throttle_notice = QLabel(
            "⚠ 为确保您认真阅读全部合规条款，已限制向下滚动速度，请随阅读进度耐心逐条浏览。"
        )
        self.throttle_notice.setWordWrap(True)
        self.throttle_notice.setStyleSheet(
            "background: #FFFBEB; color: #92400E; border: 1px solid #FDE68A; "
            "border-radius: 6px; padding: 6px 10px; font-size: 12px; font-weight: 600;"
        )
        self.throttle_notice.setVisible(False)
        root.addWidget(self.throttle_notice)

        # Consent checkbox + clickable word-wrapped label (mandatory mode only)
        self.consent_row_widget = QWidget()
        consent_lay = QHBoxLayout(self.consent_row_widget)
        consent_lay.setContentsMargins(0, 2, 0, 2)
        consent_lay.setSpacing(8)

        self.consent_cb = QCheckBox("")
        self.consent_cb.setEnabled(False)
        self.consent_cb.toggled.connect(lambda _: self._update_gate_ui())
        consent_lay.addWidget(self.consent_cb, 0, Qt.AlignmentFlag.AlignTop)

        self.consent_label = QLabel(
            "我已年满 18 周岁，完整阅读并理解上述协议，承诺仅用于学习与个人艺术章创作，"
            "绝不用于伪造任何公章、合同章、财务章或从事任何违法违规行为。"
        )
        self.consent_label.setWordWrap(True)
        self.consent_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.consent_label.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #0F172A;")
        self.consent_label.mousePressEvent = self._on_consent_label_clicked  # type: ignore[method-assign]
        consent_lay.addWidget(self.consent_label, 1)

        self.consent_row_widget.setVisible(not self._read_only)
        root.addWidget(self.consent_row_widget)

        # Footer buttons
        footer = QHBoxLayout()
        footer.setSpacing(10)

        if self._read_only:
            footer.addStretch(1)
            self.close_btn = QPushButton("关闭")
            self.close_btn.setObjectName("PrimaryButton")
            self.close_btn.setMinimumHeight(36)
            self.close_btn.setMinimumWidth(110)
            self.close_btn.clicked.connect(self.accept)
            footer.addWidget(self.close_btn)
        else:
            self.reject_btn = QPushButton("拒绝并退出")
            self.reject_btn.setMinimumHeight(38)
            self.reject_btn.setMinimumWidth(120)
            self.reject_btn.setAutoDefault(False)
            self.reject_btn.clicked.connect(self.reject)
            footer.addWidget(self.reject_btn)

            footer.addStretch(1)

            self.accept_btn = QPushButton()
            self.accept_btn.setObjectName("PrimaryButton")
            self.accept_btn.setMinimumHeight(38)
            self.accept_btn.setMinimumWidth(260)
            self.accept_btn.setEnabled(False)
            self.accept_btn.setAutoDefault(False)
            self.accept_btn.clicked.connect(self._on_accept_clicked)
            footer.addWidget(self.accept_btn)

        root.addLayout(footer)

    # ------------------------------------------------------------------
    # Reading Timer & Gate Logic
    # ------------------------------------------------------------------
    @property
    def elapsed_seconds(self) -> float:
        return self._elapsed_seconds

    @property
    def remaining_seconds(self) -> int:
        return max(0, int(math.ceil(self._required_seconds - self._elapsed_seconds)))

    @property
    def time_satisfied(self) -> bool:
        return self._elapsed_seconds >= self._required_seconds - 1e-6

    @property
    def scroll_satisfied(self) -> bool:
        return self.browser.reached_bottom

    def _is_actively_reading(self) -> bool:
        if not self._require_active_window:
            return True
        if self.isMinimized() or not self.isVisible():
            return False
        return self.isActiveWindow()

    def advance_reading_time(self, delta_seconds: float, *, force_active: bool = False) -> None:
        """Advance reading timer & rate-limited scroll frontier (also used by unit tests)."""
        if self._read_only or delta_seconds <= 0.0:
            return
        if not force_active and not self._is_actively_reading():
            self._paused_by_inactive = True
            self._update_gate_ui()
            return
        self._paused_by_inactive = False
        self._elapsed_seconds = min(self._required_seconds, self._elapsed_seconds + float(delta_seconds))
        self.browser.advance_allowed_scroll(float(delta_seconds))
        self._update_gate_ui()

    def _on_tick(self) -> None:
        self.advance_reading_time(_TICK_INTERVAL_MS / 1000.0)

    def _on_scroll_throttled(self) -> None:
        if self._read_only:
            return
        rem = self.remaining_seconds
        extra = f"（还需阅读约 {rem} 秒）" if rem > 0 else "（请继续缓慢滑至文末）"
        self.throttle_notice.setText(
            f"⚠ 为确保您认真阅读全部合规条款，已限制向下滚动速度，请耐心逐条浏览{extra}。"
        )
        self.throttle_notice.setVisible(True)
        self._throttle_hide_timer.start()

    def _update_gate_ui(self) -> None:
        if self._read_only:
            return

        rem = self.remaining_seconds
        pct = int(min(100, round((self._elapsed_seconds / self._required_seconds) * 100.0)))
        self.progress_bar.setValue(pct)

        if self.time_satisfied:
            self.timer_pill.setText("✓ 1. 已读满 30 秒")
            self.timer_pill.setStyleSheet("font-size: 12px; font-weight: 700; color: #059669; border: none;")
        elif self._paused_by_inactive:
            self.timer_pill.setText(f"⏸ 1. 窗口未激活，计时暂停（余 {rem} 秒）")
            self.timer_pill.setStyleSheet("font-size: 12px; font-weight: 700; color: #D97706; border: none;")
        else:
            self.timer_pill.setText(f"⏱ 1. 强制阅读计时：还剩 {rem} 秒")
            self.timer_pill.setStyleSheet("font-size: 12px; font-weight: 600; color: #B91C1C; border: none;")

        if self.scroll_satisfied:
            self.scroll_pill.setText("✓ 2. 已滑至文末")
            self.scroll_pill.setStyleSheet("font-size: 12px; font-weight: 700; color: #059669; border: none;")
        else:
            self.scroll_pill.setText("📜 2. 限速滑动至文末：未完成")
            self.scroll_pill.setStyleSheet("font-size: 12px; font-weight: 600; color: #475569; border: none;")

        can_check = self.time_satisfied and self.scroll_satisfied
        self.consent_cb.setEnabled(can_check)
        self.consent_label.setStyleSheet(
            "font-size: 12.5px; font-weight: 600; color: #0F172A;"
            if can_check
            else "font-size: 12.5px; font-weight: 600; color: #94A3B8;"
        )
        if not can_check and self.consent_cb.isChecked():
            self.consent_cb.setChecked(False)

        if self.consent_cb.isChecked() and can_check:
            self.check_pill.setText("✓ 3. 已勾选合法承诺")
            self.check_pill.setStyleSheet("font-size: 12px; font-weight: 700; color: #059669; border: none;")
        elif can_check:
            self.check_pill.setText("☐ 3. 请勾选下方合规承诺")
            self.check_pill.setStyleSheet("font-size: 12px; font-weight: 700; color: #D92626; border: none;")
        else:
            self.check_pill.setText("☐ 3. 勾选合规承诺（待解锁）")
            self.check_pill.setStyleSheet("font-size: 12px; font-weight: 600; color: #94A3B8; border: none;")

        ready = can_check and self.consent_cb.isChecked()
        self.accept_btn.setEnabled(ready)
        if ready:
            self.accept_btn.setText("我已完整阅读并承诺合法使用，进入软件")
        elif not self.time_satisfied:
            self.accept_btn.setText(f"请认真阅读协议（还需 {rem} 秒）")
        elif not self.scroll_satisfied:
            self.accept_btn.setText("请将协议向下滚动至最底部")
        else:
            self.accept_btn.setText("请先勾选上方合规承诺复选框")

    def _on_consent_label_clicked(self, event) -> None:
        if self.consent_cb.isEnabled():
            self.consent_cb.toggle()

    def _on_accept_clicked(self) -> None:
        if not (self.time_satisfied and self.scroll_satisfied and self.consent_cb.isChecked()):
            return
        self._timer.stop()
        if self._settings is not None:
            self._settings.accept_agreement(AGREEMENT_VERSION)
        self.accept()

    def reject(self) -> None:
        self._timer.stop()
        super().reject()

    def closeEvent(self, event) -> None:
        self._timer.stop()
        super().closeEvent(event)
