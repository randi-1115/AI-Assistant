"""用户设置接口。

P3 简化版只有长期记忆开关；默认开启，GET 不写库。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user_id
from app.db.session import get_db
from app.schemas.settings import SettingsRead, SettingsUpdate
from app.services.settings_service import SettingsService

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=SettingsRead)
async def read_settings(
    db: AsyncSession = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> SettingsRead:
    return await SettingsService(db).get_user_settings(user_id)


@router.patch("", response_model=SettingsRead)
async def update_settings(
    payload: SettingsUpdate,
    db: AsyncSession = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
) -> SettingsRead:
    return await SettingsService(db).update_settings(user_id, payload)
