"""记忆接口。

本轮只提供“清空全部记忆”，没有列表/新增/编辑/单条删除。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user_id
from app.db.session import get_db
from app.schemas.memory import MemoryClearResult
from app.services.memory_service import MemoryService

router = APIRouter(prefix="/memories", tags=["memories"])


@router.delete("", response_model=MemoryClearResult)
async def clear_memories(
    db: AsyncSession = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> MemoryClearResult:
    deleted = await MemoryService(db).clear_all(user_id)
    return MemoryClearResult(deleted=deleted)
