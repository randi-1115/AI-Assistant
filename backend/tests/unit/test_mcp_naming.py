"""MCP 工具名规范化与冲突处理。"""

from __future__ import annotations

from app.mcp.naming import (
    MAX_TOOL_NAME_CHARS,
    MCP_GET_PROMPT,
    MCP_LIST_PROMPTS,
    MCP_LIST_RESOURCES,
    MCP_READ_RESOURCE,
    build_tool_name,
    sanitize_component,
)


def test_sanitize_component_handles_invalid_and_leading_digits() -> None:
    assert sanitize_component("My Server-1", fallback_prefix="server") == "my_server_1"
    assert sanitize_component("9lives", fallback_prefix="tool").startswith("tool_9lives")
    assert sanitize_component("中文", fallback_prefix="tool").startswith("tool_")
    assert "__" not in sanitize_component("a__b___c", fallback_prefix="tool")


def test_build_tool_name_is_namespaced_and_unique() -> None:
    used: set[str] = set()
    first = build_tool_name("demo", "echo", used)
    second = build_tool_name("demo", "echo", used)
    assert first == "mcp__demo__echo"
    assert second != first
    assert second in used


def test_build_tool_name_respects_length_limit() -> None:
    used: set[str] = set()
    name = build_tool_name("s" * 100, "t" * 100, used)
    assert len(name) <= MAX_TOOL_NAME_CHARS
    assert name.startswith("mcp__")
    assert name in used


def test_meta_tool_names_are_stable() -> None:
    assert MCP_LIST_RESOURCES == "mcp_list_resources"
    assert MCP_READ_RESOURCE == "mcp_read_resource"
    assert MCP_LIST_PROMPTS == "mcp_list_prompts"
    assert MCP_GET_PROMPT == "mcp_get_prompt"
