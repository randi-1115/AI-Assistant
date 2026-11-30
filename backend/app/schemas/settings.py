"""用户设置契约。

P3 简化版只有长期记忆开关；是否开启与会话/记忆条数一起返回，方便设置页展示。
"""

from __future__ import annotations

from pydantic import BaseModel


class SettingsRead(BaseModel):
    memory_enabled: bool
    memory_total: int
    memory_active: int


class SettingsUpdate(BaseModel):
    # 只有显式传 memory_enabled 才修改；空 body 原样返回当前设置。
    memory_enabled: bool | None = None
