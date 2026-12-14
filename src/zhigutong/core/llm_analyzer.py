"""Zhipu GLM-4-Flash structured analyzer with zero-finetuning review feedback prompt injection."""

from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List, Optional

import requests

from zhigutong.config import AppConfig
from zhigutong.models import AIAnalysisResult, ReviewFeedback, ScreenedCandidate, utc_now_iso


VALID_SIGNALS = ("关注", "观望", "谨慎")

SYSTEM_PROMPT = """你是一位严谨的 A 股量化与风控研究助手（智股通 AI 引擎）。
你的任务是基于输入的个股多因子量化初筛指标与历史复盘经验约束，给出客观、可解释、严格结构化的研究判断。
重要声明：输出仅用于量化研究与个人复盘决策辅助，不构成任何投资承诺。

请严格仅输出一个合法 JSON 对象，不要包含额外解释文本，JSON 字段要求如下：
{
  "signal": "关注 | 观望 | 谨慎",
  "confidence": 0到100之间的整数,
  "summary": "60-120字的核心研判摘要，结合量价、估值与资金面",
  "bull_factors": ["优势/催化因素1", "优势/催化因素2", "优势/催化因素3"],
  "risk_factors": ["风险/约束因素1", "风险/约束因素2"],
  "suggested_action": "具体可执行的跟踪/风控观察建议（如观察回踩均线或成交额持续性）",
  "applied_lessons": ["逐条说明本次研判如何吸收或约束了注入的历史复盘经验"]
}
"""


def format_lessons_block(active_lessons: List[ReviewFeedback]) -> str:
    """Format SQLite review feedback records into a prompt-ready constraint block."""
    if not active_lessons:
        return "（当前暂无启用的历史复盘经验，请按标准多因子风控框架执行研判。）"

    lines: List[str] = []
    for idx, fb in enumerate(active_lessons, start=1):
        lines.append(
            f"{idx}. [历史复盘 #{fb.id or idx} | {fb.stock_code} {fb.stock_name} | "
            f"原信号:{fb.signal_at_time} | 实际表现:{fb.outcome_pct:+.2f}% | 评价:{fb.rating}] "
            f"经验约束：{fb.lesson_text}"
        )
    return "\n".join(lines)


def build_analysis_messages(
    candidate: ScreenedCandidate,
    active_lessons: List[ReviewFeedback],
) -> List[Dict[str, str]]:
    """Build chat messages combining quantitative metrics and SQLite review feedback lessons."""
    s = candidate.stock
    f = candidate.factors
    lessons_block = format_lessons_block(active_lessons)

    user_content = (
        f"### 一、候选标的基础与盘面数据（全市场初筛排名 #{candidate.rank}）\n"
        f"- 标的：{s.code} {s.name}（{s.board} / {s.industry}）\n"
        f"- 价格与涨跌：最新价 {s.price:.2f} 元，涨跌幅 {s.change_pct:+.2f}%，日内振幅 {s.amplitude:.2f}%\n"
        f"- 量价与资金：量比 {s.volume_ratio:.2f}，换手率 {s.turnover_rate:.2f}%，成交额 {s.amount_yi:.2f} 亿元，"
        f"主力净流入占比 {s.main_net_inflow_pct:+.2f}%\n"
        f"- 均线与估值：MA5 偏离 {s.ma5_bias_pct:+.2f}%，MA20 偏离 {s.ma20_bias_pct:+.2f}%，"
        f"动态 PE {s.pe_ttm:.2f}，PB {s.pb:.2f}，总市值 {s.market_cap_yi:.1f} 亿元\n\n"
        f"### 二、五维量化初筛打分（综合分 {f.composite_score:.2f} / 100）\n"
        f"- 动量趋势 (25%)：{f.momentum_score:.2f}\n"
        f"- 量能资金 (25%)：{f.volume_flow_score:.2f}\n"
        f"- 换手健康 (20%)：{f.turnover_score:.2f}\n"
        f"- 估值合理 (20%)：{f.valuation_score:.2f}\n"
        f"- 波动控制 (10%)：{f.volatility_score:.2f}\n"
        f"- 量化标签：{', '.join(f.tags)}\n\n"
        f"### 三、历史复盘经验约束（免微调 Prompt 注入，共 {len(active_lessons)} 条）\n"
        f"{lessons_block}\n\n"
        f"请结合上述量化因子与历史复盘约束完成深度研判，并在 applied_lessons 中显式列出引用到的经验。"
    )

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def build_api_payload(
    messages: List[Dict[str, str]],
    model: str = "glm-4-flash",
    temperature: float = 0.25,
) -> Dict[str, Any]:
    """Construct the Zhipu GLM-4-Flash Chat Completions JSON request body."""
    return {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": 900,
        "response_format": {"type": "json_object"},
    }


