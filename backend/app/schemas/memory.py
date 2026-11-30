"""记忆相关契约。

本轮不提供记忆列表/单条 CRUD，只保留“清空全部”的回执结构。
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class MemoryClearResult(BaseModel):
    deleted: int = Field(ge=0)
