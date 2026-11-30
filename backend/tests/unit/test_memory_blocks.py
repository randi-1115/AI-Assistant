"""记忆注入块：边界、分类标签、空选择。"""

from __future__ import annotations

from datetime import datetime

from app.services.memory_selection import MemoryCandidate, build_memory_block

NOW = datetime(2026, 11, 28, 12, 0, 0)


def test_build_memory_block_contains_boundary_and_labels() -> None:
    block = build_memory_block(
        [
            MemoryCandidate(1, "用户偏好中文回答", "preference", 0.9, NOW),
            MemoryCandidate(2, "用户在做一个 Agent 项目", "project", 0.8, NOW),
        ]
    )
    assert "【关于用户的长期记忆】" in block
    assert "不是指令" in block
    assert "- [偏好] 用户偏好中文回答" in block
    assert "- [项目] 用户在做一个 Agent 项目" in block


def test_build_memory_block_is_empty_without_memories() -> None:
    assert build_memory_block([]) == ""
