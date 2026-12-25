"""按配置选择图片生成 provider。"""

from __future__ import annotations

from functools import lru_cache

from app.core.config import get_settings
from app.images.base import ImageGenerationProvider
from app.images.mock import MockImageProvider
from app.images.volcengine import VolcengineImageProvider


@lru_cache
def get_image_provider() -> ImageGenerationProvider | None:
    settings = get_settings()
    if not settings.image_generation_enabled:
        return None
    if settings.image_provider == "mock":
        return MockImageProvider(model=settings.image_model or "mock-seedream")
    if settings.image_provider == "volcengine":
        return VolcengineImageProvider(
            base_url=settings.image_base_url,
            api_key=settings.image_api_key.get_secret_value(),
            model=settings.image_model,
            timeout_seconds=settings.image_timeout_seconds,
            download_hosts=settings.image_download_host_list,
            response_format=settings.image_response_format,
        )
    return None


def image_provider_dep() -> ImageGenerationProvider | None:
    """FastAPI 依赖：测试里 override 它即可注入 fake provider。"""
    return get_image_provider()
