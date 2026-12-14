"""End-to-end asynchronous & synchronous analysis pipeline: Fetch -> Screen -> AI -> SQLite -> Alert."""

from __future__ import annotations

from typing import Callable, List, Optional

from zhigutong.config import AppConfig
from zhigutong.core.database import Database
from zhigutong.core.llm_analyzer import ZhipuLLMAnalyzer
from zhigutong.core.market_data import get_market_provider
from zhigutong.core.screener import QuantitativeScreener, ScreenerConfig
from zhigutong.models import (
    AIAnalysisResult,
    ScanRunResult,
    ScreenedCandidate,
    utc_now_iso,
)


ProgressCallback = Callable[[int, str], None]
CandidateCallback = Callable[[AIAnalysisResult], None]
AlertCallback = Callable[[AIAnalysisResult], None]
CancelCheck = Callable[[], bool]


class PipelineCancelledError(RuntimeError):
    """Raised internally when the user cancels an active scan run."""


class AnalysisPipeline:
    """Orchestrates full market fetch, multi-factor screening, AI reasoning, SQLite logging, and alerts."""

    def __init__(
        self,
        config: AppConfig,
        db: Database,
        screener: Optional[QuantitativeScreener] = None,
        analyzer: Optional[ZhipuLLMAnalyzer] = None,
    ) -> None:
        self.config = config
        self.db = db
        self.screener = screener or QuantitativeScreener(
            ScreenerConfig(target_count=config.screener_target_count)
        )
        self.analyzer = analyzer or ZhipuLLMAnalyzer(config=config)

    def run(
        self,
        mode: Optional[str] = None,
        target_candidates: Optional[int] = None,
        top_n: Optional[int] = None,
        seed: int = 20250515,
        progress_cb: Optional[ProgressCallback] = None,
        candidate_cb: Optional[CandidateCallback] = None,
        alert_cb: Optional[AlertCallback] = None,
        is_cancelled: Optional[CancelCheck] = None,
    ) -> ScanRunResult:
        effective_mode = (mode or self.config.app_mode).strip().lower()
        cand_limit = target_candidates or self.config.screener_target_count
        ai_limit = top_n or self.config.ai_top_n
        started_at = utc_now_iso()

        def emit_progress(pct: int, msg: str) -> None:
            if progress_cb:
                progress_cb(pct, msg)

        def check_cancel() -> None:
            if is_cancelled and is_cancelled():
                raise PipelineCancelledError("用户取消了当前扫描流水线")

        emit_progress(5, "正在读取 SQLite 历史复盘经验库...")
        active_lessons = self.db.get_active_lessons(limit=6)
        check_cancel()

        emit_progress(15, f"正在拉取全市场 A 股实时快照（模式: {effective_mode.upper()}）...")
        provider = get_market_provider(
            mode=effective_mode,
            universe_size=self.config.mock_universe_size,
            seed=seed,
        )
        market_res = provider.fetch_market_snapshot()
        check_cancel()

        emit_progress(
            32,
            f"已获取 {len(market_res.stocks):,} 只 A 股数据，正在执行五维量化初筛漏斗...",
        )
        candidates, stats = self.screener.screen(market_res.stocks, target_count=cand_limit)
        check_cancel()

        run_id = self.db.create_scan_run(mode=effective_mode, started_at=started_at)
        self.db.save_candidates(run_id, candidates)

        emit_progress(
            48,
            f"初筛漏斗完成：{stats.total_scanned:,} -> {stats.selected_count} 只候选（已注入 {len(active_lessons)} 条复盘经验）",
        )

        to_analyze = candidates[: min(ai_limit, len(candidates))]
        decisions: List[AIAnalysisResult] = []
        alerts: List[AIAnalysisResult] = []

        total_ai = max(1, len(to_analyze))
        for idx, cand in enumerate(to_analyze, start=1):
            check_cancel()
            pct = 48 + int((idx / total_ai) * 46)
            emit_progress(
                pct,
                f"AI 深度研判 ({idx}/{len(to_analyze)})：{cand.stock.code} {cand.stock.name}...",
            )
            decision = self.analyzer.analyze(cand, active_lessons=active_lessons, mode=effective_mode)
            self.db.save_ai_decision(run_id, decision)
            decisions.append(decision)

            if candidate_cb:
                candidate_cb(decision)

            if decision.signal == "关注" and decision.confidence >= self.config.alert_confidence_threshold:
                alerts.append(decision)
                if alert_cb:
                    alert_cb(decision)

        finished_at = utc_now_iso()
        self.db.finalize_scan_run(
            run_id=run_id,
            stats=stats,
            analyzed_count=len(decisions),
            high_confidence_count=len(alerts),
            injected_lessons_count=len(active_lessons),
            fallback_notice=market_res.fallback_notice,
            finished_at=finished_at,
        )

        emit_progress(
            100,
            f"扫描完成：{stats.total_scanned:,} -> {stats.selected_count} 候选 -> {len(decisions)} 深度分析 -> {len(alerts)} 条高置信推送",
        )

        return ScanRunResult(
            run_id=run_id,
            mode=effective_mode,
            started_at=started_at,
            finished_at=finished_at,
            stats=stats,
            candidates=candidates,
            decisions=decisions,
            alerts=alerts,
            injected_lessons=active_lessons,
            fallback_notice=market_res.fallback_notice,
        )

    def analyze_single_candidate(
        self,
        run_id: int,
        candidate: ScreenedCandidate,
        mode: Optional[str] = None,
    ) -> AIAnalysisResult:
        """Run on-demand AI deep analysis for any candidate row beyond the initial Top N."""
        effective_mode = (mode or self.config.app_mode).strip().lower()
        active_lessons = self.db.get_active_lessons(limit=6)
        decision = self.analyzer.analyze(candidate, active_lessons=active_lessons, mode=effective_mode)
        self.db.save_ai_decision(run_id, decision)
        return decision