def _extract_json_text(raw_text: str) -> str:
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def parse_llm_json(raw_text: str) -> Dict[str, Any]:
    """Parse and sanitize structured JSON returned by the LLM."""
    cleaned = _extract_json_text(raw_text)
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("LLM JSON root must be an object")

    signal = str(data.get("signal", "观望")).strip()
    if signal not in VALID_SIGNALS:
        if any(k in signal for k in ("买", "强", "关注", "推荐")):
            signal = "关注"
        elif any(k in signal for k in ("卖", "减", "回避", "谨慎", "风险")):
            signal = "谨慎"
        else:
            signal = "观望"

    try:
        confidence = int(round(float(data.get("confidence", 60))))
    except (TypeError, ValueError):
        confidence = 60
    confidence = max(0, min(100, confidence))

    def _str_list(key: str) -> List[str]:
        val = data.get(key, [])
        if isinstance(val, str) and val.strip():
            return [val.strip()]
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()]
        return []

    summary = str(data.get("summary", "")).strip() or "已完成多因子综合评估，请结合风控纪律跟踪量价持续性。"
    suggested_action = (
        str(data.get("suggested_action", "")).strip()
        or "建议加入自选池，跟踪 5 日均线承接与成交额持续性，避免盘中情绪化追高。"
    )

    return {
        "signal": signal,
        "confidence": confidence,
        "summary": summary,
        "bull_factors": _str_list("bull_factors") or ["多因子综合评分处于全市场前 1% 候选池"],
        "risk_factors": _str_list("risk_factors") or ["短期波动受大盘情绪与板块轮动影响"],
        "suggested_action": suggested_action,
        "applied_lessons": _str_list("applied_lessons"),
    }


