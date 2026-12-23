"""会话级记忆管理器。

与 MemoryStore（跨会话长期记忆）不同，
SessionMemory 仅在当前分析会话内有效，
用于 L4 压缩时提供零 Token 的上下文摘要。
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class Milestone:
    """关键里程碑记录。"""

    event_type: str
    detail: str
    at: str = ""

    def to_dict(self) -> Dict[str, str]:
        return {
            "type": self.event_type,
            "detail": self.detail,
            "at": self.at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> Milestone:
        return cls(
            event_type=str(data.get("type", "")),
            detail=str(data.get("detail", "")),
            at=str(data.get("at", "")),
        )


class SessionMemoryManager:
    """会话级记忆管理器。

    维护当前会话的结构化摘要，支持：
    - L4 压缩后写入摘要
    - 关键里程碑追加
    - 持久化到 .session/ 目录
    """

    def __init__(
        self,
        company: str = "",
        trade_date: str = "",
        persist_dir: str = ".session",
    ) -> None:
        self._company = company
        self._trade_date = trade_date
        self._persist_dir = persist_dir
        self._summary: str = ""
        self._milestones: List[Milestone] = []
        self._updated_at: str = ""
        self._session_id: str = ""

        # 灵活生成 session_id：优先 company_trade_date，其次 company，最后时间戳
        if company and trade_date:
            self._session_id = f"{company}_{trade_date}"
        elif company:
            self._session_id = company
        else:
            # 无公司名时使用时间戳
            self._session_id = f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    @property
    def summary(self) -> str:
        return self._summary

    @property
    def milestones(self) -> List[Milestone]:
        return list(self._milestones)

    def update_from_compaction(self, summary: str) -> None:
        """L4 压缩后更新 session_memory。"""
        self._summary = summary
        self._updated_at = datetime.now().isoformat()
        self.save()
        logger.info(f"[SessionMemory] L4 压缩更新摘要 ({len(summary)} 字)")

    def update_from_milestone(self, event_type: str, detail: str) -> None:
        """关键里程碑时追加更新。

        Args:
            event_type: 事件类型，如 "report_completed" / "debate_finished" / "decision_made"
            detail: 事件详情。
        """
        milestone = Milestone(
            event_type=event_type,
            detail=detail,
            at=datetime.now().isoformat(),
        )
        self._milestones.append(milestone)
        self._updated_at = datetime.now().isoformat()

        self._append_to_summary(event_type, detail)
        self.save()
        logger.info(f"[SessionMemory] 里程碑: {event_type} - {detail}")

    def _append_to_summary(self, event_type: str, detail: str) -> None:
        """将里程碑追加到摘要文本。"""
        type_labels = {
            "report_completed": "报告完成",
            "debate_finished": "辩论结束",
            "decision_made": "决策完成",
        }
        label = type_labels.get(event_type, event_type)
        line = f"- {label}: {detail}"

        if self._summary:
            self._summary += f"\n{line}"
        else:
            self._summary = f"### 进展记录\n{line}"

    def get(self) -> str:
        """获取当前 session_memory。"""
        return self._summary

    def clear(self) -> None:
        """清空（新会话开始时调用）。"""
        self._summary = ""
        self._milestones = []
        self._updated_at = ""
        self._session_id = ""

    def _persist_path(self) -> str:
        """获取持久化文件路径。"""
        os.makedirs(self._persist_dir, exist_ok=True)
        filename = f"{self._session_id}.json" if self._session_id else "default.json"
        return os.path.join(self._persist_dir, filename)

    def save(self) -> None:
        """持久化到 JSON 文件。"""
        if not self._session_id:
            return

        data = {
            "session_id": self._session_id,
            "company": self._company,
            "trade_date": self._trade_date,
            "updated_at": self._updated_at,
            "summary": self._summary,
            "milestones": [m.to_dict() for m in self._milestones],
        }

        path = self._persist_path()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def load(self) -> bool:
        """从持久化文件恢复。

        Returns:
            True 表示成功加载，False 表示文件不存在或加载失败。
        """
        path = self._persist_path()
        if not os.path.exists(path):
            return False

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            self._session_id = str(data.get("session_id", ""))
            self._company = str(data.get("company", ""))
            self._trade_date = str(data.get("trade_date", ""))
            self._updated_at = str(data.get("updated_at", ""))
            self._summary = str(data.get("summary", ""))
            self._milestones = [
                Milestone.from_dict(m)
                for m in data.get("milestones", [])
            ]

            logger.info(
                f"[SessionMemory] 加载会话记忆: {self._session_id} "
                f"({len(self._milestones)} 个里程碑)"
            )
            return True
        except (json.JSONDecodeError, OSError, KeyError) as e:
            logger.warning(f"[SessionMemory] 加载失败: {e}")
            return False

    def to_dict(self) -> Dict[str, Any]:
        """导出为字典。"""
        return {
            "session_id": self._session_id,
            "company": self._company,
            "trade_date": self._trade_date,
            "updated_at": self._updated_at,
            "summary": self._summary,
            "milestones": [m.to_dict() for m in self._milestones],
        }
