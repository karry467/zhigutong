# 智股通 · 本地 AI 量化分析助手 (Zhigutong)

> 基于 **Python + PySide6 + AkShare + SQLite + 智谱 GLM-4-Flash** 构建的本地桌面端 A 股量化初筛与 AI 深度研判工具。
> 通过「**全市场量化漏斗初筛 (5,200+ → ~50) → 免微调复盘经验 Prompt 注入 → GLM-4-Flash 结构化研判 → SQLite 决策与复盘闭环 → 后台常驻浮动球与高置信弹窗推送**」五段式流水线，实现低成本、可解释、可持续进化的本地个人量化研究工作台。

---

## 核心特性

1. **全市场五维量化初筛漏斗 (`5,200+ → ~50`)**
   - 双数据源支持：**Live 模式** 通过 `AkShare` (`ak.stock_zh_a_spot_em`) 拉取全市场 A 股实时行情；**Mock 模式** 内置确定性 **5,260 只仿真 A 股市场**（覆盖沪深主板、创业板、科创板、北交所及 ST/停牌/异常样本），断网或未配置 Key 时开箱即演示，Live 异常时自动优雅降级。
   - 自动剔除 `ST / *ST / 退市`、停牌及低流动性/极端估值异常标的，按 **动量趋势 (25%)、量能资金 (25%)、换手健康 (20%)、估值 PE/PB (20%)、波动控制 (10%)** 计算可解释五维综合分并收敛至前 `~50` 只候选池。
2. **智谱 GLM-4-Flash 结构化研判 + 免微调 Prompt 闭环**
   - 接入智谱开放平台 `glm-4-flash` Chat Completions API（含超时、指数退避重试与严格 JSON 抽取校验），输出固定结构：`signal (关注/观望/谨慎)`、`confidence (0-100)`、`summary`、`bull_factors`、`risk_factors`、`suggested_action`、`applied_lessons`。
   - **免微调复盘反馈注入**：每次 AI 研判前自动从 SQLite 读取已启用的历史复盘经验与误判教训，动态拼装进 Prompt 约束段落，避免重复踩坑，并在 UI「决策日志与复盘闭环」页提供实时 Prompt 注入片段预览。
3. **SQLite 全链路决策日志与复盘闭环**
   - 完整落库 `scan_runs`（扫描批次）、`screening_candidates`（初筛候选与五维因子明细）、`ai_decisions`（AI 结构化研判）、`review_feedbacks`（人工复盘收益与经验规则）。
   - 在详情面板填写复盘收益率、评价（有效/一般/误判）与经验规则后一键入库，立即影响下一次 AI 研判。
4. **PySide6 异步流水线 + 桌面常驻浮动球与弹窗推送**
   - 基于 `QThread` + 信号/槽机制执行后台扫描与单股精析，支持进度条实时反馈、一键取消与定时轮询监控，界面零卡顿。
   - 关闭主窗口自动最小化至 **无边框置顶半透明浮动球 (`FloatingBallWidget`)**，实时显示扫描状态与高置信信号角标，支持自由拖拽、双击还原主控制台、右键快捷扫描与高置信 **桌面气泡弹窗 (`AlertPopupWidget`)** 推送。

---

## 系统架构

```mermaid
flowchart LR
    A["全市场数据层\nAkShare 实盘 / 5,260+ Mock 引擎"] --> B["多因子量化漏斗\n剔除 ST·停牌·异常\n五维加权评分 → Top 50"]
    B --> C["SQLite 持久化\nscan_runs / screening_candidates"]
    F["SQLite 复盘经验库\nreview_feedbacks (active=1)"] -->|"免微调 Prompt 动态注入"| D["智谱 GLM-4-Flash 分析器\n结构化 JSON 输出 / Mock 降级"]
    B -->|"Top N 候选标的"| D
    D --> E["SQLite 决策日志\nai_decisions"]
    D -->|"signal=关注 且 置信度≥阈值"| G["桌面气泡弹窗\nAlertPopupWidget"]
    E --> H["PySide6 主控制台\nKPI / 候选表 / 因子图 / 复盘录入"]
    H -->|"用户记录复盘收益与教训"| F
    H <-->|"隐藏 / 双击还原"| I["后台常驻浮动球\nFloatingBallWidget + 系统托盘"]
```

