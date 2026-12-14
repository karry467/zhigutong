"""Unit tests for 5,200+ stock universe generation and multi-factor quantitative funnel."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from zhigutong.core.market_data import MockMarketDataProvider
from zhigutong.core.screener import QuantitativeScreener, ScreenerConfig
from zhigutong.models import StockSnapshot


class TestQuantitativeScreener(unittest.TestCase):
    def test_5200_plus_universe_narrows_to_50_valid_candidates(self) -> None:
        provider = MockMarketDataProvider(universe_size=5260, seed=20250515)
        fetched = provider.fetch_market_snapshot()
        self.assertGreaterEqual(len(fetched.stocks), 5200)
        self.assertEqual(fetched.source, "mock")

        screener = QuantitativeScreener(ScreenerConfig(target_count=50))
        candidates, stats = screener.screen(fetched.stocks)

        self.assertEqual(stats.total_scanned, 5260)
        self.assertGreater(stats.excluded_st_suspended, 100)
        self.assertGreater(stats.excluded_liquidity_valuation, 500)
        self.assertEqual(len(candidates), 50)
        self.assertEqual(stats.selected_count, 50)

        # Verify monotonic rank ordering, valid score bounds, and strict ST/suspended exclusion
        prev_score = 101.0
        for idx, cand in enumerate(candidates, start=1):
            self.assertEqual(cand.rank, idx)
            self.assertFalse(cand.stock.is_st)
            self.assertFalse(cand.stock.is_suspended)
            self.assertNotIn("ST", cand.stock.name.upper())
            self.assertNotIn("退", cand.stock.name)
            self.assertGreater(cand.stock.price, 0.0)
            self.assertGreaterEqual(cand.factors.composite_score, 0.0)
            self.assertLessEqual(cand.factors.composite_score, 100.0)
            self.assertLessEqual(cand.factors.composite_score, prev_score + 1e-6)
            prev_score = cand.factors.composite_score

    def test_explicit_st_and_suspended_are_excluded(self) -> None:
        samples = [
            StockSnapshot(
                code="000999", name="*ST风险", board="深市主板", industry="化工材料",
                price=12.0, change_pct=4.0, volume_ratio=2.2, turnover_rate=5.0,
                amount_yi=8.0, pe_ttm=20.0, pb=2.1, market_cap_yi=120.0, amplitude=4.2,
                main_net_inflow_pct=6.0, ma5_bias_pct=2.0, ma20_bias_pct=5.0, is_st=True,
            ),
            StockSnapshot(
                code="600888", name="停牌股份", board="沪市主板", industry="半导体",
                price=0.0, change_pct=0.0, volume_ratio=0.0, turnover_rate=0.0,
                amount_yi=0.0, pe_ttm=22.0, pb=2.0, market_cap_yi=200.0, amplitude=0.0,
                is_suspended=True,
            ),
            StockSnapshot(
                code="300308", name="中际旭创", board="创业板", industry="算力硬件",
                price=142.0, change_pct=3.8, volume_ratio=2.1, turnover_rate=5.4,
                amount_yi=18.5, pe_ttm=28.0, pb=4.1, market_cap_yi=1560.0, amplitude=4.5,
                main_net_inflow_pct=7.2, ma5_bias_pct=2.1, ma20_bias_pct=5.6,
            ),
        ]
        screener = QuantitativeScreener(ScreenerConfig(target_count=10))
        candidates, stats = screener.screen(samples)
        self.assertEqual(stats.excluded_st_suspended, 2)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].stock.code, "300308")


if __name__ == "__main__":
    unittest.main()
