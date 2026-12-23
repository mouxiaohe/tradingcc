"""风险辩论 Leader（裁判 + 任务管理器）。

自主编排风险辩论流程：
1. 启动三个 RiskWorker（Risky/Safe/Neutral）并行执行
2. 每轮结束后 LLM 自主判断：继续辩论 / 裁决 / 追加任务
3. 信息充分后调用 LLM 裁决，写入 context.final_decision
"""

from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage, SystemMessage

from tradingcc.agent_loop.context import TradingContext
from tradingcc.debate.protocols import create_shutdown_msg
from tradingcc.debate.risk_task_board import RiskTaskBoard
from tradingcc.debate.risk_worker import RISK_THREAD_ID, RiskWorker
from tradingcc.sub_agents.utils import detect_market, get_company_name
from tradingcc.teams.message import Message
from tradingcc.teams.message_bus import MessageBus

logger = logging.getLogger(__name__)

DECIDE_ACTION_PROMPT = """你是风险评估团队的负责人。
你的团队正在对一项交易计划进行风险评估，团队成员包括：
- 激进风险分析师（关注上行空间）
- 保守风险分析师（关注下行风险）
- 中立风险分析师（平衡观点）

当前状态：
{task_board_status}

辩论历史摘要：
{debate_summary}

已进行轮次: {round_count}

请判断下一步应该做什么：
- "continue"：辩论不充分，各方还没充分交锋，需要继续辩论
- "decide"：信息已经足够充分，可以做出最终风险裁决
- "add_task"：发现还有重要的风险维度尚未被覆盖，需要追加评估任务

以 JSON 格式输出：
{{"action": "continue|decide|add_task", "reason": "简要说明原因"}}

仅输出 JSON，不要输出其他内容。"""

ADD_TASK_PROMPT = """你是风险评估团队的负责人。
你的团队已经评估了以下风险维度：

已完成的任务：
{completed_tasks}

辩论中发现的新线索：
{debate_summary}

请识别还有哪些重要的风险维度尚未被覆盖。
以 JSON 数组格式输出，每个元素包含：
- "description": 该风险维度的简要描述
- "rationale": 为什么需要追加评估

仅输出 JSON 数组。如果没有需要追加的维度，输出空数组 []。"""

RISK_JUDGE_PROMPT = """作为风险评估总监，你需要综合三位分析师（激进、保守、中立）的观点，做出最终风险裁决。

=== 公司: {company_name}（{ticker}）===
市场: {market_name}（{market_label}）
日期: {current_date}

=== 分析报告 ===
{reports}

=== 各任务评估结果 ===
{task_results}

=== 辩论历史 ===
{debate_history}

请给出最终风险裁决，包括：
1. **风险评级**：低 / 中 / 高 / 极高
2. **关键风险因素**：列出最重要的 3-5 个风险点
3. **三方共识与分歧**：哪些观点三方一致，哪些存在分歧
4. **交易计划调整建议**：基于风险评估，是否建议调整交易计划（仓位、止损、时机等）
5. **最终结论**：明确的风险评估结论

⚠️ 所有价格请使用 {currency_name}（{currency_symbol}）作为单位。
请用中文撰写。"""


