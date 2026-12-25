"""离线图片生成 provider：不联网、零成本，用于开发联调和测试。

生成的图是按 prompt 哈希取色的纯色 PNG（带简单的对角条纹），能验证
「生成 → 落盘 → SSE → 前端画廊」整条链路，不追求画质。
"""

from __future__ import annotations

import asyncio
import hashlib
import io

from PIL import Image, ImageDraw

from app.images.base import GeneratedImage, ImageGenerationProvider, ImageRequest


class MockImageProvider(ImageGenerationProvider):
    name = "mock-image"

    def __init__(self, *, model: str = "mock-seedream", delay_ms: int = 0) -> None:
        self.model = model
        self.delay_ms = max(0, delay_ms)

    def _render(self, prompt: str, index: int) -> bytes:
        digest = hashlib.sha256(f"{prompt}:{index}".encode("utf-8")).digest()
        color = (digest[0], digest[1], digest[2])
        image = Image.new("RGB", (512, 512), color)
        draw = ImageDraw.Draw(image)
        draw.rectangle((32, 32, 480, 480), outline=(255, 255, 255), width=6)
        draw.line((32, 32, 480, 480), fill=(255, 255, 255), width=4)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    async def generate(self, request: ImageRequest) -> list[GeneratedImage]:
        if self.delay_ms:
            await asyncio.sleep(self.delay_ms / 1000)
        # 参考图也验证一遍：只要传进来就必须是非空字节。
        for reference in request.references:
            if not reference.data:
                raise ValueError("mock：参考图内容为空")
        return [
            GeneratedImage(
                data=self._render(request.prompt, 0),
                mime_type="image/png",
                width=512,
                height=512,
                revised_prompt=request.prompt,
            )
        ]
