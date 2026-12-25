"""系统能力查询。

前端用它决定哪些入口该置灰。原则是**诚实**：没实现的功能就返回 false，
不能报告一个「看起来能用」的能力。`memory` 表示功能已实现；用户是否开启
由 `/api/v1/settings` 的 `memory_enabled` 决定。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.ai.providers.base import Capability, LLMProvider
from app.ai.providers.registry import llm_provider_dep
from app.core.config import get_settings
from app.search import search_available

router = APIRouter(tags=["system"])


@router.get("/capabilities")
async def capabilities(provider: LLMProvider = Depends(llm_provider_dep)) -> dict[str, bool]:
    settings = get_settings()
    return {
        # 由当前 provider 推导：mock 和 deepseek 的支持情况会真实反映出来。
        "text_chat": provider.supports(Capability.TEXT_CHAT),
        "streaming": provider.supports(Capability.STREAMING),
        "vision": provider.supports(Capability.VISION),
        "tool_calling": provider.supports(Capability.TOOL_CALLING),
        # 工具是否可用由 TOOLS_ENABLED 决定；前端不再暴露工具模式开关。
        # 文件问答已实现；联网搜索取决于是否配置了真实 key。
        "web_search": search_available(settings),
        "document_qa": True,
        # 图片生成取决于 IMAGE_PROVIDER/IMAGE_MODEL/IMAGE_API_KEY 是否配齐。
        "image_generation": settings.image_generation_enabled,
        "memory": True,
        # MCP 功能已实现；是否启用/有哪些 server 由 GET /mcp/servers 反映。
        "mcp": True,
    }
