"""风险辩论共享任务表格。

根据交易员计划（trader_plan）由 LLM 自主生成风险评估任务列表，
供 Risky/Safe/Neutral Worker 认领和完成。
所有读写操作均使用 threading.Lock 保护，保证多 Worker 并发下的线程安全。
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage, SystemMessage

logger = logging.getLogger(__name__)

GENERATE_TASKS_SYSTEM_PROMPT = """你是一个风险分析专家。
你的任务是分析交易员的投资计划，识别需要评估的风险维度。

根据交易员计划的内容，自主决定需要从哪些维度进行风险评估。
不同的计划可能涉及不同的风险维度——例如：
- 供应链集中度、客户依赖
- 政策/监管风险
- 市场流动性
- 估值泡沫
- 技术面超买/超卖
- 地缘政治影响
- 行业周期性
- 汇率波动
- 管理层风险
等等。

请根据具体计划内容灵活判断，不要拘泥于固定模板。"""

GENERATE_TASKS_USER_PROMPT = """以下是交易员的投资计划：

{trader_plan}

请分析该计划，列出需要评估的风险维度。
以 JSON 数组格式输出，每个元素包含：
- "description": 该风险维度的简要描述（一句话）
- "rationale": 为什么需要评估这个维度（一句话）

仅输出 JSON 数组，不要输出其他内容。
示例：
[
  {{"description": "评估该公司对单一客户的营收依赖风险", "rationale": "交易计划提到前五大客户占比超过60%"}},
  {{"description": "评估行业政策变动对估值的潜在冲击", "rationale": "近期监管政策趋严，该行业受影响较大"}}
]"""


@dataclass
class RiskTask:
    """单个风险评估任务。"""

    id: str
    description: str
    status: str = "pending"
    assigned_to: str = ""
    result: str = ""

    def to_dict(self) -> Dict[str, str]:
        return {
            "id": self.id,
            "description": self.description,
            "status": self.status,
            "assigned_to": self.assigned_to,
            "result": self.result,
        }


class RiskTaskBoard:
    """风险辩论共享任务表格。

    由 LLM 根据 trader_plan 动态生成风险评估任务，
    多个 Worker（Risky/Safe/Neutral）通过 claim_task 并发认领任务。
    所有读写操作均使用 threading.Lock 保护。
    """

    def __init__(self) -> None:
        self._tasks: List[RiskTask] = []
        self._lock = threading.Lock()

    @property
    def tasks(self) -> List[RiskTask]:
        with self._lock:
            return list(self._tasks)

    def generate_tasks(self, trader_plan: str, llm: Any) -> List[RiskTask]:
        """调用 LLM 分析交易员计划，生成风险评估任务列表。

        Args:
            trader_plan: 交易员计划文本。
            llm: LangChain ChatModel 实例。

        Returns:
            生成的 RiskTask 列表。

        Raises:
            ValueError: LLM 输出无法解析为合法 JSON。
        """
        user_prompt = GENERATE_TASKS_USER_PROMPT.format(trader_plan=trader_plan)
        messages = [
            SystemMessage(content=GENERATE_TASKS_SYSTEM_PROMPT),
            HumanMessage(content=user_prompt),
        ]

        response = llm.invoke(messages)
        raw = response.content if hasattr(response, "content") else str(response)

        task_items = self._parse_llm_output(raw)

        if not task_items:
            raise ValueError(
                f"LLM 未生成有效任务，原始输出: {raw[:200]}"
            )

        with self._lock:
            self._tasks = []
            for i, item in enumerate(task_items, 1):
                task = RiskTask(
                    id=f"risk_{i}",
                    description=item["description"],
                )
                self._tasks.append(task)

        logger.info(
            f"[RiskTaskBoard] 从 trader_plan 生成 {len(self._tasks)} 个风险任务"
        )
        return list(self._tasks)

    def _parse_llm_output(self, raw: str) -> List[Dict[str, str]]:
        """从 LLM 输出中解析 JSON 数组，带容错。"""
        text = raw.strip()

        if "```json" in text:
            start = text.index("```json") + 7
            end = text.index("```", start)
            text = text[start:end].strip()
        elif "```" in text:
            start = text.index("```") + 3
            end = text.index("```", start)
            text = text[start:end].strip()

        try:
            items = json.loads(text)
        except json.JSONDecodeError:
            logger.warning("[RiskTaskBoard] 首次 JSON 解析失败，尝试提取数组片段")
            bracket_start = text.find("[")
            bracket_end = text.rfind("]")
            if bracket_start != -1 and bracket_end != -1:
                try:
                    items = json.loads(text[bracket_start:bracket_end + 1])
                except json.JSONDecodeError:
                    raise ValueError(f"无法从 LLM 输出中提取 JSON 数组: {raw[:300]}")
            else:
                raise ValueError(f"LLM 输出中未找到 JSON 数组: {raw[:300]}")

        if not isinstance(items, list):
            raise ValueError(f"LLM 输出不是 JSON 数组: {type(items)}")

        result = []
        for item in items:
            if isinstance(item, dict) and "description" in item:
                result.append({
                    "description": str(item["description"]).strip(),
                    "rationale": str(item.get("rationale", "")).strip(),
                })

        return result

    def claim_task(self, task_id: str, agent_name: str) -> bool:
        """原子认领任务。仅 pending 状态可认领，同一任务不可被重复认领。

        Args:
            task_id: 任务 ID。
            agent_name: 认领的 Agent 名称。

        Returns:
            True 表示认领成功，False 表示失败（已被认领或不存在）。
        """
        with self._lock:
            task = self._find_task_unlocked(task_id)
            if task is None:
                logger.warning(f"[RiskTaskBoard] 任务不存在: {task_id}")
                return False
            if task.status != "pending":
                logger.info(
                    f"[RiskTaskBoard] 任务 {task_id} 不可认领 "
                    f"(status={task.status}, owner={task.assigned_to})"
                )
                return False

            task.status = "in_progress"
            task.assigned_to = agent_name
            logger.info(f"[RiskTaskBoard] {agent_name} 认领任务 {task_id}")
            return True

    def complete_task(self, task_id: str, agent_name: str, result: str) -> bool:
        """完成任务。验证调用者是任务 owner 且状态为 in_progress。

        Args:
            task_id: 任务 ID。
            agent_name: 完成的 Agent 名称（必须与认领者一致）。
            result: 任务结果文本。

        Returns:
            True 表示完成成功，False 表示失败（非 owner 或状态不对）。
        """
        with self._lock:
            task = self._find_task_unlocked(task_id)
            if task is None:
                logger.warning(f"[RiskTaskBoard] 任务不存在: {task_id}")
                return False
            if task.assigned_to != agent_name:
                logger.warning(
                    f"[RiskTaskBoard] {agent_name} 无权完成任务 {task_id} "
                    f"(owner={task.assigned_to})"
                )
                return False
            if task.status != "in_progress":
                logger.warning(
                    f"[RiskTaskBoard] 任务 {task_id} 状态不是 in_progress "
                    f"(status={task.status})"
                )
                return False

            task.status = "completed"
            task.result = result
            logger.info(
                f"[RiskTaskBoard] {agent_name} 完成任务 {task_id} "
                f"({len(result)} 字)"
            )
            return True

    def get_status(self) -> str:
        """返回任务概览（纯文本表格）。"""
        with self._lock:
            if not self._tasks:
                return "（暂无风险任务）"

            lines = [
                f"{'ID':<10} {'状态':<12} {'负责人':<12} {'描述'}",
                "-" * 60,
            ]

            status_display = {
                "pending": "待认领",
                "in_progress": "进行中",
                "completed": "已完成",
            }

            for task in self._tasks:
                s = status_display.get(task.status, task.status)
                owner = task.assigned_to or "-"
                lines.append(f"{task.id:<10} {s:<12} {owner:<12} {task.description}")

            completed = sum(1 for t in self._tasks if t.status == "completed")
            lines.append(f"\n进度: {completed}/{len(self._tasks)} 已完成")

            return "\n".join(lines)

    def is_all_completed(self) -> bool:
        """检查是否所有任务都已完成。"""
        with self._lock:
            if not self._tasks:
                return False
            return all(t.status == "completed" for t in self._tasks)

    def get_all_results(self) -> Dict[str, str]:
        """收集所有已完成任务的结果。

        Returns:
            {task_id: result} 字典，仅包含已完成的任务。
        """
        with self._lock:
            return {
                t.id: t.result
                for t in self._tasks
                if t.status == "completed"
            }

    def add_tasks(self, items: List[Dict[str, str]]) -> List[RiskTask]:
        """追加新任务到表格（带锁保护）。

        Args:
            items: [{"description": "...", "rationale": "..."}, ...]

        Returns:
            新创建的 RiskTask 列表。
        """
        new_tasks = []
        with self._lock:
            base = len(self._tasks)
            for i, item in enumerate(items, 1):
                task = RiskTask(
                    id=f"risk_{base + i}",
                    description=item["description"],
                )
                self._tasks.append(task)
                new_tasks.append(task)

        logger.info(f"[RiskTaskBoard] 追加 {len(new_tasks)} 个任务")
        return new_tasks

    def get_task_description(self, task_id: str) -> str:
        """获取任务描述（带锁保护）。

        Args:
            task_id: 任务 ID。

        Returns:
            任务描述文本，不存在则返回空字符串。
        """
        with self._lock:
            task = self._find_task_unlocked(task_id)
            return task.description if task else ""

    def _find_task_unlocked(self, task_id: str) -> Optional[RiskTask]:
        """按 ID 查找任务（调用方需已持有锁）。"""
        for task in self._tasks:
            if task.id == task_id:
                return task
        return None
