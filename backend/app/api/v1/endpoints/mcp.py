"""MCP 只读状态。

不提供启停/编辑/执行端点：server 配置在 operator 文件里，工具调用由 Agent
循环完成，避免 HTTP 暴露任意外部工具执行入口。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.mcp.manager import MCPManager, get_mcp_manager
from app.schemas.mcp import MCPStatusOut

router = APIRouter(prefix="/mcp", tags=["mcp"])


@router.get("/servers", response_model=MCPStatusOut)
async def list_mcp_servers(
    manager: MCPManager = Depends(get_mcp_manager),
) -> MCPStatusOut:
    return MCPStatusOut.model_validate(manager.status())
