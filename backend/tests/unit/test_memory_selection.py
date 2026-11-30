"""记忆选择纯函数：相关性、重要度保底、预算、去重。"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.services.memory_selection import (
    MemoryCandidate,
    memory_similarity,
    normalize_memory_text,
    select_memories,
)

NOW = datetime(2026, 11, 28, 12, 0, 0)


def candidate(
    memory_id: int,
    content: str,
    *,
    importance: float = 0.5,
    days_ago: int = 0,
    category: str = "preference",
) -> MemoryCandidate:
    return MemoryCandidate(
        id=memory_id,
        content=content,
        category=category,
        importance=importance,
        updated_at=NOW - timedelta(days=days_ago),
    )


def test_normalize_is_stable_for_case_width_and_whitespace() -> None:
    assert normalize_memory_text("  Ｐｙｔｈｏｎ   开发者。 ") == "python 开发者"


def test_similarity_detects_exact_and_containment() -> None:
    assert memory_similarity("用户偏好中文回答。", "用户偏好中文回答") == 1.0
    # 长度比 >= 0.8 的包含关系视为近似重复；明显更长的补充内容不会被误删。
    assert memory_similarity("用户偏好中文回答", "用户偏好中文回答啊") == 1.0
    assert memory_similarity("用户偏好中文回答", "用户偏好中文回答，并且喜欢简洁") < 1.0
    assert memory_similarity("likes python", "weather forecast") < 0.2


def test_high_importance_is_always_included_without_query_overlap() -> None:
    memories = [
        candidate(1, "用户偏好中文回答", importance=0.95),
        candidate(2, "用户的目标是转行后端", importance=0.90),
        candidate(3, "用户在做一个 AI 助手项目", importance=0.85),
        candidate(4, "用户喜欢猫", importance=0.30),
    ]
    selected = select_memories(
        memories,
        "weather forecast",
        max_items=5,
        always_items=3,
        importance_threshold=0.7,
        max_chars=1000,
        now=NOW,
    )
    assert [item.id for item in selected] == [1, 2, 3]


def test_relevant_memories_fill_remaining_slots_without_duplicates() -> None:
    memories = [
        candidate(1, "用户偏好中文回答", importance=0.9),
        candidate(2, "用户主要使用 Python", importance=0.5),
        candidate(3, "用户也在使用 Docker", importance=0.6),
        candidate(4, "用户喜欢猫", importance=0.2),
    ]
    selected = select_memories(
        memories,
        "Python Docker 项目",
        max_items=3,
        always_items=1,
        importance_threshold=0.7,
        max_chars=1000,
        now=NOW,
    )
    ids = [item.id for item in selected]
    assert ids[0] == 1
    assert 2 in ids and 3 in ids
    assert len(ids) == len(set(ids)) == 3


def test_char_budget_keeps_at_least_one_and_skips_overflow() -> None:
    memories = [
        candidate(1, "a" * 50, importance=0.9),
        candidate(2, "b" * 50, importance=0.8),
        candidate(3, "c" * 50, importance=0.7),
    ]
    selected = select_memories(
        memories,
        "",
        max_items=3,
        always_items=3,
        importance_threshold=0.5,
        max_chars=120,
        now=NOW,
    )
    assert [item.id for item in selected] == [1, 2]
    assert len(selected[0].content) + len(selected[1].content) <= 120


def test_empty_query_returns_only_important_memories() -> None:
    memories = [
        candidate(1, "用户偏好中文回答", importance=0.9),
        candidate(2, "用户主要使用 Python", importance=0.5),
    ]
    selected = select_memories(
        memories,
        "",
        max_items=5,
        always_items=3,
        importance_threshold=0.7,
        max_chars=1000,
        now=NOW,
    )
    assert [item.id for item in selected] == [1]


def test_disabled_or_empty_inputs_return_empty() -> None:
    assert select_memories(
        [],
        "python",
        max_items=5,
        always_items=3,
        importance_threshold=0.7,
        max_chars=1000,
        now=NOW,
    ) == []
