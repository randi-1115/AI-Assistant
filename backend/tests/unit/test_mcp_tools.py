"""MCP 适配器：工具定义、参数、内容、元工具与注册表接入。"""

from __future__ import annotations

from pathlib import Path

from app.core.config import Settings
from app.mcp.manager import MCPManager
from app.tools.base import ToolContext
from app.tools.mcp import MCPTool, MCPToolArgs, build_mcp_tools
from app.tools.registry import build_default_registry
from tests.fixtures.mcp.helpers import make_mcp_settings, write_mcp_config


def test_mcp_tool_definition_uses_server_schema(
    mcp_manager: MCPManager, mcp_settings: Settings
) -> None:
    tools = {tool.name: tool for tool in build_mcp_tools(mcp_settings, mcp_manager)}
    tool = tools["mcp__demo__echo"]
    assert isinstance(tool, MCPTool)
    assert tool.server == "demo"
    assert tool.original_name == "echo"
    definition = tool.definition()
    assert definition["function"]["name"] == "mcp__demo__echo"
    assert "[MCP:demo]" in definition["function"]["description"]
    assert definition["function"]["parameters"]["type"] == "object"
    assert "text" in definition["function"]["parameters"]["properties"]
    assert definition["function"]["parameters"] != MCPToolArgs.model_json_schema()


def test_mcp_args_allow_arbitrary_object_fields() -> None:
    args = MCPToolArgs.model_validate({"text": "hi", "nested": {"n": 1}})
    assert args.model_dump() == {"text": "hi", "nested": {"n": 1}}


async def test_registry_exposes_and_executes_mcp_tools(
    mcp_manager: MCPManager, mcp_settings: Settings
) -> None:
    registry = build_default_registry(mcp_settings, mcp_manager=mcp_manager)
    context = ToolContext(user_id=1)
    names = [definition["function"]["name"] for definition in registry.definitions(context)]

    assert "mcp__demo__echo" in names
    assert "mcp_list_resources" in names
    assert "mcp_read_resource" in names
    assert "mcp_list_prompts" in names
    assert "mcp_get_prompt" in names
    # 本地 tools_enabled 为空，但 MCP 工具仍应被允许。
    assert "calculator" not in names

    result = await registry.execute("mcp__demo__echo", {"text": "hi"}, context)
    assert result.status == "success"
    assert result.content == "hi"
    assert result.data["provider"] == "mcp:demo"

    result = await registry.execute("mcp_list_resources", {}, context)
    assert result.status == "success"
    assert "demo://readme" in result.content

    result = await registry.execute(
        "mcp_read_resource", {"server": "demo", "uri": "demo://readme"}, context
    )
    assert result.status == "success"
    assert "fake readme content" in result.content
    assert "不可信数据" in result.content

    result = await registry.execute(
        "mcp_get_prompt",
        {"server": "demo", "name": "explain", "arguments": {"topic": "MCP"}},
        context,
    )
    assert result.status == "success"
    assert "explain MCP" in result.content

    result = await registry.execute("mcp__demo__fail", {}, context)
    assert result.status == "failed"
    assert result.error_code == "mcp_tool_error"


async def test_resource_and_prompt_allowlists_are_enforced(tmp_path: Path) -> None:
    config_path = write_mcp_config(
        tmp_path / "mcp.json",
        allowed_resources=["demo://readme"],
        allowed_prompts=["explain"],
    )
    settings = make_mcp_settings(config_path)
    manager = MCPManager(settings)
    await manager.start()
    try:
        registry = build_default_registry(settings, mcp_manager=manager)
        context = ToolContext(user_id=1)

        result = await registry.execute(
            "mcp_read_resource", {"server": "demo", "uri": "demo://notes"}, context
        )
        assert result.status == "failed"
        assert result.error_code == "mcp_resource_not_allowed"

        result = await registry.execute(
            "mcp_get_prompt", {"server": "demo", "name": "unknown"}, context
        )
        assert result.status == "failed"
        assert result.error_code == "mcp_prompt_not_allowed"
    finally:
        await manager.stop()
