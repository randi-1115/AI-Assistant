"""图片校验与归一化（P4）。

两条原则：
- 不信任扩展名：用 Pillow 真正解码一次，确认格式与扩展名一致。
- 交给模型前一定缩放/重编码：原图动辄几 MB、几千像素，直接 base64 会
  浪费带宽和视觉 token，也容易撞上供应商的单图大小限制。

这里全是同步阻塞函数（Pillow 是 CPU 活），调用方必须放进线程池。
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

# 只收这些格式。SVG 是 XML，存在内联 XSS 风险；BMP 体积大且供应商不一定支持。
SUPPORTED_IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".gif"}
)

_EXTENSION_FORMATS: dict[str, frozenset[str]] = {
    ".png": frozenset({"PNG"}),
    ".jpg": frozenset({"JPEG"}),
    ".jpeg": frozenset({"JPEG"}),
    ".webp": frozenset({"WEBP"}),
    ".gif": frozenset({"GIF"}),
}

_FORMAT_MIME: dict[str, str] = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
    "GIF": "image/gif",
}

# 缩到上限之后仍超字节预算时，继续按这个比例缩小。
_SHRINK_FACTOR = 0.8


class InvalidImageError(Exception):
    """图片无法解码、格式不符或尺寸超限。"""


def is_supported_image_extension(extension: str) -> bool:
    ext = extension.strip().lower()
    if not ext.startswith("."):
        ext = f".{ext}"
    return ext in SUPPORTED_IMAGE_EXTENSIONS


def _open_and_validate(path: Path, extension: str, max_pixels: int) -> Image.Image:
    ext = extension.strip().lower()
    if not ext.startswith("."):
        ext = f".{ext}"
    allowed = _EXTENSION_FORMATS.get(ext)
    if allowed is None:
        raise InvalidImageError(f"不支持的图片格式：{ext}")

    try:
        with Image.open(path) as probe:
            probe.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise InvalidImageError("图片无法解码或文件已损坏") from exc

    try:
        image = Image.open(path)
        image.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise InvalidImageError("图片无法解码或文件已损坏") from exc

    image_format = (image.format or "").upper()
    if image_format not in allowed:
        raise InvalidImageError(
            f"图片实际格式为 {image_format or '未知'}，与扩展名 {ext} 不符"
        )
    width, height = image.size
    if width < 1 or height < 1:
        raise InvalidImageError("图片尺寸不合法")
    if width * height > max_pixels:
        raise InvalidImageError(f"图片像素数超过限制（{max_pixels}）")
    return image


def sniff_image(path: Path, extension: str, *, max_pixels: int) -> str:
    """校验图片真实格式并返回 MIME；失败抛 InvalidImageError。"""
    image = _open_and_validate(path, extension, max_pixels)
    try:
        return _FORMAT_MIME.get((image.format or "").upper(), "application/octet-stream")
    finally:
        image.close()


def sniff_image_bytes(data: bytes, *, max_pixels: int) -> tuple[str, int, int]:
    """校验内存里的图片字节，返回 (mime, width, height)。

    用于图片生成结果落盘前的校验：不信任上游返回的 content-type。
    """
    if not data:
        raise InvalidImageError("图片内容为空")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise InvalidImageError("生成结果不是有效图片") from exc
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise InvalidImageError("生成结果不是有效图片") from exc
    try:
        image_format = (image.format or "").upper()
        if image_format not in _FORMAT_MIME:
            raise InvalidImageError(f"生成结果格式不受支持：{image_format or '未知'}")
        width, height = image.size
        if width < 1 or height < 1:
            raise InvalidImageError("生成结果尺寸不合法")
        if width * height > max_pixels:
            raise InvalidImageError("生成结果像素数超过限制")
        return _FORMAT_MIME[image_format], width, height
    finally:
        image.close()


def _flatten_alpha(image: Image.Image, background: tuple[int, int, int]) -> Image.Image:
    if image.mode in ("RGBA", "LA") or (
        image.mode == "P" and "transparency" in image.info
    ):
        rgba = image.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, background)
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        return canvas
    if image.mode not in ("RGB", "L"):
        return image.convert("RGB")
    return image


def _encode(image: Image.Image, *, prefer_png: bool, quality: int) -> tuple[bytes, str]:
    buffer = io.BytesIO()
    if prefer_png:
        image.save(buffer, format="PNG", optimize=True)
        return buffer.getvalue(), "image/png"
    image.save(buffer, format="JPEG", quality=quality, optimize=True)
    return buffer.getvalue(), "image/jpeg"


def normalize_for_model(
    path: Path,
    *,
    max_edge: int,
    max_bytes: int,
    quality: int,
    max_pixels: int,
) -> tuple[bytes, str]:
    """把图片缩放/重编码成适合发给视觉模型的字节与 MIME。

    返回的字节数保证 <= max_bytes（极端情况下继续降质量/缩小）。
    """
    image = _open_and_validate(path, path.suffix, max_pixels)
    try:
        image = ImageOps.exif_transpose(image)
        # GIF 只取第一帧，动画对理解没有额外价值且体积不可控。
        if getattr(image, "is_animated", False):
            image.seek(0)
        has_alpha = image.mode in ("RGBA", "LA") or (
            image.mode == "P" and "transparency" in image.info
        )
        prefer_png = has_alpha and image.size[0] * image.size[1] <= 4_000_000

        if image.size[0] > max_edge or image.size[1] > max_edge:
            image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)

        if prefer_png:
            data, mime = _encode(image, prefer_png=True, quality=quality)
        else:
            rgb = _flatten_alpha(image, (255, 255, 255))
            data, mime = _encode(rgb, prefer_png=False, quality=quality)

        current = image
        while len(data) > max_bytes:
            width, height = current.size
            if width <= 64 or height <= 64:
                # 已经缩到极限还超限，说明不是正常图片；交给上层报错。
                raise InvalidImageError("图片压缩后仍然超过大小限制")
            new_size = (
                max(1, int(width * _SHRINK_FACTOR)),
                max(1, int(height * _SHRINK_FACTOR)),
            )
            current = current.resize(new_size, Image.Resampling.LANCZOS)
            if prefer_png and len(data) > max_bytes:
                # PNG 压不下去时转 JPEG（丢掉透明通道）。
                prefer_png = False
                current = _flatten_alpha(current, (255, 255, 255))
            if prefer_png:
                data, mime = _encode(current, prefer_png=True, quality=quality)
            else:
                data, mime = _encode(current, prefer_png=False, quality=quality)

        return data, mime
    finally:
        image.close()


def to_data_url(data: bytes, mime: str) -> str:
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def extension_for_mime(mime: str) -> str:
    for image_format, image_mime in _FORMAT_MIME.items():
        if image_mime == mime:
            return f".{image_format.lower()}"
    return ".png"
