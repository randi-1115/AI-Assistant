"""火山方舟（Volcengine Ark）图片生成 adapter。

注意：Seedream 的模型 ID、参考图字段名、size 取值、b64/url 响应shape
以控制台与实测为准，全部集中在 `_build_payload` / `_parse_response`。
改参数只改这两个方法。
"""

from __future__ import annotations

import base64
import logging
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.errors import (
    ImageAuthError,
    ImageRateLimitError,
    ImageTimeoutError,
    ImageUpstreamError,
)
from app.images.base import GeneratedImage, ImageGenerationProvider, ImageRequest

logger = logging.getLogger(__name__)

IMAGES_PATH = "/images/generations"
MAX_LOGGED_BODY_CHARS = 500


def _data_url(reference: Any) -> str:
    encoded = base64.b64encode(reference.data).decode("ascii")
    return f"data:{reference.mime_type};base64,{encoded}"


class VolcengineImageProvider(ImageGenerationProvider):
    name = "volcengine"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 120.0,
        download_hosts: tuple[str, ...] = (),
        response_format: str = "b64_json",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("VolcengineImageProvider 需要 api_key")
        if not model:
            raise ValueError("VolcengineImageProvider 需要 model")
        base = base_url.rstrip("/")
        # 容忍把完整端点写进 IMAGE_BASE_URL 的情况，避免拼成
        # .../images/generations/images/generations。
        if base.endswith(IMAGES_PATH):
            base = base[: -len(IMAGES_PATH)].rstrip("/")
        self.base_url = base
        self._api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.download_hosts = tuple(host.lower() for host in download_hosts)
        self.response_format = response_format
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(self.timeout_seconds),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            transport=self._transport,
        )

    def _build_payload(self, request: ImageRequest) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": request.prompt,
            "size": request.size,
            "watermark": request.watermark,
            # 默认让上游直接回 base64，避免落盘前还要下载一个临时 URL；
            # 供应商不支持时把 IMAGE_RESPONSE_FORMAT 改成 url。
            "response_format": self.response_format,
        }
        if request.references:
            # Seedream 4.x/5.x 的参考图字段为 image 数组，元素可以是 data URL。
            payload["image"] = [_data_url(item) for item in request.references]
        return payload

    def _host_allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname:
            return False
        host = parsed.hostname.lower()
        return any(host == item or host.endswith(f".{item}") for item in self.download_hosts)

    async def _download(self, url: str) -> bytes:
        if not self._host_allowed(url):
            raise ImageUpstreamError("图片生成结果 URL 不在允许的域名内")
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout_seconds),
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = await client.get(url)
                if response.status_code >= 400:
                    raise ImageUpstreamError("下载生成图片失败")
                return response.content
        except httpx.TimeoutException as exc:
            raise ImageTimeoutError() from exc
        except httpx.RequestError as exc:
            raise ImageUpstreamError("无法下载生成图片") from exc

    async def _parse_response(self, data: dict[str, Any]) -> list[GeneratedImage]:
        items = data.get("data")
        if not isinstance(items, list) or not items:
            raise ImageUpstreamError("图片生成服务返回了空结果")
        results: list[GeneratedImage] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            revised = item.get("revised_prompt")
            raw_b64 = item.get("b64_json")
            if isinstance(raw_b64, str) and raw_b64:
                try:
                    content = base64.b64decode(raw_b64)
                except (ValueError, TypeError) as exc:
                    raise ImageUpstreamError("图片生成结果不是合法 base64") from exc
                results.append(GeneratedImage(data=content, revised_prompt=revised))
                continue
            url = item.get("url")
            if isinstance(url, str) and url:
                results.append(
                    GeneratedImage(
                        data=await self._download(url),
                        revised_prompt=revised,
                    )
                )
                continue
            logger.warning("图片生成返回项缺少 b64_json/url，已跳过")
        if not results:
            raise ImageUpstreamError("图片生成服务没有返回可用图片")
        return results

    def _map_status_error(self, status_code: int, body: bytes) -> Exception:
        text = body.decode("utf-8", errors="replace")[:MAX_LOGGED_BODY_CHARS]
        logger.warning("图片服务返回 HTTP %s：%s", status_code, text)
        if status_code in (401, 403):
            return ImageAuthError()
        if status_code == 429:
            return ImageRateLimitError()
        return ImageUpstreamError()

    async def generate(self, request: ImageRequest) -> list[GeneratedImage]:
        payload = self._build_payload(request)
        try:
            async with self._client() as client:
                response = await client.post(IMAGES_PATH, json=payload)
                if response.status_code >= 400:
                    raise self._map_status_error(response.status_code, response.content)
                data = response.json()
        except httpx.TimeoutException as exc:
            raise ImageTimeoutError() from exc
        except httpx.RequestError as exc:
            raise ImageUpstreamError("无法连接图片生成服务") from exc
        except ValueError as exc:
            raise ImageUpstreamError("图片生成服务返回了无法解析的响应") from exc
        return await self._parse_response(data)
