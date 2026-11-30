"""v1 路由汇总。

挂载 system / conversations / chat / files / tools / settings / memories。
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import (
    chat,
    conversations,
    files,
    mcp,
    memories,
    settings,
    system,
    tools,
)

api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(conversations.router)
api_router.include_router(chat.router)
api_router.include_router(files.router)
api_router.include_router(tools.router)
api_router.include_router(settings.router)
api_router.include_router(memories.router)
api_router.include_router(mcp.router)
