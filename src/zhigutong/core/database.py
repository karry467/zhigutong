"""SQLite persistence for scan runs, candidates, AI decisions, and review feedback loop."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterator, List, Optional

from zhigutong.models import (
    AIAnalysisResult,
    ReviewFeedback,
    ScreenedCandidate,
    ScreeningStats,
    utc_now_iso,
)


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS scan_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mode TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    total_scanned INTEGER NOT NULL DEFAULT 0,
    filtered_st_suspended INTEGER NOT NULL DEFAULT 0,
    filtered_liquidity_val INTEGER NOT NULL DEFAULT 0,
    candidate_count INTEGER NOT NULL DEFAULT 0,
    analyzed_count INTEGER NOT NULL DEFAULT 0,
    high_confidence_count INTEGER NOT NULL DEFAULT 0,
    injected_lessons_count INTEGER NOT NULL DEFAULT 0,
    fallback_notice TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS screening_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    rank INTEGER NOT NULL,
    stock_code TEXT NOT NULL,
    stock_name TEXT NOT NULL,
    board TEXT NOT NULL,
    industry TEXT NOT NULL,
    price REAL NOT NULL,
    change_pct REAL NOT NULL,
    volume_ratio REAL NOT NULL,
    turnover_rate REAL NOT NULL,
    amount_yi REAL NOT NULL,
    pe_ttm REAL NOT NULL,
    pb REAL NOT NULL,
    market_cap_yi REAL NOT NULL,
    amplitude REAL NOT NULL,
    composite_score REAL NOT NULL,
    momentum_score REAL NOT NULL,
    volume_flow_score REAL NOT NULL,
    turnover_score REAL NOT NULL,
    valuation_score REAL NOT NULL,
    volatility_score REAL NOT NULL,
    tags_json TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES scan_runs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    stock_code TEXT NOT NULL,
    stock_name TEXT NOT NULL,
    signal TEXT NOT NULL,
    confidence INTEGER NOT NULL,
    summary TEXT NOT NULL,
    bull_factors_json TEXT NOT NULL,
    risk_factors_json TEXT NOT NULL,
    suggested_action TEXT NOT NULL,
    applied_lessons_json TEXT NOT NULL,
    model_used TEXT NOT NULL,
    prompt_lessons_count INTEGER NOT NULL DEFAULT 0,
    raw_response TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES scan_runs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS review_feedbacks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    decision_id INTEGER,
    stock_code TEXT NOT NULL,
    stock_name TEXT NOT NULL,
    signal_at_time TEXT NOT NULL,
    outcome_pct REAL NOT NULL,
    rating TEXT NOT NULL,
    lesson_text TEXT NOT NULL,
    active_for_prompt INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY(decision_id) REFERENCES ai_decisions(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_candidates_run ON screening_candidates(run_id, rank);
CREATE INDEX IF NOT EXISTS idx_decisions_run ON ai_decisions(run_id, confidence DESC);
CREATE INDEX IF NOT EXISTS idx_feedback_active ON review_feedbacks(active_for_prompt, id DESC);
"""


