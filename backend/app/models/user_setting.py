"""user_settings 表：每个用户一行设置。

P3 简化版只存长期记忆开关与提炼节流状态。**没有行等价于默认开启**：
GET 设置不写库，只有用户切换开关或首次提炼时才懒创建。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BIGINT_UNSIGNED, DATETIME_MS, Base, TimestampMixin


class UserSetting(Base, TimestampMixin):
    __tablename__ = "user_settings"

    user_id: Mapped[int] = mapped_column(
        BIGINT_UNSIGNED,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # 默认开启；用户显式关闭后写入 False。
    memory_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    # 提炼游标：最后一条被处理过的用户消息 id。
    memory_last_extracted_message_id: Mapped[int | None] = mapped_column(
        BIGINT_UNSIGNED, nullable=True
    )
    # 提炼节流时间；失败也会更新，避免反复重试。
    memory_last_extracted_at: Mapped[datetime | None] = mapped_column(
        DATETIME_MS, nullable=True
    )
    # 预留实验性偏好，不承载记忆核心状态。
    settings_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<UserSetting user_id={self.user_id} memory_enabled={self.memory_enabled}>"