try:
    from PySide6.QtCore import QThread, Signal

    class PipelineWorker(QThread):
        """Background Qt worker executing AnalysisPipeline without blocking the desktop UI."""

        progress_changed = Signal(int, str)
        candidate_analyzed = Signal(object)
        alert_triggered = Signal(object)
        run_completed = Signal(object)
        run_failed = Signal(str)

        def __init__(
            self,
            pipeline: AnalysisPipeline,
            mode: str,
            top_n: int,
            target_candidates: int,
            seed: int = 20250515,
            parent=None,
        ) -> None:
            super().__init__(parent)
            self.pipeline = pipeline
            self.mode = mode
            self.top_n = top_n
            self.target_candidates = target_candidates
            self.seed = seed
            self._cancel_requested = False

        def request_cancel(self) -> None:
            self._cancel_requested = True

        def run(self) -> None:
            try:
                result = self.pipeline.run(
                    mode=self.mode,
                    target_candidates=self.target_candidates,
                    top_n=self.top_n,
                    seed=self.seed,
                    progress_cb=lambda pct, msg: self.progress_changed.emit(pct, msg),
                    candidate_cb=lambda dec: self.candidate_analyzed.emit(dec),
                    alert_cb=lambda alert: self.alert_triggered.emit(alert),
                    is_cancelled=lambda: self._cancel_requested,
                )
                self.run_completed.emit(result)
            except PipelineCancelledError as exc:
                self.run_failed.emit(str(exc))
            except Exception as exc:
                self.run_failed.emit(f"流水线执行失败：{exc}")

    class SingleAnalysisWorker(QThread):
        """Background Qt worker analyzing a single user-selected candidate on demand."""

        finished_decision = Signal(object)
        failed = Signal(str)

        def __init__(
            self,
            pipeline: AnalysisPipeline,
            run_id: int,
            candidate: ScreenedCandidate,
            mode: str,
            parent=None,
        ) -> None:
            super().__init__(parent)
            self.pipeline = pipeline
            self.run_id = run_id
            self.candidate = candidate
            self.mode = mode

        def run(self) -> None:
            try:
                decision = self.pipeline.analyze_single_candidate(
                    run_id=self.run_id,
                    candidate=self.candidate,
                    mode=self.mode,
                )
                self.finished_decision.emit(decision)
            except Exception as exc:
                self.failed.emit(f"单股 AI 分析失败：{exc}")

except ImportError:
    PipelineWorker = None  # type: ignore
    SingleAnalysisWorker = None  # type: ignore
