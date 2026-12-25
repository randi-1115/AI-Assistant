"""OpenAI 兼容 adapter 的多模态请求形状与视觉模型路由。"""

from __future__ import annotations

import json

import httpx
import pytest

from app.ai.providers.base import Capability, ChatMessage, ChatOptions, ImageInput
from app.ai.providers.openai_compat import OpenAICompatibleProvider
from app.core.errors import LLMUpstreamError

IMAGE = ImageInput(data_url="data:image/png;base64,AAAA", detail="high")


def provider(handler, **overrides) -> OpenAICompatibleProvider:
    kwargs = {
        "name": "test",
        "base_url": "https://text.test",
        "api_key": "text-key",
        "model": "text-model",
        "transport": httpx.MockTransport(handler),
    }
    kwargs.update(overrides)
    return OpenAICompatibleProvider(**kwargs)


def test_text_only_request_keeps_string_content() -> None:
    p = provider(lambda request: httpx.Response(200, json={}))
    payload = p._build_payload([ChatMessage("user", "你好")], None, stream=False)
    assert payload["model"] == "text-model"
    assert payload["messages"][0]["content"] == "你好"
    assert not p.supports(Capability.VISION)


def test_image_request_uses_content_array_and_vision_model() -> None:
    p = provider(
        lambda request: httpx.Response(200, json={}),
        vision_model="vision-model",
        vision_base_url="https://vision.test",
        vision_api_key="vision-key",
    )
    payload = p._build_payload(
        [ChatMessage("user", "", images=(IMAGE,))], None, stream=False
    )
    assert payload["model"] == "vision-model"
    content = payload["messages"][0]["content"]
    assert content == [
        {"type": "image_url", "image_url": {"url": IMAGE.data_url, "detail": "high"}}
    ]
    assert p.supports(Capability.VISION)


def test_image_request_includes_text_before_image() -> None:
    p = provider(lambda request: httpx.Response(200, json={}), vision_model="vm")
    payload = p._build_payload(
        [ChatMessage("user", "这是什么？", images=(IMAGE,))], None, stream=False
    )
    content = payload["messages"][0]["content"]
    assert content[0] == {"type": "text", "text": "这是什么？"}
    assert content[1]["type"] == "image_url"


def test_image_request_does_not_expose_tools() -> None:
    p = provider(lambda request: httpx.Response(200, json={}), vision_model="vm")
    options = ChatOptions(tools=({"type": "function", "function": {"name": "x"}},))
    payload = p._build_payload(
        [ChatMessage("user", "hi", images=(IMAGE,))], options, stream=False
    )
    assert "tools" not in payload

    text_payload = p._build_payload([ChatMessage("user", "hi")], options, stream=False)
    assert "tools" in text_payload


async def test_vision_request_uses_vision_endpoint_and_key() -> None:
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["host"] = request.url.host
        captured["auth"] = request.headers["authorization"]
        captured["body"] = request.content.decode()
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "看到了"}, "finish_reason": "stop"}],
                "model": "vision-model",
            },
        )

    p = provider(
        handler,
        vision_model="vision-model",
        vision_base_url="https://vision.test/v1",
        vision_api_key="vision-key",
    )
    result = await p.chat([ChatMessage("user", "看图", images=(IMAGE,))])
    assert result.text == "看到了"
    assert captured["host"] == "vision.test"
    assert captured["auth"] == "Bearer vision-key"
    assert json.loads(captured["body"])["model"] == "vision-model"


async def test_images_without_vision_model_fail_clearly() -> None:
    p = provider(lambda request: httpx.Response(200, json={}))
    with pytest.raises(LLMUpstreamError):
        await p.chat([ChatMessage("user", "看图", images=(IMAGE,))])
