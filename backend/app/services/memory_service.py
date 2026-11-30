"""长期记忆：上下文注入、清空全部、后台提炼。

简化版没有逐条 CRUD；用户只能关闭记忆或清空全部。提炼失败必须静默降级，
绝不能影响聊天主流程。
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.providers.base import ChatOptions, LLMProvider
from app.ai.prompts.memory_extraction import build_memory_extraction_messages
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.user_memory import UserMemory
from app.repositories.memory_repo import MemoryRepository
from app.repositories.message_repo import STATUS_COMPLETE, MessageRepository
from app.repositories.user_setting_repo import UserSettingRepository
from app.services.memory_selection import (
    ExtractedMemory,
    MemoryCandidate,
    build_memory_block,
    content_hash,
    is_extraction_due,
    memory_similarity,
    parse_extraction_response,
    select_memories,
)
from app.services.settings_service import is_memory_enabled

logger = logging.getLogger(__name__)


def _now_ms() -> datetime:
    """DATETIME(3) 只存毫秒，先截断以便 claim 后能精确比较。"""
    now = datetime.now()
    return now.replace(microsecond=(now.microsecond // 1000) * 1000)


@dataclass(frozen=True, slots=True)
class MemoryPromptResult:
    block: str
    ids: list[int]
    enabled: bool


async def load_memory_context(
    session: AsyncSession,
    *,
    user_id: int,
    query: str,
    now: datetime | None = None,
) -> MemoryPromptResult:
    """读取当前用户记忆并选择本轮要注入的条目；标记 last_used_at 但不 commit。"""
    settings = get_settings()
    setting = await UserSettingRepository(session).get(user_id)
    if not is_memory_enabled(setting):
        return MemoryPromptResult(block="", ids=[], enabled=False)

    repository = MemoryRepository(session)
    memories = await repository.list_active(
        user_id, limit=settings.memory_query_max_candidates
    )
    candidates = [
        MemoryCandidate(
            id=memory.id,
            content=memory.content,
            category=memory.category,
            importance=float(memory.importance),
            updated_at=memory.updated_at,
        )
        for memory in memories
    ]
    moment = now or datetime.now()
    selected = select_memories(
        candidates,
        query,
        max_items=settings.memory_injection_max_items,
        always_items=settings.memory_injection_always_items,
        importance_threshold=settings.memory_injection_importance_threshold,
        max_chars=settings.memory_injection_max_chars,
        now=moment,
    )
    ids = [memory.id for memory in selected]
    if ids:
        await repository.mark_used(ids, now=moment)
    return MemoryPromptResult(
        block=build_memory_block(selected),
        ids=ids,
        enabled=True,
    )


class MemoryService:
    """请求作用域的简单管理操作。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.memories = MemoryRepository(session)

    async def clear_all(self, user_id: int) -> int:
        # 更新提炼时间戳：既给清空后的 60 秒节流，也让正在飞行中的提炼
        # 在写回前发现时间戳已变而放弃，避免“清空后又冒出来”。
        now = _now_ms()
        setting = await UserSettingRepository(self.session).get_or_create(user_id)
        setting.memory_last_extracted_at = now
        deleted = await self.memories.delete_all(user_id)
        await self.session.commit()
        return deleted


