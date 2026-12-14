"""Always-on-top draggable FloatingBallWidget and AlertPopupWidget toast notification."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from zhigutong.models import AIAnalysisResult


class FloatingBallWidget(QWidget):
    """Frameless, always-on-top translucent floating orb for background monitoring."""

    restore_requested = Signal()
    scan_requested = Signal()
    test_alert_requested = Signal()
    toggle_alerts_requested = Signal(bool)
    quit_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(92, 92)
        self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        self.setToolTip("智股通后台监控浮动球\n双击：打开主控制台 | 右键：快捷操作 | 拖动：调整位置")

        self._status_mode: str = "idle"  # "idle" | "scanning" | "alert"
        self._status_label: str = "待机"
        self._signal_count: int = 0
        self._alerts_enabled: bool = True
        self._pulse_phase: int = 0
        self._drag_offset: Optional[QPoint] = None
        self._is_dragging: bool = False

        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(450)
        self._pulse_timer.timeout.connect(self._on_pulse_tick)
        self._pulse_timer.start()

        self._position_near_right_edge()

    def _position_near_right_edge(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        self.move(geo.right() - self.width() - 28, geo.bottom() - self.height() - 120)

    def _on_pulse_tick(self) -> None:
        if self._status_mode in ("scanning", "alert"):
            self._pulse_phase = (self._pulse_phase + 1) % 4
            self.update()

    def set_status(self, mode: str, label: str, signal_count: Optional[int] = None) -> None:
        """Update orb ring color, status text, and optional signal badge count."""
        self._status_mode = mode
        self._status_label = label
        if signal_count is not None:
            self._signal_count = max(0, int(signal_count))
        self.update()

    def set_alerts_enabled(self, enabled: bool) -> None:
        self._alerts_enabled = enabled
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        ring_colors = {
            "idle": QColor("#06B6D4"),
            "scanning": QColor("#F59E0B"),
            "alert": QColor("#10B981"),
        }
        accent = ring_colors.get(self._status_mode, QColor("#06B6D4"))

        # Subtle glowing outer halo
        halo_alpha = 55 + (self._pulse_phase * 20 if self._status_mode != "idle" else 0)
        halo_color = QColor(accent)
        halo_color.setAlpha(min(130, halo_alpha))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo_color))
        painter.drawEllipse(QRectF(6, 6, 80, 80))

        # Core dark circular sphere
        grad = QLinearGradient(12, 12, 80, 80)
        grad.setColorAt(0.0, QColor("#1E293B"))
        grad.setColorAt(1.0, QColor("#0B1120"))
        painter.setBrush(QBrush(grad))
        painter.setPen(QPen(accent, 2.6))
        painter.drawEllipse(QRectF(12, 12, 68, 68))

        # Brand title
        painter.setPen(QColor("#F8FAFC"))
        title_font = QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold)
        painter.setFont(title_font)
        painter.drawText(QRectF(12, 24, 68, 22), Qt.AlignmentFlag.AlignCenter, "智股通")

        # Status text
        painter.setPen(accent)
        sub_font = QFont("Microsoft YaHei UI", 8, QFont.Weight.DemiBold)
        painter.setFont(sub_font)
        painter.drawText(QRectF(12, 47, 68, 18), Qt.AlignmentFlag.AlignCenter, self._status_label)

        # Signal badge pill in top-right corner
        if self._signal_count > 0:
            badge_rect = QRectF(58, 6, 26, 22)
            painter.setPen(QPen(QColor("#0B1120"), 1.5))
            painter.setBrush(QBrush(QColor("#F43F5E")))
            painter.drawRoundedRect(badge_rect, 11, 11)
            painter.setPen(QColor("#FFFFFF"))
            badge_font = QFont("Segoe UI", 8, QFont.Weight.Bold)
            painter.setFont(badge_font)
            badge_txt = "99+" if self._signal_count > 99 else str(self._signal_count)
            painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_txt)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._is_dragging = False
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            target = event.globalPosition().toPoint() - self._drag_offset
            if (target - self.pos()).manhattanLength() > 3:
                self._is_dragging = True
            self.move(target)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
            self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.restore_requested.emit()
            event.accept()

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            """
            QMenu {
                background-color: #111827;
                color: #F1F5F9;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 4px;
            }
            QMenu::item {
                padding: 6px 16px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #0891B2;
            }
            """
        )
        act_open = QAction("打开主控制台", self)
        act_open.triggered.connect(self.restore_requested.emit)
        menu.addAction(act_open)

        act_scan = QAction("立即启动全市场扫描", self)
        act_scan.triggered.connect(self.scan_requested.emit)
        menu.addAction(act_scan)

        act_test = QAction("预览信号弹窗推送", self)
        act_test.triggered.connect(self.test_alert_requested.emit)
        menu.addAction(act_test)

        act_toggle = QAction("弹窗推送提醒（已开启）" if self._alerts_enabled else "弹窗推送提醒（已暂停）", self)
        act_toggle.triggered.connect(self._toggle_alerts)
        menu.addAction(act_toggle)

        menu.addSeparator()
        act_quit = QAction("退出智股通", self)
        act_quit.triggered.connect(self.quit_requested.emit)
        menu.addAction(act_quit)

        menu.exec(event.globalPos())

    def _toggle_alerts(self) -> None:
        self._alerts_enabled = not self._alerts_enabled
        self.toggle_alerts_requested.emit(self._alerts_enabled)


class AlertPopupWidget(QFrame):
    """Frameless always-on-top toast alert pushed when high-confidence AI signals trigger."""

    view_detail_requested = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setFixedWidth(365)
        self._current_code: str = ""
        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self.hide)

        self.setStyleSheet(
            """
            AlertPopupWidget {
                background-color: #111827;
                border: 1.5px solid #06B6D4;
                border-radius: 12px;
            }
            QLabel {
                background: transparent;
                color: #F1F5F9;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        top_row = QHBoxLayout()
        self.badge_label = QLabel("AI 高置信信号推送")
        self.badge_label.setStyleSheet(
            "background-color: #064E3B; color: #34D399; border-radius: 4px; "
            "padding: 2px 8px; font-weight: 700; font-size: 11px;"
        )
        top_row.addWidget(self.badge_label)
        top_row.addStretch()

        self.conf_label = QLabel("置信度 85%")
        self.conf_label.setStyleSheet("color: #38BDF8; font-weight: 700; font-size: 12px;")
        top_row.addWidget(self.conf_label)
        root.addLayout(top_row)

        self.stock_label = QLabel("300308 中际旭创 · 信号：关注")
        self.stock_label.setStyleSheet("font-size: 15px; font-weight: 700; color: #F8FAFC;")
        root.addWidget(self.stock_label)

        self.summary_label = QLabel("")
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet("color: #CBD5E1; font-size: 12px; line-height: 1.4;")
        root.addWidget(self.summary_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_dismiss = QPushButton("忽略")
        self.btn_dismiss.setFixedHeight(28)
        self.btn_dismiss.clicked.connect(self.hide)
        btn_row.addWidget(self.btn_dismiss)

        self.btn_detail = QPushButton("查看研判详情")
        self.btn_detail.setObjectName("PrimaryBtn")
        self.btn_detail.setFixedHeight(28)
        self.btn_detail.clicked.connect(self._on_view_detail)
        btn_row.addWidget(self.btn_detail)
        root.addLayout(btn_row)

    def show_decision(self, decision: AIAnalysisResult, duration_ms: int = 8500) -> None:
        """Populate popup with an AIAnalysisResult and display near bottom-right corner."""
        self._current_code = decision.stock_code
        self.conf_label.setText(f"置信度 {decision.confidence}%")
        self.stock_label.setText(f"{decision.stock_code} {decision.stock_name} · 信号：{decision.signal}")
        self.summary_label.setText(decision.summary)
        self.adjustSize()

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = geo.right() - self.width() - 24
            y = geo.bottom() - self.height() - 28
            self.move(x, y)

        self.show()
        self.raise_()
        if duration_ms > 0:
            self._auto_hide_timer.start(duration_ms)

    def enterEvent(self, event) -> None:
        self._auto_hide_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._auto_hide_timer.start(3500)
        super().leaveEvent(event)

    def _on_view_detail(self) -> None:
        self._auto_hide_timer.stop()
        self.hide()
        if self._current_code:
            self.view_detail_requested.emit(self._current_code)
