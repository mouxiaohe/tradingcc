"""记忆文件存储。

每条记忆存为 .memory/{name}.md（带 YAML frontmatter），
同时维护 MEMORY.md 索引文件，支持 save/load/list/delete 操作。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import portalocker
import yaml

logger = logging.getLogger(__name__)

INDEX_FILENAME = "MEMORY.md"
FRONTMATTER_SEP = "---"
INDEX_LINE_PATTERN = re.compile(
    r"^-\s*\[([^\]]+)\]\(\./([^)]+)\):\s*(.+)$"
)


@dataclass
class MemoryItem:
    """单条记忆。"""

    name: str
    description: str
    content: str = ""
    tags: List[str] = field(default_factory=list)
    created_at: str = ""

    def to_frontmatter_dict(self) -> Dict[str, object]:
        d: Dict[str, object] = {
            "name": self.name,
            "description": self.description,
            "created_at": self.created_at,
        }
        if self.tags:
            d["tags"] = list(self.tags)
        return d

    @classmethod
    def from_frontmatter(cls, header: Dict[str, object], body: str) -> MemoryItem:
        return cls(
            name=str(header.get("name", "")),
            description=str(header.get("description", "")),
            content=body.strip(),
            tags=list(header.get("tags") or []),
            created_at=str(header.get("created_at", "")),
        )


class MemoryStore:
    """记忆文件存储。

    每条记忆以 .memory/{name}.md 独立文件存储（YAML frontmatter + 正文），
    MEMORY.md 索引文件维护所有记忆的摘要列表。
    索引更新使用 portalocker 独占锁保证并发安全。
    """

    def __init__(self, base_dir: str = ".") -> None:
        self._memory_dir = Path(base_dir) / ".memory"
        self._memory_dir.mkdir(parents=True, exist_ok=True)
        self._index_path = self._memory_dir / INDEX_FILENAME

    def save(
        self,
        content: str,
        name: str,
        description: str,
        tags: Optional[List[str]] = None,
    ) -> MemoryItem:
        """保存一条记忆。

        写入 .memory/{name}.md（YAML frontmatter + 正文），
        并更新 MEMORY.md 索引。同名记忆覆盖更新。

        Args:
            content: 记忆正文。
            name: 记忆唯一标识。
            description: 一句话摘要。
            tags: 标签列表（可选）。

        Returns:
            创建的 MemoryItem。

        Raises:
            ValueError: name 为空。
        """
        if not name:
            raise ValueError("记忆 name 不能为空")

        now = datetime.now().isoformat()
        item = MemoryItem(
            name=name,
            description=description,
            content=content,
            tags=tags or [],
            created_at=now,
        )

        self._write_memory_file(item)
        self._update_index(name, description)

        logger.info(f"[MemoryStore] 保存记忆 {name}: {description}")
        return item

    def load(self, name: str) -> Optional[str]:
        """读取记忆正文（不含 frontmatter）。

        Args:
            name: 记忆标识。

        Returns:
            正文文本，不存在返回 None。
        """
        item = self.load_item(name)
        return item.content if item else None

    def load_item(self, name: str) -> Optional[MemoryItem]:
        """读取完整 MemoryItem（含 frontmatter）。

        Args:
            name: 记忆标识。

        Returns:
            MemoryItem 实例，不存在返回 None。
        """
        path = self._memory_path(name)
        if not path.exists():
            return None

        try:
            text = path.read_text(encoding="utf-8")
            header, body = self._parse_frontmatter(text)
            return MemoryItem.from_frontmatter(header, body)
        except (OSError, yaml.YAMLError) as e:
            logger.warning(f"[MemoryStore] 读取记忆 {name} 失败: {e}")
            return None

    def list(self) -> List[MemoryItem]:
        """读取 MEMORY.md 索引，返回所有记忆摘要。

        Returns:
            MemoryItem 列表（仅含 name/description，content 为空）。
        """
        if not self._index_path.exists():
            return []

        items: List[MemoryItem] = []
        try:
            text = self._index_path.read_text(encoding="utf-8")
        except OSError as e:
            logger.warning(f"[MemoryStore] 读取索引失败: {e}")
            return []

        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            m = INDEX_LINE_PATTERN.match(line)
            if m:
                items.append(MemoryItem(
                    name=m.group(1),
                    description=m.group(3),
                ))
            else:
                logger.debug(f"[MemoryStore] 跳过无法解析的索引行: {line}")

        return items

    def delete(self, name: str) -> bool:
        """删除记忆文件和索引行。

        Args:
            name: 记忆标识。

        Returns:
            True 表示删除成功，False 表示不存在。
        """
        path = self._memory_path(name)
        if not path.exists():
            return False

        path.unlink()
        self._remove_index_line(name)
        logger.info(f"[MemoryStore] 删除记忆 {name}")
        return True

    def _memory_path(self, name: str) -> Path:
        return self._memory_dir / f"{name}.md"

    def _write_memory_file(self, item: MemoryItem) -> None:
        path = self._memory_path(item.name)
        header = yaml.dump(
            item.to_frontmatter_dict(),
            allow_unicode=True,
            default_flow_style=False,
            sort_keys=False,
        ).strip()
        text = f"{FRONTMATTER_SEP}\n{header}\n{FRONTMATTER_SEP}\n\n{item.content}\n"
        path.write_text(text, encoding="utf-8")

    def _update_index(self, name: str, description: str) -> None:
        new_line = f"- [{name}](./{name}.md): {description}"

        try:
            with open(self._index_path, "a+", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_EX | portalocker.LOCK_NB)
                try:
                    f.seek(0)
                    lines = f.read().splitlines()

                    updated_lines = []
                    replaced = False
                    for line in lines:
                        m = INDEX_LINE_PATTERN.match(line.strip())
                        if m and m.group(1) == name:
                            updated_lines.append(new_line)
                            replaced = True
                        else:
                            updated_lines.append(line)

                    if not replaced:
                        updated_lines.append(new_line)

                    f.seek(0)
                    f.truncate()
                    f.write("\n".join(updated_lines) + "\n")
                finally:
                    portalocker.unlock(f)
        except portalocker.exceptions.AlreadyLocked:
            logger.warning(f"[MemoryStore] 索引文件被锁定，跳过更新: {name}")
        except OSError as e:
            logger.warning(f"[MemoryStore] 更新索引失败: {e}")

    def _remove_index_line(self, name: str) -> None:
        if not self._index_path.exists():
            return

        try:
            with open(self._index_path, "r+", encoding="utf-8") as f:
                portalocker.lock(f, portalocker.LOCK_EX | portalocker.LOCK_NB)
                try:
                    lines = f.read().splitlines()
                    kept = [
                        line for line in lines
                        if not (
                            INDEX_LINE_PATTERN.match(line.strip())
                            and INDEX_LINE_PATTERN.match(line.strip()).group(1) == name
                        )
                    ]
                    f.seek(0)
                    f.truncate()
                    if kept:
                        f.write("\n".join(kept) + "\n")
                finally:
                    portalocker.unlock(f)
        except (portalocker.exceptions.AlreadyLocked, OSError) as e:
            logger.warning(f"[MemoryStore] 删除索引行失败: {e}")

    @staticmethod
    def _parse_frontmatter(text: str) -> tuple:
        """解析 YAML frontmatter，返回 (header_dict, body_str)。"""
        text = text.strip()
        if not text.startswith(FRONTMATTER_SEP):
            return {}, text

        parts = text.split(FRONTMATTER_SEP, 2)
        if len(parts) < 3:
            return {}, text

        header = yaml.safe_load(parts[1]) or {}
        body = parts[2].strip()
        return header, body
