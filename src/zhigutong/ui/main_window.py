"""Main desktop dashboard window for Zhigutong (智股通 · 本地 AI 量化分析助手)."""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QBrush, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from zhigutong import __app_name__, __version__
from zhigutong.config import AppConfig
from zhigutong.core.database import Database
from zhigutong.core.llm_analyzer import format_lessons_block
from zhigutong.core.pipeline import AnalysisPipeline, PipelineWorker, SingleAnalysisWorker
from zhigutong.models import (
    AIAnalysisResult,
    ReviewFeedback,
    ScanRunResult,
    ScreenedCandidate,
)
from zhigutong.ui.floating_ball import AlertPopupWidget, FloatingBallWidget
from zhigutong.ui.styles import DARK_FINTECH_QSS


class NumericTableItem(QTableWidgetItem):
    """Table item sorting numerically via UserRole instead of lexicographical string order."""

    def __init__(self, display_text: str, sort_value: float) -> None:
        super().__init__(display_text)
        self.setData(Qt.ItemDataRole.UserRole, float(sort_value))

    def __lt__(self, other: QTableWidgetItem) -> bool:
        own = self.data(Qt.ItemDataRole.UserRole)
        other_val = other.data(Qt.ItemDataRole.UserRole)
        if own is not None and other_val is not None:
            return float(own) < float(other_val)
        return super().__lt__(other)


class KpiCard(QFrame):
    """Compact dark fintech KPI summary tile."""

    def __init__(self, title: str, value: str, subtitle: str, accent: str = "#38BDF8") -> None:
        super().__init__()
        self.setObjectName("KpiCard")
        self.setMinimumHeight(82)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)

        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("KpiTitle")
        layout.addWidget(self.title_lbl)

        self.value_lbl = QLabel(value)
        self.value_lbl.setObjectName("KpiValue")
        self.value_lbl.setStyleSheet(f"color: {accent}; font-size: 22px; font-weight: 700; background: transparent;")
        layout.addWidget(self.value_lbl)

        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setObjectName("KpiSub")
        layout.addWidget(self.sub_lbl)

    def set_value(self, value: str, subtitle: Optional[str] = None) -> None:
        self.value_lbl.setText(value)
        if subtitle is not None:
            self.sub_lbl.setText(subtitle)


def _create_app_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setBrush(QBrush(QColor("#0B1120")))
    painter.setPen(QColor("#06B6D4"))
    painter.drawEllipse(4, 4, 56, 56)
    painter.setPen(QColor("#38BDF8"))
    font = painter.font()
    font.setPointSize(20)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "智")
    painter.end()
    return QIcon(pixmap)


