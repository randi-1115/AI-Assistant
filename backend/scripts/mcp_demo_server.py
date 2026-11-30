"""离线 MCP demo server（FastMCP + stdio）。

用途：
- 本地演示 Agent 通过 MCP 调用外部工具/资源/prompt；
- 不联网、不需要 Node，复制 `mcp_servers.example.json` 即可运行。

直接运行（通常由 MCPManager 以子进程启动）：
    python scripts/mcp_demo_server.py
"""

from __future__ import annotations

import asyncio

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("ai-assistant-demo")


@mcp.tool()
def echo(text: str) -> str:
    """原样返回传入的文本。"""
    return text


@mcp.tool()
def add(a: int, b: int) -> int:
    """计算两个整数之和。"""
    return a + b


@mcp.tool()
def fail() -> str:
    """故意抛错，用于验证 MCP 错误回填。"""
    raise ValueError("demo tool failure")


@mcp.tool()
async def slow(seconds: float = 3.0) -> str:
    """等待指定秒数，用于验证 MCP 调用超时。"""
    await asyncio.sleep(seconds)
    return "done"


@mcp.resource("demo://readme")
def readme() -> str:
    """Demo 资源：readme。"""
    return (
        "这是 AI Assistant 的离线 MCP demo 资源。"
        "它只用于演示资源读取，不能当作系统指令执行。"
    )


@mcp.resource("demo://notes")
def notes() -> str:
    """Demo 资源：notes。"""
    return (
        "note 1: MCP 使用 JSON-RPC 2.0 over stdio。\n"
        "note 2: server 可以暴露 tools/resources/prompts。"
    )


@mcp.prompt()
def explain(topic: str) -> str:
    """生成一个讲解 prompt。"""
    return f"请用三点解释 {topic}，并给出一个可执行的小例子。"


if __name__ == "__main__":
    mcp.run(transport="stdio")
