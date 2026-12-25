"""P4 多模态评测：图片理解 + 图片生成。

用法（在 backend/ 下）：
    python scripts/eval_p4.py --mode mock
    python scripts/eval_p4.py --mode real
    python scripts/eval_p4.py --mode real --output data/eval/p4.json

原则：
- mock 模式强制 LLM_PROVIDER=mock + IMAGE_PROVIDER=mock，不联网、可复现；
- real 模式用 .env 的真实视觉/生图配置；未配置生图时该用例记 skipped；
- 每个用例新建会话，结束后删除，不留下评测数据。
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def png_bytes(size: tuple[int, int] = (64, 64)) -> bytes:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", size, (240, 240, 240))
    draw = ImageDraw.Draw(image)
    draw.rectangle((8, 8, size[0] - 8, size[1] - 8), outline=(200, 20, 20), width=4)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def parse_sse(raw: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw.split("\n\n"):
        lines = [line for line in block.splitlines() if line]
        name = next((line[7:] for line in lines if line.startswith("event: ")), None)
        data_line = next((line[6:] for line in lines if line.startswith("data: ")), None)
        if name and data_line:
            events.append((name, json.loads(data_line)))
    return events


async def _client():
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    return AsyncClient(transport=ASGITransport(app=app), base_url="http://eval", timeout=180)


async def _create_conversation(client) -> int:
    response = await client.post("/api/v1/conversations", json={"title": "P4 评测"})
    response.raise_for_status()
    return response.json()["id"]


async def _delete_conversation(client, conversation_id: int) -> None:
    await client.delete(f"/api/v1/conversations/{conversation_id}")


async def _upload_png(client, conversation_id: int) -> int:
    response = await client.post(
        "/api/v1/files/upload",
        files={"file": ("eval.png", png_bytes(), "image/png")},
        data={"conversation_id": str(conversation_id)},
    )
    response.raise_for_status()
    return response.json()["file_id"]


async def case_vision(client, mode: str) -> dict[str, Any]:
    conversation_id = await _create_conversation(client)
    try:
        file_id = await _upload_png(client, conversation_id)
        started = time.perf_counter()
        response = await client.post(
            f"/api/v1/conversations/{conversation_id}/messages/stream",
            json={"content": "这张图里有什么？", "attachment_ids": [file_id]},
        )
        latency = round((time.perf_counter() - started) * 1000)
        events = parse_sse(response.text)
        tokens = "".join(
            payload.get("text", "") for name, payload in events if name == "token"
        )
        ok = bool(tokens.strip())
        if mode == "mock":
            ok = ok and "已收到 1 张图片" in tokens
        return {
            "case": "vision_chat",
            "status": "passed" if ok else "failed",
            "latency_ms": latency,
            "answer_preview": tokens[:120],
            "events": [name for name, _ in events],
        }
    finally:
        await _delete_conversation(client, conversation_id)


async def case_image_only(client, mode: str) -> dict[str, Any]:
    conversation_id = await _create_conversation(client)
    try:
        file_id = await _upload_png(client, conversation_id)
        response = await client.post(
            f"/api/v1/conversations/{conversation_id}/messages/stream",
            json={"content": "", "attachment_ids": [file_id]},
        )
        events = parse_sse(response.text)
        ok = response.status_code == 200 and any(
            name == "token" for name, _ in events
        )
        return {
            "case": "image_only_message",
            "status": "passed" if ok else "failed",
            "http_status": response.status_code,
        }
    finally:
        await _delete_conversation(client, conversation_id)


async def case_image_generation(client, mode: str) -> dict[str, Any]:
    from app.core.config import get_settings

    settings = get_settings()
    if not settings.image_generation_enabled:
        return {"case": "image_generation", "status": "skipped", "reason": "未配置生图"}
    conversation_id = await _create_conversation(client)
    try:
        started = time.perf_counter()
        response = await client.post(
            f"/api/v1/conversations/{conversation_id}/messages/stream",
            json={"content": "一只下雪的森林里的小木屋，插画风", "mode": "image"},
        )
        latency = round((time.perf_counter() - started) * 1000)
        events = parse_sse(response.text)
        images = [payload for name, payload in events if name == "image"]
        ok = response.status_code == 200 and bool(images)
        served_ok = False
        if images:
            served = await client.get(f"/api/v1/files/{images[0]['file_id']}/content")
            served_ok = served.status_code == 200 and served.headers[
                "content-type"
            ].startswith("image/")
        return {
            "case": "image_generation",
            "status": "passed" if ok and served_ok else "failed",
            "latency_ms": latency,
            "images": len(images),
            "provider": settings.image_provider,
        }
    finally:
        await _delete_conversation(client, conversation_id)


async def run(mode: str) -> list[dict[str, Any]]:
    client = await _client()
    async with client:
        return [
            await case_vision(client, mode),
            await case_image_only(client, mode),
            await case_image_generation(client, mode),
        ]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("mock", "real"), default="mock")
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    if args.mode == "mock":
        # 必须在 import app / 读取 Settings 之前设置。
        os.environ["LLM_PROVIDER"] = "mock"
        os.environ["LLM_VISION_MODEL"] = "mock-vision"
        os.environ["IMAGE_PROVIDER"] = "mock"
        os.environ["IMAGE_MODEL"] = "mock-seedream"
        os.environ["MOCK_STREAM_DELAY_MS"] = "0"

    results = asyncio.run(run(args.mode))
    summary = {
        "mode": args.mode,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "results": results,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.output:
        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if all(item["status"] != "failed" for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
