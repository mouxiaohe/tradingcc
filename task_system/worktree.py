"""Worktree 隔离模块。

为每个并行任务创建独立工作目录，
复制配置文件和数据目录，避免并行任务间的文件冲突。
"""

from __future__ import annotations

import json
import logging
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)


@dataclass
class Worktree:
    """单个任务的隔离工作目录。"""

    task_id: str
    path: Path
    config_dir: Path
    cache_dir: Path
    results_dir: Path

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "path": str(self.path),
            "config_dir": str(self.config_dir),
            "cache_dir": str(self.cache_dir),
            "results_dir": str(self.results_dir),
        }


class WorktreeManager:
    """管理任务隔离工作目录。

    每个任务在 .worktrees/{task_id}/ 下获得独立目录，
    包含 config/、cache/、results/ 子目录。
    """

    def __init__(
        self, base_dir: str = ".", worktrees_dir: str = ".worktrees"
    ) -> None:
        self._base_dir = Path(base_dir).resolve()
        self._worktrees_root = self._base_dir / worktrees_dir
        self._worktrees_root.mkdir(parents=True, exist_ok=True)

    def create(self, task_id: str) -> Worktree:
        """为任务创建隔离工作目录。

        Args:
            task_id: 任务 ID。

        Returns:
            Worktree 实例。

        Raises:
            ValueError: task_id 为空。
        """
        if not task_id:
            raise ValueError("task_id 不能为空")

        wt_path = self._worktrees_root / task_id

        if wt_path.exists():
            logger.info(f"[WorktreeManager] worktree 已存在: {task_id}")
            return self._load_existing(task_id)

        config_dir = wt_path / "config"
        cache_dir = wt_path / "cache"
        results_dir = wt_path / "results"

        config_dir.mkdir(parents=True, exist_ok=True)
        cache_dir.mkdir(parents=True, exist_ok=True)
        results_dir.mkdir(parents=True, exist_ok=True)

        self._copy_config(config_dir)
        self._write_metadata(wt_path, task_id)

        worktree = Worktree(
            task_id=task_id,
            path=wt_path,
            config_dir=config_dir,
            cache_dir=cache_dir,
            results_dir=results_dir,
        )

        logger.info(f"[WorktreeManager] 创建 worktree: {task_id} -> {wt_path}")
        return worktree

    def cleanup(self, task_id: str) -> bool:
        """删除任务的隔离目录。

        Args:
            task_id: 任务 ID。

        Returns:
            True 表示删除成功，False 表示目录不存在。
        """
        wt_path = self._worktrees_root / task_id
        if not wt_path.exists():
            return False

        shutil.rmtree(wt_path)
        logger.info(f"[WorktreeManager] 清理 worktree: {task_id}")
        return True

    def get(self, task_id: str) -> Optional[Worktree]:
        """获取已存在的 Worktree。

        Args:
            task_id: 任务 ID。

        Returns:
            Worktree 实例，不存在返回 None。
        """
        wt_path = self._worktrees_root / task_id
        if not wt_path.exists():
            return None
        return self._load_existing(task_id)

    def list_active(self) -> List[str]:
        """列出所有活跃的 worktree task_id。"""
        return sorted(
            d.name
            for d in self._worktrees_root.iterdir()
            if d.is_dir() and not d.name.startswith(".")
        )

    def cleanup_all(self) -> int:
        """删除所有 worktree。

        Returns:
            删除的 worktree 数量。
        """
        count = 0
        for task_id in self.list_active():
            if self.cleanup(task_id):
                count += 1
        logger.info(f"[WorktreeManager] 清理全部 worktree: {count} 个")
        return count

    def _copy_config(self, config_dir: Path) -> None:
        """从源目录复制配置文件到 worktree。"""
        src_config = self._base_dir / "config" / "settings.yaml"
        if src_config.exists():
            dst = config_dir / "settings.yaml"
            shutil.copy2(src_config, dst)
            logger.debug(f"[WorktreeManager] 复制配置: {src_config} -> {dst}")

    def _write_metadata(self, wt_path: Path, task_id: str) -> None:
        """写入 worktree 元数据。"""
        meta = {
            "task_id": task_id,
            "created_at": datetime.now().isoformat(),
            "base_dir": str(self._base_dir),
        }
        meta_path = wt_path / "worktree.json"
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

    def _load_existing(self, task_id: str) -> Worktree:
        """从已有目录加载 Worktree。"""
        wt_path = self._worktrees_root / task_id
        return Worktree(
            task_id=task_id,
            path=wt_path,
            config_dir=wt_path / "config",
            cache_dir=wt_path / "cache",
            results_dir=wt_path / "results",
        )
