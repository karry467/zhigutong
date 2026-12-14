"""Zhigutong (智股通) CLI and Desktop GUI entrypoint."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow running `python main.py` directly from repository root without editable install
ROOT_DIR = Path(__file__).resolve().parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from zhigutong import __app_name__, __version__
from zhigutong.config import AppConfig
from zhigutong.core.database import Database
from zhigutong.core.pipeline import AnalysisPipeline


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zhigutong",
        description=f"{__app_name__} v{__version__}",
    )
    parser.add_argument(
        "--cli",
        action="store_true",
        help="无界面 CLI 模式执行完整量化漏斗 + AI 研判 + SQLite 落库并打印摘要",
    )
    parser.add_argument(
        "--mode",
        choices=("mock", "live"),
        default=None,
        help="覆盖 .env 中的运行模式 (mock | live)",
    )
    parser.add_argument(
        "--target",
        type=int,
        default=None,
        help="量化初筛漏斗保留的候选股数量（默认 50）",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=None,
        help="送入 AI 深度分析的前 N 只候选股（默认读取 AI_TOP_N）",
    )
    parser.add_argument(
        "--db",
        type=str,
        default=None,
        help="自定义 SQLite 数据库文件路径",
    )
    parser.add_argument(
        "--seed-demo-lessons",
        action="store_true",
        help="若复盘库为空，预置 2 条示例复盘经验以演示 Prompt 注入效果",
    )
    return parser


def run_cli(args: argparse.Namespace, config: AppConfig) -> int:
    if args.mode:
        config.app_mode = args.mode
    if args.db:
        config.db_path = Path(args.db)

    db = Database(config.db_path)
    if args.seed_demo_lessons:
        db.seed_sample_feedbacks_if_empty()

    pipeline = AnalysisPipeline(config=config, db=db)

    def on_progress(pct: int, msg: str) -> None:
        print(f"[{pct:3d}%] {msg}")

    result = pipeline.run(
        mode=config.app_mode,
        target_candidates=args.target or config.screener_target_count,
        top_n=args.top or config.ai_top_n,
        progress_cb=on_progress,
    )

    print("\n" + "=" * 76)
    print(f"{__app_name__} | 批次 #{result.run_id} | 模式: {result.mode.upper()}")
    print(
        f"全市场漏斗: {result.stats.total_scanned:,} 只 -> "
        f"剔除ST/停牌 {result.stats.excluded_st_suspended} -> "
        f"剔除流动性/估值异常 {result.stats.excluded_liquidity_valuation} -> "
        f"精选候选 {result.stats.selected_count} 只"
    )
    print(
        f"AI 深度分析: {len(result.decisions)} 只 | "
        f"高置信推送: {len(result.alerts)} 条 | "
        f"注入历史复盘经验: {len(result.injected_lessons)} 条"
    )
    if result.fallback_notice:
        print(f"[降级提示] {result.fallback_notice}")
    print("-" * 76)
    print(f"{'排名':<4} {'代码':<8} {'名称':<10} {'行业':<10} {'量化分':>6} {'信号':<6} {'置信度':>6}")
    print("-" * 76)
    cand_map = {c.stock.code: c for c in result.candidates}
    for dec in result.decisions:
        c = cand_map[dec.stock_code]
        print(
            f"#{c.rank:<3} {dec.stock_code:<8} {dec.stock_name:<10} "
            f"{c.stock.industry:<10} {c.factors.composite_score:>6.1f} "
            f"{dec.signal:<6} {dec.confidence:>5d}%"
        )
        print(f"     摘要: {dec.summary}")
        if dec.applied_lessons:
            print(f"     复盘约束: {dec.applied_lessons[0]}")
    print("=" * 76)
    print(f"SQLite 日志已写入: {db.db_path}")
    print("免责声明: 以上结果仅用于量化算法研究与个人复盘，不构成任何投资建议。")
    return 0


def run_gui(args: argparse.Namespace, config: AppConfig) -> int:
    if args.mode:
        config.app_mode = args.mode
    if args.db:
        config.db_path = Path(args.db)

    from PySide6.QtWidgets import QApplication
    from zhigutong.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setQuitOnLastWindowClosed(False)

    win = MainWindow(config=config, auto_seed_demo=True)
    win.show()
    win.show_floating_ball()
    return app.exec()


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    config = AppConfig.from_env()
    if args.cli:
        return run_cli(args, config)
    return run_gui(args, config)


if __name__ == "__main__":
    raise SystemExit(main())