class MainWindow(QMainWindow):
    """Primary desktop interface combining screening funnel, AI reports, feedback loop, and floating orb."""

    def __init__(
        self,
        config: AppConfig,
        db: Optional[Database] = None,
        auto_seed_demo: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.db = db or Database(config.db_path)
        if auto_seed_demo and config.app_mode == "mock":
            self.db.seed_sample_feedbacks_if_empty()

        self.pipeline = AnalysisPipeline(config=self.config, db=self.db)
        self._worker: Optional[PipelineWorker] = None
        self._single_worker: Optional[SingleAnalysisWorker] = None
        self._current_result: Optional[ScanRunResult] = None
        self._candidate_by_code: Dict[str, ScreenedCandidate] = {}
        self._decision_by_code: Dict[str, AIAnalysisResult] = {}
        self._selected_code: Optional[str] = None
        self._alerts_enabled: bool = True
        self._force_quitting: bool = False

        self.setWindowTitle(f"{__app_name__} v{__version__}")
        self.resize(1380, 860)
        self.setMinimumSize(1120, 700)
        self._app_icon = _create_app_icon()
        self.setWindowIcon(self._app_icon)
        self.setStyleSheet(DARK_FINTECH_QSS)

        self.floating_ball = FloatingBallWidget()
        self.alert_popup = AlertPopupWidget()
        self._connect_overlay_signals()

        self._tray_icon: Optional[QSystemTrayIcon] = None
        self._init_tray_icon()

        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(self.config.auto_scan_interval_sec * 1000)
        self._auto_timer.timeout.connect(self._on_auto_timer_tick)

        self._build_ui()
        self.refresh_history_tab()
        self._update_lessons_kpi()

    def _connect_overlay_signals(self) -> None:
        self.floating_ball.restore_requested.connect(self.restore_from_floating_ball)
        self.floating_ball.scan_requested.connect(self.start_scan)
        self.floating_ball.test_alert_requested.connect(self.preview_alert_popup)
        self.floating_ball.toggle_alerts_requested.connect(self._set_alerts_enabled)
        self.floating_ball.quit_requested.connect(self.force_quit)
        self.alert_popup.view_detail_requested.connect(self._on_alert_view_detail)

    def _init_tray_icon(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self._app_icon, self)
        tray.setToolTip(__app_name__)

        menu = QMenu(self)
        act_show = QAction("显示主控制台", self)
        act_show.triggered.connect(self.restore_from_floating_ball)
        menu.addAction(act_show)

        act_ball = QAction("显示桌面浮动球", self)
        act_ball.triggered.connect(self.show_floating_ball)
        menu.addAction(act_ball)

        act_scan = QAction("立即运行量化扫描", self)
        act_scan.triggered.connect(self.start_scan)
        menu.addAction(act_scan)

        menu.addSeparator()
        act_quit = QAction("退出程序", self)
        act_quit.triggered.connect(self.force_quit)
        menu.addAction(act_quit)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray_icon = tray

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.restore_from_floating_ball()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 12, 14, 10)
        root.setSpacing(10)

        # 1. Top Command Bar
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_layout = QVBoxLayout(top_bar)
        top_layout.setContentsMargins(14, 10, 14, 10)
        top_layout.setSpacing(8)

        row1 = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_lbl = QLabel("智股通 · 本地 AI 量化分析助手")
        title_lbl.setObjectName("AppTitle")
        sub_lbl = QLabel("全市场多因子初筛漏斗 (5,200+ → ~50) · 智谱 GLM-4-Flash 结构化研判 · SQLite 复盘 Prompt 闭环")
        sub_lbl.setObjectName("AppSubtitle")
        title_box.addWidget(title_lbl)
        title_box.addWidget(sub_lbl)
        row1.addLayout(title_box)
        row1.addStretch()

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Mock 演示模式 (5,260只A股)", "mock")
        self.mode_combo.addItem("Live 实盘模式 (AkShare + GLM-4)", "live")
        idx = 1 if self.config.app_mode == "live" else 0
        self.mode_combo.setCurrentIndex(idx)
        self.mode_combo.setMinimumWidth(220)
        row1.addWidget(self.mode_combo)

        row1.addWidget(QLabel("AI 精析 Top:"))
        self.top_n_spin = QSpinBox()
        self.top_n_spin.setRange(1, 30)
        self.top_n_spin.setValue(self.config.ai_top_n)
        self.top_n_spin.setFixedWidth(60)
        row1.addWidget(self.top_n_spin)

        self.btn_scan = QPushButton("一键启动扫描流水线")
        self.btn_scan.setObjectName("PrimaryBtn")
        self.btn_scan.clicked.connect(self.start_scan)
        row1.addWidget(self.btn_scan)

        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setObjectName("DangerBtn")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.cancel_scan)
        row1.addWidget(self.btn_cancel)

        self.btn_float = QPushButton("隐藏至浮动球")
        self.btn_float.clicked.connect(self.hide_to_floating_ball)
        row1.addWidget(self.btn_float)
        top_layout.addLayout(row1)

        row2 = QHBoxLayout()
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(14)
        row2.addWidget(self.progress_bar, 1)

        self.stage_label = QLabel("就绪：点击「一键启动扫描流水线」运行全市场漏斗与 AI 研判")
        self.stage_label.setStyleSheet("color: #94A3B8; font-size: 12px; background: transparent;")
        row2.addWidget(self.stage_label)

        self.chk_auto_scan = QCheckBox(f"定时监控 ({self.config.auto_scan_interval_sec}s)")
        self.chk_auto_scan.toggled.connect(self._on_toggle_auto_scan)
        row2.addWidget(self.chk_auto_scan)

        self.chk_alerts = QCheckBox("弹窗推送")
        self.chk_alerts.setChecked(True)
        self.chk_alerts.toggled.connect(self._set_alerts_enabled)
        row2.addWidget(self.chk_alerts)

        top_layout.addLayout(row2)
        root.addWidget(top_bar)

        # 2. KPI Cards Row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_total = KpiCard("全市场扫描标的", "0", "等待启动漏斗", "#38BDF8")
        self.kpi_candidates = KpiCard("量化初筛候选", "0", "目标 Top 50", "#818CF8")
        self.kpi_analyzed = KpiCard("AI 深度分析", "0", "GLM-4-Flash 结构化输出", "#2DD4BF")
        self.kpi_alerts = KpiCard("高置信推送信号", "0", f"阈值 ≥ {self.config.alert_confidence_threshold}%", "#10B981")
        self.kpi_lessons = KpiCard("注入复盘经验", "0 条", "SQLite 免微调闭环", "#F59E0B")
        for card in (
            self.kpi_total,
            self.kpi_candidates,
            self.kpi_analyzed,
            self.kpi_alerts,
            self.kpi_lessons,
        ):
            kpi_row.addWidget(card)
        root.addLayout(kpi_row)

        # 3. Main Tabs
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_workbench_tab(), "量化初筛与 AI 分析台")
        self.tabs.addTab(self._build_history_tab(), "决策日志与复盘闭环")
        root.addWidget(self.tabs, 1)

        self.statusBar().showMessage(
            f"本地 SQLite：{self.db.db_path} | 免责声明：本工具仅用于量化研究与个人复盘，不构成投资建议。"
        )

    def _build_workbench_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # Left Pane: Filter controls + Sortable Candidate Table
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 6, 0)
        left_layout.setSpacing(8)

        filter_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索代码 / 名称 / 行业...")
        self.search_input.textChanged.connect(self._apply_table_filters)
        filter_row.addWidget(self.search_input, 1)

        self.signal_filter = QComboBox()
        self.signal_filter.addItems(["全部信号", "仅看已分析", "关注", "观望", "谨慎"])
        self.signal_filter.currentIndexChanged.connect(self._apply_table_filters)
        filter_row.addWidget(self.signal_filter)
        left_layout.addLayout(filter_row)

        self.candidate_table = QTableWidget(0, 11)
        self.candidate_table.setHorizontalHeaderLabels(
            [
                "排名",
                "代码",
                "名称",
                "行业",
                "最新价",
                "涨跌幅%",
                "量比",
                "换手率%",
                "量化总分",
                "AI 信号",
                "置信度",
            ]
        )
        self.candidate_table.setAlternatingRowColors(True)
        self.candidate_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.candidate_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.candidate_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.candidate_table.setSortingEnabled(True)
        self.candidate_table.verticalHeader().setVisible(False)
        header = self.candidate_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.candidate_table.itemSelectionChanged.connect(self._on_candidate_selected)
        left_layout.addWidget(self.candidate_table, 1)

        splitter.addWidget(left_panel)

        # Right Pane: Scrollable Quant Breakdown + AI Report + Review Feedback Form
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        right_inner = QWidget()
        right_layout = QVBoxLayout(right_inner)
        right_layout.setContentsMargins(6, 0, 4, 0)
        right_layout.setSpacing(10)

        # Card A: Selected Stock & 5-Factor Breakdown
        quant_card = QFrame()
        quant_card.setObjectName("DetailCard")
        quant_layout = QVBoxLayout(quant_card)
        quant_layout.setContentsMargins(14, 12, 14, 12)
        quant_layout.setSpacing(6)

        self.detail_header_lbl = QLabel("请选择左侧候选标的查看五维量化与 AI 研判详情")
        self.detail_header_lbl.setObjectName("SectionTitle")
        quant_layout.addWidget(self.detail_header_lbl)

        self.detail_metrics_lbl = QLabel("—")
        self.detail_metrics_lbl.setWordWrap(True)
        self.detail_metrics_lbl.setStyleSheet("color: #94A3B8; font-size: 12px; background: transparent;")
        quant_layout.addWidget(self.detail_metrics_lbl)

        self.factor_bars: Dict[str, QProgressBar] = {}
        factor_specs = (
            ("momentum", "动量趋势 (25%)", "#38BDF8"),
            ("volume_flow", "量能资金 (25%)", "#2DD4BF"),
            ("turnover", "换手健康 (20%)", "#818CF8"),
            ("valuation", "估值合理 (20%)", "#10B981"),
            ("volatility", "波动控制 (10%)", "#F59E0B"),
        )
        for key, label_text, color in factor_specs:
            f_row = QHBoxLayout()
            lbl = QLabel(label_text)
            lbl.setFixedWidth(108)
            lbl.setStyleSheet("color: #CBD5E1; font-size: 12px; background: transparent;")
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(0)
            bar.setFormat("%v 分")
            bar.setStyleSheet(
                f"QProgressBar::chunk {{ background-color: {color}; border-radius: 5px; }}"
            )
            f_row.addWidget(lbl)
            f_row.addWidget(bar, 1)
            quant_layout.addLayout(f_row)
            self.factor_bars[key] = bar

        self.detail_tags_lbl = QLabel("量化标签：—")
        self.detail_tags_lbl.setStyleSheet("color: #38BDF8; font-size: 12px; background: transparent;")
        quant_layout.addWidget(self.detail_tags_lbl)
        right_layout.addWidget(quant_card)

        # Card B: AI Structured JSON Report
        ai_card = QFrame()
        ai_card.setObjectName("DetailCard")
        ai_layout = QVBoxLayout(ai_card)
        ai_layout.setContentsMargins(14, 12, 14, 12)
        ai_layout.setSpacing(8)

        ai_head = QHBoxLayout()
        ai_title = QLabel("智谱 GLM-4-Flash 结构化深度研判")
        ai_title.setObjectName("SectionTitle")
        ai_head.addWidget(ai_title)
        ai_head.addStretch()

        self.btn_analyze_single = QPushButton("对该股运行 AI 精析")
        self.btn_analyze_single.setEnabled(False)
        self.btn_analyze_single.clicked.connect(self._on_analyze_selected_stock)
        ai_head.addWidget(self.btn_analyze_single)
        ai_layout.addLayout(ai_head)

        self.ai_badge_lbl = QLabel("信号：未分析 | 置信度：—")
        self.ai_badge_lbl.setStyleSheet("color: #94A3B8; font-weight: 700; background: transparent;")
        ai_layout.addWidget(self.ai_badge_lbl)

        self.ai_report_view = QPlainTextEdit()
        self.ai_report_view.setReadOnly(True)
        self.ai_report_view.setMinimumHeight(210)
        self.ai_report_view.setPlaceholderText("完成扫描或点击「对该股运行 AI 精析」后，此处将展示结构化研判报告与应用的复盘经验。")
        ai_layout.addWidget(self.ai_report_view)
        right_layout.addWidget(ai_card)

        # Card C: Review Feedback Recording Form (Closed Loop)
        fb_card = QFrame()
        fb_card.setObjectName("DetailCard")
        fb_layout = QVBoxLayout(fb_card)
        fb_layout.setContentsMargins(14, 12, 14, 12)
        fb_layout.setSpacing(8)

        fb_title = QLabel("记录复盘反馈（写入 SQLite 并自动注入后续 Prompt）")
        fb_title.setObjectName("SectionTitle")
        fb_layout.addWidget(fb_title)

        form = QFormLayout()
        form.setSpacing(6)

        self.fb_outcome_spin = QDoubleSpinBox()
        self.fb_outcome_spin.setRange(-99.0, 300.0)
        self.fb_outcome_spin.setDecimals(2)
        self.fb_outcome_spin.setSuffix(" %")
        self.fb_outcome_spin.setValue(3.50)
        form.addRow("复盘区间涨跌:", self.fb_outcome_spin)

        self.fb_rating_combo = QComboBox()
        self.fb_rating_combo.addItems(["有效", "一般", "误判"])
        form.addRow("信号复盘评价:", self.fb_rating_combo)

        self.fb_lesson_edit = QPlainTextEdit()
        self.fb_lesson_edit.setFixedHeight(74)
        self.fb_lesson_edit.setPlaceholderText(
            "例如：高位放量且动态 PE>80 时盘中振幅放大，后续遇到类似标的下调置信度并等待回踩 5 日线。"
        )
        form.addRow("经验教训约束:", self.fb_lesson_edit)
        fb_layout.addLayout(form)

        fb_footer = QHBoxLayout()
        self.fb_active_chk = QCheckBox("立即启用 Prompt 经验注入")
        self.fb_active_chk.setChecked(True)
        fb_footer.addWidget(self.fb_active_chk)
        fb_footer.addStretch()

        self.btn_save_feedback = QPushButton("保存复盘并生效")
        self.btn_save_feedback.setObjectName("SuccessBtn")
        self.btn_save_feedback.clicked.connect(self.save_review_feedback)
        fb_footer.addWidget(self.btn_save_feedback)
        fb_layout.addLayout(fb_footer)

        right_layout.addWidget(fb_card)
        right_layout.addStretch()

        scroll.setWidget(right_inner)
        splitter.addWidget(scroll)
        splitter.setSizes([760, 560])

        layout.addWidget(splitter, 1)
        return tab

    def _build_history_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Vertical)

        # Top: Historical AI Decisions
        top_box = QWidget()
        top_layout = QVBoxLayout(top_box)
        top_layout.setContentsMargins(0, 0, 0, 0)
        hdr1 = QHBoxLayout()
        lbl1 = QLabel("SQLite 历史 AI 决策日志")
        lbl1.setObjectName("SectionTitle")
        hdr1.addWidget(lbl1)
        hdr1.addStretch()
        btn_refresh = QPushButton("刷新日志")
        btn_refresh.clicked.connect(self.refresh_history_tab)
        hdr1.addWidget(btn_refresh)
        top_layout.addLayout(hdr1)

        self.decisions_table = QTableWidget(0, 8)
        self.decisions_table.setHorizontalHeaderLabels(
            ["ID", "批次", "时间", "代码", "名称", "信号", "置信度", "注入经验/摘要"]
        )
        self.decisions_table.setAlternatingRowColors(True)
        self.decisions_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.decisions_table.verticalHeader().setVisible(False)
        dh = self.decisions_table.horizontalHeader()
        dh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        top_layout.addWidget(self.decisions_table, 1)
        splitter.addWidget(top_box)

        # Bottom: Review Feedbacks + Live Prompt Injection Preview
        bottom_split = QSplitter(Qt.Orientation.Horizontal)

        fb_box = QWidget()
        fb_layout = QVBoxLayout(fb_box)
        fb_layout.setContentsMargins(0, 0, 6, 0)
        hdr2 = QHBoxLayout()
        lbl2 = QLabel("历史复盘经验库（勾选状态控制是否注入 GLM-4 Prompt）")
        lbl2.setObjectName("SectionTitle")
        hdr2.addWidget(lbl2)
        hdr2.addStretch()
        self.btn_toggle_fb = QPushButton("切换启用状态")
        self.btn_toggle_fb.clicked.connect(self._on_toggle_selected_feedback)
        hdr2.addWidget(self.btn_toggle_fb)
        self.btn_delete_fb = QPushButton("删除选中")
        self.btn_delete_fb.setObjectName("DangerBtn")
        self.btn_delete_fb.clicked.connect(self._on_delete_selected_feedback)
        hdr2.addWidget(self.btn_delete_fb)
        fb_layout.addLayout(hdr2)

        self.feedback_table = QTableWidget(0, 7)
        self.feedback_table.setHorizontalHeaderLabels(
            ["ID", "标的", "原信号", "复盘收益%", "评价", "Prompt 注入", "经验约束内容"]
        )
        self.feedback_table.setAlternatingRowColors(True)
        self.feedback_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.feedback_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.feedback_table.verticalHeader().setVisible(False)
        fh = self.feedback_table.horizontalHeader()
        fh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        fh.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        fb_layout.addWidget(self.feedback_table, 1)
        bottom_split.addWidget(fb_box)

        prompt_box = QWidget()
        prompt_layout = QVBoxLayout(prompt_box)
        prompt_layout.setContentsMargins(6, 0, 0, 0)
        lbl3 = QLabel("实时 Prompt 注入预览（下次扫描自动拼接）")
        lbl3.setObjectName("SectionTitle")
        prompt_layout.addWidget(lbl3)
        self.prompt_preview = QPlainTextEdit()
        self.prompt_preview.setReadOnly(True)
        prompt_layout.addWidget(self.prompt_preview, 1)
        bottom_split.addWidget(prompt_box)
        bottom_split.setSizes([780, 480])

        splitter.addWidget(bottom_split)
        splitter.setSizes([340, 320])
        layout.addWidget(splitter, 1)
        return tab

    def current_mode(self) -> str:
        return str(self.mode_combo.currentData() or "mock")

    def start_scan(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return

        mode = self.current_mode()
        top_n = int(self.top_n_spin.value())
        self.btn_scan.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress_bar.setValue(2)
        self.stage_label.setText("正在启动异步量化扫描流水线...")
        self.floating_ball.set_status("scanning", "扫描中")

        self._worker = PipelineWorker(
            pipeline=self.pipeline,
            mode=mode,
            top_n=top_n,
            target_candidates=self.config.screener_target_count,
            parent=self,
        )
        self._worker.progress_changed.connect(self._on_progress_changed)
        self._worker.alert_triggered.connect(self._on_alert_triggered)
        self._worker.run_completed.connect(self._on_scan_completed)
        self._worker.run_failed.connect(self._on_scan_failed)
        self._worker.start()

    def cancel_scan(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_cancel()
            self.stage_label.setText("正在取消当前扫描任务...")

    def _on_progress_changed(self, pct: int, message: str) -> None:
        self.progress_bar.setValue(pct)
        self.stage_label.setText(message)

    def _on_alert_triggered(self, decision: AIAnalysisResult) -> None:
        if self._alerts_enabled:
            self.alert_popup.show_decision(decision)

    def _on_scan_completed(self, result: ScanRunResult) -> None:
        self.btn_scan.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.apply_scan_result(result)

    def _on_scan_failed(self, error_msg: str) -> None:
        self.btn_scan.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.stage_label.setText(error_msg)
        self.floating_ball.set_status("idle", "待机")
        self.statusBar().showMessage(error_msg, 8000)

    def apply_scan_result(self, result: ScanRunResult) -> None:
        """Render a completed ScanRunResult into KPIs, candidate table, detail panel, and history."""
        self._current_result = result
        self._candidate_by_code = {c.stock.code: c for c in result.candidates}
        self._decision_by_code = result.decision_map()

        st = result.stats
        self.kpi_total.set_value(
            f"{st.total_scanned:,}",
            f"剔除 ST/停牌 {st.excluded_st_suspended} · 低流动性/估值异常 {st.excluded_liquidity_valuation}",
        )
        self.kpi_candidates.set_value(
            str(st.selected_count),
            f"初筛合格池 {st.qualified_pool:,} 只取前 {st.selected_count}",
        )
        self.kpi_analyzed.set_value(
            str(len(result.decisions)),
            f"批次 #{result.run_id} · {result.mode.upper()}",
        )
        self.kpi_alerts.set_value(
            str(len(result.alerts)),
            f"阈值 ≥ {self.config.alert_confidence_threshold}%",
        )
        self._update_lessons_kpi(injected_last_run=len(result.injected_lessons))

        self.progress_bar.setValue(100)
        if result.fallback_notice:
            self.stage_label.setText(result.fallback_notice)
            self.statusBar().showMessage(result.fallback_notice, 10000)
        else:
            self.stage_label.setText(
                f"批次 #{result.run_id} 完成：全市场 {st.total_scanned:,} -> {st.selected_count} 候选 -> "
                f"{len(result.decisions)} 只 AI 深度研判（{len(result.alerts)} 条高置信推送）"
            )

        if result.alerts:
            self.floating_ball.set_status("alert", f"{len(result.alerts)}信号", signal_count=len(result.alerts))
        else:
            self.floating_ball.set_status("idle", "监控中", signal_count=0)

        self._populate_candidate_table()
        self.refresh_history_tab()
        if result.candidates:
            self.select_stock_by_code(result.candidates[0].stock.code)

    def _populate_candidate_table(self) -> None:
        self.candidate_table.setSortingEnabled(False)
        self.candidate_table.setRowCount(0)
        if not self._current_result:
            self.candidate_table.setSortingEnabled(True)
            return

        for cand in self._current_result.candidates:
            s = cand.stock
            f = cand.factors
            dec = self._decision_by_code.get(s.code)
            row = self.candidate_table.rowCount()
            self.candidate_table.insertRow(row)

            items = [
                NumericTableItem(f"#{cand.rank}", cand.rank),
                QTableWidgetItem(s.code),
                QTableWidgetItem(s.name),
                QTableWidgetItem(s.industry),
                NumericTableItem(f"{s.price:.2f}", s.price),
                NumericTableItem(f"{s.change_pct:+.2f}%", s.change_pct),
                NumericTableItem(f"{s.volume_ratio:.2f}", s.volume_ratio),
                NumericTableItem(f"{s.turnover_rate:.2f}%", s.turnover_rate),
                NumericTableItem(f"{f.composite_score:.1f}", f.composite_score),
                QTableWidgetItem(dec.signal if dec else "待分析"),
                NumericTableItem(f"{dec.confidence}%" if dec else "—", dec.confidence if dec else -1),
            ]

            # Color accents for change% and AI signal
            if s.change_pct > 0:
                items[5].setForeground(QBrush(QColor("#F43F5E")))
            elif s.change_pct < 0:
                items[5].setForeground(QBrush(QColor("#10B981")))

            items[8].setForeground(QBrush(QColor("#38BDF8")))
            if dec:
                sig_color = {
                    "关注": "#10B981",
                    "观望": "#F59E0B",
                    "谨慎": "#F43F5E",
                }.get(dec.signal, "#94A3B8")
                items[9].setForeground(QBrush(QColor(sig_color)))
                items[10].setForeground(QBrush(QColor(sig_color)))
            else:
                items[9].setForeground(QBrush(QColor("#64748B")))
                items[10].setForeground(QBrush(QColor("#64748B")))

            for col, item in enumerate(items):
                if col in (0, 1, 4, 5, 6, 7, 8, 9, 10):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.candidate_table.setItem(row, col, item)

        self.candidate_table.setSortingEnabled(True)
        self._apply_table_filters()

    def _apply_table_filters(self) -> None:
        keyword = self.search_input.text().strip().lower()
        sig_mode = self.signal_filter.currentText()

        for row in range(self.candidate_table.rowCount()):
            code_item = self.candidate_table.item(row, 1)
            name_item = self.candidate_table.item(row, 2)
            ind_item = self.candidate_table.item(row, 3)
            sig_item = self.candidate_table.item(row, 9)
            if not code_item or not name_item or not ind_item or not sig_item:
                continue

            haystack = f"{code_item.text()} {name_item.text()} {ind_item.text()}".lower()
            sig_text = sig_item.text()

            match_kw = (not keyword) or (keyword in haystack)
            if sig_mode == "全部信号":
                match_sig = True
            elif sig_mode == "仅看已分析":
                match_sig = sig_text != "待分析"
            else:
                match_sig = sig_text == sig_mode

            self.candidate_table.setRowHidden(row, not (match_kw and match_sig))

    def _on_candidate_selected(self) -> None:
        selected = self.candidate_table.selectedItems()
        if not selected:
            return
        row = selected[0].row()
        code_item = self.candidate_table.item(row, 1)
        if not code_item:
            return
        self._render_candidate_detail(code_item.text())

    def select_stock_by_code(self, code: str) -> None:
        for row in range(self.candidate_table.rowCount()):
            item = self.candidate_table.item(row, 1)
            if item and item.text() == code:
                self.candidate_table.selectRow(row)
                self._render_candidate_detail(code)
                return

    def _render_candidate_detail(self, code: str) -> None:
        cand = self._candidate_by_code.get(code)
        if not cand:
            return
        self._selected_code = code
        s = cand.stock
        f = cand.factors
        dec = self._decision_by_code.get(code)

        self.detail_header_lbl.setText(
            f"#{cand.rank}  {s.code} {s.name}  ·  {s.board} / {s.industry}  ·  综合分 {f.composite_score:.1f}"
        )
        self.detail_metrics_lbl.setText(
            f"最新价 {s.price:.2f} 元 ({s.change_pct:+.2f}%) | 量比 {s.volume_ratio:.2f} | "
            f"换手 {s.turnover_rate:.2f}% | 成交额 {s.amount_yi:.2f} 亿 | 主力净流入 {s.main_net_inflow_pct:+.2f}%\n"
            f"动态 PE {s.pe_ttm:.1f} | PB {s.pb:.2f} | 总市值 {s.market_cap_yi:.1f} 亿 | "
            f"振幅 {s.amplitude:.2f}% | MA5偏离 {s.ma5_bias_pct:+.2f}% / MA20偏离 {s.ma20_bias_pct:+.2f}%"
        )

        self.factor_bars["momentum"].setValue(int(round(f.momentum_score)))
        self.factor_bars["volume_flow"].setValue(int(round(f.volume_flow_score)))
        self.factor_bars["turnover"].setValue(int(round(f.turnover_score)))
        self.factor_bars["valuation"].setValue(int(round(f.valuation_score)))
        self.factor_bars["volatility"].setValue(int(round(f.volatility_score)))
        self.detail_tags_lbl.setText(f"量化标签：{'  ·  '.join(f.tags)}")

        self.btn_analyze_single.setEnabled(self._current_result is not None)

        if dec:
            color_map = {"关注": "#10B981", "观望": "#F59E0B", "谨慎": "#F43F5E"}
            col = color_map.get(dec.signal, "#94A3B8")
            self.ai_badge_lbl.setText(
                f"信号：{dec.signal}   |   置信度：{dec.confidence}%   |   "
                f"模型：{dec.model_used}   |   注入复盘经验：{dec.prompt_lessons_count} 条"
            )
            self.ai_badge_lbl.setStyleSheet(f"color: {col}; font-weight: 700; background: transparent;")

            bull_lines = "\n".join(f"  + {x}" for x in dec.bull_factors)
            risk_lines = "\n".join(f"  - {x}" for x in dec.risk_factors)
            lesson_lines = (
                "\n".join(f"  * {x}" for x in dec.applied_lessons)
                if dec.applied_lessons
                else "  （当前暂无启用的复盘约束）"
            )
            report = (
                f"【核心研判】\n{dec.summary}\n\n"
                f"【多头催化与量化依据】\n{bull_lines}\n\n"
                f"【风控警示要点】\n{risk_lines}\n\n"
                f"【建议跟踪动作】\n  > {dec.suggested_action}\n\n"
                f"【已应用的历史复盘约束】\n{lesson_lines}"
            )
            self.ai_report_view.setPlainText(report)
        else:
            self.ai_badge_lbl.setText("信号：尚未执行 AI 深度分析（超出本次 Top N 范围）")
            self.ai_badge_lbl.setStyleSheet("color: #94A3B8; font-weight: 700; background: transparent;")
            self.ai_report_view.setPlainText(
                "该标的已通过全市场 5,200+ → 50 量化初筛漏斗。\n"
                "可点击右上角「对该股运行 AI 精析」即时调用 GLM-4-Flash / 本地模型生成结构化报告。"
            )

    def _on_analyze_selected_stock(self) -> None:
        if not self._current_result or not self._selected_code:
            return
        cand = self._candidate_by_code.get(self._selected_code)
        if not cand:
            return
        if self._single_worker is not None and self._single_worker.isRunning():
            return

        self.btn_analyze_single.setEnabled(False)
        self.btn_analyze_single.setText("AI 分析中...")
        self._single_worker = SingleAnalysisWorker(
            pipeline=self.pipeline,
            run_id=self._current_result.run_id,
            candidate=cand,
            mode=self.current_mode(),
            parent=self,
        )
        self._single_worker.finished_decision.connect(self._on_single_analysis_done)
        self._single_worker.failed.connect(self._on_single_analysis_failed)
        self._single_worker.start()

    def _on_single_analysis_done(self, decision: AIAnalysisResult) -> None:
        self.btn_analyze_single.setEnabled(True)
        self.btn_analyze_single.setText("对该股运行 AI 精析")
        self._decision_by_code[decision.stock_code] = decision
        if self._current_result:
            self._current_result.decisions.append(decision)
        self._populate_candidate_table()
        self.select_stock_by_code(decision.stock_code)
        self.refresh_history_tab()
        self.statusBar().showMessage(
            f"已完成 {decision.stock_code} {decision.stock_name} AI 精析并写入 SQLite。",
            5000,
        )

    def _on_single_analysis_failed(self, msg: str) -> None:
        self.btn_analyze_single.setEnabled(True)
        self.btn_analyze_single.setText("对该股运行 AI 精析")
        self.statusBar().showMessage(msg, 6000)

    def save_review_feedback(self) -> Optional[int]:
        """Persist user review lesson into SQLite and immediately activate it for next Prompt."""
        lesson_text = self.fb_lesson_edit.toPlainText().strip()
        if not lesson_text:
            QMessageBox.warning(self, "提示", "请先填写具体的复盘经验或风控约束规则。")
            return None

        code = self._selected_code or "000001"
        cand = self._candidate_by_code.get(code)
        dec = self._decision_by_code.get(code)
        name = cand.stock.name if cand else (dec.stock_name if dec else "通用复盘规则")
        signal_at_time = dec.signal if dec else "观察"

        feedback = ReviewFeedback(
            decision_id=dec.decision_id if dec else None,
            stock_code=code,
            stock_name=name,
            signal_at_time=signal_at_time,
            outcome_pct=float(self.fb_outcome_spin.value()),
            rating=self.fb_rating_combo.currentText(),
            lesson_text=lesson_text,
            active_for_prompt=self.fb_active_chk.isChecked(),
        )
        fb_id = self.db.add_review_feedback(feedback)
        self.fb_lesson_edit.clear()
        self._update_lessons_kpi()
        self.refresh_history_tab()
        self.statusBar().showMessage(
            f"复盘经验 #{fb_id}（{code} {name}）已写入 SQLite，下次 AI 研判将自动注入 Prompt！",
            7000,
        )
        return fb_id

    def refresh_history_tab(self) -> None:
        decisions = self.db.list_recent_decisions(limit=80)
        self.decisions_table.setRowCount(0)
        for d in decisions:
            row = self.decisions_table.rowCount()
            self.decisions_table.insertRow(row)
            vals = [
                str(d.decision_id or ""),
                f"#{d.run_id or ''}",
                d.created_at,
                d.stock_code,
                d.stock_name,
                d.signal,
                f"{d.confidence}%",
                f"[注入{d.prompt_lessons_count}条经验 | {d.model_used}] {d.summary}",
            ]
            for col, text in enumerate(vals):
                item = QTableWidgetItem(text)
                if col in (0, 1, 3, 5, 6):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.decisions_table.setItem(row, col, item)

        feedbacks = self.db.list_review_feedbacks(limit=80)
        self.feedback_table.setRowCount(0)
        for fb in feedbacks:
            row = self.feedback_table.rowCount()
            self.feedback_table.insertRow(row)
            vals = [
                str(fb.id or ""),
                f"{fb.stock_code} {fb.stock_name}",
                fb.signal_at_time,
                f"{fb.outcome_pct:+.2f}%",
                fb.rating,
                "已启用" if fb.active_for_prompt else "已停用",
                fb.lesson_text,
            ]
            for col, text in enumerate(vals):
                item = QTableWidgetItem(text)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, fb.id)
                if col in (0, 2, 3, 4, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 5:
                    item.setForeground(QBrush(QColor("#10B981" if fb.active_for_prompt else "#64748B")))
                self.feedback_table.setItem(row, col, item)

        active_lessons = self.db.get_active_lessons(limit=6)
        self.prompt_preview.setPlainText(format_lessons_block(active_lessons))
        self._update_lessons_kpi()

    def _on_toggle_selected_feedback(self) -> None:
        row = self.feedback_table.currentRow()
        if row < 0:
            return
        id_item = self.feedback_table.item(row, 0)
        status_item = self.feedback_table.item(row, 5)
        if not id_item or not status_item:
            return
        fb_id = int(id_item.data(Qt.ItemDataRole.UserRole))
        is_active = status_item.text() == "已启用"
        self.db.set_feedback_active(fb_id, not is_active)
        self.refresh_history_tab()

    def _on_delete_selected_feedback(self) -> None:
        row = self.feedback_table.currentRow()
        if row < 0:
            return
        id_item = self.feedback_table.item(row, 0)
        if not id_item:
            return
        fb_id = int(id_item.data(Qt.ItemDataRole.UserRole))
        self.db.delete_feedback(fb_id)
        self.refresh_history_tab()

    def _update_lessons_kpi(self, injected_last_run: Optional[int] = None) -> None:
        active_cnt = self.db.count_active_lessons()
        sub = (
            f"上次扫描已注入 {injected_last_run} 条"
            if injected_last_run is not None
            else "下次扫描自动注入 GLM-4"
        )
        self.kpi_lessons.set_value(f"{active_cnt} 条", sub)

    def _on_toggle_auto_scan(self, enabled: bool) -> None:
        if enabled:
            self._auto_timer.start()
            self.statusBar().showMessage(
                f"已开启后台定时监控：每 {self.config.auto_scan_interval_sec} 秒自动触发全市场扫描。",
                5000,
            )
        else:
            self._auto_timer.stop()
            self.statusBar().showMessage("已关闭后台定时监控。", 4000)

    def _on_auto_timer_tick(self) -> None:
        self.start_scan()

    def _set_alerts_enabled(self, enabled: bool) -> None:
        self._alerts_enabled = enabled
        self.chk_alerts.blockSignals(True)
        self.chk_alerts.setChecked(enabled)
        self.chk_alerts.blockSignals(False)
        self.floating_ball.set_alerts_enabled(enabled)

    def show_floating_ball(self) -> None:
        self.floating_ball.show()
        self.floating_ball.raise_()

    def hide_to_floating_ball(self) -> None:
        self.floating_ball.show()
        self.floating_ball.raise_()
        self.hide()

    def restore_from_floating_ball(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def preview_alert_popup(self) -> None:
        if self._current_result and self._current_result.decisions:
            target = self._current_result.alerts[0] if self._current_result.alerts else self._current_result.decisions[0]
        else:
            target = AIAnalysisResult(
                stock_code="300308",
                stock_name="中际旭创",
                signal="关注",
                confidence=86,
                summary="量比 2.15 叠加主力净流入 +7.4%，五维量化初筛综合分 91.2，已结合历史复盘风控规则通过校验。",
                bull_factors=["算力硬件板块量价齐升"],
                risk_factors=["关注短线冲高回踩承接"],
                suggested_action="纳入核心观察池，跟踪 5 日均线支撑。",
            )
        self.alert_popup.show_decision(target)

    def _on_alert_view_detail(self, stock_code: str) -> None:
        self.restore_from_floating_ball()
        self.tabs.setCurrentIndex(0)
        self.select_stock_by_code(stock_code)

    def force_quit(self) -> None:
        self._force_quitting = True
        self._cleanup_resources()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _cleanup_resources(self) -> None:
        self._auto_timer.stop()
        for worker in (self._worker, self._single_worker):
            if worker is not None and worker.isRunning():
                if hasattr(worker, "request_cancel"):
                    worker.request_cancel()
                worker.wait(2000)
        self.floating_ball.close()
        self.alert_popup.close()
        if self._tray_icon is not None:
            self._tray_icon.hide()

    def closeEvent(self, event) -> None:
        if self._force_quitting:
            self._cleanup_resources()
            event.accept()
            return
        # Minimize to always-on-top floating ball for background monitoring
        self.hide_to_floating_ball()
        event.ignore()
