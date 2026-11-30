"""MCP 层的可预期错误。

工具适配器会把这些异常转换成 `ToolError`/`ToolUnavailable`，让注册表统一
映射成 SSE `tool_status` 与 `tool_runs` 终态。消息必须是模型安全的短文本。
"""

from __future__ import annotations


class MCPError(Exception):
    code: str = "mcp_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        self.message = message
        if code is not None:
            self.code = code
        super().__init__(message)


class MCPUnavailable(MCPError):
    code = "mcp_server_unavailable"


class MCPCallFailed(MCPError):
    code = "mcp_tool_error"


class MCPProtocolError(MCPError):
    code = "mcp_protocol_error"


class MCPNotAllowed(MCPError):
    code = "mcp_not_allowed"
