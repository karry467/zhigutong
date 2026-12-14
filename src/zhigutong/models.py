"""Domain data structures shared across screening, database, LLM, and UI layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional


def utc_now_iso() -> str:
    """Return local-friendly ISO timestamp string (YYYY-MM-DD HH:MM:SS)."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class StockSnapshot:
    """Point-in-time market snapshot for a single A-share stock."""

    code: str
    name: str
    board: str
    industry: str
    price: float
    change_pct: float
    volume_ratio: float
    turnover_rate: float
    amount_yi: float
    pe_ttm: float
    pb: float
    market_cap_yi: float
    amplitude: float
    main_net_inflow_pct: float = 0.0
    ma5_bias_pct: float = 0.0
    ma20_bias_pct: float = 0.0
    is_st: bool = False
    is_suspended: bool = False


@dataclass
class FactorBreakdown:
    """Explainable 5-factor quantitative score breakdown (each 0-100)."""

    momentum_score: float
    volume_flow_score: float
    turnover_score: float
    valuation_score: float
    volatility_score: float
    composite_score: float
    tags: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, float]:
        return {
            "动量趋势 (25%)": round(self.momentum_score, 2),
            "量能资金 (25%)": round(self.volume_flow_score, 2),
            "换手健康 (20%)": round(self.turnover_score, 2),
            "估值合理 (20%)": round(self.valuation_score, 2),
            "波动控制 (10%)": round(self.volatility_score, 2),
        }


@dataclass
class ScreenedCandidate:
    """A stock passing the multi-factor quantitative funnel."""

    rank: int
    stock: StockSnapshot
    factors: FactorBreakdown


@dataclass
class ScreeningStats:
    """Funnel telemetry from full universe down to top candidates."""

    total_scanned: int
    excluded_st_suspended: int
    excluded_liquidity_valuation: int
    qualified_pool: int
    selected_count: int


@dataclass
class ReviewFeedback:
    """Historical post-decision review lesson persisted in SQLite for prompt injection."""

    stock_code: str
    stock_name: str
    signal_at_time: str
    outcome_pct: float
    rating: str  # "有效" | "一般" | "误判"
    lesson_text: str
    active_for_prompt: bool = True
    decision_id: Optional[int] = None
    id: Optional[int] = None
    created_at: str = field(default_factory=utc_now_iso)


@dataclass
class AIAnalysisResult:
    """Structured AI analysis output returned by GLM-4-Flash or deterministic Mock analyzer."""

    stock_code: str
    stock_name: str
    signal: str  # "关注" | "观望" | "谨慎"
    confidence: int  # 0..100
    summary: str
    bull_factors: List[str]
    risk_factors: List[str]
    suggested_action: str
    applied_lessons: List[str] = field(default_factory=list)
    model_used: str = "mock-glm-4-flash"
    prompt_lessons_count: int = 0
    raw_response: str = ""
    created_at: str = field(default_factory=utc_now_iso)
    decision_id: Optional[int] = None
    run_id: Optional[int] = None


@dataclass
class ScanRunResult:
    """Complete output of a single pipeline execution."""

    run_id: int
    mode: str
    started_at: str
    finished_at: str
    stats: ScreeningStats
    candidates: List[ScreenedCandidate]
    decisions: List[AIAnalysisResult]
    alerts: List[AIAnalysisResult]
    injected_lessons: List[ReviewFeedback]
    fallback_notice: str = ""

    def decision_map(self) -> Dict[str, AIAnalysisResult]:
        return {d.stock_code: d for d in self.decisions}
