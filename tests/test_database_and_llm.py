"""Tests for SQLite persistence, feedback injection into GLM-4-Flash prompts, and LLM parsing."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from zhigutong.config import AppConfig
from zhigutong.core.database import Database
from zhigutong.core.llm_analyzer import (
    ZhipuLLMAnalyzer,
    build_analysis_messages,
    build_api_payload,
    parse_llm_json,
)
from zhigutong.core.screener import QuantitativeScreener
from zhigutong.models import ReviewFeedback, StockSnapshot


def _sample_candidate():
    stock = StockSnapshot(
        code="688256",
        name="寒武纪",
        board="科创板",
        industry="人工智能",
        price=395.0,
        change_pct=5.2,
        volume_ratio=2.4,
        turnover_rate=6.8,
        amount_yi=32.4,
        pe_ttm=115.0,
        pb=12.4,
        market_cap_yi=1650.0,
        amplitude=7.6,
        main_net_inflow_pct=5.8,
        ma5_bias_pct=3.1,
        ma20_bias_pct=7.5,
    )
    screener = QuantitativeScreener()
    candidates, _ = screener.screen([stock], target_count=5)
    return candidates[0]


class TestDatabaseAndLLM(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_zhigutong.db"
        self.db = Database(self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_sqlite_persistence_and_feedback_prompt_injection(self) -> None:
        cand = _sample_candidate()
        run_id = self.db.create_scan_run(mode="mock")
        self.db.save_candidates(run_id, [cand])

        # Record a specific review feedback lesson in SQLite
        unique_lesson = "动态市盈率超过100倍且振幅大于7%时严禁追高，必须下调置信度。"
        fb_id = self.db.add_review_feedback(
            ReviewFeedback(
                stock_code="688256",
                stock_name="寒武纪",
                signal_at_time="关注",
                outcome_pct=-5.4,
                rating="误判",
                lesson_text=unique_lesson,
                active_for_prompt=True,
            )
        )
        self.assertGreater(fb_id, 0)

        # Verify SQLite retrieves active lesson and Prompt actually injects it
        active_lessons = self.db.get_active_lessons(limit=5)
        self.assertEqual(len(active_lessons), 1)
        self.assertEqual(active_lessons[0].lesson_text, unique_lesson)

        messages = build_analysis_messages(cand, active_lessons)
        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[1]["role"], "user")
        self.assertIn(unique_lesson, messages[1]["content"])
        self.assertIn("688256", messages[1]["content"])
        self.assertIn("免微调 Prompt 注入", messages[1]["content"])

        # Deactivating feedback removes it from active prompt lessons
        self.db.set_feedback_active(fb_id, False)
        self.assertEqual(len(self.db.get_active_lessons(limit=5)), 0)

        # Re-enable and run Mock LLM analyzer to verify applied_lessons & SQLite decision log
        self.db.set_feedback_active(fb_id, True)
        cfg = AppConfig(app_mode="mock", db_path=self.db_path)
        analyzer = ZhipuLLMAnalyzer(cfg)
        active = self.db.get_active_lessons(limit=5)
        decision_with_lesson = analyzer.analyze(cand, active_lessons=active, mode="mock")
        decision_without_lesson = analyzer.analyze(cand, active_lessons=[], mode="mock")

        self.assertIn(decision_with_lesson.signal, ("关注", "观望", "谨慎"))
        self.assertGreaterEqual(decision_with_lesson.confidence, 0)
        self.assertLessEqual(decision_with_lesson.confidence, 100)
        self.assertLess(decision_with_lesson.confidence, decision_without_lesson.confidence)
        self.assertTrue(len(decision_with_lesson.applied_lessons) >= 1)

        dec_id = self.db.save_ai_decision(run_id, decision_with_lesson)
        self.assertGreater(dec_id, 0)
        saved_decisions = self.db.list_recent_decisions(limit=10)
        self.assertEqual(len(saved_decisions), 1)
        self.assertEqual(saved_decisions[0].stock_code, "688256")
        self.assertEqual(saved_decisions[0].prompt_lessons_count, 1)

    def test_live_api_payload_and_json_response_parsing(self) -> None:
        cand = _sample_candidate()
        messages = build_analysis_messages(cand, [])
        payload = build_api_payload(messages, model="glm-4-flash")
        self.assertEqual(payload["model"], "glm-4-flash")
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertEqual(len(payload["messages"]), 2)

        # Mocked HTTP response from Zhipu API endpoint
        fake_session = MagicMock()
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "signal": "观望",
                                "confidence": 74,
                                "summary": "AI 算力龙头放量活跃，但动态估值偏高建议等待回踩确认。",
                                "bull_factors": ["量能充沛", "资金净流入"],
                                "risk_factors": ["高PE估值波动大"],
                                "suggested_action": "关注5日均线支撑",
                                "applied_lessons": ["已参考高PE风控约束"],
                            },
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        fake_session.post.return_value = fake_resp

        cfg = AppConfig(app_mode="live", zhipu_api_key="test-key-123", zhipu_model="glm-4-flash")
        analyzer = ZhipuLLMAnalyzer(cfg, session=fake_session)
        result = analyzer.analyze(cand, active_lessons=[], mode="live")

        self.assertEqual(result.signal, "观望")
        self.assertEqual(result.confidence, 74)
        self.assertEqual(result.model_used, "glm-4-flash")
        fake_session.post.assert_called_once()
        call_kwargs = fake_session.post.call_args.kwargs
        self.assertEqual(call_kwargs["headers"]["Authorization"], "Bearer test-key-123")
        self.assertEqual(call_kwargs["json"]["model"], "glm-4-flash")

        # Markdown-fenced JSON parsing robustness
        fenced = '```json\n{"signal": "关注", "confidence": 120, "summary": "测试"}\n```'
        parsed = parse_llm_json(fenced)
        self.assertEqual(parsed["signal"], "关注")
        self.assertEqual(parsed["confidence"], 100)


if __name__ == "__main__":
    unittest.main()
