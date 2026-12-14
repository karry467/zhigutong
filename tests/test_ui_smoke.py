"""Headless PySide6 offscreen smoke tests for MainWindow, FloatingBallWidget, and AlertPopupWidget."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtWidgets import QApplication

from zhigutong.config import AppConfig
from zhigutong.core.database import Database
from zhigutong.core.pipeline import AnalysisPipeline
from zhigutong.ui.floating_ball import AlertPopupWidget, FloatingBallWidget
from zhigutong.ui.main_window import MainWindow


class TestPySide6UISmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_mainwindow_floating_ball_and_alert_popup_offscreen(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "ui_smoke.db"
            cfg = AppConfig(app_mode="mock", db_path=db_path, screener_target_count=50, ai_top_n=4)
            db = Database(db_path)

            win = MainWindow(config=cfg, db=db, auto_seed_demo=True)
            self.assertIsInstance(win.floating_ball, FloatingBallWidget)
            self.assertIsInstance(win.alert_popup, AlertPopupWidget)

            # Run pipeline synchronously and bind result to UI
            result = AnalysisPipeline(config=cfg, db=db).run(mode="mock", target_candidates=50, top_n=4)
            win.apply_scan_result(result)
            self._app.processEvents()

            self.assertEqual(win.candidate_table.rowCount(), 50)
            self.assertEqual(win.kpi_candidates.value_lbl.text(), "50")
            self.assertEqual(win.kpi_analyzed.value_lbl.text(), "4")

            # Verify interactive review feedback form writes to SQLite and updates Prompt Preview
            custom_rule = "单日换手超过15%且量比>4时谨慎追高，优先观察次日缩量承接。"
            win.fb_outcome_spin.setValue(-2.8)
            win.fb_rating_combo.setCurrentText("误判")
            win.fb_lesson_edit.setPlainText(custom_rule)
            fb_id = win.save_review_feedback()
            self.assertIsNotNone(fb_id)
            self.assertIn(custom_rule, win.prompt_preview.toPlainText())

            # Exercise floating ball & alert popup rendering in offscreen mode
            win.floating_ball.set_status("alert", "3信号", signal_count=3)
            win.floating_ball.show()
            win.floating_ball.repaint()
            win.preview_alert_popup()
            self._app.processEvents()

            # Clean shutdown without hanging threads or widgets
            win._force_quitting = True
            win.close()
            self._app.processEvents()


if __name__ == "__main__":
    unittest.main()