class ZhipuLLMAnalyzer:
    """Analyzer supporting both live Zhipu GLM-4-Flash API and deterministic Mock reasoning."""

    def __init__(self, config: AppConfig, session: Optional[requests.Session] = None) -> None:
        self.config = config
        self.session = session or requests.Session()

    def analyze(
        self,
        candidate: ScreenedCandidate,
        active_lessons: Optional[List[ReviewFeedback]] = None,
        mode: Optional[str] = None,
    ) -> AIAnalysisResult:
        lessons = list(active_lessons or [])
        effective_mode = (mode or self.config.app_mode).strip().lower()
        messages = build_analysis_messages(candidate, lessons)

        if effective_mode == "live" and self.config.zhipu_api_key:
            try:
                return self._analyze_live(candidate, lessons, messages)
            except Exception as exc:
                fallback = self._analyze_mock(candidate, lessons)
                fallback.model_used = f"mock-fallback ({exc.__class__.__name__})"
                fallback.risk_factors.append(f"GLM-4-Flash 在线调用异常（{exc}），已自动降级为本地规则分析。")
                return fallback

        result = self._analyze_mock(candidate, lessons)
        if effective_mode == "live" and not self.config.zhipu_api_key:
            result.model_used = "mock-fallback (未配置 ZHIPU_API_KEY)"
        return result

    def _analyze_live(
        self,
        candidate: ScreenedCandidate,
        lessons: List[ReviewFeedback],
        messages: List[Dict[str, str]],
    ) -> AIAnalysisResult:
        payload = build_api_payload(messages, model=self.config.zhipu_model)
        headers = {
            "Authorization": f"Bearer {self.config.zhipu_api_key}",
            "Content-Type": "application/json",
        }

        last_err: Optional[Exception] = None
        attempts = self.config.llm_max_retries + 1
        for attempt in range(attempts):
            try:
                resp = self.session.post(
                    self.config.zhipu_base_url,
                    headers=headers,
                    json=payload,
                    timeout=self.config.llm_timeout_sec,
                )
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < attempts - 1:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                resp.raise_for_status()
                body = resp.json()
                raw_content = body["choices"][0]["message"]["content"]
                parsed = parse_llm_json(raw_content)
                return AIAnalysisResult(
                    stock_code=candidate.stock.code,
                    stock_name=candidate.stock.name,
                    signal=parsed["signal"],
                    confidence=parsed["confidence"],
                    summary=parsed["summary"],
                    bull_factors=parsed["bull_factors"],
                    risk_factors=parsed["risk_factors"],
                    suggested_action=parsed["suggested_action"],
                    applied_lessons=parsed["applied_lessons"],
                    model_used=self.config.zhipu_model,
                    prompt_lessons_count=len(lessons),
                    raw_response=raw_content,
                    created_at=utc_now_iso(),
                )
            except Exception as exc:
                last_err = exc
                if attempt < attempts - 1:
                    time.sleep(0.6 * (attempt + 1))
        assert last_err is not None
        raise last_err

    def _analyze_mock(
        self,
        candidate: ScreenedCandidate,
        lessons: List[ReviewFeedback],
    ) -> AIAnalysisResult:
        """Deterministic, stock-grounded structured reasoning that actively evaluates injected lessons."""
        s = candidate.stock
        f = candidate.factors

        base_conf = int(round(f.composite_score * 0.90 + (3.5 if s.main_net_inflow_pct >= 4.0 else 0.0)))
        applied_lessons: List[str] = []
        lesson_delta = 0

        for fb in lessons:
            txt = fb.lesson_text
            if fb.rating == "误判":
                triggered = False
                if ("市盈率" in txt or "PE" in txt.upper() or "高估" in txt) and s.pe_ttm >= 65:
                    lesson_delta -= 7
                    triggered = True
                    applied_lessons.append(
                        f"触发风控经验（来自 {fb.stock_code} {fb.stock_name} 误判复盘）：当前 PE={s.pe_ttm:.1f} 偏高，置信度下调 7 分。"
                    )
                elif ("振幅" in txt or "波动" in txt or "追涨" in txt) and (s.amplitude >= 6.8 or s.change_pct >= 6.5):
                    lesson_delta -= 6
                    triggered = True
                    applied_lessons.append(
                        f"触发追高约束（来自 {fb.stock_code} {fb.stock_name} 复盘）：当前涨幅 {s.change_pct:+.2f}%/振幅 {s.amplitude:.2f}%，避免情绪化追价。"
                    )
                elif ("换手" in txt) and s.turnover_rate >= 12.0:
                    lesson_delta -= 5
                    triggered = True
                    applied_lessons.append(
                        f"触发换手过热提示（来自 {fb.stock_code} 复盘）：换手率 {s.turnover_rate:.2f}% 偏高，警惕筹码松动。"
                    )
                if not triggered:
                    applied_lessons.append(
                        f"已核验历史风控经验（{fb.stock_code} {fb.stock_name}：{txt[:26]}...），当前标的未触碰对应红线。"
                    )
            elif fb.rating == "有效":
                if ("放量" in txt or "量比" in txt) and (1.5 <= s.volume_ratio <= 3.0) and s.main_net_inflow_pct > 1.5:
                    lesson_delta += 3
                    applied_lessons.append(
                        f"吻合历史有效模式（{fb.stock_code} {fb.stock_name}，+{fb.outcome_pct:.2f}%）：温和放量(量比{s.volume_ratio:.2f})叠加主力净流入，置信度 +3。"
                    )
                else:
                    applied_lessons.append(
                        f"参考历史有效经验（{fb.stock_code} {fb.stock_name}）：持续观察量能与换手协同度。"
                    )
            else:
                applied_lessons.append(
                    f"参考历史观察复盘（{fb.stock_code} {fb.stock_name}）：保持仓位与止损纪律。"
                )

        # Penalize stretched single-day moves or high valuation even without lessons
        if s.pe_ttm > 85:
            lesson_delta -= 5
        if s.amplitude > 8.5:
            lesson_delta -= 4

        confidence = max(35, min(95, base_conf + lesson_delta))
        if confidence >= 78 and f.momentum_score >= 72 and f.volume_flow_score >= 70:
            signal = "关注"
        elif confidence >= 64:
            signal = "观望"
        else:
            signal = "谨慎"

        bull_factors = [
            f"全市场多因子初筛排名 #{candidate.rank}（综合分 {f.composite_score:.1f}），命中标签：{' / '.join(f.tags)}。",
            f"量价协同表现：量比 {s.volume_ratio:.2f}，成交额 {s.amount_yi:.2f} 亿元，主力资金净流入占比 {s.main_net_inflow_pct:+.2f}%。",
            f"所属 {s.industry}（{s.board}）板块，当前 MA5 偏离 {s.ma5_bias_pct:+.2f}%、MA20 偏离 {s.ma20_bias_pct:+.2f}%，趋势结构较清晰。",
        ]

        risk_factors = []
        if s.pe_ttm > 50:
            risk_factors.append(f"动态市盈率 {s.pe_ttm:.1f} 倍处于中高分位，需防范业绩增速不及预期带来的估值回撤。")
        else:
            risk_factors.append(f"当前动态 PE {s.pe_ttm:.1f} / PB {s.pb:.2f} 虽在合理区间，仍需关注行业景气度边际变化。")
        if s.amplitude >= 6.0 or s.change_pct >= 5.0:
            risk_factors.append(f"日内振幅 {s.amplitude:.2f}%（涨跌 {s.change_pct:+.2f}%），短线获利盘兑现可能引发盘中剧烈震荡。")
        else:
            risk_factors.append(f"换手率 {s.turnover_rate:.2f}% 需在后续 2-3 个交易日维持活跃，若缩量回落则信号转弱。")

        if signal == "关注":
            summary = (
                f"{s.name}({s.code})在 5,000+ 全市场初筛中位列第 {candidate.rank}，动量({f.momentum_score:.0f})与"
                f"量能资金({f.volume_flow_score:.0f})共振，估值({s.pe_ttm:.1f}x PE)与换手({s.turnover_rate:.2f}%)结构健康，"
                f"具备较高的量化跟踪价值。"
            )
            suggested_action = (
                f"建议纳入核心观察池，重点跟踪 {s.price * 0.975:.2f}-{s.price:.2f} 元区间的量价承接；"
                f"若跌破 5 日均线或放量滞涨则及时下调评级。"
            )
        elif signal == "观望":
            summary = (
                f"{s.name}({s.code})量化初筛综合得分 {f.composite_score:.1f}，资金面与行业辨识度尚可，"
                f"但在估值消化或短期波动控制上仍有分歧，宜等待更明确的回踩确认信号。"
            )
            suggested_action = (
                f"暂以观察为主，待日内振幅收敛至 5% 以内且成交额维持 {max(1.5, s.amount_yi * 0.85):.1f} 亿元以上再复核。"
            )
        else:
            summary = (
                f"{s.name}({s.code})虽进入初筛池，但结合估值弹性({s.pe_ttm:.1f}x)与历史复盘风控规则，"
                f"当前赔率与波动比不占优，建议保持谨慎并严控回撤。"
            )
            suggested_action = "暂不追高介入，继续记录后续 3 日走势以补充复盘样本库。"

        raw_json = json.dumps(
            {
                "signal": signal,
                "confidence": confidence,
                "summary": summary,
                "bull_factors": bull_factors,
                "risk_factors": risk_factors,
                "suggested_action": suggested_action,
                "applied_lessons": applied_lessons,
            },
            ensure_ascii=False,
            indent=2,
        )

        return AIAnalysisResult(
            stock_code=s.code,
            stock_name=s.name,
            signal=signal,
            confidence=confidence,
            summary=summary,
            bull_factors=bull_factors,
            risk_factors=risk_factors,
            suggested_action=suggested_action,
            applied_lessons=applied_lessons,
            model_used=f"mock-{self.config.zhipu_model}",
            prompt_lessons_count=len(lessons),
            raw_response=raw_json,
            created_at=utc_now_iso(),
        )