class RiskLeader:
    """风险辩论 Leader。

    自主编排三方风险辩论流程，LLM 驱动决策循环，
    最终裁决写入 context.final_decision。
    """

    def __init__(
        self,
        llm: Any,
        context: TradingContext,
        task_board: RiskTaskBoard,
        judge_llm: Any = None,
        max_rounds: int = 10,
        poll_interval: float = 1.0,
        timeout: float = 300.0,
        session_id: str = "",
        teams_dir: str = ".teams",
    ) -> None:
        self.llm = llm
        self.judge_llm = judge_llm or llm
        self.context = context
        self.task_board = task_board
        self.max_rounds = max_rounds
        self.poll_interval = poll_interval
        self.timeout = timeout
        self.thread_id = RISK_THREAD_ID

        if not session_id:
            session_id = f"risk_{context.company}_{context.trade_date}"

        self.bus = MessageBus(session_id=session_id, teams_dir=teams_dir)
        self._round_count = 0

    def broadcast_task_board(self) -> None:
        """读取任务表格状态，广播到 MessageBus。"""
        status = self.task_board.get_status()
        msg = Message.create(
            sender="risk_leader",
            recipient="all",
            content=status,
            msg_type="task_board_update",
            thread_id=self.thread_id,
            sender_display="风险总监",
        )
        self.bus.send(msg)
        logger.info("[RiskLeader] 任务表格已广播")

    def start_workers(self) -> Dict[str, RiskWorker]:
        """初始化三个 RiskWorker 实例。

        Returns:
            {role: worker} 字典。
        """
        workers = {}
        for role in ["risky", "safe", "neutral"]:
            w = RiskWorker(
                llm=self.llm,
                context=self.context,
                bus=self.bus,
                task_board=self.task_board,
                role=role,
                thread_id=self.thread_id,
            )
            workers[role] = w

        logger.info(f"[RiskLeader] 已启动 {len(workers)} 个 Worker")
        return workers

    def _worker_phase(self, worker: RiskWorker, round_num: int) -> None:
        """单个 Worker 的一轮工作：认领 → 执行 → 回应。"""
        task = worker.claim_next_task()
        if task:
            worker.work_on_task(task, round_num=round_num)

        worker.receive_messages()
        worker.respond_to_others(round_num=round_num)

    def run_debate_phase(self, workers: Dict[str, RiskWorker]) -> None:
        """三人并行执行一轮辩论。"""
        self._round_count += 1
        logger.info(f"[RiskLeader] === 第 {self._round_count} 轮并行辩论 ===")

        with ThreadPoolExecutor(max_workers=len(workers)) as pool:
            futures = [
                pool.submit(self._worker_phase, w, self._round_count)
                for w in workers.values()
            ]
            wait(futures)

        self.broadcast_task_board()
        logger.info("[RiskLeader] 本轮并行辩论完成")

    def decide_next_action(self) -> str:
        """LLM 自主判断下一步行动。

        Returns:
            "continue" | "decide" | "add_task"
        """
        if self._round_count >= self.max_rounds:
            logger.info(f"[RiskLeader] 达到最大轮次 {self.max_rounds}，强制裁决")
            return "decide"

        debate_history = self.bus.get_history(self.thread_id)
        debate_summary = "\n".join(
            f"{m.payload.get('sender_display', m.sender)}: {m.content[:200]}"
            for m in debate_history[-10:]
        ) or "（无辩论记录）"

        prompt = DECIDE_ACTION_PROMPT.format(
            task_board_status=self.task_board.get_status(),
            debate_summary=debate_summary,
            round_count=self._round_count,
        )

        messages = [
            SystemMessage(content=prompt),
            HumanMessage(content="请判断下一步。"),
        ]
        response = self.llm.invoke(messages)
        raw = response.content if hasattr(response, "content") else str(response)

        action = self._parse_action(raw)
        logger.info(f"[RiskLeader] 自主决策: {action} (round={self._round_count})")
        return action

    def _parse_action(self, raw: str) -> str:
        """从 LLM 输出中解析 action 字段。"""
        text = raw.strip()

        if "```json" in text:
            start = text.index("```json") + 7
            end = text.index("```", start)
            text = text[start:end].strip()
        elif "```" in text:
            start = text.index("```") + 3
            end = text.index("```", start)
            text = text[start:end].strip()

        brace_start = text.find("{")
        brace_end = text.rfind("}")
        if brace_start != -1 and brace_end != -1:
            text = text[brace_start:brace_end + 1]

        try:
            data = json.loads(text)
            action = data.get("action", "continue")
            if action in ("continue", "decide", "add_task"):
                return action
        except (json.JSONDecodeError, AttributeError):
            pass

        logger.warning(f"[RiskLeader] 无法解析决策: {raw[:200]}，默认 continue")
        return "continue"

    def generate_additional_tasks(self) -> int:
        """LLM 识别未覆盖的风险维度，通过 task_board 公开方法追加任务。

        Returns:
            新增任务数量。
        """
        completed_tasks = self.task_board.tasks
        completed_text = "\n".join(
            f"- {t.id}: {t.description}"
            for t in completed_tasks
            if t.status == "completed"
        ) or "（无已完成任务）"

        debate_history = self.bus.get_history(self.thread_id)
        debate_summary = "\n".join(
            f"{m.payload.get('sender_display', m.sender)}: {m.content[:150]}"
            for m in debate_history[-8:]
        ) or "（无辩论记录）"

        prompt = ADD_TASK_PROMPT.format(
            completed_tasks=completed_text,
            debate_summary=debate_summary,
        )

        messages = [
            SystemMessage(content=prompt),
            HumanMessage(content="请识别未覆盖的风险维度。"),
        ]
        response = self.llm.invoke(messages)
        raw = response.content if hasattr(response, "content") else str(response)

        new_items = self._parse_task_list(raw)
        if not new_items:
            logger.info("[RiskLeader] 无新增任务")
            return 0

        added = self.task_board.add_tasks(new_items)
        logger.info(f"[RiskLeader] 追加 {len(added)} 个风险任务")
        return len(added)

    def _parse_task_list(self, raw: str) -> List[Dict[str, str]]:
        """从 LLM 输出中解析任务列表 JSON。"""
        text = raw.strip()

        if "```json" in text:
            start = text.index("```json") + 7
            end = text.index("```", start)
            text = text[start:end].strip()
        elif "```" in text:
            start = text.index("```") + 3
            end = text.index("```", start)
            text = text[start:end].strip()

        bracket_start = text.find("[")
        bracket_end = text.rfind("]")
        if bracket_start != -1 and bracket_end != -1:
            text = text[bracket_start:bracket_end + 1]

        try:
            items = json.loads(text)
        except json.JSONDecodeError:
            logger.warning(f"[RiskLeader] 无法解析任务列表: {raw[:200]}")
            return []

        if not isinstance(items, list):
            return []

        result = []
        for item in items:
            if isinstance(item, dict) and "description" in item:
                result.append({
                    "description": str(item["description"]).strip(),
                    "rationale": str(item.get("rationale", "")).strip(),
                })
        return result

    def monitor_progress(self) -> bool:
        """轮询任务表格直到全部完成或超时。

        Returns:
            True 表示全部完成，False 表示超时。
        """
        start_time = time.monotonic()
        while True:
            if self.task_board.is_all_completed():
                return True
            elapsed = time.monotonic() - start_time
            if elapsed >= self.timeout:
                total = len(self.task_board.tasks)
                done = sum(1 for t in self.task_board.tasks if t.status == "completed")
                logger.warning(
                    f"[RiskLeader] 监控超时 ({self.timeout}s)，已完成 {done}/{total}"
                )
                return False
            time.sleep(self.poll_interval)

    def _format_reports(self) -> str:
        labels = {
            "market": "市场研究报告",
            "sentiment": "社交媒体情绪报告",
            "news": "最新世界事务新闻",
            "fundamentals": "公司基本面报告",
        }
        parts = []
        for key, label in labels.items():
            content = self.context.get_report(key)
            if content:
                parts.append(f"【{label}】\n{content}")
        return "\n\n".join(parts) if parts else "（暂无报告）"

    def _format_debate_history(self) -> str:
        history = self.bus.get_history(self.thread_id)
        lines = []
        for msg in history:
            if msg.msg_type in ("debate", "risk_assessment"):
                sender = msg.payload.get("sender_display", msg.sender)
                lines.append(f"{sender}: {msg.content}")
        return "\n".join(lines) if lines else "（无辩论记录）"

    def make_decision(self) -> str:
        """收集任务结果 + 辩论历史，LLM 裁决，写入 context。

        Returns:
            最终风险决策文本。
        """
        ticker = self.context.company
        market_info = detect_market(ticker)
        company_name = get_company_name(ticker, market_info)
        market_label = "中国A股" if market_info["is_china"] else "海外市场"

        task_results = self.task_board.get_all_results()
        task_results_text = "\n".join(
            f"【{tid}】{self.task_board.get_task_description(tid)}\n{result}"
            for tid, result in task_results.items()
        ) or "（无任务结果）"

        prompt = RISK_JUDGE_PROMPT.format(
            company_name=company_name,
            ticker=ticker,
            market_name=market_info["market_name"],
            market_label=market_label,
            currency_name=market_info["currency_name"],
            currency_symbol=market_info["currency_symbol"],
            reports=self._format_reports(),
            task_results=task_results_text,
            debate_history=self._format_debate_history(),
        )

        user_msg = f"请对 {company_name}（{ticker}）的风险辩论做出最终裁决。"

        messages = [SystemMessage(content=prompt), HumanMessage(content=user_msg)]
        response = self.judge_llm.invoke(messages)
        content = response.content if hasattr(response, "content") else str(response)

        self.context.risk_debate.judge_decision = content
        self.context.risk_debate.count = self._round_count * 3
        self.context.risk_debate.history = self._format_debate_history()
        self.context.final_decision = content

        logger.info(f"[RiskLeader] 裁决完成: {len(content)} 字")
        return content

    def _send_shutdown(self, workers: Dict[str, RiskWorker]) -> None:
        """向所有 Worker 发送关闭信号。"""
        for worker in workers.values():
            msg = create_shutdown_msg(
                sender="risk_leader",
                recipient=worker.agent_name,
                reason="debate_complete",
                thread_id=self.thread_id,
            )
            self.bus.send(msg)
        logger.info("[RiskLeader] 已向所有 Worker 发送关闭信号")

    def run(self) -> str:
        """执行完整的风险辩论流程（自主决策循环）。

        Returns:
            最终风险决策文本（同时写入 context.final_decision）。
        """
        logger.info(
            f"[RiskLeader] 开始风险辩论: {self.context.company}, "
            f"max_rounds={self.max_rounds}"
        )

        workers = self.start_workers()
        self.broadcast_task_board()

        while True:
            self.run_debate_phase(workers)

            if self.task_board.is_all_completed():
                action = "decide"
            else:
                action = self.decide_next_action()

            if action == "decide":
                break
            elif action == "add_task":
                added = self.generate_additional_tasks()
                if added > 0:
                    self.broadcast_task_board()
                continue
            else:
                continue

        decision = self.make_decision()
        self._send_shutdown(workers)

        logger.info(
            f"[RiskLeader] 风险辩论完成: "
            f"{self._round_count} 轮, 决策 {len(decision)} 字"
        )

        return decision

    def cleanup(self) -> None:
        """清理 MessageBus session 目录。"""
        self.bus.cleanup()
