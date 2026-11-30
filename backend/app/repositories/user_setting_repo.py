"""user_settings 表的读写。

没有行等价于默认开启：读路径用 get() 就可以，写路径/提炼前才 get_or_create()。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user_setting import UserSetting


class UserSettingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, user_id: int) -> UserSetting | None:
        return await self.session.get(UserSetting, user_id)

    async def get_or_create(self, user_id: int) -> UserSetting:
        setting = await self.get(user_id)
        if setting is None:
            # memory_enabled 默认 True，与“没有行=默认开启”保持一致。
            setting = UserSetting(user_id=user_id, memory_enabled=True)
            self.session.add(setting)
            await self.session.flush()
        return setting

    async def update(self, user_id: int, changes: Mapping[str, Any]) -> UserSetting:
        setting = await self.get_or_create(user_id)
        for key, value in changes.items():
            setattr(setting, key, value)
        await self.session.flush()
        return setting

    async def claim_extraction(
        self,
        user_id: int,
        *,
        min_interval_seconds: int,
        now: datetime,
    ) -> bool:
        """原子抢占本轮提炼权。

        只有 memory_enabled 为真、且距上次提炼超过最小间隔时才成功。
        调用方必须先 get_or_create()，否则 UPDATE 没有行可改。
        """
        cutoff = now - timedelta(seconds=max(0, min_interval_seconds))
        result = await self.session.execute(
            update(UserSetting)
            .where(
                UserSetting.user_id == user_id,
                UserSetting.memory_enabled.is_(True),
                or_(
                    UserSetting.memory_last_extracted_at.is_(None),
                    UserSetting.memory_last_extracted_at <= cutoff,
                ),
            )
            .values(memory_last_extracted_at=now)
        )
        return bool(result.rowcount)