class Database:
    """Thread-safe local SQLite storage powering decision history and review-feedback injection."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def create_scan_run(self, mode: str, started_at: Optional[str] = None) -> int:
        ts = started_at or utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO scan_runs (mode, started_at) VALUES (?, ?)",
                (mode, ts),
            )
            return int(cur.lastrowid)

    def finalize_scan_run(
        self,
        run_id: int,
        stats: ScreeningStats,
        analyzed_count: int,
        high_confidence_count: int,
        injected_lessons_count: int,
        fallback_notice: str = "",
        finished_at: Optional[str] = None,
    ) -> None:
        ts = finished_at or utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE scan_runs
                SET finished_at = ?,
                    total_scanned = ?,
                    filtered_st_suspended = ?,
                    filtered_liquidity_val = ?,
                    candidate_count = ?,
                    analyzed_count = ?,
                    high_confidence_count = ?,
                    injected_lessons_count = ?,
                    fallback_notice = ?
                WHERE id = ?
                """,
                (
                    ts,
                    stats.total_scanned,
                    stats.excluded_st_suspended,
                    stats.excluded_liquidity_valuation,
                    stats.selected_count,
                    analyzed_count,
                    high_confidence_count,
                    injected_lessons_count,
                    fallback_notice,
                    run_id,
                ),
            )

    def save_candidates(self, run_id: int, candidates: List[ScreenedCandidate]) -> None:
        if not candidates:
            return
        rows = [
            (
                run_id,
                c.rank,
                c.stock.code,
                c.stock.name,
                c.stock.board,
                c.stock.industry,
                c.stock.price,
                c.stock.change_pct,
                c.stock.volume_ratio,
                c.stock.turnover_rate,
                c.stock.amount_yi,
                c.stock.pe_ttm,
                c.stock.pb,
                c.stock.market_cap_yi,
                c.stock.amplitude,
                c.factors.composite_score,
                c.factors.momentum_score,
                c.factors.volume_flow_score,
                c.factors.turnover_score,
                c.factors.valuation_score,
                c.factors.volatility_score,
                json.dumps(c.factors.tags, ensure_ascii=False),
            )
            for c in candidates
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO screening_candidates (
                    run_id, rank, stock_code, stock_name, board, industry,
                    price, change_pct, volume_ratio, turnover_rate, amount_yi,
                    pe_ttm, pb, market_cap_yi, amplitude,
                    composite_score, momentum_score, volume_flow_score,
                    turnover_score, valuation_score, volatility_score, tags_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def save_ai_decision(self, run_id: int, decision: AIAnalysisResult) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO ai_decisions (
                    run_id, stock_code, stock_name, signal, confidence,
                    summary, bull_factors_json, risk_factors_json,
                    suggested_action, applied_lessons_json,
                    model_used, prompt_lessons_count, raw_response, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    decision.stock_code,
                    decision.stock_name,
                    decision.signal,
                    int(decision.confidence),
                    decision.summary,
                    json.dumps(decision.bull_factors, ensure_ascii=False),
                    json.dumps(decision.risk_factors, ensure_ascii=False),
                    decision.suggested_action,
                    json.dumps(decision.applied_lessons, ensure_ascii=False),
                    decision.model_used,
                    int(decision.prompt_lessons_count),
                    decision.raw_response,
                    decision.created_at,
                ),
            )
            decision_id = int(cur.lastrowid)
            decision.decision_id = decision_id
            decision.run_id = run_id
            return decision_id

    def add_review_feedback(self, feedback: ReviewFeedback) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO review_feedbacks (
                    decision_id, stock_code, stock_name, signal_at_time,
                    outcome_pct, rating, lesson_text, active_for_prompt, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    feedback.decision_id,
                    feedback.stock_code,
                    feedback.stock_name,
                    feedback.signal_at_time,
                    float(feedback.outcome_pct),
                    feedback.rating,
                    feedback.lesson_text.strip(),
                    1 if feedback.active_for_prompt else 0,
                    feedback.created_at,
                ),
            )
            feedback.id = int(cur.lastrowid)
            return feedback.id

    def set_feedback_active(self, feedback_id: int, active: bool) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE review_feedbacks SET active_for_prompt = ? WHERE id = ?",
                (1 if active else 0, feedback_id),
            )

    def delete_feedback(self, feedback_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM review_feedbacks WHERE id = ?", (feedback_id,))

    def get_active_lessons(self, limit: int = 6) -> List[ReviewFeedback]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM review_feedbacks
                WHERE active_for_prompt = 1
                ORDER BY id DESC
                LIMIT ?
                """,
                (max(1, limit),),
            ).fetchall()
        return [self._row_to_feedback(r) for r in rows]

    def list_review_feedbacks(self, limit: int = 100) -> List[ReviewFeedback]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM review_feedbacks ORDER BY id DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
        return [self._row_to_feedback(r) for r in rows]

    def list_recent_decisions(self, limit: int = 100) -> List[AIAnalysisResult]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM ai_decisions ORDER BY id DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
        results: List[AIAnalysisResult] = []
        for r in rows:
            results.append(
                AIAnalysisResult(
                    decision_id=int(r["id"]),
                    run_id=int(r["run_id"]),
                    stock_code=str(r["stock_code"]),
                    stock_name=str(r["stock_name"]),
                    signal=str(r["signal"]),
                    confidence=int(r["confidence"]),
                    summary=str(r["summary"]),
                    bull_factors=json.loads(r["bull_factors_json"] or "[]"),
                    risk_factors=json.loads(r["risk_factors_json"] or "[]"),
                    suggested_action=str(r["suggested_action"]),
                    applied_lessons=json.loads(r["applied_lessons_json"] or "[]"),
                    model_used=str(r["model_used"]),
                    prompt_lessons_count=int(r["prompt_lessons_count"]),
                    raw_response=str(r["raw_response"]),
                    created_at=str(r["created_at"]),
                )
            )
        return results

    def list_recent_runs(self, limit: int = 30) -> List[Dict[str, object]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM scan_runs ORDER BY id DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_run_candidates(self, run_id: int) -> List[Dict[str, object]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM screening_candidates WHERE run_id = ? ORDER BY rank ASC",
                (run_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def count_active_lessons(self) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM review_feedbacks WHERE active_for_prompt = 1"
            ).fetchone()
        return int(row["cnt"]) if row else 0

    def seed_sample_feedbacks_if_empty(self) -> int:
        """Seed 2 concise starter review lessons for first-time interactive demo."""
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM review_feedbacks").fetchone()
            if row and int(row["cnt"]) > 0:
                return 0

        samples = [
            ReviewFeedback(
                stock_code="300308",
                stock_name="中际旭创",
                signal_at_time="关注",
                outcome_pct=6.85,
                rating="有效",
                lesson_text="温和放量（量比1.6-2.8）且主力净流入为正、换手率处于3%-8%区间时，趋势延续性更稳健。",
                active_for_prompt=True,
            ),
            ReviewFeedback(
                stock_code="688256",
                stock_name="寒武纪",
                signal_at_time="关注",
                outcome_pct=-4.20,
                rating="误判",
                lesson_text="动态市盈率高于80倍且日内振幅超过7%的高位追涨标的，需下调置信度并优先标记回踩观察风险。",
                active_for_prompt=True,
            ),
        ]
        for fb in samples:
            self.add_review_feedback(fb)
        return len(samples)

    @staticmethod
    def _row_to_feedback(row: sqlite3.Row) -> ReviewFeedback:
        return ReviewFeedback(
            id=int(row["id"]),
            decision_id=int(row["decision_id"]) if row["decision_id"] is not None else None,
            stock_code=str(row["stock_code"]),
            stock_name=str(row["stock_name"]),
            signal_at_time=str(row["signal_at_time"]),
            outcome_pct=float(row["outcome_pct"]),
            rating=str(row["rating"]),
            lesson_text=str(row["lesson_text"]),
            active_for_prompt=bool(row["active_for_prompt"]),
            created_at=str(row["created_at"]),
        )
