"""user_memories 表：长期记忆的稳定事实。

一条记忆只放一个可复用的偏好/目标/事实，不保存整段对话。精确去重由
(user_id, content_hash) 唯一索引兜底；近似去重在服务层做。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Index, Numeric, String, UniqueConstraint, text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BIGINT_UNSIGNED, DATETIME_MS, Base, TimestampMixin

MEMORY_CATEGORIES = ("preference", "goal", "project", "fact", "other")
MEMORY_CATEGORY_DEFAULT = "other"


class UserMemory(Base, TimestampMixin):
    __tablename__ = "user_memories"
    __table_args__ = (
        Index(
            "ix_user_memories_user_active_updated",
            "user_id",
            "is_active",
            "updated_at",
        ),
        UniqueConstraint(
            "user_id",
            "content_hash",
            name="uq_user_memories_user_content_hash",
        ),
    )

    id: Mapped[int] = mapped_column(BIGINT_UNSIGNED, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BIGINT_UNSIGNED, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    content: Mapped[str] = mapped_column(String(500), nullable=False)
    # 规范化内容的 SHA-256，用于并发下的精确去重。
    content_hash: Mapped[str] = mapped_column(mysql.CHAR(64), nullable=False)
    category: Mapped[str] = mapped_column(
        String(50), nullable=False, default=MEMORY_CATEGORY_DEFAULT,
        server_default=MEMORY_CATEGORY_DEFAULT,
    )
    importance: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.50"),
        server_default=text("0.50"),
    )
    # 删会话不删长期记忆；来源置空即可。
    source_conversation_id: Mapped[int | None] = mapped_column(
        BIGINT_UNSIGNED,
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DATETIME_MS, nullable=True)

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<UserMemory id={self.id} user_id={self.user_id} category={self.category!r}>"
