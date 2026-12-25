"""图片生成供应商的中立契约。

业务层只依赖本模块；具体供应商（火山方舟 Seedream）的参数名、响应结构
都收在对应 adapter 里，换供应商不需要改 chat_service。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ReferenceImage:
    """一张参考图（图生图/改图）。data 是已经校验并缩放过的图片字节。"""

    data: bytes
    mime_type: str
    filename: str = "reference"


@dataclass(frozen=True, slots=True)
class ImageRequest:
    prompt: str
    references: tuple[ReferenceImage, ...] = ()
    size: str = "2K"
    watermark: bool = False


@dataclass(frozen=True, slots=True)
class GeneratedImage:
    """供应商返回的一张图片。mime_type 以实际解码结果为准，不信任响应头。"""

    data: bytes
    mime_type: str = ""
    width: int | None = None
    height: int | None = None
    revised_prompt: str | None = None


class ImageGenerationProvider(ABC):
    name: str = "unknown"
    model: str = ""

    @abstractmethod
    async def generate(self, request: ImageRequest) -> list[GeneratedImage]:
        """生成 1..n 张图片；失败时抛 app.core.errors 里的 Image* 异常。"""
