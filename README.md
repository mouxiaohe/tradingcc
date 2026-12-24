# TradingCC

<p>
  <img alt="version" src="https://img.shields.io/badge/version-0.3.0-blue.svg" />
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" />
  <img alt="status" src="https://img.shields.io/badge/status-持续迭代中-orange.svg" />
</p>

> 基于动态 Agent Loop 的智能投研分析助手 —— 让 Agent 自己规划任务、调用工具、组织辩论，完成从数据到投资研究结论的完整流程。

## 项目简介

TradingCC 是对 [TradingAgents-CN](https://github.com/hsliuping/TradingAgents-CN) 分析流程的一次运行时重构。它不再把分析步骤写死成 LangGraph 的固定 DAG，而是把流程控制权交给 LLM：

```text
用户输入 → Agent Loop → LLM 决策 → tool_calls → 执行工具 → ToolMessage → LLM …
```

在一次分析中，主 Agent 会自行规划步骤、调用金融数据工具、派出 4 个专业分析师子 Agent，随后组织看涨/看跌投资辩论和三方风险评估，最终汇总出结构化的研究报告与投资结论。

项目定位为 **Agent 架构学习与研究项目**，用于探索 Claude Code 风格的 Agent Loop、Subagent、Agent Teams、任务系统与记忆系统在金融投研场景中的落地方式。

> ⚠️ 本项目仅用于学习与研究，不构成投资建议，也不接入任何实盘交易。

## 核心特性

- **动态 Agent Loop** — [agent_loop/loop.py](agent_loop/loop.py) 实现 `messages → LLM → tool_calls → ToolMessage` 循环，由模型自主选择工具与终止时机，而不是按固定节点流转。`max_iterations` 提供循环上限保护，工具异常会被包装成 `ToolResult` 返回给模型。
- **专业分工的 SubAgent** — 4 个分析师（市场 / 情绪 / 新闻 / 基本面）各自拥有独立的系统提示词、工具子集和消息历史，由主 Agent 通过 `task` 工具按需启动，报告写回 `TradingContext`。
- **多 Agent 辩论与协作** — 投资辩论（Bull vs Bear → 裁判）通过 `MessageBus` 交换论点；风险辩论由 `RiskLeader` 驱动 `Risky / Safe / Neutral` 三个 Worker，围绕共享的 `RiskTaskBoard` 认领任务并协作。
- **30 个注册工具** — 启动时注册 4 个基础工具、18 个金融数据工具、`todo_write`、4 个任务系统工具、`task` 与 2 个辩论工具。
- **任务与记忆** — `todo_write` 负责单轮规划；Task System 以 JSON 文件持久化任务，支持依赖、认领锁与中断恢复；长期记忆写入带 frontmatter 的 Markdown，并通过索引注入系统提示词。
- **上下文治理** — 发送给 LLM 前经过 L3 大结果落盘 → L1 消息裁剪 → L2 旧工具结果压缩；若估算 token 仍超出预算，再触发 L4 摘要压缩。
- **Hooks 扩展点** — `on_turn_start`、`on_before_llm`、`on_after_tool`、`on_turn_end` 等事件用于接入任务进度与记忆提取逻辑。

## 架构图

```mermaid
flowchart TB
    User(["用户"]) --> CLI["main.py<br/>CLI · 命令循环 · 会话管理"]

    subgraph RUNTIME [核心运行时：agent_loop]
        Loop["Agent Loop<br/>messages → LLM → tool_calls → ToolMessage"]
        Context["TradingContext<br/>目标 · 报告 · 交易计划 · 辩论状态 · 待办"]
        Compact["上下文治理<br/>L3 落盘 → L1 裁剪 → L2 压缩 → L4 摘要"]
        Loop --> Compact
        Loop <--> Context
    end

    CLI --> Loop

    subgraph TOOLS [工具层：ToolRegistry]
        Basic["基础工具 ×4<br/>bash · read · write · edit"]
        Finance["金融数据工具 ×18<br/>行情 · 指标 · 新闻 · 情绪 · 基本面"]
        Todo["todo_write"]
        TaskSys["任务系统 ×4<br/>create / list / claim / complete_task"]
        TaskTool["task"]
        InvTool["start_investment_debate"]
        RiskTool["start_risk_debate"]
    end

    Loop --> Basic
    Loop --> Finance
    Loop --> Todo
    Loop --> TaskSys
    Loop --> TaskTool
    Loop --> InvTool
    Loop --> RiskTool

    subgraph COLLAB [协作层：子 Agent 与 Agent Teams]
        Analysts["4 个专业分析师子 Agent<br/>market_analyst · sentiment_analyst<br/>news_analyst · fundamentals_analyst"]
        InvDebate["投资辩论<br/>Bull vs Bear → ResearchManager 裁决"]
        RiskDebate["风险辩论<br/>RiskLeader + Risky / Safe / Neutral"]
        Bus["MessageBus<br/>.teams/ 文件收件箱"]
        Board["RiskTaskBoard<br/>共享任务表"]
    end

    TaskTool --> Analysts
    Analysts -->|"每个子 Agent 独立运行 agent_loop"| Loop
    InvTool --> InvDebate
    RiskTool --> RiskDebate
    InvDebate <--> Bus
    RiskDebate <--> Bus
    RiskDebate <--> Board
    InvDebate -->|"investment_plan / trader_plan"| Context
    RiskDebate -->|"final_decision"| Context

    subgraph DATA [数据与持久化层]
        Toolkit["TradingAgents-CN 数据层<br/>Tushare · Finnhub · Alpha Vantage<br/>yfinance · AKShare · 新闻 / 社媒"]
        Memory["长期记忆<br/>.memory/*.md + MEMORY.md 索引"]
        Files["运行时数据<br/>.session/ · .tasks/ · .task_outputs/"]
        Hooks["Hooks<br/>on_before_llm · on_after_tool · on_turn_end"]
    end

    Finance --> Toolkit
    CLI --> Hooks
    Hooks --> Memory
    Hooks --> Files
    Memory --> Context
    TaskSys --> Files
```

图示说明：

- **主 Agent 与子 Agent 共用同一套 `agent_loop` 实现**，但子 Agent 拥有独立的消息历史和专用工具子集，彼此上下文隔离。
- **工具统一通过 `ToolRegistry` 注册和调度**，主 Agent 通过标准 `tool_calls` 使用它们，不关心具体实现。
- **`TradingContext` 是共享状态容器**，保存分析目标、四份报告、投资计划、辩论状态和最终决策，并将当前进度注入系统提示词。
- **辩论协作通过文件实现**：`MessageBus` 负责消息投递，`RiskTaskBoard` 负责任务认领与状态同步。

### 一次分析的完整链路

1. **初始化** — [main.py](main.py) 加载配置与 LLM，注册工具、子 Agent 和辩论工具，加载长期记忆与未完成任务。
2. **规划** — 主 Agent 在系统提示中看到分析目标、已有报告和待办状态，先通过 `todo_write` 拆分步骤，再选择工具执行。
3. **分析** — 主 Agent 通过 `task` 启动子 Agent；每个子 Agent 独立运行 `agent_loop`，完成后报告写入 `TradingContext.reports`。
4. **投资辩论** — 四份报告齐备后，调用 `start_investment_debate`：Bull 与 Bear 经 `MessageBus` 交替发言，裁判输出 `investment_plan`（并作为 `trader_plan` 进入下一阶段）。
5. **风险辩论** — 调用 `start_risk_debate`：`RiskTaskBoard` 先依据交易计划生成风险任务，Leader 再启动三个 Worker 并行认领任务并辩论；Leader 决定继续、追加任务或裁决，输出 `final_decision`。
6. **输出与记忆** — 从响应中解析 `[REPORT:类型] ... [/REPORT]` 标记写回上下文，报告同时存入记忆；每轮结束触发记忆提取与任务状态 Hook。

## 工具一览

| 工具组 | 数量 | 说明 |
| --- | :---: | --- |
| 基础工具 | 4 | `bash`、`read`、`write`、`edit`，用于文件读写与命令执行 |
| 金融数据工具 | 18 | 统一行情/情绪/新闻/基本面工具、美股数据、新闻与社媒、A 股数据 |
| 规划与任务 | 5 | `todo_write` + `create_task` / `list_tasks` / `claim_task` / `complete_task` |
| 子 Agent | 1 | `task`，按 `agent_type` 启动 4 个分析师之一 |
| 辩论 | 2 | `start_investment_debate`、`start_risk_debate` |
| **合计** | **30** | `main.py` 启动时的注册数量 |

金融数据工具封装自 TradingAgents-CN 的 Toolkit，覆盖 A 股 / 港股 / 美股；具体可用性取决于数据源配置、API Key 与网络状况。

## 演示

### 演示视频

[![TradingCC 演示视频封面](docs/demo-cover.png)](docs/demo.mp4)

▶ [观看演示视频](docs/demo.mp4)（约 87 秒，完整演示了从启动、四个分析师、投资辩论、风险评估到最终报告的全过程）

<!-- 可选内嵌播放：将 GitHub 附件上传后得到的 user-attachments 链接单独粘贴在此行下方（没有链接时可忽略）。 -->

### 示例输出（节选）

下面内容来自项目中的一次本地运行记录（新易盛 `300502.SZ` · 2026-09-10），用于展示最终报告的章节结构与输出形态：

| 报告部分 | 内容节选 |
| --- | --- |
| 市场分析 | 最新参考价 ¥410.90（-0.94%）；MACD 金叉、RSI 中性；短期超跌反弹，中长期趋势仍偏空 |
| 情绪分析 | 情绪倾向中性，讨论热度低；机构端偏谨慎 |
| 新闻分析 | 2026 中报营收 209.10 亿、归母净利 75.29 亿；机构减持；光模块板块资金流出 |
| 基本面分析 | PE 53.0 倍、PB 27.46 倍；ROE 34.9%；资产负债率 33.2%；基本面评分 7.5/10 |
| 投资计划 | 稳健/中长线：观望为主；激进/短线：轻仓（≤2 成），止损参考 382.20 |
| 最终决策 | 中性偏谨慎，观望为主，暂不建议买入 |

*行情数据具有时效性，节选仅用于展示输出格式，不构成投资建议。*

## 快速开始

### 环境要求

- Python 3.11+（当前开发环境为 Python 3.11）
- Git
- 一个可用的 LLM（DeepSeek、OpenAI、DashScope、Anthropic、Ollama 等）

本项目只包含 Agent 运行时，金融数据工具复用 [TradingAgents-CN](https://github.com/hsliuping/TradingAgents-CN) 的 `tradingagents` 数据层。请将两个项目放在同一个工作区，并保留目录名：

```text
workspace/
├── TradingAgents-CN-main/   # 数据层：提供 tradingagents 包与 Toolkit
└── tradingcc/               # 本项目
```

`tests/` 中的部分脚本默认在上一级目录的 `TradingAgents-CN-main` 中查找原项目。

### 安装

1. 按 TradingAgents-CN 的 README 安装其依赖，确保 `import tradingagents` 成功。
2. 安装本项目的运行时依赖：

```bash
pip install langchain-core langchain-openai pyyaml rich portalocker croniter
```

按所选 LLM provider 补充安装：

- Anthropic：`pip install langchain-anthropic`
- Ollama：`pip install langchain-ollama`（或 `langchain-community`）
- 数据源所需的 `tushare`、`finnhub-python`、`akshare`、`yfinance` 等由 TradingAgents-CN 管理

### 配置

```bash
cp config/settings.example.yaml config/settings.yaml
```

Windows PowerShell：

```powershell
Copy-Item config\settings.example.yaml config\settings.yaml
```

在 `config/settings.yaml` 中填写所选 provider 的 `model`、`base_url`、`api_key`，以及需要用到的 `data_sources` 密钥。`sub_agent_llm` 可选，不填则继承 `llm`。

- `config/settings.yaml` 已被 `.gitignore` 忽略，请勿提交真实密钥；仓库中只保留 `config/settings.example.yaml`。
- 也支持环境变量覆盖，例如 `TRADINGCC_LLM_PROVIDER`、`TRADINGCC_LLM_MODEL`、`TRADINGCC_LLM_BASE_URL`、`TRADINGCC_LLM_API_KEY`，以及 `TUSHARE_TOKEN`、`ALPHA_VANTAGE_API_KEY`、`FINNHUB_API_KEY` 等数据源变量。

### 启动

在 `tradingcc` 目录中执行：

```bash
python main.py
python main.py --company 300502 --date 2026-09-10
```

常用命令行参数：`--company / -c` 预设股票代码，`--date / -d` 预设交易日期，`--verbose / -v` 输出详细日志。

启动后直接输入自然语言分析任务即可，例如：

> 分析 300502 在 2026-09-10 的投资价值，并给出最终决策。

CLI 斜杠命令：

| 命令 | 作用 |
| --- | --- |
| `/help` | 显示帮助 |
| `/set <股票> [日期]` | 设置分析目标 |
| `/status` | 查看当前分析状态 |
| `/tools` | 列出已注册工具 |
| `/check` | 检查数据源配置 |
| `/clear` | 清空对话历史 |
| `/quit` 或 `/exit` | 退出程序 |

> 运行后会占用 LLM 与数据源额度，并在本地生成记忆、会话和任务文件。

## 项目结构

```text
tradingcc/
├── main.py                  # CLI 入口：初始化、工具注册、对话循环
├── agent_loop/              # 动态循环、工具抽象、上下文、压缩与裁剪
├── tools/                   # 基础工具、18 个金融数据工具、待办工具
├── sub_agents/              # 4 个分析师子 Agent 与 task 工具
├── debate/                  # 投资辩论、风险辩论、裁判与任务板
├── teams/                   # MessageBus 与消息协议
├── task_system/             # 持久化任务、认领、依赖、恢复、隔离
├── memory/                  # 长期记忆存储与提取
├── hooks/                   # 生命周期事件与任务 / 记忆 Hook
├── scheduler/               # Cron 调度与后台任务（实验性）
├── docs/                    # 演示视频与封面图
├── config/                  # 配置加载与示例
├── eval/                    # FinGAIA 评测脚本与适配测试集
├── scripts/                 # 辅助脚本
├── tests/                   # 单元 / 集成 / 端到端测试脚本
└── README.md
```

运行后生成的 `.memory/`、`.session/`、`.tasks/`、`.task_outputs/`、`.teams/`、`.worktrees/` 等目录属于运行时数据，已加入 `.gitignore`，请勿提交。

## 开发状态

- ✅ **已接入主流程**：动态 Agent Loop、工具注册与容错、4 个分析师子 Agent、投资辩论、风险辩论、持久化任务、长期/会话记忆、四层上下文治理、Hooks。
- 🧪 **实验性 / 尚未接入主流程**：`scheduler/` 的 Cron 调度与后台任务、`tools/background_tool.py`、`task_system/worktree.py` 等模块已有实现（部分含测试），但 `main.py` 尚未注册或启用它们。
- 🧭 **仍在迭代**：更多数据源容错与重试、错误恢复、评测效果与交互体验。
- `eval/` 提供 FinGAIA 评测脚本（`eval_fingaia.py`，支持 `--ids` / `--difficulty` / `--industry` / `--limit` / `--dry-run`）与 36 题适配测试集；评测仍在进行中，当前不展示成绩。

`tests/` 中保留了开发过程中的单元、集成和端到端测试脚本；部分测试会调用真实 LLM 或数据源，运行前请查看文件顶部说明并配置好环境。

## 致谢

- [TradingAgents-CN](https://github.com/hsliuping/TradingAgents-CN) —— 数据层与金融数据工具来源。
- [TradingAgents](https://github.com/TauricResearch/TradingAgents) —— 原始多 Agent 投研框架。
- 架构设计参考 Claude Code 的 Agent Loop、Subagent、Agent Teams 等模式。

## 免责声明

本项目仅用于技术学习与研究。LLM 生成内容可能存在错误或过时信息，行情数据受数据源可用性影响；任何输出都不构成投资建议。使用本项目产生的一切后果由使用者自行承担。
