"""MCP 工具在聊天 Agent 循环、工具状态和只读 API 中的端到端行为。"""

from __future__ import annotations

from httpx import AsyncClient
from sqlalchemy import text

from app.db.session import SessionLocal
from app.mcp.manager import MCPManager
from tests.integration.conftest import create_conversation
from tests.integration.test_chat_stream_api import names, parse_sse, payload


async def tool_runs(message_id: int) -> list[dict]:
    async with SessionLocal() as session:
        result = await session.execute(
            text(
                "SELECT tool_name, status, error_code, duration_ms FROM tool_runs "
                "WHERE message_id = :mid ORDER BY id"
            ),
            {"mid": message_id},
        )
        return [dict(row._mapping) for row in result]


async def assistant_message(
    client: AsyncClient, conversation_id: int, message_id: int
) -> dict:
    messages = (
        await client.get(f"/api/v1/conversations/{conversation_id}/messages")
    ).json()
    return next(item for item in messages if item["id"] == message_id)


async def test_mcp_tool_call_streams_status_and_metadata(
    client: AsyncClient, mcp_override: MCPManager
) -> None:
    conversation = await create_conversation(client)
    response = await client.post(
        f"/api/v1/conversations/{conversation['id']}/messages/stream",
        json={"content": '__mock_tool__mcp__demo__echo {"text":"hi"}'},
    )
    assert response.status_code == 200, response.text
    events = parse_sse(response.text)
    start = payload(events, "message_start")

    order = names(events)
    assert order[0] == "message_start"
    assert order.index("tool_status") < order.index("token")
    assert order[-1] == "message_end"

    statuses = [data for name, data in events if name == "tool_status"]
    assert statuses[0]["status"] == "running"
    terminal = statuses[-1]
    assert terminal["tool"] == "mcp__demo__echo"
    assert terminal["status"] == "done"
    assert terminal["provider"] == "mcp:demo"
    assert "text" in terminal["arguments_summary"]

    assistant = await assistant_message(
        client, conversation["id"], start["assistant_message_id"]
    )
    assert assistant["metadata_json"]["agent"]["tool_calls"] == 1
    assert assistant["metadata_json"]["tool_statuses"][0]["tool"] == "mcp__demo__echo"

    rows = await tool_runs(start["assistant_message_id"])
    assert [(row["tool_name"], row["status"]) for row in rows] == [
        ("mcp__demo__echo", "success")
    ]


async def test_mcp_resource_and_prompt_meta_tools(
    client: AsyncClient, mcp_override: MCPManager
) -> None:
    conversation = await create_conversation(client)
    content = "\n".join(
        [
            "__mock_tool__mcp_list_resources {}",
            '__mock_tool__mcp_read_resource {"server":"demo","uri":"demo://readme"}',
            '__mock_tool__mcp_get_prompt {"server":"demo","name":"explain","arguments":{"topic":"MCP"}}',
        ]
    )
    response = await client.post(
        f"/api/v1/conversations/{conversation['id']}/messages/stream",
        json={"content": content},
    )
    assert response.status_code == 200, response.text
    events = parse_sse(response.text)
    start = payload(events, "message_start")

    done = [
        data
        for name, data in events
        if name == "tool_status" and data["status"] == "done"
    ]
    assert [item["tool"] for item in done] == [
        "mcp_list_resources",
        "mcp_read_resource",
        "mcp_get_prompt",
    ]

    rows = await tool_runs(start["assistant_message_id"])
    assert [row["tool_name"] for row in rows] == [
        "mcp_list_resources",
        "mcp_read_resource",
        "mcp_get_prompt",
    ]
    assert all(row["status"] == "success" for row in rows)


async def test_mcp_status_and_tools_endpoints(
    client: AsyncClient, mcp_override: MCPManager
) -> None:
    status = (await client.get("/api/v1/mcp/servers")).json()
    assert status["enabled"] is True
    assert status["config_error"] is None
    server = status["servers"][0]
    assert server["name"] == "demo"
    assert server["state"] == "ready"
    assert server["tool_count"] == 4
    assert server["resource_count"] == 2
    assert server["prompt_count"] == 1
    assert server["tools"] == ["echo", "add", "fail", "slow"]

    tools = (await client.get("/api/v1/tools")).json()["tools"]
    by_name = {tool["name"]: tool for tool in tools}
    assert "mcp__demo__echo" in by_name
    assert "text" in by_name["mcp__demo__echo"]["parameters"]["properties"]
    assert by_name["mcp__demo__echo"]["available"] is True

    capabilities = (await client.get("/api/v1/capabilities")).json()
    assert capabilities["mcp"] is True


async def test_mcp_disabled_does_not_expose_tools(client: AsyncClient) -> None:
    status = (await client.get("/api/v1/mcp/servers")).json()
    assert status["enabled"] is False
    assert status["servers"] == []

    tools = (await client.get("/api/v1/tools")).json()["tools"]
    assert all(not tool["name"].startswith("mcp") for tool in tools)
