"""End-to-end pipeline and CLI subprocess verification tests."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from zhigutong.config import AppConfig
from zhigutong.core.database import Database
from zhigutong.core.pipeline import AnalysisPipeline


class TestPipelineAndCLI(unittest.TestCase):
    def test_end_to_end_pipeline_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "pipeline.db"
            cfg = AppConfig(app_mode="mock", db_path=db_path, screener_target_count=50, ai_top_n=5)
            db = Database(db_path)
            db.seed_sample_feedbacks_if_empty()

            pipeline = AnalysisPipeline(config=cfg, db=db)
            progress_events = []
            res = pipeline.run(
                mode="mock",
                target_candidates=50,
                top_n=5,
                progress_cb=lambda pct, msg: progress_events.append((pct, msg)),
            )

            self.assertEqual(res.stats.total_scanned, 5260)
            self.assertEqual(len(res.candidates), 50)
            self.assertEqual(len(res.decisions), 5)
            self.assertEqual(len(res.injected_lessons), 2)
            self.assertGreaterEqual(len(progress_events), 5)
            self.assertEqual(progress_events[-1][0], 100)

            runs = db.list_recent_runs(limit=5)
            self.assertEqual(len(runs), 1)
            self.assertEqual(runs[0]["candidate_count"], 50)
            self.assertEqual(runs[0]["analyzed_count"], 5)
            self.assertEqual(len(db.get_run_candidates(res.run_id)), 50)

    def test_cli_entrypoint_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "cli.db"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "main.py"),
                    "--cli",
                    "--mode",
                    "mock",
                    "--top",
                    "5",
                    "--seed-demo-lessons",
                    "--db",
                    str(db_path),
                ],
                cwd=str(ROOT),
                env={**os.environ, "PYTHONUTF8": "1"},
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, msg=f"STDERR:\n{proc.stderr}\nSTDOUT:\n{proc.stdout}")
            self.assertIn("全市场漏斗: 5,260", proc.stdout)
            self.assertIn("精选候选 50 只", proc.stdout)
            self.assertIn("AI 深度分析: 5 只", proc.stdout)
            self.assertIn("注入历史复盘经验: 2 条", proc.stdout)
            self.assertTrue(db_path.exists())


if __name__ == "__main__":
    unittest.main()
