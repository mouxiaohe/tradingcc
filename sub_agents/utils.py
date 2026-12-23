"""子 Agent 共享工具函数。

提取各分析师子 Agent 共用的公司名称解析和市场检测逻辑。
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def detect_market(ticker: str) -> dict:
    """检测股票市场类型。

    Returns:
        包含 is_china/is_hk/is_us/market_name/currency_name/currency_symbol 的字典。
    """
    from tradingagents.utils.stock_utils import StockUtils

    return StockUtils.get_market_info(ticker)


def get_company_name(ticker: str, market_info: dict) -> str:
    """根据股票代码获取公司名称。

    支持 A 股、港股、美股三个市场。
    """
    try:
        if market_info["is_china"]:
            from tradingagents.dataflows.interface import get_china_stock_info_unified

            stock_info = get_china_stock_info_unified(ticker)
            if stock_info and "股票名称:" in stock_info:
                return stock_info.split("股票名称:")[1].split("\n")[0].strip()

            try:
                from tradingagents.dataflows.data_source_manager import (
                    get_china_stock_info_unified as get_info_dict,
                )

                info_dict = get_info_dict(ticker)
                if info_dict and info_dict.get("name"):
                    return info_dict["name"]
            except Exception:
                pass

            return f"股票代码{ticker}"

        elif market_info["is_hk"]:
            try:
                from tradingagents.dataflows.providers.hk.improved_hk import (
                    get_hk_company_name_improved,
                )

                return get_hk_company_name_improved(ticker)
            except Exception:
                clean_ticker = ticker.replace(".HK", "").replace(".hk", "")
                return f"港股{clean_ticker}"

        elif market_info["is_us"]:
            us_stock_names = {
                "AAPL": "苹果公司",
                "TSLA": "特斯拉",
                "NVDA": "英伟达",
                "MSFT": "微软",
                "GOOGL": "谷歌",
                "AMZN": "亚马逊",
                "META": "Meta",
                "NFLX": "奈飞",
            }
            return us_stock_names.get(ticker.upper(), f"美股{ticker}")

        return f"股票{ticker}"

    except Exception as e:
        logger.error(f"获取公司名称失败: {e}")
        return f"股票{ticker}"
