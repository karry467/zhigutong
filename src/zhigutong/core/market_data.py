"""Market data providers: AkShare live A-share spot fetcher + realistic 5,200+ Mock universe."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import List, Optional, Tuple

from zhigutong.models import StockSnapshot


INDUSTRIES: Tuple[str, ...] = (
    "半导体",
    "人工智能",
    "算力硬件",
    "新能源车",
    "光伏储能",
    "医药生物",
    "消费电子",
    "通信设备",
    "银行保险",
    "白酒食品",
    "化工材料",
    "工业自动化",
    "军工电子",
    "软件服务",
    "有色金属",
    "电力公用",
    "汽车零部件",
    "证券金融",
    "医疗器械",
    "家用电器",
    "机器人",
    "创新药",
)

ANCHOR_STOCKS: Tuple[Tuple[str, str, str, str, float, float, float], ...] = (
    # (code, name, board, industry, base_price, base_pe, base_cap_yi)
    ("600519", "贵州茅台", "沪市主板", "白酒食品", 1568.0, 22.8, 19680.0),
    ("300750", "宁德时代", "创业板", "光伏储能", 248.5, 21.6, 10940.0),
    ("002594", "比亚迪", "深市主板", "新能源车", 296.4, 24.5, 8620.0),
    ("300308", "中际旭创", "创业板", "算力硬件", 136.8, 28.4, 1520.0),
    ("688256", "寒武纪", "科创板", "人工智能", 388.0, 118.0, 1615.0),
    ("300059", "东方财富", "创业板", "证券金融", 22.4, 34.2, 3530.0),
    ("600036", "招商银行", "沪市主板", "银行保险", 38.6, 6.8, 9730.0),
    ("002475", "立讯精密", "深市主板", "消费电子", 41.2, 22.3, 2980.0),
    ("300760", "迈瑞医疗", "创业板", "医疗器械", 268.2, 26.7, 3250.0),
    ("688111", "金山办公", "科创板", "软件服务", 298.5, 86.0, 1380.0),
    ("000063", "中兴通讯", "深市主板", "通信设备", 36.8, 19.4, 1760.0),
    ("002415", "海康威视", "深市主板", "人工智能", 31.5, 21.1, 2910.0),
    ("002230", "科大讯飞", "深市主板", "人工智能", 49.6, 98.5, 1148.0),
    ("601899", "紫金矿业", "沪市主板", "有色金属", 17.8, 14.9, 4730.0),
    ("002371", "北方华创", "深市主板", "半导体", 374.0, 35.8, 1990.0),
    ("603259", "药明康德", "沪市主板", "创新药", 58.9, 17.6, 1710.0),
    ("300274", "阳光电源", "创业板", "光伏储能", 82.4, 16.5, 1705.0),
    ("300124", "汇川技术", "创业板", "工业自动化", 64.3, 33.4, 1720.0),
    ("601138", "工业富联", "沪市主板", "算力硬件", 24.6, 19.8, 4880.0),
    ("688981", "中芯国际", "科创板", "半导体", 89.2, 74.5, 7100.0),
    ("603501", "韦尔股份", "沪市主板", "半导体", 112.4, 42.1, 1365.0),
    ("603986", "兆易创新", "沪市主板", "半导体", 104.8, 56.2, 698.0),
    ("688041", "海光信息", "科创板", "算力硬件", 128.5, 92.4, 2985.0),
    ("601689", "拓普集团", "沪市主板", "汽车零部件", 56.2, 29.8, 945.0),
    ("002050", "三花智控", "深市主板", "机器人", 27.4, 31.5, 1020.0),
    ("600309", "万华化学", "沪市主板", "化工材料", 76.5, 15.2, 2400.0),
    ("600900", "长江电力", "沪市主板", "电力公用", 28.9, 21.4, 7070.0),
    ("000333", "美的集团", "深市主板", "家用电器", 73.8, 14.3, 5620.0),
    ("600276", "恒瑞医药", "沪市主板", "创新药", 48.2, 46.8, 3075.0),
    ("300502", "新易盛", "创业板", "算力硬件", 119.5, 31.2, 846.0),
    ("688008", "澜起科技", "科创板", "半导体", 68.4, 49.6, 782.0),
    ("002049", "紫光国微", "深市主板", "军工电子", 64.9, 32.7, 551.0),
    ("601012", "隆基绿能", "沪市主板", "光伏储能", 17.6, 26.5, 1335.0),
    ("000858", "五粮液", "深市主板", "白酒食品", 138.2, 16.9, 5365.0),
    ("300014", "亿纬锂能", "创业板", "光伏储能", 45.8, 22.1, 936.0),
)

_NAME_PREFIXES = (
    "华", "中", "国", "新", "天", "金", "东", "南", "北", "海",
    "瑞", "恒", "创", "智", "科", "信", "光", "电", "星", "博",
    "盛", "宏", "联", "聚", "云", "晶", "嘉", "鼎", "德", "安",
    "蓝", "凯", "铭", "锐", "汇", "通", "亿", "万", "润", "泰",
)

_NAME_MIDDLES = (
    "芯", "微", "数", "能", "源", "迈", "捷", "达", "威", "胜",
    "康", "诺", "讯", "飞", "拓", "远", "辰", "泽", "丰", "朗",
    "科", "研", "思", "维", "立", "诚", "卓", "越", "航", "翔",
)

_NAME_SUFFIXES = (
    "科技", "电子", "股份", "智能", "医药", "能源", "新材", "装备",
    "光电", "信息", "生物", "精密", "电气", "控股", "通信", "数据",
)


def infer_board_from_code(code: str) -> str:
    """Infer Chinese A-share market board from 6-digit stock code."""
    c = code.strip()
    if c.startswith("688") or c.startswith("689"):
        return "科创板"
    if c.startswith("300") or c.startswith("301"):
        return "创业板"
    if c.startswith("60"):
        return "沪市主板"
    if c.startswith("00"):
        return "深市主板"
    return "北交所"


def _to_float(val: object, default: float = 0.0) -> float:
    try:
        if val is None:
            return default
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


@dataclass
class MarketFetchResult:
    """Market snapshot payload together with mode and fallback metadata."""

    stocks: List[StockSnapshot]
    source: str  # "akshare" | "mock"
    fallback_notice: str = ""


class MockMarketDataProvider:
    """Deterministic, high-speed 5,200+ symbol A-share market simulator."""

    def __init__(self, universe_size: int = 5260, seed: int = 20250515) -> None:
        self.universe_size = max(100, universe_size)
        self.seed = seed

    def fetch_market_snapshot(self) -> MarketFetchResult:
        rng = random.Random(self.seed)
        stocks: List[StockSnapshot] = []
        used_codes: set[str] = set()

        # 1. Seed representative real A-share anchor stocks with realistic intraday variations
        for idx, (code, name, board, industry, base_price, base_pe, base_cap) in enumerate(ANCHOR_STOCKS):
            used_codes.add(code)
            # Make ~12 anchors show strong quant setups so demo tables feel authentic & recognizable
            if idx % 3 == 0:
                change_pct = round(rng.uniform(2.1, 5.8), 2)
                volume_ratio = round(rng.uniform(1.65, 2.85), 2)
                turnover = round(rng.uniform(3.2, 7.6), 2)
                inflow = round(rng.uniform(3.5, 11.8), 2)
                amplitude = round(rng.uniform(3.1, 5.9), 2)
                ma5_bias = round(rng.uniform(0.8, 3.6), 2)
                ma20_bias = round(rng.uniform(2.0, 8.2), 2)
            else:
                change_pct = round(rng.gauss(0.8, 2.6), 2)
                change_pct = max(-9.8, min(9.8, change_pct))
                volume_ratio = round(max(0.45, rng.gauss(1.25, 0.55)), 2)
                turnover = round(max(0.35, rng.gauss(3.1, 2.2)), 2)
                inflow = round(rng.gauss(0.6, 4.5), 2)
                amplitude = round(max(1.2, abs(change_pct) + rng.uniform(1.0, 3.2)), 2)
                ma5_bias = round(rng.gauss(0.5, 2.4), 2)
                ma20_bias = round(rng.gauss(1.2, 5.5), 2)

            price = round(base_price * (1.0 + change_pct / 100.0), 2)
            amount_yi = round(max(1.2, base_cap * (turnover / 100.0) * rng.uniform(0.28, 0.52)), 2)
            pb = round(max(0.6, base_pe * rng.uniform(0.08, 0.19)), 2)
            stocks.append(
                StockSnapshot(
                    code=code,
                    name=name,
                    board=board,
                    industry=industry,
                    price=price,
                    change_pct=change_pct,
                    volume_ratio=volume_ratio,
                    turnover_rate=turnover,
                    amount_yi=amount_yi,
                    pe_ttm=round(base_pe, 2),
                    pb=pb,
                    market_cap_yi=round(base_cap, 1),
                    amplitude=amplitude,
                    main_net_inflow_pct=inflow,
                    ma5_bias_pct=ma5_bias,
                    ma20_bias_pct=ma20_bias,
                    is_st=False,
                    is_suspended=False,
                )
            )

        # 2. Generate remaining stocks up to universe_size (5,260+) across all A-share boards
        # Build deterministic non-colliding code pools per board (total capacity > 15,000 codes).
        board_pools = (
            ("沪市主板", ("600", "601", "603", "605"), 0.44),
            ("深市主板", ("000", "001", "002", "003"), 0.28),
            ("创业板", ("300", "301"), 0.15),
            ("科创板", ("688", "689"), 0.08),
            ("北交所", ("830", "831", "870", "920"), 0.05),
        )
        remaining = max(0, self.universe_size - len(stocks))
        allocated_codes: List[Tuple[str, str]] = []
        for idx_b, (board_name, b_prefixes, ratio) in enumerate(board_pools):
            pool = [
                f"{p}{n:03d}"
                for p in b_prefixes
                for n in range(1, 1000)
                if f"{p}{n:03d}" not in used_codes
            ]
            rng.shuffle(pool)
            quota = remaining - len(allocated_codes) if idx_b == len(board_pools) - 1 else int(remaining * ratio)
            chosen = pool[: max(0, quota)]
            for c in chosen:
                used_codes.add(c)
                allocated_codes.append((c, board_name))

        # Safety top-up if universe_size is larger than normal quotas
        if len(allocated_codes) < remaining:
            for n in range(100000, 999999):
                c = f"{n:06d}"
                if c not in used_codes:
                    used_codes.add(c)
                    allocated_codes.append((c, infer_board_from_code(c)))
                    if len(allocated_codes) >= remaining:
                        break

        rng.shuffle(allocated_codes)
        for i, (code, board) in enumerate(allocated_codes):

            industry = INDUSTRIES[i % len(INDUSTRIES)]
            base_name = (
                _NAME_PREFIXES[(i * 7 + rng.randint(0, 39)) % len(_NAME_PREFIXES)]
                + _NAME_MIDDLES[(i * 11 + rng.randint(0, 29)) % len(_NAME_MIDDLES)]
                + _NAME_SUFFIXES[(i * 5 + rng.randint(0, 15)) % len(_NAME_SUFFIXES)]
            )

            # Inject realistic ST/*ST (~3.5%) and suspended (~1.6%) distributions
            roll = rng.random()
            is_st = roll < 0.035
            is_suspended = 0.035 <= roll < 0.051
            if is_st:
                name = ("*ST" if rng.random() < 0.55 else "ST") + base_name[:2]
            else:
                name = base_name

            if is_suspended:
                stocks.append(
                    StockSnapshot(
                        code=code,
                        name=name,
                        board=board,
                        industry=industry,
                        price=0.0,
                        change_pct=0.0,
                        volume_ratio=0.0,
                        turnover_rate=0.0,
                        amount_yi=0.0,
                        pe_ttm=0.0,
                        pb=0.0,
                        market_cap_yi=round(rng.uniform(15.0, 180.0), 1),
                        amplitude=0.0,
                        main_net_inflow_pct=0.0,
                        ma5_bias_pct=0.0,
                        ma20_bias_pct=0.0,
                        is_st=is_st,
                        is_suspended=True,
                    )
                )
                continue

            # Create ~1.5% high-quality quant breakout candidates + broad normal market distribution
            is_alpha_setup = (not is_st) and (0.982 <= roll < 0.997)
            if is_alpha_setup:
                change_pct = round(rng.uniform(1.8, 6.2), 2)
                volume_ratio = round(rng.uniform(1.55, 2.95), 2)
                turnover = round(rng.uniform(3.0, 8.8), 2)
                pe_ttm = round(rng.uniform(15.0, 39.0), 2)
                pb = round(rng.uniform(1.5, 4.8), 2)
                market_cap = round(rng.uniform(65.0, 950.0), 1)
                amount_yi = round(rng.uniform(2.8, 28.0), 2)
                amplitude = round(rng.uniform(2.8, 6.2), 2)
                inflow = round(rng.uniform(3.2, 13.5), 2)
                ma5_bias = round(rng.uniform(0.9, 3.8), 2)
                ma20_bias = round(rng.uniform(2.2, 9.0), 2)
                price = round(rng.uniform(14.0, 135.0), 2)
            else:
                limit = 19.9 if board in ("创业板", "科创板") else (29.9 if board == "北交所" else 9.9)
                change_pct = round(max(-limit, min(limit, rng.gauss(-0.1, 3.1))), 2)
                volume_ratio = round(max(0.15, rng.lognormvariate(0.0, 0.55)), 2)
                turnover = round(max(0.08, rng.lognormvariate(0.7, 0.85)), 2)
                market_cap = round(max(8.0, rng.lognormvariate(4.1, 1.05)), 1)
                amount_yi = round(max(0.05, market_cap * (turnover / 100.0) * rng.uniform(0.25, 0.75)), 2)
                # ~18% negative PE (loss-making) or extreme high PE
                pe_roll = rng.random()
                if pe_roll < 0.16:
                    pe_ttm = round(rng.uniform(-120.0, -3.0), 2)
                elif pe_roll < 0.28:
                    pe_ttm = round(rng.uniform(165.0, 480.0), 2)
                else:
                    pe_ttm = round(rng.uniform(6.0, 125.0), 2)
                pb = round(max(0.25, rng.lognormvariate(0.9, 0.7)), 2)
                amplitude = round(max(0.6, abs(change_pct) + rng.uniform(0.8, 4.8)), 2)
                inflow = round(rng.gauss(-0.3, 6.2), 2)
                ma5_bias = round(rng.gauss(0.0, 3.5), 2)
                ma20_bias = round(rng.gauss(0.0, 7.8), 2)
                price = round(max(1.4, rng.lognormvariate(2.5, 0.75)), 2)

            stocks.append(
                StockSnapshot(
                    code=code,
                    name=name,
                    board=board,
                    industry=industry,
                    price=price,
                    change_pct=change_pct,
                    volume_ratio=volume_ratio,
                    turnover_rate=turnover,
                    amount_yi=amount_yi,
                    pe_ttm=pe_ttm,
                    pb=pb,
                    market_cap_yi=market_cap,
                    amplitude=amplitude,
                    main_net_inflow_pct=inflow,
                    ma5_bias_pct=ma5_bias,
                    ma20_bias_pct=ma20_bias,
                    is_st=is_st,
                    is_suspended=False,
                )
            )

        return MarketFetchResult(stocks=stocks, source="mock", fallback_notice="")


class LiveAkShareMarketProvider:
    """Live A-share snapshot provider using AkShare with graceful fallback to Mock universe."""

    def __init__(self, fallback_provider: Optional[MockMarketDataProvider] = None) -> None:
        self.fallback_provider = fallback_provider or MockMarketDataProvider()

    def fetch_market_snapshot(self) -> MarketFetchResult:
        try:
            import akshare as ak  # type: ignore
        except Exception as exc:
            fallback = self.fallback_provider.fetch_market_snapshot()
            fallback.fallback_notice = (
                f"当前环境未安装 akshare（{exc.__class__.__name__}），已自动降级为内置 "
                f"{len(fallback.stocks)} 只 A 股仿真行情数据。"
            )
            return fallback

        try:
            df = ak.stock_zh_a_spot_em()
            if df is None or len(df) == 0:
                raise RuntimeError("AkShare 返回空行情表")

            stocks: List[StockSnapshot] = []
            for row in df.to_dict(orient="records"):
                code = str(row.get("代码", "")).strip()
                name = str(row.get("名称", "")).strip()
                if not code or not name:
                    continue

                price = _to_float(row.get("最新价"), 0.0)
                change_pct = _to_float(row.get("涨跌幅"), 0.0)
                volume_ratio = _to_float(row.get("量比"), 1.0)
                turnover = _to_float(row.get("换手率"), 0.0)
                amount_yuan = _to_float(row.get("成交额"), 0.0)
                amount_yi = round(amount_yuan / 1e8, 3) if amount_yuan > 0 else 0.0
                pe_ttm = _to_float(row.get("市盈率-动态"), 0.0)
                pb = _to_float(row.get("市净率"), 0.0)
                cap_yuan = _to_float(row.get("总市值"), 0.0)
                market_cap_yi = round(cap_yuan / 1e8, 2) if cap_yuan > 0 else 0.0
                amplitude = _to_float(row.get("振幅"), abs(change_pct))
                change_60d = _to_float(row.get("60日涨跌幅"), change_pct * 1.5)
                speed_5m = _to_float(row.get("涨速"), 0.0)

                upper_name = name.upper()
                is_st = ("ST" in upper_name) or ("退" in name)
                is_suspended = price <= 0.0 or amount_yi <= 0.0

                stocks.append(
                    StockSnapshot(
                        code=code,
                        name=name,
                        board=infer_board_from_code(code),
                        industry="A股实时板块",
                        price=round(price, 2),
                        change_pct=round(change_pct, 2),
                        volume_ratio=round(volume_ratio, 2),
                        turnover_rate=round(turnover, 2),
                        amount_yi=round(amount_yi, 2),
                        pe_ttm=round(pe_ttm, 2),
                        pb=round(pb, 2),
                        market_cap_yi=round(market_cap_yi, 1),
                        amplitude=round(amplitude, 2),
                        main_net_inflow_pct=round(max(-15.0, min(15.0, change_pct * 0.9 + speed_5m * 1.8)), 2),
                        ma5_bias_pct=round(max(-12.0, min(12.0, change_pct * 0.55)), 2),
                        ma20_bias_pct=round(max(-20.0, min(25.0, change_60d * 0.35)), 2),
                        is_st=is_st,
                        is_suspended=is_suspended,
                    )
                )

            if not stocks:
                raise RuntimeError("未能解析有效 A 股快照记录")
            return MarketFetchResult(stocks=stocks, source="akshare", fallback_notice="")
        except Exception as exc:
            fallback = self.fallback_provider.fetch_market_snapshot()
            fallback.fallback_notice = (
                f"AkShare 实盘接口请求失败（{exc}），已自动切换至内置 "
                f"{len(fallback.stocks)} 只 A 股仿真行情继续执行。"
            )
            return fallback


def get_market_provider(mode: str, universe_size: int = 5260, seed: int = 20250515):
    """Factory returning either Mock or Live AkShare provider."""
    mock_provider = MockMarketDataProvider(universe_size=universe_size, seed=seed)
    if mode.strip().lower() == "live":
        return LiveAkShareMarketProvider(fallback_provider=mock_provider)
    return mock_provider
