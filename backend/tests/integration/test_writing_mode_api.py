"""帮我写作模式：P1 路径、无 Agent 工具、metadata 与 regenerate 继承。"""

from __future__ import annotations

from httpx import AsyncClient

from app.ai.providers.mock import MockProvider
from app.services.chat_service import ChatService
from tests.integration.conftest import (
    create_conversation,
    current_user_id,
    upload_file,
)
from tests.integration.test_chat_stream_api import names, parse_sse


async def test_prepare_send_writing_mode_uses_prompt_and_p1(
    client: AsyncClient,
) -> None:
    conversation = await create_conversation(client)
    user_id = await current_user_id()
    service = ChatService(MockProvider(chunk_size=1, stream_delay_ms=0))
    prepared = await service.prepare_send(
        conversation_id=conversation["id"],
        user_id=user_id,
        content="写一篇关于秋天的短文",
        mode="write",
    )

    assert prepared.mode == "write"
    assert prepared.agent_mode == "off"
    system_prompt = prepared.provider_messages[0].content
    for keyword in ("文章创作", "润色", "续写", "大纲", "总结"):
        assert keyword in system_prompt
    assert "你可以按需调用提供的工具" not in system_prompt

    messages = (
        await client.get(f"/api/v1/conversations/{conversation['id']}/messages")
    ).json()
    user = next(item for item in messages if item["role"] == "user")
    assert user["metadata_json"]["mode"] == "write"
    assert user["metadata_json"]["agent_mode"] == "off"


async def test_writing_mode_stream_has_no_tool_events(client: AsyncClient) -> None:
    conversation = await create_conversation(client)
    response = await client.post(
        f"/api/v1/conversations/{conversation['id']}/messages/stream",
        json={
            "content": '写一段文字 __mock_tool__calculator {"expression":"1+1"}',
            "mode": "write",
        },
    )
    assert response.status_code == 200, response.text
    events = parse_sse(response.text)
    assert "tool_status" not in names(events)

    messages = (
        await client.get(f"/api/v1/conversations/{conversation['id']}/messages")
    ).json()
    user = next(item for item in messages if item["role"] == "user")
    assistant = next(item for item in messages if item["role"] == "assistant")
    assert user["metadata_json"]["mode"] == "write"
    assert assistant["status"] == "complete"
    assert "agent" not in (assistant["metadata_json"] or {})


async def test_regenerate_inherits_writing_mode(client: AsyncClient) -> None:
    conversation = await create_conversation(client)
    await client.post(
        f"/api/v1/conversations/{conversation['id']}/messages/stream",
        json={"content": "写一篇短文", "mode": "write"},
    )
    user_id = await current_user_id()
    service = ChatService(MockProvider(chunk_size=1, stream_delay_ms=0))
    prepared = await service.prepare_regenerate(
        conversation_id=conversation["id"], user_id=user_id
    )

    assert prepared.mode == "write"
    assert prepared.agent_mode == "off"
    assert "文章创作" in prepared.provider_messages[0].content


async def test_writing_mode_still_uses_attachment_rag(client: AsyncClient) -> None:
    conversation = await create_conversation(client)
    uploaded = await upload_file(
        client,
        conversation_id=conversation["id"],
        name="autumn.txt",
        content="秋天是收获的季节，树叶变黄，天气转凉。".encode("utf-8"),
    )
    assert uploaded.status_code == 201, uploaded.text
    file_id = uploaded.json()["file_id"]

    user_id = await current_user_id()
    service = ChatService(MockProvider(chunk_size=1, stream_delay_ms=0))
    prepared = await service.prepare_send(
        conversation_id=conversation["id"],
        user_id=user_id,
        content="总结这份文件",
        mode="write",
        attachment_ids=[file_id],
    )

    assert prepared.agent_mode == "off"
    assert prepared.mode == "write"
    assert prepared.attachment_ids == [file_id]
    assert "从用户上传资料中检索到的片段" in prepared.provider_messages[0].content