---

## 目录结构

```text
zhigutong/
├── main.py                              # GUI / CLI 统一入口
├── requirements.txt                     # 依赖清单
├── .env.example                         # 运行模式与智谱 API 配置模板
├── src/zhigutong/
│   ├── config.py                        # 内置轻量 .env 解析与 AppConfig
│   ├── models.py                        # 全链路强类型数据结构
│   ├── core/
│   │   ├── market_data.py               # AkShare 实盘抓取 + 5,260+ Mock A股生成器
│   │   ├── screener.py                  # 五维多因子量化初筛漏斗引擎
│   │   ├── database.py                  # SQLite 4表结构、CRUD 与复盘经验检索
│   │   ├── llm_analyzer.py              # 智谱 GLM-4-Flash 客户端、Prompt 构造与 Mock 引擎
│   │   └── pipeline.py                  # 同步编排器 + PySide6 QThread 异步 Worker
│   └── ui/
│       ├── styles.py                    # 深色金融科技 QSS 主题
│       ├── floating_ball.py             # 置顶浮动球 FloatingBallWidget + 推送弹窗 AlertPopupWidget
│       └── main_window.py               # 主控制台、复盘表单、历史日志与系统托盘
└── tests/
    ├── test_screener.py                 # 5,260+ -> 50 漏斗与 ST 剔除测试
    ├── test_database_and_llm.py         # SQLite 持久化、Prompt 复盘注入与 GLM 载荷测试
    ├── test_pipeline_cli.py             # 端到端流水线与 CLI 子进程测试
    └── test_ui_smoke.py                 # PySide6 无头 (offscreen) GUI 冒烟测试
```

---

## 快速开始

### 1. 克隆与安装依赖

```bash
git clone https://github.com/karry467/zhigutong.git
cd zhigutong
pip install -r requirements.txt
```

> 仅运行 **Mock 演示模式** 时，只需安装 `PySide6` 与 `requests`（内置 `.env` 解析器与离线仿真市场）；如需启用 **Live 实盘行情**，确保已安装 `akshare`。

### 2. 配置 `.env`（Mock 演示 vs Live 实盘）

复制配置模板：

```bash
copy .env.example .env    # Windows PowerShell/CMD
# 或 cp .env.example .env  # macOS / Linux
```

- **Mock 离线演示模式（默认，开箱即用）**：
  ```ini
  APP_MODE=mock
  ZHIPU_API_KEY=
  ```
- **Live 实盘数据 + 智谱 GLM-4-Flash 模式**：
  ```ini
  APP_MODE=live
  ZHIPU_API_KEY=your_zhipu_api_key_here
  ZHIPU_MODEL=glm-4-flash
  ```
  > 若 `APP_MODE=live` 但未安装 `akshare`、网络受限或 `ZHIPU_API_KEY` 留空，程序会自动记录降级提示并回退到本地仿真行情/规则分析器，保证流程不中断。

### 3. 启动桌面应用 / CLI 演示

```bash
# 启动 PySide6 桌面端（含主控制台 + 置顶浮动球）
python main.py

# 无界面 CLI 一键体验（5,260+ 初筛 -> Top 50 -> Top 5 AI 精析并落库）
python main.py --cli --top 5 --seed-demo-lessons
```

### 4. 运行自动化测试

```bash
python -m unittest discover -s tests -v
```

---

## 免责声明

本项目（**智股通 / Zhigutong**）仅用于 **量化算法研究、大模型 Prompt 工程实践与个人复盘决策辅助**，所有量化评分、AI 结构化结论及模拟行情数据均**不构成任何证券投资建议或收益承诺**。股市有风险，投资需谨慎。
