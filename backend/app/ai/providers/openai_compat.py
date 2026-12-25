"""OpenAI 兼容协议 adapter（DeepSeek 及同类服务都走这条路）。

刻意用 httpx 手写而不用 openai SDK：依赖已经在，SSE 解析是显式的，出问题时
能直接看到原始数据流。代价是这里要自己处理分块和边界情况。

两个容易踩的点：
1. **每个请求都新建 AsyncClient**。绝不复用长生命周期的 client——用户点
   「停止生成」时，生成器会被关闭，靠 `async with` 的清理来断开上游连接。
   共享 client 会让取消失效，上游还在烧 token。
2. **usage 的位置因供应商而异**。OpenAI 会额外发一个 choices 为空的
   usage chunk；DeepSeek 不发，用量挂在最后一个有内容的 chunk 上。
   所以每个 chunk 都要检查 usage 字段，并且要守卫空 choices。
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from app.ai.providers.base import (
    Capability,
    ChatMessage,
    ChatOptions,
    ChatResult,
    ChatUsage,
    LLMProvider,
    StreamEvent,
    ToolCall,
)
from app.core.errors import (
    LLMAuthError,
    LLMError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUpstreamError,
)

logger = logging.getLogger(__name__)

CHAT_COMPLETIONS_PATH = "/chat/completions"
MODELS_PATH = "/models"
# 日志里最多保留多少字符的上游响应正文。
MAX_LOGGED_BODY_CHARS = 500


class OpenAICompatibleProvider(LLMProvider):
    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str,
        model: str,
        vision_model: str | None = None,
        vision_base_url: str | None = None,
        vision_api_key: str | None = None,
        timeout_seconds: float = 60.0,
        default_max_output_tokens: int = 2048,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("OpenAICompatibleProvider 需要 api_key")
        if not model:
            raise ValueError("OpenAICompatibleProvider 需要 model")
        self.name = name
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.model = model
        # 留空表示不支持图片输入；配置后 capabilities 才会报告 VISION。
        self.vision_model = (vision_model or "").strip() or None
        # 视觉可以指向另一家 OpenAI 兼容服务；留空时复用主 LLM 的地址与密钥。
        self.vision_base_url = (vision_base_url or base_url).rstrip("/")
        self._vision_api_key = vision_api_key or api_key
        self.timeout_seconds = timeout_seconds
        self.default_max_output_tokens = default_max_output_tokens
        # 测试时注入 httpx.MockTransport，从而不联网。
        self._transport = transport
        capabilities = {Capability.TEXT_CHAT, Capability.STREAMING, Capability.TOOL_CALLING}
        if self.vision_model:
            capabilities.add(Capability.VISION)
        self._capabilities = frozenset(capabilities)

    # --- 内部 ---

    def _client(
        self, timeout_seconds: float | None = None, *, vision: bool = False
    ) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.vision_base_url if vision else self.base_url,
            # 单次调用可以覆盖全局超时：agent 循环会用剩余时间预算收紧每一步。
            timeout=httpx.Timeout(timeout_seconds or self.timeout_seconds),
            headers={
                "Authorization": (
                    f"Bearer {self._vision_api_key if vision else self._api_key}"
                ),
                "Content-Type": "application/json",
            },
            transport=self._transport,
        )

    @staticmethod
    def _content_payload(message: ChatMessage) -> Any:
        """把消息正文转成 OpenAI 的 content。

        没有图片时保持纯字符串，避免改变文本路径的请求形状；有图片时使用
        multimodal 的 content 数组。空正文 + 图片时不发空 text part。
        """
        if not message.images:
            return message.content
        parts: list[dict[str, Any]] = []
        if message.content:
            parts.append({"type": "text", "text": message.content})
        for image in message.images:
            image_url: dict[str, Any] = {"url": image.data_url}
            if image.detail:
                image_url["detail"] = image.detail
            parts.append({"type": "image_url", "image_url": image_url})
        return parts

    def _message_payload(self, message: ChatMessage) -> dict[str, Any]:
        """把内部消息转成 OpenAI chat.completions 的形状。"""
        payload: dict[str, Any] = {"role": message.role}
        if message.tool_calls:
            payload["content"] = message.content or None
            payload["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": call.arguments},
                }
                for call in message.tool_calls
            ]
        else:
            payload["content"] = self._content_payload(message)
        if message.tool_call_id is not None:
            payload["tool_call_id"] = message.tool_call_id
        return payload

    def _resolve_model(self, messages: Sequence[ChatMessage]) -> str:
        """带图请求走视觉模型；没配置视觉模型时由调用方在更早处拦下。"""
        if any(message.images for message in messages):
            if not self.vision_model:
                raise LLMUpstreamError("当前模型未配置视觉能力，无法处理图片")
            return self.vision_model
        return self.model

    def _build_payload(
        self,
        messages: Sequence[ChatMessage],
        options: ChatOptions | None,
        *,
        stream: bool,
    ) -> dict[str, Any]:
        options = options or ChatOptions()
        has_images = any(message.images for message in messages)
        payload: dict[str, Any] = {
            "model": self._resolve_model(messages),
            "messages": [self._message_payload(m) for m in messages],
            "max_tokens": options.max_output_tokens or self.default_max_output_tokens,
        }
        if options.temperature is not None:
            payload["temperature"] = options.temperature
        # 多数厂商对「图片 + function calling」组合的支持不一致；本轮图片请求
        # 明确不暴露工具，工具路径仍保持原样。
        if options.tools and not has_images:
            payload["tools"] = list(options.tools)
            payload["tool_choice"] = options.tool_choice or "auto"
        if stream:
            payload["stream"] = True
            # 拿不到用量时下面的解析会给出 usage=None，不会伪造。
            payload["stream_options"] = {"include_usage": True}
        return payload

    def _map_status_error(self, status_code: int, body: bytes) -> LLMError:
        text = body.decode("utf-8", errors="replace")[:MAX_LOGGED_BODY_CHARS]
        # 上游正文只进日志，不进响应体。
        logger.warning("模型服务返回 HTTP %s：%s", status_code, text)
        if status_code in (401, 403):
            return LLMAuthError("模型服务鉴权失败，请检查后端配置的 API Key")
        if status_code == 429:
            return LLMRateLimitError()
        if status_code == 404:
            return LLMUpstreamError(
                f"模型服务返回 404，请确认 LLM_BASE_URL 与 LLM_MODEL 是否正确"
                f"（当前模型：{self.model}）"
            )
        return LLMUpstreamError(f"模型服务返回 HTTP {status_code}")

    @staticmethod
    def _parse_usage(raw: Any) -> ChatUsage | None:
        if not isinstance(raw, dict):
            return None
        return ChatUsage(
            input_tokens=raw.get("prompt_tokens"),
            output_tokens=raw.get("completion_tokens"),
        )

    def _parse_chunk(
        self, data: str
    ) -> tuple[str | None, str | None, ChatUsage | None, list[dict[str, Any]]]:
        """把一条 SSE data 解析成 (文本增量, finish_reason, usage, tool 增量)。"""
        payload = json.loads(data)
        usage = self._parse_usage(payload.get("usage"))
        choices = payload.get("choices") or []
        if not choices:
            # OpenAI 的 usage-only chunk 就是这个形状：choices 为空。
            return None, None, usage, []
        choice = choices[0] or {}
        delta = choice.get("delta") or {}
        tool_deltas = delta.get("tool_calls") or []
        return (
            delta.get("content"),
            choice.get("finish_reason"),
            usage,
            tool_deltas if isinstance(tool_deltas, list) else [],
        )

    @staticmethod
    def _parse_message_tool_calls(message: dict[str, Any]) -> tuple[ToolCall, ...]:
        calls: list[ToolCall] = []
        for index, item in enumerate(message.get("tool_calls") or []):
            if not isinstance(item, dict):
                continue
            function = item.get("function") or {}
            calls.append(
                ToolCall(
                    id=str(item.get("id") or f"call-{index}"),
                    name=str(function.get("name") or ""),
                    arguments=str(function.get("arguments") or ""),
                )
            )
        return tuple(calls)

    # --- LLMProvider ---

    async def chat(
        self, messages: Sequence[ChatMessage], options: ChatOptions | None = None
    ) -> ChatResult:
        payload = self._build_payload(messages, options, stream=False)
        timeout = (options or ChatOptions()).timeout_seconds
        vision = any(message.images for message in messages)
        try:
            async with self._client(timeout, vision=vision) as client:
                response = await client.post(CHAT_COMPLETIONS_PATH, json=payload)
                if response.status_code >= 400:
                    raise self._map_status_error(response.status_code, response.content)
                data = response.json()
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError() from exc
        except httpx.RequestError as exc:
            raise LLMUpstreamError("无法连接模型服务") from exc

        choices = data.get("choices") or []
        if not choices:
            raise LLMUpstreamError("模型服务返回了空结果")
        choice = choices[0] or {}
        message = choice.get("message") or {}
        return ChatResult(
            text=message.get("content") or "",
            model_name=data.get("model") or self.model,
            finish_reason=choice.get("finish_reason"),
            usage=self._parse_usage(data.get("usage")),
            tool_calls=self._parse_message_tool_calls(message),
        )

    async def stream_chat(
        self, messages: Sequence[ChatMessage], options: ChatOptions | None = None
    ) -> AsyncIterator[StreamEvent]:
        payload = self._build_payload(messages, options, stream=True)
        timeout = (options or ChatOptions()).timeout_seconds
        vision = any(message.images for message in messages)
        finish_reason: str | None = None
        # tool_calls 在流里是分片到达的：按 index 累积 id/name/arguments。
        pending: dict[int, dict[str, str]] = {}
        try:
            async with self._client(timeout, vision=vision) as client:
                async with client.stream("POST", CHAT_COMPLETIONS_PATH, json=payload) as response:
                    if response.status_code >= 400:
                        body = await response.aread()
                        raise self._map_status_error(response.status_code, body)

                    async for line in response.aiter_lines():
                        line = line.strip()
                        # 空行是事件分隔符；': ' 开头是保活注释（heartbeat）。
                        if not line or line.startswith(":"):
                            continue
                        if not line.startswith("data:"):
                            continue
                        data = line[len("data:") :].strip()
                        if data == "[DONE]":
                            break
                        try:
                            text, chunk_finish, usage, tool_deltas = self._parse_chunk(data)
                        except json.JSONDecodeError:
                            logger.warning("跳过无法解析的 SSE 数据行：%s", data[:200])
                            continue

                        if usage is not None:
                            yield StreamEvent.usage_event(usage)
                        if text:
                            yield StreamEvent.token(text)
                        for delta_call in tool_deltas:
                            self._accumulate_tool_delta(pending, delta_call)
                        if chunk_finish:
                            # 记下但**不要立刻 return**：OpenAI 会在带 finish_reason
                            # 的 chunk 之后**再**发一个 choices 为空、只带 usage 的
                            # chunk。提前返回会把用量丢掉。
                            # DeepSeek 则是把 finish_reason 和 usage 放在同一个
                            # chunk 上，两种形态这样处理都能覆盖。
                            finish_reason = chunk_finish
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError() from exc
        except httpx.RequestError as exc:
            raise LLMUpstreamError("无法连接模型服务") from exc

        # 工具调用分片在流结束后才完整，按 index 顺序一次性交给调用方。
        for index in sorted(pending):
            slot = pending[index]
            yield StreamEvent.tool_call_event(
                ToolCall(
                    id=slot.get("id") or f"call-{index}",
                    name=slot.get("name") or "",
                    arguments=slot.get("arguments") or "",
                )
            )

        # 上游没给 finish_reason 就结束了（直接断流），按 stop 处理。
        yield StreamEvent.done(finish_reason or "stop")

    @staticmethod
    def _accumulate_tool_delta(pending: dict[int, dict[str, str]], delta: Any) -> None:
        if not isinstance(delta, dict):
            return
        try:
            index = int(delta.get("index") or 0)
        except (TypeError, ValueError):
            index = 0
        slot = pending.setdefault(index, {"id": "", "name": "", "arguments": ""})
        if delta.get("id"):
            slot["id"] = str(delta["id"])
        function = delta.get("function") or {}
        if function.get("name") and not slot["name"]:
            # name 通常只在第一片出现；重复覆盖会把名字拼坏。
            slot["name"] = str(function["name"])
        if function.get("arguments"):
            slot["arguments"] += str(function["arguments"])

    async def list_models(self) -> list[str]:
        """拉取可用模型名，用于确认 LLM_MODEL 该填什么。"""
        try:
            async with self._client() as client:
                response = await client.get(MODELS_PATH)
                if response.status_code >= 400:
                    raise self._map_status_error(response.status_code, response.content)
                data = response.json()
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError() from exc
        except httpx.RequestError as exc:
            raise LLMUpstreamError("无法连接模型服务") from exc
        return [item.get("id", "") for item in data.get("data") or [] if item.get("id")]
