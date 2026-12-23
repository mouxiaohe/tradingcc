"""金融数据工具注册模块。

将原项目 tradingagents Toolkit 中的所有数据获取方法
包装为 CC 标准 Tool 接口，附带 JSON Schema 描述。

工具分类：
- 统一工具（自动识别 A 股/港股/美股）
- 美股数据工具（Yahoo Finance / SimFin / Finnhub）
- 新闻工具（Google / Finnhub / Reddit / OpenAI）
- 中国市场工具（A 股数据 / 基本面 / 情绪）
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional

from tradingcc.agent_loop.tool import Tool, ToolRegistry

logger = logging.getLogger(__name__)


class FinancialTool(Tool):
    """金融数据工具：包装原 Toolkit 方法为标准 Tool 接口。

    支持两种模式：
    1. 传入原 Toolkit 的 @tool 方法（自动提取 name/description/schema）
    2. 手动指定 name/description/schema（适用于无 @tool 装饰的方法）
    """

    def __init__(
        self,
        name: str,
        description: str,
        parameters_schema: Dict[str, Any],
        fn: Callable[..., str],
    ) -> None:
        self._name = name
        self._description = description
        self._schema = parameters_schema
        self._fn = fn

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return self._description

    @property
    def parameters_schema(self) -> Dict[str, Any]:
        return self._schema

    def execute(self, **kwargs: Any) -> str:
        return self._fn(**kwargs)


def _get_toolkit_instance():
    """延迟获取 Toolkit 实例（避免导入时副作用）。"""
    from tradingagents.agents.utils.agent_utils import Toolkit
    return Toolkit()


def _invoke(method, **kwargs):
    """统一调用 Toolkit 方法。

    @tool 装饰的方法返回 StructuredTool 对象，需要 .invoke(dict)；
    普通方法可直接 (**kwargs) 调用。此函数自动适配两种情况。
    """
    if hasattr(method, "invoke") and callable(method.invoke):
        return method.invoke(kwargs)
    return method(**kwargs)


def _extract_schema_from_langchain_tool(tool_method) -> Dict[str, Any]:
    """从 LangChain @tool 装饰的方法中提取 JSON Schema。"""
    schema = {"type": "object", "properties": {}}
    required = []

    if hasattr(tool_method, "args"):
        for param_name, param_info in tool_method.args.items():
            param_schema = {}
            if isinstance(param_info, dict):
                param_schema["type"] = param_info.get("type", "string")
                param_schema["description"] = param_info.get("description", "")
                if "enum" in param_info:
                    param_schema["enum"] = param_info["enum"]
                if "default" in param_info:
                    param_schema["default"] = param_info["default"]
            else:
                param_schema["type"] = "string"
                param_schema["description"] = str(param_info)

            schema["properties"][param_name] = param_schema

            if "default" not in param_info if isinstance(param_info, dict) else True:
                required.append(param_name)

    if required:
        schema["required"] = required

    return schema


# ============================================================
# 工具定义列表
# ============================================================

def _build_unified_tools() -> List[FinancialTool]:
    """构建统一工具（自动识别 A 股/港股/美股）。"""
    tools = []

    # 1. 统一市场数据工具
    tools.append(FinancialTool(
        name="get_stock_market_data_unified",
        description=(
            "获取股票市场数据和技术指标分析报告。"
            "自动识别股票类型（A 股、港股、美股）并调用相应数据源。"
            "包含 MA、MACD、RSI、布林带等技术指标。"
            "系统会自动扩展日期范围到 365 天以确保指标计算准确。"
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "股票代码（如 000001、0700.HK、AAPL）"},
                "start_date": {"type": "string", "description": "开始日期 YYYY-MM-DD，传当前分析日期即可，系统自动扩展"},
                "end_date": {"type": "string", "description": "结束日期 YYYY-MM-DD，通常与 start_date 相同"},
            },
            "required": ["ticker", "start_date", "end_date"],
        },
        fn=lambda ticker, start_date, end_date: _invoke(
            _get_toolkit_instance().get_stock_market_data_unified,
            ticker=ticker, start_date=start_date, end_date=end_date,
        ),
    ))

    # 2. 统一情绪分析工具
    tools.append(FinancialTool(
        name="get_stock_sentiment_unified",
        description=(
            "获取股票社交媒体情绪分析。"
            "自动识别股票类型，A 股/港股使用中文平台数据，美股使用 Reddit 数据。"
            "返回投资者情绪、讨论热度、关键观点。"
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "股票代码（如 000001、0700.HK、AAPL）"},
                "curr_date": {"type": "string", "description": "当前日期 YYYY-MM-DD"},
            },
            "required": ["ticker", "curr_date"],
        },
        fn=lambda ticker, curr_date: _invoke(
            _get_toolkit_instance().get_stock_sentiment_unified,
            ticker=ticker, curr_date=curr_date,
        ),
    ))

    # 3. 统一新闻工具
    tools.append(FinancialTool(
        name="get_stock_news_unified",
        description=(
            "获取股票相关新闻分析。"
            "自动识别股票类型，A 股/港股使用东方财富和 Google 新闻，美股使用 Finnhub。"
            "返回近 7 天的新闻汇总。"
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "股票代码（如 000001、0700.HK、AAPL）"},
                "curr_date": {"type": "string", "description": "当前日期 YYYY-MM-DD"},
            },
            "required": ["ticker", "curr_date"],
        },
        fn=lambda ticker, curr_date: _invoke(
            _get_toolkit_instance().get_stock_news_unified,
            ticker=ticker, curr_date=curr_date,
        ),
    ))

    # 4. 统一基本面工具
    tools.append(FinancialTool(
        name="get_stock_fundamentals_unified",
        description=(
            "获取股票基本面分析数据。"
            "自动识别股票类型，包含财务报表、估值指标、盈利能力等。"
            "A 股使用 Tushare 数据源，港股使用 AKShare，美股使用 Finnhub/OpenAI。"
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "股票代码（如 000001、0700.HK、AAPL）"},
                "start_date": {"type": "string", "description": "开始日期 YYYY-MM-DD（可选）"},
                "end_date": {"type": "string", "description": "结束日期 YYYY-MM-DD（可选）"},
                "curr_date": {"type": "string", "description": "当前日期 YYYY-MM-DD（可选）"},
            },
            "required": ["ticker"],
        },
        fn=lambda ticker, start_date=None, end_date=None, curr_date=None: _invoke(
            _get_toolkit_instance().get_stock_fundamentals_unified,
            ticker=ticker, start_date=start_date, end_date=end_date, curr_date=curr_date,
        ),
    ))

    return tools


def _build_us_market_tools() -> List[FinancialTool]:
    """构建美股数据工具。"""
    tools = []

    # Yahoo Finance 数据（通过 Clash 代理访问）
    CLASH_PROXY = "http://127.0.0.1:7890"

    def _get_yfin_data_with_proxy(symbol, start_date, end_date):
        import os
        old_http = os.environ.get("HTTP_PROXY")
        old_https = os.environ.get("HTTPS_PROXY")
        try:
            os.environ["HTTP_PROXY"] = CLASH_PROXY
            os.environ["HTTPS_PROXY"] = CLASH_PROXY
            return _invoke(
                _get_toolkit_instance().get_YFin_data_online,
                symbol=symbol, start_date=start_date, end_date=end_date,
            )
        finally:
            if old_http is None:
                os.environ.pop("HTTP_PROXY", None)
            else:
                os.environ["HTTP_PROXY"] = old_http
            if old_https is None:
                os.environ.pop("HTTPS_PROXY", None)
            else:
                os.environ["HTTPS_PROXY"] = old_https

    tools.append(FinancialTool(
        name="get_YFin_data",
        description="从 Yahoo Finance 获取股票历史价格数据（OHLCV）。通过代理访问。",
        parameters_schema={
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "股票代码（如 AAPL、TSM）"},
                "start_date": {"type": "string", "description": "开始日期 YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "结束日期 YYYY-MM-DD"},
            },
            "required": ["symbol", "start_date", "end_date"],
        },
        fn=_get_yfin_data_with_proxy,
    ))

    # stockstats 技术指标
    tools.append(FinancialTool(
        name="get_stockstats_indicators_report",
        description="获取指定技术指标的分析报告。支持的指标: macd, macds, macdh, rsi, boll(布林带中轨), boll_ub(上轨), boll_lb(下轨), atr, vwma, mfi, close_50_sma, close_200_sma, close_10_ema。注意: 布林带用 boll/boll_ub/boll_lb，不要用 bollinger_bands。",
        parameters_schema={
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "股票代码（如 AAPL）"},
                "indicator": {"type": "string", "description": "技术指标名称，可选: macd, rsi, boll, boll_ub, boll_lb, atr, vwma, mfi"},
                "curr_date": {"type": "string", "description": "当前日期 YYYY-MM-DD"},
                "look_back_days": {"type": "integer", "description": "回溯天数，默认 30", "default": 30},
            },
            "required": ["symbol", "indicator", "curr_date"],
        },
        fn=lambda symbol, indicator, curr_date, look_back_days=30: _invoke(
            _get_toolkit_instance().get_stockstats_indicators_report_online,
            symbol=symbol, indicator=indicator, curr_date=curr_date, look_back_days=look_back_days,
        ),
    ))

    # Finnhub 内部交易
    tools.append(FinancialTool(
        name="get_finnhub_company_insider_sentiment",
        description="获取公司过去 30 天的内部人士情绪数据（来自 SEC 公开信息）。",
        parameters_schema={
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "股票代码"},
                "curr_date": {"type": "string", "description": "当前日期 YYYY-MM-DD"},
            },
            "required": ["ticker", "curr_date"],
        },
        fn=lambda ticker, curr_date: _invoke(
            _get_toolkit_instance().get_finnhub_company_insider_sentiment,
            ticker=ticker, curr_date=curr_date,
        ),
    ))

    tools.append(FinancialTool(
        name="get_finnhub_company_insider_transactions",
        description="获取公司过去 30 天的内部人士交易记录（来自 SEC 公开信息）。",
        parameters_schema={
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "股票代码"},
                "curr_date": {"type": "string", "description": "当前日期 YYYY-MM-DD"},
            },
            "required": ["ticker", "curr_date"],
        },
        fn=lambda ticker, curr_date: _invoke(
            _get_toolkit_instance().get_finnhub_company_insider_transactions,
            ticker=ticker, curr_date=curr_date,
        ),
    ))

    return tools


def _build_news_tools() -> List[FinancialTool]:
    """构建新闻工具。"""
    tools = []

    tools.append(FinancialTool(
        name="get_google_news",
        description="[已降级 - 不可用] 当前环境无法访问 Google News（网络限制），请勿调用此工具。请使用 get_finnhub_news 或 get_stock_news_unified 替代。",
        parameters_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"},
                "curr_date": {"type": "string", "description": "当前日期 YYYY-MM-DD"},
            },
            "required": ["query", "curr_date"],
        },
        fn=lambda query, curr_date: (
            "Google News 当前不可用（网络限制导致超时）。"
            "请使用 get_finnhub_news（美股）或 get_stock_news_unified（通用）获取新闻数据。"
        ),
    ))

    tools.append(FinancialTool(
        name="get_finnhub_news",
        description="从 Finnhub 获取指定股票在日期范围内的新闻。",
        parameters_schema={
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "股票代码（如 AAPL）"},
                "start_date": {"type": "string", "description": "开始日期 YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "结束日期 YYYY-MM-DD"},
            },
            "required": ["ticker", "start_date", "end_date"],
        },
        fn=lambda ticker, start_date, end_date: _invoke(
            _get_toolkit_instance().get_finnhub_news,
            ticker=ticker, start_date=start_date, end_date=end_date,
        ),
    ))

    tools.append(FinancialTool(
        name="get_reddit_news",
        description="[已降级 - 不可用] 本地 Reddit 数据文件不存在，请勿调用此工具。请使用 get_finnhub_news 或 get_stock_news_unified 替代。",
        parameters_schema={
            "type": "object",
            "properties": {
                "curr_date": {"type": "string", "description": "日期 YYYY-MM-DD"},
            },
            "required": ["curr_date"],
        },
        fn=lambda curr_date: (
            "Reddit 新闻数据当前不可用（本地数据文件不存在）。"
            "请使用 get_finnhub_news（美股）或 get_stock_news_unified（通用）获取新闻数据。"
        ),
    ))

    tools.append(FinancialTool(
        name="get_reddit_stock_info",
        description="[已降级 - 不可用] 本地 Reddit 数据文件不存在，请勿调用此工具。请使用 get_finnhub_news 或 get_stock_sentiment_unified 替代。",
        parameters_schema={
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "股票代码"},
                "curr_date": {"type": "string", "description": "日期 YYYY-MM-DD"},
            },
            "required": ["ticker", "curr_date"],
        },
        fn=lambda ticker, curr_date: (
            "Reddit 股票讨论数据当前不可用（本地数据文件不存在）。"
            "请使用 get_finnhub_news 或 get_stock_sentiment_unified 获取相关信息。"
        ),
    ))

    tools.append(FinancialTool(
        name="get_stock_news_openai",
        description="[已降级 - 不可用] OpenAI API Key 未配置，请勿调用。请使用 get_finnhub_news 或 get_stock_news_unified 替代。",
        parameters_schema={
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "股票代码"},
                "curr_date": {"type": "string", "description": "当前日期 YYYY-MM-DD"},
            },
            "required": ["ticker", "curr_date"],
        },
        fn=lambda ticker, curr_date: (
            "OpenAI 新闻 API 不可用（API Key 未配置）。"
            "请使用 get_finnhub_news 或 get_stock_news_unified 获取新闻。"
        ),
    ))

    tools.append(FinancialTool(
        name="get_global_news_openai",
        description="[已降级 - 不可用] OpenAI API Key 未配置，请勿调用。请使用 get_finnhub_news 替代。",
        parameters_schema={
            "type": "object",
            "properties": {
                "curr_date": {"type": "string", "description": "当前日期 YYYY-MM-DD"},
            },
            "required": ["curr_date"],
        },
        fn=lambda curr_date: (
            "OpenAI 全球新闻 API 不可用（API Key 未配置）。"
            "请使用 get_finnhub_news 获取新闻。"
        ),
    ))

    tools.append(FinancialTool(
        name="get_realtime_stock_news",
        description=(
            "获取股票的实时新闻分析（15-30 分钟内），解决传统新闻源滞后性问题。"
            "整合多个财经 API，A 股/港股优先使用中文财经源。"
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "股票代码（如 AAPL、600036.SH）"},
                "curr_date": {"type": "string", "description": "当前日期 YYYY-MM-DD"},
            },
            "required": ["ticker", "curr_date"],
        },
        fn=lambda ticker, curr_date: _invoke(
            _get_toolkit_instance().get_realtime_stock_news,
            ticker=ticker, curr_date=curr_date,
        ),
    ))

    return tools


def _build_china_market_tools() -> List[FinancialTool]:
    """构建中国市场专用工具。"""
    tools = []

    tools.append(FinancialTool(
        name="get_china_stock_data",
        description=(
            "获取中国 A 股实时和历史数据（通过 Tushare 等专业数据源）。"
            "支持实时行情、历史 K 线、技术指标。"
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "stock_code": {"type": "string", "description": "中国股票代码（如 000001、600519）"},
                "start_date": {"type": "string", "description": "开始日期 YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "结束日期 YYYY-MM-DD"},
            },
            "required": ["stock_code", "start_date", "end_date"],
        },
        fn=lambda stock_code, start_date, end_date: _invoke(
            _get_toolkit_instance().get_china_stock_data,
            stock_code=stock_code, start_date=start_date, end_date=end_date,
        ),
    ))

    tools.append(FinancialTool(
        name="get_chinese_social_sentiment",
        description=(
            "获取中国社交媒体和财经平台上的股票情绪分析。"
            "整合雪球、东方财富股吧、新浪财经等中国本土平台数据。"
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "股票代码"},
                "curr_date": {"type": "string", "description": "当前日期 YYYY-MM-DD"},
            },
            "required": ["ticker", "curr_date"],
        },
        fn=lambda ticker, curr_date: _invoke(
            _get_toolkit_instance().get_chinese_social_sentiment,
            ticker=ticker, curr_date=curr_date,
        ),
    ))

    tools.append(FinancialTool(
        name="get_china_market_overview",
        description=(
            "获取中国股市整体概览，包括主要指数（上证指数、深证成指、创业板指等）的实时行情。"
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "curr_date": {"type": "string", "description": "当前日期 YYYY-MM-DD"},
            },
            "required": ["curr_date"],
        },
        fn=lambda curr_date: _invoke(
            _get_toolkit_instance().get_china_market_overview, curr_date=curr_date,
        ),
    ))

    return tools


# ============================================================
# 注册函数
# ============================================================

def register_financial_tools(registry: ToolRegistry) -> int:
    """将全量金融数据工具注册到 ToolRegistry。

    Args:
        registry: 目标 ToolRegistry 实例。

    Returns:
        成功注册的工具数量。
    """
    all_tools: List[FinancialTool] = []

    try:
        all_tools.extend(_build_unified_tools())
        logger.info(f"[金融工具] 统一工具: 4 个")
    except Exception as e:
        logger.warning(f"[金融工具] 统一工具构建失败: {e}")

    try:
        all_tools.extend(_build_us_market_tools())
        logger.info(f"[金融工具] 美股数据工具: 7 个")
    except Exception as e:
        logger.warning(f"[金融工具] 美股工具构建失败: {e}")

    try:
        all_tools.extend(_build_news_tools())
        logger.info(f"[金融工具] 新闻工具: 7 个")
    except Exception as e:
        logger.warning(f"[金融工具] 新闻工具构建失败: {e}")

    try:
        all_tools.extend(_build_china_market_tools())
        logger.info(f"[金融工具] 中国市场工具: 3 个")
    except Exception as e:
        logger.warning(f"[金融工具] 中国市场工具构建失败: {e}")

    registered = 0
    for tool in all_tools:
        try:
            registry.register(tool)
            registered += 1
        except ValueError as e:
            logger.warning(f"[金融工具] 跳过重复工具: {e}")

    logger.info(f"[金融工具] 共注册 {registered}/{len(all_tools)} 个工具")
    return registered
