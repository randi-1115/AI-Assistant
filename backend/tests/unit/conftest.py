"""MCP 单元测试夹具：用本机 Python 启动离线 fake server。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app.core.config import Settings
from app.mcp.manager import MCPManager
from tests.fixtures.mcp.helpers import make_mcp_settings, write_mcp_config


@pytest.fixture
def mcp_config_path(tmp_path: Path) -> Path:
    return write_mcp_config(tmp_path / "mcp_servers.json")


@pytest.fixture
def mcp_settings(mcp_config_path: Path) -> Settings:
    return make_mcp_settings(mcp_config_path)


@pytest.fixture
async def mcp_manager(mcp_settings: Settings) -> AsyncIterator[MCPManager]:
    manager = MCPManager(mcp_settings)
    await manager.start()
    try:
        yield manager
    finally:
        await manager.stop()
