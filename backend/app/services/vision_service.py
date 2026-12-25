"""把用户消息里的图片组装成视觉模型可用的 ImageInput。

约束：
- 只回溯最近 `VISION_HISTORY_TURNS` 轮用户消息，避免每轮都把历史图片重新计费。
- 单次最多 `VISION_MAX_IMAGES_PER_REQUEST` 张，超出的丢掉最旧的。
- 送模型前统一缩放/重编码，控制 base64 体积与视觉 token。
- 归属校验仍然走 AttachmentRepository，跨用户图片永远拿不到。
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import anyio
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.providers.base import ROLE_USER, ImageInput
from app.core.config import Settings
from app.models.attachment import KIND_IMAGE, Attachment
from app.rag.images import InvalidImageError, normalize_for_model, to_data_url
from app.repositories.attachment_repo import AttachmentRepository
from app.storage.base import StorageBackend

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class VisionContext:
    """一次请求要注入的图片。

    by_message_id 的键是数据库消息 id；值为该消息应携带的图片。
    """

    by_message_id: dict[int, tuple[ImageInput, ...]] = field(default_factory=dict)
    total: int = 0
    truncated: bool = False


def image_attachment_ids(metadata: Any) -> list[int]:
    """从消息 metadata_json 的附件快照里挑出图片附件 id。"""
    if not isinstance(metadata, dict):
        return []
    entries = metadata.get("attachments")
    if not isinstance(entries, list):
        return []
    ids: list[int] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        # 老消息没有 kind 字段；默认按文档处理，不会误把文档当图片。
        if entry.get("kind") != KIND_IMAGE:
            continue
        try:
            file_id = int(entry.get("id"))
        except (TypeError, ValueError):
            continue
        if file_id > 0 and file_id not in ids:
            ids.append(file_id)
    return ids


def collect_message_image_ids(
    history: Sequence[Any], *, max_turns: int
) -> dict[int, list[int]]:
    """返回 {消息 id: [图片附件 id]}，按时间倒序（新消息在前）。"""
    if max_turns <= 0:
        return {}
    collected: dict[int, list[int]] = {}
    seen_user_messages = 0
    for message in reversed(history):
        if getattr(message, "role", None) != ROLE_USER:
            continue
        seen_user_messages += 1
        if seen_user_messages > max_turns:
            break
        ids = image_attachment_ids(getattr(message, "metadata_json", None))
        message_id = getattr(message, "id", None)
        if ids and message_id is not None:
            collected[int(message_id)] = ids
    return collected


async def _load_attachments(
    session: AsyncSession, user_id: int, ids: Sequence[int]
) -> dict[int, Attachment]:
    if not ids:
        return {}
    rows = await AttachmentRepository(session).list_owned_by_ids(user_id, ids)
    return {
        row.id: row
        for row in rows
        if row.kind == KIND_IMAGE and (row.mime_type or "").startswith("image/")
    }


async def _encode_one(
    attachment: Attachment, storage: StorageBackend, settings: Settings
) -> ImageInput | None:
    path = storage.path_for(attachment.storage_key)
    try:
        data, mime = await anyio.to_thread.run_sync(
            functools.partial(
                normalize_for_model,
                path,
                max_edge=settings.vision_max_image_edge,
                max_bytes=settings.vision_max_image_bytes,
                quality=settings.vision_jpeg_quality,
                max_pixels=settings.vision_max_image_pixels,
            )
        )
    except (InvalidImageError, OSError) as exc:
        logger.warning("图片编码失败，跳过 file_id=%s：%s", attachment.id, exc)
        return None
    return ImageInput(
        data_url=to_data_url(data, mime),
        detail=settings.llm_vision_image_detail or None,
    )


async def build_vision_context(
    session: AsyncSession,
    *,
    user_id: int,
    history: Sequence[Any],
    storage: StorageBackend,
    settings: Settings,
    max_images: int | None = None,
) -> VisionContext:
    """按历史消息收集图片，做归属校验、张数上限和缩放编码。"""
    by_message = collect_message_image_ids(
        history, max_turns=settings.vision_history_turns
    )
    if not by_message:
        return VisionContext()

    limit = max_images or settings.vision_max_images_per_request
    # 保持「新消息优先」：dict 的插入顺序就是倒序遍历历史得到的顺序。
    ordered_ids: list[int] = []
    for ids in by_message.values():
        for file_id in ids:
            if file_id not in ordered_ids:
                ordered_ids.append(file_id)

    truncated = len(ordered_ids) > limit
    selected_ids = ordered_ids[:limit]
    attachments = await _load_attachments(session, user_id, selected_ids)

    encoded: dict[int, ImageInput] = {}
    # 按新到旧编码，保证截断时保留的是最新图片。
    for file_id in selected_ids:
        attachment = attachments.get(file_id)
        if attachment is None:
            continue
        image = await _encode_one(attachment, storage, settings)
        if image is not None:
            encoded[file_id] = image

    result = VisionContext(truncated=truncated)
    for message_id, ids in by_message.items():
        parts = tuple(encoded[file_id] for file_id in ids if file_id in encoded)
        if parts:
            result.by_message_id[message_id] = parts
            result.total += len(parts)
    return result


def has_images(by_message_id: Mapping[int, tuple[ImageInput, ...]]) -> bool:
    return any(by_message_id.values())
