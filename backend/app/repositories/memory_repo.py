"""user_memories 与提炼窗口的数据库访问。

所有记忆查询都强制带 user_id。本轮没有单条 CRUD 接口，只有清空全部。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.message import Message
from app.models.user_memory import UserMemory


class MemoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_active(self, user_id: int, *, limit: int) -> list[UserMemory]:
        result = await self.session.execute(
            select(UserMemory)
            .where(UserMemory.user_id == user_id, UserMemory.is_active.is_(True))
            .order_by(
                UserMemory.importance.desc(),
                UserMemory.updated_at.desc(),
                UserMemory.id.desc(),
            )
            .limit(limit)
        )
        return list(result.scalars().all())

    async def list_recent(self, user_id: int, *, limit: int) -> list[UserMemory]:
        """活跃 + 停用都取，用于提炼去重，避免重新加回用户已停用的记忆。"""
        result = await self.session.execute(
            select(UserMemory)
            .where(UserMemory.user_id == user_id)
            .order_by(UserMemory.updated_at.desc(), UserMemory.id.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def count(self, user_id: int, *, active_only: bool = False) -> int:
        conditions = [UserMemory.user_id == user_id]
        if active_only:
            conditions.append(UserMemory.is_active.is_(True))
        total = await self.session.scalar(
            select(func.count()).select_from(UserMemory).where(*conditions)
        )
        return int(total or 0)

    async def get_by_hash(self, user_id: int, content_hash: str) -> UserMemory | None:
        result = await self.session.execute(
            select(UserMemory).where(
                UserMemory.user_id == user_id,
                UserMemory.content_hash == content_hash,
            )
        )
        return result.scalar_one_or_none()

    async def list_hashes(self, user_id: int, hashes: Sequence[str]) -> set[str]:
        if not hashes:
            return set()
        result = await self.session.execute(
            select(UserMemory.content_hash).where(
                UserMemory.user_id == user_id,
                UserMemory.content_hash.in_(list(hashes)),
            )
        )
        return set(result.scalars().all())

    async def create(
        self,
        user_id: int,
        *,
        content: str,
        content_hash: str,
        category: str,
        importance: Decimal,
        source_conversation_id: int | None = None,
        is_active: bool = True,
    ) -> UserMemory:
        memory = UserMemory(
            user_id=user_id,
            content=content,
            content_hash=content_hash,
            category=category,
            importance=importance,
            source_conversation_id=source_conversation_id,
            is_active=is_active,
        )
        self.session.add(memory)
        await self.session.flush()
        return memory

    async def bulk_create(self, rows: Sequence[dict[str, Any]]) -> int:
        if not rows:
            return 0
        self.session.add_all([UserMemory(**row) for row in rows])
        await self.session.flush()
        return len(rows)

    async def delete_all(self, user_id: int) -> int:
        result = await self.session.execute(
            delete(UserMemory).where(UserMemory.user_id == user_id)
        )
        return int(result.rowcount or 0)

    async def mark_used(self, ids: Sequence[int], *, now: datetime) -> None:
        """只更新 last_used_at，不改变 updated_at（避免注入看起来像编辑）。"""
        if not ids:
            return
        await self.session.execute(
            update(UserMemory)
            .where(UserMemory.id.in_(list(ids)))
            .values(last_used_at=now, updated_at=UserMemory.updated_at)
        )

    async def count_user_messages_after(
        self,
        conversation_id: int,
        *,
        after_message_id: int | None,
    ) -> int:
        conditions = [
            Message.conversation_id == conversation_id,
            Message.role == "user",
        ]
        if after_message_id is not None:
            conditions.append(Message.id > after_message_id)
        total = await self.session.scalar(
            select(func.count()).select_from(Message).where(*conditions)
        )
        return int(total or 0)

    async def list_extraction_window(
        self,
        conversation_id: int,
        *,
        after_message_id: int | None,
        limit: int,
    ) -> list[Message]:
        statement = select(Message).where(Message.conversation_id == conversation_id)
        if after_message_id is not None:
            statement = statement.where(Message.id > after_message_id)
        # 取最近的 limit 条，再翻成升序，便于按对话顺序拼提示词。
        statement = statement.order_by(Message.id.desc()).limit(limit)
        result = await self.session.execute(statement)
        return list(reversed(result.scalars().all()))
