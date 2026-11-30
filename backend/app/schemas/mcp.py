"""MCP 只读状态契约。

只暴露 server 名称/状态/数量/原始工具名和截断后的错误；不返回 command、
args、env 等可能包含本地路径或密钥的配置。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class MCPServerStatusOut(BaseModel):
    name: str
    state: Literal["disabled", "starting", "ready", "failed", "stopped"]
    description: str | None = None
    tool_count: int = Field(ge=0)
    resource_count: int = Field(ge=0)
    prompt_count: int = Field(ge=0)
    tools: list[str] = Field(default_factory=list)
    error: str | None = None


class MCPStatusOut(BaseModel):
    enabled: bool
    config_error: str | None = None
    servers: list[MCPServerStatusOut] = Field(default_factory=list)
