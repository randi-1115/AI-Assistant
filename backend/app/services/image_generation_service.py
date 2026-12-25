"""图片生成编排：配额 → 参考图 → 调用供应商 → 校验 → 落盘 → 建附件行。

设计要点：
- 不在持有数据库事务时等待供应商（可能 60s+），先生成、后写库。
- 生成结果按实际解码结果判断格式，不信任上游 content-type。
- 任何一步失败都要清理已经写入的磁盘对象，避免孤儿文件。
"""

from __future__ import annotations

import functools
import io
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Sequence

import anyio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.errors import (
    FileNotFound,
    ImageGenerationUnavailable,
    ImageQuotaExceeded,
    ImageUpstreamError,
    InvalidFileContent,
    TooManyReferenceImages,
    ValidationAppError,
)
from app.db.session import SessionLocal
from app.images.base import (
    GeneratedImage,
    ImageGenerationProvider,
    ImageRequest,
    ReferenceImage,
)
from app.models.attachment import KIND_GENERATED, KIND_IMAGE, PARSE_READY, Attachment
from app.rag.images import (
    InvalidImageError,
    extension_for_mime,
    normalize_for_model,
    sniff_image_bytes,
)
from app.repositories.attachment_repo import AttachmentRepository
from app.storage import get_storage
from app.storage.base import (
    EmptyFileError,
    FileTooLargeError,
    StorageBackend,
    StorageError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class GeneratedArtifact:
    attachment: Attachment
    image: GeneratedImage


def _quota_day_start() -> datetime:
    """本地时区的“今天 0 点”，转成数据库使用的 naive UTC。"""
    local_now = datetime.now(UTC).astimezone()
    local_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return local_start.astimezone(UTC).replace(tzinfo=None)


class ImageGenerationService:
    def __init__(
        self,
        provider: ImageGenerationProvider | None,
        *,
        session_factory: async_sessionmaker[AsyncSession] = SessionLocal,
        storage: StorageBackend | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.provider = provider
        self.session_factory = session_factory
        self.storage = storage or get_storage()
        self.settings = settings or get_settings()

    async def _prepare_references(
        self, session: AsyncSession, user_id: int, reference_ids: Sequence[int]
    ) -> tuple[ReferenceImage, ...]:
        if not reference_ids:
            return ()
        if len(reference_ids) > self.settings.image_max_reference_images:
            raise TooManyReferenceImages(
                f"最多支持 {self.settings.image_max_reference_images} 张参考图"
            )
        rows = await AttachmentRepository(session).list_owned_by_ids(
            user_id, reference_ids
        )
        by_id = {row.id: row for row in rows}
        missing = [file_id for file_id in reference_ids if file_id not in by_id]
        if missing:
            raise FileNotFound(f"参考图不存在：{missing[0]}")
        references: list[ReferenceImage] = []
        for file_id in reference_ids:
            attachment = by_id[file_id]
            if attachment.kind != KIND_IMAGE:
                raise ValidationAppError("图片生成模式只接受参考图片，不能使用文档")
            path = self.storage.path_for(attachment.storage_key)
            try:
                data, mime = await anyio.to_thread.run_sync(
                    functools.partial(
                        normalize_for_model,
                        path,
                        max_edge=self.settings.vision_max_image_edge,
                        max_bytes=self.settings.vision_max_image_bytes,
                        quality=self.settings.vision_jpeg_quality,
                        max_pixels=self.settings.vision_max_image_pixels,
                    )
                )
            except (InvalidImageError, OSError) as exc:
                raise InvalidFileContent("参考图无法读取或已损坏") from exc
            references.append(
                ReferenceImage(
                    data=data,
                    mime_type=mime,
                    filename=attachment.original_name,
                )
            )
        return tuple(references)

    async def _save_results(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        conversation_id: int,
        results: Sequence[GeneratedImage],
    ) -> list[GeneratedArtifact]:
        saved_keys: list[str] = []
        artifacts: list[GeneratedArtifact] = []
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        try:
            for index, image in enumerate(results, start=1):
                try:
                    mime, width, height = sniff_image_bytes(
                        image.data, max_pixels=self.settings.vision_max_image_pixels
                    )
                except InvalidImageError as exc:
                    raise ImageUpstreamError(str(exc)) from exc
                if len(image.data) > self.settings.image_max_generated_bytes:
                    raise ImageUpstreamError("生成图片超过大小限制")
                extension = extension_for_mime(mime)
                try:
                    stored = await self.storage.save(
                        io.BytesIO(image.data),
                        user_id=user_id,
                        extension=extension,
                        max_bytes=self.settings.image_max_generated_bytes,
                    )
                except (FileTooLargeError, EmptyFileError, StorageError) as exc:
                    raise ImageUpstreamError(f"保存生成图片失败：{exc}") from exc
                saved_keys.append(stored.storage_key)
                attachment = await AttachmentRepository(session).create(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    original_name=f"生成图片-{stamp}-{index}{extension}",
                    storage_key=stored.storage_key,
                    extension=extension,
                    size_bytes=stored.size_bytes,
                    mime_type=mime,
                    sha256=stored.sha256,
                    kind=KIND_GENERATED,
                    parse_status=PARSE_READY,
                )
                artifacts.append(
                    GeneratedArtifact(
                        attachment=attachment,
                        image=GeneratedImage(
                            data=image.data,
                            mime_type=mime,
                            width=width,
                            height=height,
                            revised_prompt=image.revised_prompt,
                        ),
                    )
                )
            await session.commit()
            return artifacts
        except BaseException:
            # 包括 CancelledError：客户端中断时也要回滚并清掉已写入的磁盘对象。
            await session.rollback()
            for key in saved_keys:
                await self._delete_quietly(key)
            raise

    async def generate(
        self,
        *,
        user_id: int,
        conversation_id: int,
        prompt: str,
        reference_ids: Sequence[int] = (),
    ) -> list[GeneratedArtifact]:
        if self.provider is None:
            raise ImageGenerationUnavailable()
        text = prompt.strip()
        if not text:
            raise ValidationAppError("图片生成模式需要输入提示词")
        if len(text) > self.settings.image_prompt_max_chars:
            raise ValidationAppError(
                f"提示词最多 {self.settings.image_prompt_max_chars} 个字符"
            )

        references: tuple[ReferenceImage, ...] = ()
        async with self.session_factory() as session:
            repo = AttachmentRepository(session)
            used_today = await repo.count_generated_since(user_id, _quota_day_start())
            if used_today >= self.settings.image_daily_limit:
                raise ImageQuotaExceeded(
                    f"今日图片生成额度已用完（{self.settings.image_daily_limit} 张）"
                )
            references = await self._prepare_references(session, user_id, reference_ids)

        results = await self.provider.generate(
            ImageRequest(
                prompt=text,
                references=references,
                size=self.settings.image_size,
                watermark=self.settings.image_watermark,
            )
        )
        if not results:
            raise ImageUpstreamError("图片生成服务没有返回图片")

        async with self.session_factory() as session:
            return await self._save_results(
                session,
                user_id=user_id,
                conversation_id=conversation_id,
                results=results,
            )

    async def delete_generated(
        self, *, user_id: int, file_ids: Sequence[int]
    ) -> None:
        """删除一批生成图（DB + 磁盘）。重新生成时清理旧结果。"""
        if not file_ids:
            return
        async with self.session_factory() as session:
            repo = AttachmentRepository(session)
            rows = await repo.list_owned_by_ids(user_id, file_ids)
            generated = [row for row in rows if row.kind == KIND_GENERATED]
            keys = [(row.id, row.storage_key) for row in generated]
            for file_id, _ in keys:
                await repo.delete_owned(file_id, user_id)
            await session.commit()
        for _, key in keys:
            await self._delete_quietly(key)

    async def _delete_quietly(self, storage_key: str) -> None:
        try:
            await self.storage.delete(storage_key)
        except StorageError:
            logger.warning("删除生成图片失败 key=%s", storage_key)


def image_metadata(artifact: GeneratedArtifact, index: int) -> dict:
    """SSE 与 assistant metadata_json 共用的图片描述。"""
    attachment = artifact.attachment
    image = artifact.image
    return {
        "file_id": attachment.id,
        "mime_type": image.mime_type or attachment.mime_type or "image/png",
        "width": image.width,
        "height": image.height,
        "revised_prompt": image.revised_prompt,
        "index": index,
    }