class MemoryExtractionService:
    """后台提炼：节流、去重、数量上限；任何失败都只记日志。"""

    def __init__(
        self,
        provider: LLMProvider,
        *,
        session_factory: async_sessionmaker[AsyncSession] = SessionLocal,
    ) -> None:
        self.provider = provider
        self.session_factory = session_factory

    async def extract_after_turn(self, *, conversation_id: int, user_id: int) -> int:
        try:
            return await self._extract(conversation_id=conversation_id, user_id=user_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "长期记忆提炼失败 conversation_id=%s user_id=%s",
                conversation_id,
                user_id,
            )
            return 0

    async def _extract(self, *, conversation_id: int, user_id: int) -> int:
        settings = get_settings()
        if not settings.memory_extraction_enabled:
            return 0

        now = _now_ms()
        cursor: int | None
        latest_user_id: int | None

        # --- 读取窗口并抢占节流权；随后关闭 session，不在模型调用期间持有事务 ---
        async with self.session_factory() as session:
            setting = await UserSettingRepository(session).get_or_create(user_id)
            if not setting.memory_enabled:
                return 0

            messages = MessageRepository(session)
            last_assistant = await messages.last_assistant(conversation_id)
            if last_assistant is None or last_assistant.status != STATUS_COMPLETE:
                return 0

            latest_user = await messages.last_user(conversation_id)
            if latest_user is None:
                return 0

            memory_repo = MemoryRepository(session)
            cursor = setting.memory_last_extracted_message_id
            new_user_messages = await memory_repo.count_user_messages_after(
                conversation_id, after_message_id=cursor
            )
            if not is_extraction_due(
                enabled=True,
                now=now,
                last_extracted_at=setting.memory_last_extracted_at,
                new_user_messages=new_user_messages,
                min_messages=settings.memory_extraction_min_user_messages,
                min_interval=settings.memory_extraction_min_interval_seconds,
            ):
                return 0

            claimed = await UserSettingRepository(session).claim_extraction(
                user_id,
                min_interval_seconds=settings.memory_extraction_min_interval_seconds,
                now=now,
            )
            await session.commit()
            if not claimed:
                return 0

            latest_user_id = latest_user.id
            window = await memory_repo.list_extraction_window(
                conversation_id,
                after_message_id=cursor,
                limit=settings.memory_extraction_max_messages,
            )
            history = self._snapshot_history(
                window, max_chars=settings.memory_extraction_max_chars
            )
            existing = await memory_repo.list_recent(
                user_id, limit=settings.memory_extraction_existing_limit
            )
            existing_contents, existing_hashes = self._snapshot_existing(
                existing, max_chars=settings.memory_extraction_existing_max_chars
            )

        if not history:
            return 0

        prompt = build_memory_extraction_messages(
            history=history,
            existing_memories=existing_contents,
            max_items=settings.memory_extraction_max_items,
        )
        result = await self.provider.chat(
            prompt,
            ChatOptions(
                temperature=0.2,
                max_output_tokens=settings.memory_extraction_max_output_tokens,
                timeout_seconds=settings.memory_extraction_timeout_seconds,
            ),
        )
        parsed = parse_extraction_response(
            result.text or "",
            max_items=settings.memory_extraction_max_items,
            max_content_chars=settings.memory_max_content_chars,
        )
        if parsed is None:
            logger.warning(
                "记忆提炼返回了无法解析的 JSON conversation_id=%s", conversation_id
            )
            return 0

        rows = self._dedupe_rows(
            parsed,
            user_id=user_id,
            conversation_id=conversation_id,
            existing_contents=existing_contents,
            existing_hashes=existing_hashes,
        )

        # --- 写入并推进游标；合法空结果也推进，非法 JSON/异常则不推进 ---
        async with self.session_factory() as session:
            setting = await UserSettingRepository(session).get_or_create(user_id)
            if not setting.memory_enabled:
                return 0
            # 清空全部或另一轮提炼会改写这个时间戳；不是本次 claim 的值就放弃。
            if setting.memory_last_extracted_at != now:
                logger.info(
                    "记忆提炼在写回前失效（可能已清空或被抢先） conversation_id=%s",
                    conversation_id,
                )
                return 0

            repository = MemoryRepository(session)
            active = await repository.count(user_id, active_only=True)
            remaining = max(0, settings.memory_max_active - active)
            rows = rows[:remaining]

            try:
                if rows:
                    await repository.bulk_create(rows)
                setting.memory_last_extracted_message_id = latest_user_id
                await session.commit()
            except IntegrityError:
                await session.rollback()
                logger.warning(
                    "记忆写入撞唯一索引，跳过本轮 conversation_id=%s", conversation_id
                )
                await self._advance_cursor(user_id, latest_user_id)
                return 0
        return len(rows)

    @staticmethod
    def _snapshot_history(
        messages: list, *, max_chars: int
    ) -> list[tuple[str, str]]:
        """从最近的消息向前取，保证内容最相关的尾部不被挤掉。"""
        items: list[tuple[str, str]] = []
        used = 0
        for message in reversed(messages):
            if message.role not in ("user", "assistant"):
                continue
            content = (message.content or "").strip()
            if not content:
                continue
            remaining = max_chars - used
            if remaining <= 0:
                break
            text = content[:remaining]
            items.append((message.role, text))
            used += len(text)
        items.reverse()
        return items

    @staticmethod
    def _snapshot_existing(
        memories: list[UserMemory], *, max_chars: int
    ) -> tuple[list[str], set[str]]:
        contents: list[str] = []
        used = 0
        for memory in memories:
            content = (memory.content or "").strip()
            if not content:
                continue
            remaining = max_chars - used
            if remaining <= 0:
                break
            text = content[:remaining]
            contents.append(text)
            used += len(text)
        return contents, {memory.content_hash for memory in memories}

    @staticmethod
    def _dedupe_rows(
        parsed: list[ExtractedMemory],
        *,
        user_id: int,
        conversation_id: int,
        existing_contents: list[str],
        existing_hashes: set[str],
    ) -> list[dict]:
        rows: list[dict] = []
        seen_hashes = set(existing_hashes)
        for item in parsed:
            digest = content_hash(item.content)
            if digest in seen_hashes:
                continue
            if any(
                memory_similarity(item.content, text) >= 0.8
                for text in existing_contents
            ):
                continue
            if any(
                memory_similarity(item.content, row["content"]) >= 0.8
                for row in rows
            ):
                continue
            seen_hashes.add(digest)
            rows.append(
                {
                    "user_id": user_id,
                    "content": item.content,
                    "content_hash": digest,
                    "category": item.category,
                    "importance": Decimal(str(item.importance)).quantize(
                        Decimal("0.01")
                    ),
                    "source_conversation_id": conversation_id,
                    "is_active": True,
                }
            )
        return rows

    async def _advance_cursor(self, user_id: int, latest_user_id: int) -> None:
        try:
            async with self.session_factory() as session:
                setting = await UserSettingRepository(session).get_or_create(user_id)
                setting.memory_last_extracted_message_id = latest_user_id
                await session.commit()
        except Exception:  # noqa: BLE001 - 清理失败也不能影响聊天
            logger.exception("推进记忆提炼游标失败 user_id=%s", user_id)
