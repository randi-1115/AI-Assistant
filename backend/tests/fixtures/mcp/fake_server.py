"""测试用离线 MCP server（FastMCP + stdio）。

测试用 `sys.executable` 启动，不联网、不依赖 Node；工具/资源/prompt 名称和
返回值都保持确定性。
"""

from __future__ import annotations

import asyncio

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("fake")


@mcp.tool()
def echo(text: str) -> str:
    """原样返回文本。"""
    return text


@mcp.tool()
def add(a: int, b: int) -> int:
    """两数相加。"""
    return a + b


@mcp.tool()
def fail() -> str:
    """故意失败。"""
    raise ValueError("fake tool failure")


@mcp.tool()
async def slow(seconds: float = 5.0) -> str:
    """等待指定秒数。"""
    await asyncio.sleep(seconds)
    return "done"


@mcp.resource("demo://readme")
def readme() -> str:
    """测试资源。"""
    return "fake readme content"


@mcp.resource("demo://notes")
def notes() -> str:
    """测试资源。"""
    return "fake notes content"


@mcp.prompt()
def explain(topic: str) -> str:
    """测试 prompt。"""
    return f"explain {topic}"


if __name__ == "__main__":
    mcp.run(transport="stdio")
