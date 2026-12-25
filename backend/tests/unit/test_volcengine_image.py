"""火山方舟图片 adapter：请求形状、b64/url 解析、错误映射（MockTransport）。"""

from __future__ import annotations

import base64
import io
import json

import httpx
import pytest
from PIL import Image

from app.core.errors import (
    ImageAuthError,
    ImageRateLimitError,
    ImageTimeoutError,
    ImageUpstreamError,
)
from app.images.base import ImageRequest, ReferenceImage
from app.images.volcengine import VolcengineImageProvider


def png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), (1, 2, 3)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_base_url_with_full_endpoint_is_normalized() -> None:
    provider = VolcengineImageProvider(
        base_url="https://ark.test/api/v3/images/generations",
        api_key="k",
        model="m",
    )
    assert provider.base_url == "https://ark.test/api/v3"


def make_provider(handler) -> VolcengineImageProvider:
    return VolcengineImageProvider(
        base_url="https://ark.test/api/v3",
        api_key="ark-key",
        model="seedream-test",
        download_hosts=("volces.com",),
        transport=httpx.MockTransport(handler),
    )


async def test_parses_b64_and_builds_reference_payload() -> None:
    content = png_bytes()
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        captured["auth"] = request.headers["authorization"]
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "b64_json": base64.b64encode(content).decode(),
                        "revised_prompt": "一只猫",
                    }
                ]
            },
        )

    provider = make_provider(handler)
    reference = ReferenceImage(data=content, mime_type="image/png", filename="ref.png")
    results = await provider.generate(
        ImageRequest(prompt="画一只猫", references=(reference,), size="2K")
    )
    assert results[0].data == content
    assert results[0].revised_prompt == "一只猫"

    body = captured["body"]
    assert body["model"] == "seedream-test"
    assert body["response_format"] == "b64_json"
    assert body["image"] == ["data:image/png;base64," + base64.b64encode(content).decode()]
    assert captured["auth"] == "Bearer ark-key"


async def test_downloads_url_from_allowlisted_host() -> None:
    content = png_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, content=content)
        return httpx.Response(
            200, json={"data": [{"url": "https://ark-project.volces.com/a.png"}]}
        )

    results = await make_provider(handler).generate(ImageRequest(prompt="hi"))
    assert results[0].data == content


async def test_rejects_url_from_unknown_host() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, content=b"should not fetch")
        return httpx.Response(200, json={"data": [{"url": "https://evil.example/a.png"}]})

    with pytest.raises(ImageUpstreamError):
        await make_provider(handler).generate(ImageRequest(prompt="hi"))


@pytest.mark.parametrize(
    ("status", "error_cls"),
    [(401, ImageAuthError), (403, ImageAuthError), (429, ImageRateLimitError)],
)
async def test_maps_status_errors(status, error_cls) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, content=b"upstream says no")

    with pytest.raises(error_cls):
        await make_provider(handler).generate(ImageRequest(prompt="hi"))


async def test_maps_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ImageTimeoutError):
        await make_provider(handler).generate(ImageRequest(prompt="hi"))


async def test_rejects_empty_data() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": []})

    with pytest.raises(ImageUpstreamError):
        await make_provider(handler).generate(ImageRequest(prompt="hi"))
