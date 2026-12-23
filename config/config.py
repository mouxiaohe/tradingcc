"""tradingcc 配置系统。

独立的 YAML 配置管理，支持：
- LLM provider 配置（ollama/openai/dashscope/deepseek/anthropic）
- Agent Loop 参数
- 子 Agent 参数
- 环境变量覆盖
- LLM 实例工厂
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

logger = logging.getLogger(__name__)

# 默认配置文件路径
DEFAULT_CONFIG_PATH = Path(__file__).parent / "settings.yaml"

# 环境变量前缀
ENV_PREFIX = "TRADINGCC_"


@dataclass
class LLMConfig:
    """LLM 配置。"""

    provider: str = "ollama"
    model: str = "qwen3.5:cloud"
    base_url: str = "http://localhost:11434"
    api_key: str = ""
    temperature: float = 0.2
    max_tokens: int = 4096
    disable_thinking: bool = False

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LLMConfig":
        return cls(
            provider=data.get("provider", "ollama"),
            model=data.get("model", "qwen3.5:cloud"),
            base_url=data.get("base_url", "http://localhost:11434"),
            api_key=data.get("api_key", ""),
            temperature=float(data.get("temperature", 0.2)),
            max_tokens=int(data.get("max_tokens", 4096)),
            disable_thinking=bool(data.get("disable_thinking", False)),
        )


@dataclass
class AgentLoopConfigData:
    """Agent Loop 配置。"""

    max_iterations: int = 100
    max_tokens: int = 4096
    temperature: float = 0.7
    context_window: int = 64000

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AgentLoopConfigData":
        return cls(
            max_iterations=int(data.get("max_iterations", 100)),
            max_tokens=int(data.get("max_tokens", 4096)),
            temperature=float(data.get("temperature", 0.7)),
            context_window=int(data.get("context_window", 64000)),
        )


@dataclass
class SubAgentsConfig:
    """子 Agent 配置。"""

    max_iterations: int = 10

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SubAgentsConfig":
        return cls(max_iterations=int(data.get("max_iterations", 10)))


@dataclass
class PathsConfig:
    """路径配置。"""

    results_dir: str = "./results"
    logs_dir: str = "./logs"
    cache_dir: str = "./cache"

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PathsConfig":
        return cls(
            results_dir=data.get("results_dir", "./results"),
            logs_dir=data.get("logs_dir", "./logs"),
            cache_dir=data.get("cache_dir", "./cache"),
        )


@dataclass
class LoggingConfig:
    """日志配置。"""

    level: str = "INFO"
    format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LoggingConfig":
        return cls(
            level=data.get("level", "INFO"),
            format=data.get("format", "%(asctime)s - %(name)s - %(levelname)s - %(message)s"),
        )


@dataclass
class TradingCCConfig:
    """tradingcc 顶层配置。"""

    llm: LLMConfig = field(default_factory=LLMConfig)
    sub_agent_llm: LLMConfig = field(default_factory=LLMConfig)
    agent_loop: AgentLoopConfigData = field(default_factory=AgentLoopConfigData)
    sub_agents: SubAgentsConfig = field(default_factory=SubAgentsConfig)
    data_sources: Dict[str, str] = field(default_factory=dict)
    paths: PathsConfig = field(default_factory=PathsConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TradingCCConfig":
        llm_data = data.get("llm", {})
        # sub_agent_llm 默认继承 llm 配置
        sub_agent_llm_data = data.get("sub_agent_llm", llm_data.copy())
        # 子 Agent 默认使用更低的 temperature
        if "temperature" not in sub_agent_llm_data:
            sub_agent_llm_data["temperature"] = 0.1

        return cls(
            llm=LLMConfig.from_dict(llm_data),
            sub_agent_llm=LLMConfig.from_dict(sub_agent_llm_data),
            agent_loop=AgentLoopConfigData.from_dict(data.get("agent_loop", {})),
            sub_agents=SubAgentsConfig.from_dict(data.get("sub_agents", {})),
            data_sources=data.get("data_sources", {}),
            paths=PathsConfig.from_dict(data.get("paths", {})),
            logging=LoggingConfig.from_dict(data.get("logging", {})),
        )


def _apply_env_overrides(config: TradingCCConfig) -> None:
    """应用环境变量覆盖。

    支持的环境变量：
    - TRADINGCC_LLM_PROVIDER
    - TRADINGCC_LLM_MODEL
    - TRADINGCC_LLM_BASE_URL
    - TRADINGCC_LLM_API_KEY
    - TRADINGCC_LLM_TEMPERATURE
    """
    env_map = {
        f"{ENV_PREFIX}LLM_PROVIDER": ("llm", "provider", str),
        f"{ENV_PREFIX}LLM_MODEL": ("llm", "model", str),
        f"{ENV_PREFIX}LLM_BASE_URL": ("llm", "base_url", str),
        f"{ENV_PREFIX}LLM_API_KEY": ("llm", "api_key", str),
        f"{ENV_PREFIX}LLM_TEMPERATURE": ("llm", "temperature", float),
    }

    for env_key, (section, attr, converter) in env_map.items():
        value = os.environ.get(env_key)
        if value is not None:
            section_obj = getattr(config, section)
            setattr(section_obj, attr, converter(value))
            logger.info(f"[config] 环境变量覆盖: {env_key} = {value}")


def load_config(path: Optional[str | Path] = None) -> TradingCCConfig:
    """从 YAML 文件加载配置。

    Args:
        path: 配置文件路径。None 则使用默认路径 tradingcc/config/settings.yaml。

    Returns:
        TradingCCConfig 实例。
    """
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH

    if config_path.exists():
        logger.info(f"[config] 加载配置文件: {config_path}")
        with open(config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    else:
        logger.warning(f"[config] 配置文件不存在: {config_path}，使用默认配置")
        data = {}

    config = TradingCCConfig.from_dict(data)
    _apply_env_overrides(config)

    return config


# 全局配置单例
_global_config: Optional[TradingCCConfig] = None


def get_config() -> TradingCCConfig:
    """获取全局配置单例。首次调用时自动加载。"""
    global _global_config
    if _global_config is None:
        _global_config = load_config()
    return _global_config


def reset_config() -> None:
    """重置全局配置（用于测试）。"""
    global _global_config
    _global_config = None


def create_llm(llm_config: LLMConfig) -> Any:
    """根据配置创建 LLM 实例。

    支持的 provider：
    - ollama: ChatOllama
    - openai: ChatOpenAI
    - dashscope: ChatOpenAI (兼容模式)
    - deepseek: ChatOpenAI (兼容模式)
    - anthropic: ChatAnthropic

    Args:
        llm_config: LLM 配置。

    Returns:
        LangChain ChatModel 实例。
    """
    provider = llm_config.provider.lower()

    if provider == "ollama":
        try:
            from langchain_ollama import ChatOllama

            return ChatOllama(
                model=llm_config.model,
                base_url=llm_config.base_url,
                temperature=llm_config.temperature,
            )
        except ImportError:
            pass

        try:
            from langchain_community.chat_models import ChatOllama

            return ChatOllama(
                model=llm_config.model,
                base_url=llm_config.base_url,
                temperature=llm_config.temperature,
            )
        except (ImportError, AttributeError):
            pass

        from langchain_openai import ChatOpenAI

        base_url = llm_config.base_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = base_url + "/v1"

        return ChatOpenAI(
            model=llm_config.model,
            base_url=base_url,
            api_key=llm_config.api_key or "ollama",
            temperature=llm_config.temperature,
            max_tokens=llm_config.max_tokens,
        )

    elif provider in ("openai", "dashscope", "deepseek"):
        from langchain_openai import ChatOpenAI

        kwargs = {
            "model": llm_config.model,
            "temperature": llm_config.temperature,
            "max_tokens": llm_config.max_tokens,
        }

        if llm_config.api_key:
            kwargs["api_key"] = llm_config.api_key
        if llm_config.base_url:
            kwargs["base_url"] = llm_config.base_url

        # 禁用 thinking 模式，避免 reasoning_content 传递问题
        if llm_config.disable_thinking:
            kwargs["model_kwargs"] = {
                "extra_body": {"enable_thinking": False}
            }

        return ChatOpenAI(**kwargs)

    elif provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=llm_config.model,
            api_key=llm_config.api_key or os.environ.get("ANTHROPIC_API_KEY", ""),
            temperature=llm_config.temperature,
            max_tokens=llm_config.max_tokens,
        )

    else:
        raise ValueError(f"不支持的 LLM provider: {provider}")
