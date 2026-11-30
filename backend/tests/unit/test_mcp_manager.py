"""MCPManager：握手、发现、调用、allowlist、超时与失败隔离。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.mcp.manager import MCPManager
from tests.fixtures.mcp.helpers import make_mcp_settings, write_mcp_config


async def test_manager_discovers_calls_and_reads(mcp_manager: MCPManager) -> None:
    assert mcp_manager.has_tools
    assert mcp_manager.has_resource_meta
    assert mcp_manager.has_prompt_meta
    assert {tool.original_name for tool in mcp_manager.tools()} == {
        "echo",
        "add",
        "fail",
        "slow",
    }

    status = mcp_manager.status()
    assert status["enabled"] is True
    assert status["servers"][0]["state"] == "ready"
    assert status["servers"][0]["tool_count"] == 4
    assert status["servers"][0]["resource_count"] == 2
    assert status["servers"][0]["prompt_count"] == 1

    result = await mcp_manager.call_tool("demo", "echo", {"text": "hi"})
    assert result.content[0].text == "hi"

    resources = await mcp_manager.list_resources("demo")
    assert {resource.uri for resource in resources} == {
        "demo://readme",
        "demo://notes",
    }

    content = await mcp_manager.read_resource("demo", "demo://readme")
    assert content.contents[0].text == "fake readme content"

    prompts = await mcp_manager.list_prompts("demo")
    assert [prompt.name for prompt in prompts] == ["explain"]

    prompt = await mcp_manager.get_prompt("demo", "explain", {"topic": "MCP"})
    assert "explain MCP" in prompt.messages[0].content.text


async def test_tool_error_is_returned_as_is_error(mcp_manager: MCPManager) -> None:
    result = await mcp_manager.call_tool("demo", "fail", {})
    assert result.isError is True
    assert "fake tool failure" in result.content[0].text


async def test_allowlists_filter_tools_resources_and_prompts(tmp_path: Path) -> None:
    config_path = write_mcp_config(
        tmp_path / "mcp.json",
        allowed_tools=["echo"],
        allowed_resources=["demo://readme"],
        # 空列表语义是“全部允许”；这里用一个不存在的名字来验证过滤。
        allowed_prompts=["__none__"],
    )
    manager = MCPManager(make_mcp_settings(config_path))
    await manager.start()
    try:
        assert {tool.original_name for tool in manager.tools()} == {"echo"}
        resources = await manager.list_resources("demo")
        assert [resource.uri for resource in resources] == ["demo://readme"]
        prompts = await manager.list_prompts("demo")
        assert prompts == []
    finally:
        await manager.stop()


async def test_call_timeout_raises_timeout(tmp_path: Path) -> None:
    config_path = write_mcp_config(tmp_path / "mcp.json")
    settings = make_mcp_settings(config_path, mcp_call_timeout_seconds=0.2)
    manager = MCPManager(settings)
    await manager.start()
    try:
        with pytest.raises(TimeoutError):
            await manager.call_tool("demo", "slow", {"seconds": 5})
    finally:
        await manager.stop()


async def test_bad_command_marks_server_failed_without_raising(tmp_path: Path) -> None:
    config_path = tmp_path / "mcp.json"
    config_path.write_text(
        '{"mcpServers":{"bad":{"command":"definitely-not-a-real-command-xyz"}}}',
        encoding="utf-8",
    )
    manager = MCPManager(make_mcp_settings(config_path))
    await manager.start()
    try:
        status = manager.status()
        assert status["servers"][0]["state"] == "failed"
        assert status["servers"][0]["error"]
        assert manager.has_tools is False
    finally:
        await manager.stop()


async def test_missing_config_is_reported_without_raising(tmp_path: Path) -> None:
    manager = MCPManager(make_mcp_settings(tmp_path / "missing.json"))
    await manager.start()
    try:
        status = manager.status()
        assert status["enabled"] is True
        assert status["config_error"]
        assert status["servers"] == []
        assert manager.has_tools is False
    finally:
        await manager.stop()


async def test_disabled_manager_does_not_start_workers(mcp_config_path: Path) -> None:
    manager = MCPManager(make_mcp_settings(mcp_config_path, mcp_enabled=False))
    await manager.start()
    try:
        status = manager.status()
        assert status["enabled"] is False
        assert status["servers"][0]["state"] == "disabled"
        assert manager.has_tools is False
    finally:
        await manager.stop()
