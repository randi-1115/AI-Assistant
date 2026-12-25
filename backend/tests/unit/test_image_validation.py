"""图片校验与送模型前的归一化（Pillow，不联网）。"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image

from app.rag.images import (
    InvalidImageError,
    normalize_for_model,
    sniff_image,
    sniff_image_bytes,
)


def write_image(path: Path, fmt: str, size=(32, 24), color=(10, 120, 200)) -> Path:
    Image.new("RGB", size, color).save(path, format=fmt)
    return path


def test_sniff_image_returns_real_mime(tmp_path: Path) -> None:
    png = write_image(tmp_path / "a.png", "PNG")
    assert sniff_image(png, ".png", max_pixels=10_000_000) == "image/png"
    jpeg = write_image(tmp_path / "b.jpg", "JPEG")
    assert sniff_image(jpeg, ".jpg", max_pixels=10_000_000) == "image/jpeg"
    webp = write_image(tmp_path / "c.webp", "WEBP")
    assert sniff_image(webp, ".webp", max_pixels=10_000_000) == "image/webp"


def test_sniff_image_rejects_extension_mismatch(tmp_path: Path) -> None:
    jpeg_as_png = write_image(tmp_path / "fake.png", "JPEG")
    with pytest.raises(InvalidImageError):
        sniff_image(jpeg_as_png, ".png", max_pixels=10_000_000)


def test_sniff_image_rejects_corrupt_and_oversized(tmp_path: Path) -> None:
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\n")
    with pytest.raises(InvalidImageError):
        sniff_image(bad, ".png", max_pixels=10_000_000)

    big = write_image(tmp_path / "big.png", "PNG", size=(200, 200))
    with pytest.raises(InvalidImageError):
        sniff_image(big, ".png", max_pixels=100)


def test_normalize_shrinks_long_edge_and_keeps_mime(tmp_path: Path) -> None:
    path = write_image(tmp_path / "wide.png", "PNG", size=(2000, 500))
    data, mime = normalize_for_model(
        path, max_edge=800, max_bytes=5_000_000, quality=85, max_pixels=10_000_000
    )
    assert mime == "image/jpeg"
    with Image.open(io.BytesIO(data)) as image:
        assert max(image.size) <= 800


def test_normalize_preserves_alpha_as_png(tmp_path: Path) -> None:
    path = tmp_path / "alpha.png"
    Image.new("RGBA", (64, 64), (255, 0, 0, 128)).save(path, format="PNG")
    data, mime = normalize_for_model(
        path, max_edge=1568, max_bytes=5_000_000, quality=85, max_pixels=10_000_000
    )
    assert mime == "image/png"
    with Image.open(io.BytesIO(data)) as image:
        assert image.mode in ("RGBA", "P", "LA")


def test_normalize_respects_byte_budget(tmp_path: Path) -> None:
    # 随机噪点很难压到极小，用来验证循环会继续降尺寸。
    path = tmp_path / "noise.png"
    image = Image.effect_noise((512, 512), 100).convert("RGB")
    image.save(path, format="PNG")
    data, _ = normalize_for_model(
        path, max_edge=512, max_bytes=20_000, quality=60, max_pixels=10_000_000
    )
    assert len(data) <= 20_000


def test_sniff_image_bytes_roundtrip() -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), (0, 0, 0)).save(buffer, format="WEBP")
    mime, width, height = sniff_image_bytes(buffer.getvalue(), max_pixels=1_000_000)
    assert (mime, width, height) == ("image/webp", 40, 30)


def test_sniff_image_bytes_rejects_garbage() -> None:
    with pytest.raises(InvalidImageError):
        sniff_image_bytes(b"not an image", max_pixels=1_000_000)
