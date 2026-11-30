"""MCP（Model Context Protocol）Stdio 客户端。

这个包只负责协议、进程生命周期与配置；把 MCP tool 适配成项目 `Tool` 的代码
在 `app/tools/mcp.py`，避免 MCP 层反向依赖工具注册表。

具体入口在 `app.mcp.manager`：`MCPManager` / `get_mcp_manager()`。
"""
