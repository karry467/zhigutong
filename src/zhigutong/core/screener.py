"""Multi-factor quantitative screening funnel narrowing 5,000+ A-share symbols to ~50 top candidates."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Tuple

from zhigutong.models import (
    FactorBreakdown,
    ScreenedCandidate,
    ScreeningStats,
    StockSnapshot,
)


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _band_score(
    value: float,
    ideal_low: float,
    ideal_high: float,
    hard_low: float,
    hard_high: float,
) -> float:
    """Trapezoidal scoring curve returning 100 inside [ideal_low, ideal_high] and tapering smoothly."""
    if ideal_low <= value <= ideal_high:
        return 100.0
    if value < ideal_low:
        if value <= hard_low:
            return 10.0
        ratio = (value - hard_low) / max(1e-6, ideal_low - hard_low)
        return _clamp(10.0 + 90.0 * ratio)
    if value >= hard_high:
        return 15.0
    ratio = (hard_high - value) / max(1e-6, hard_high - ideal_high)
    return _clamp(15.0 + 85.0 * ratio)


@dataclass
class ScreenerConfig:
    """Configurable thresholds and factor weights for the quantitative funnel."""

    target_count: int = 50
    min_amount_yi: float = 0.8
    min_market_cap_yi: float = 20.0
    min_turnover_rate: float = 0.4
    max_turnover_rate: float = 28.0
    min_pe: float = 0.1
    max_pe: float = 160.0
    min_pb: float = 0.3
    max_pb: float = 25.0
    min_change_pct: float = -7.0
    max_change_pct: float = 15.0

    # Explainable 5-factor weights (sum == 1.00)
    weight_momentum: float = 0.25
    weight_volume_flow: float = 0.25
    weight_turnover: float = 0.20
    weight_valuation: float = 0.20
    weight_volatility: float = 0.10


class QuantitativeScreener:
    """Multi-stage A-share quantitative screening funnel (5,000+ -> ~50)."""

    def __init__(self, config: ScreenerConfig | None = None) -> None:
        self.config = config or ScreenerConfig()

    @staticmethod
    def is_st_or_risk_stock(stock: StockSnapshot) -> bool:
        upper_name = stock.name.upper()
        return (
            stock.is_st
            or upper_name.startswith("ST")
            or upper_name.startswith("*ST")
            or upper_name.startswith("S*ST")
            or "ST" in upper_name
            or "退" in stock.name
        )

    @staticmethod
    def is_suspended_or_invalid(stock: StockSnapshot) -> bool:
        return stock.is_suspended or stock.price <= 0.0 or stock.amount_yi <= 0.0

    def passes_liquidity_and_valuation(self, stock: StockSnapshot) -> bool:
        c = self.config
        if stock.amount_yi < c.min_amount_yi:
            return False
        if stock.market_cap_yi < c.min_market_cap_yi:
            return False
        if not (c.min_turnover_rate <= stock.turnover_rate <= c.max_turnover_rate):
            return False
        if not (c.min_pe <= stock.pe_ttm <= c.max_pe):
            return False
        if not (c.min_pb <= stock.pb <= c.max_pb):
            return False
        if not (c.min_change_pct <= stock.change_pct <= c.max_change_pct):
            return False
        return True

    def score_stock(self, stock: StockSnapshot) -> FactorBreakdown:
        # 1. Momentum & Trend (25%): reward healthy +1.5%..+6.5% trend & MA alignment
        change_part = _band_score(stock.change_pct, 1.5, 6.2, -5.0, 12.5)
        ma5_part = _band_score(stock.ma5_bias_pct, 0.5, 4.0, -5.0, 10.0)
        ma20_part = _band_score(stock.ma20_bias_pct, 1.5, 9.5, -8.0, 20.0)
        momentum_score = _clamp(0.55 * change_part + 0.25 * ma5_part + 0.20 * ma20_part)

        # 2. Volume Ratio & Capital Flow (25%): moderate volume expansion + net inflow
        vol_part = _band_score(stock.volume_ratio, 1.35, 3.0, 0.4, 6.5)
        inflow_part = _band_score(stock.main_net_inflow_pct, 2.5, 12.0, -8.0, 22.0)
        amount_bonus = 8.0 if stock.amount_yi >= 5.0 else (4.0 if stock.amount_yi >= 2.0 else 0.0)
        volume_flow_score = _clamp(0.55 * vol_part + 0.40 * inflow_part + amount_bonus)

        # 3. Turnover Health (20%): active liquidity without hyper-speculative churn
        turnover_score = _band_score(stock.turnover_rate, 2.5, 9.0, 0.4, 22.0)

        # 4. Valuation PE / PB (20%): reasonable GARP range
        pe_part = _band_score(stock.pe_ttm, 10.0, 40.0, 2.0, 145.0)
        pb_part = _band_score(stock.pb, 1.0, 5.2, 0.3, 18.0)
        valuation_score = _clamp(0.65 * pe_part + 0.35 * pb_part)

        # 5. Volatility Control (10%): orderly intraday amplitude
        volatility_score = _band_score(stock.amplitude, 2.2, 6.5, 0.5, 14.0)

        c = self.config
        composite = _clamp(
            momentum_score * c.weight_momentum
            + volume_flow_score * c.weight_volume_flow
            + turnover_score * c.weight_turnover
            + valuation_score * c.weight_valuation
            + volatility_score * c.weight_volatility
        )

        tags: List[str] = []
        if momentum_score >= 82:
            tags.append("趋势多头")
        if volume_flow_score >= 82:
            tags.append("放量资金流入")
        if turnover_score >= 85:
            tags.append("换手健康")
        if valuation_score >= 82:
            tags.append("估值合理")
        if volatility_score >= 85:
            tags.append("波动可控")
        if not tags:
            tags.append("均衡观察")

        return FactorBreakdown(
            momentum_score=round(momentum_score, 2),
            volume_flow_score=round(volume_flow_score, 2),
            turnover_score=round(turnover_score, 2),
            valuation_score=round(valuation_score, 2),
            volatility_score=round(volatility_score, 2),
            composite_score=round(composite, 2),
            tags=tags,
        )

    def screen(
        self,
        universe: Iterable[StockSnapshot],
        target_count: int | None = None,
    ) -> Tuple[List[ScreenedCandidate], ScreeningStats]:
        limit = target_count if target_count is not None else self.config.target_count
        limit = max(1, limit)

        total_scanned = 0
        excluded_st_suspended = 0
        excluded_liquidity_val = 0
        scored_pool: List[Tuple[StockSnapshot, FactorBreakdown]] = []

        for stock in universe:
            total_scanned += 1
            if self.is_st_or_risk_stock(stock) or self.is_suspended_or_invalid(stock):
                excluded_st_suspended += 1
                continue
            if not self.passes_liquidity_and_valuation(stock):
                excluded_liquidity_val += 1
                continue
            breakdown = self.score_stock(stock)
            scored_pool.append((stock, breakdown))

        scored_pool.sort(
            key=lambda item: (item[1].composite_score, item[0].amount_yi, item[0].code),
            reverse=True,
        )

        selected = scored_pool[:limit]
        candidates = [
            ScreenedCandidate(rank=idx, stock=stock, factors=breakdown)
            for idx, (stock, breakdown) in enumerate(selected, start=1)
        ]

        stats = ScreeningStats(
            total_scanned=total_scanned,
            excluded_st_suspended=excluded_st_suspended,
            excluded_liquidity_valuation=excluded_liquidity_val,
            qualified_pool=len(scored_pool),
            selected_count=len(candidates),
        )
        return candidates, stats
