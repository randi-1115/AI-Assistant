"""视觉附件收集的纯函数部分（不碰数据库/磁盘）。"""

from __future__ import annotations

from types import SimpleNamespace

from app.services.vision_service import (
    collect_message_image_ids,
    image_attachment_ids,
)


def message(role: str, mid: int, metadata: dict | None = None):
    return SimpleNamespace(
        id=mid, role=role, content="", status="complete", metadata_json=metadata
    )


def attachments(*entries) -> dict:
    return {"attachments": list(entries)}


def test_image_attachment_ids_only_keeps_kind_image() -> None:
    metadata = attachments(
        {"id": 1, "kind": "image", "name": "a.png"},
        {"id": 2, "kind": "document", "name": "a.txt"},
        {"id": "3", "kind": "image"},
        {"id": 4, "name": "legacy.png"},
        {"id": 5, "kind": "image"},
        "bad",
    )
    assert image_attachment_ids(metadata) == [1, 3, 5]


def test_image_attachment_ids_handles_bad_metadata() -> None:
    assert image_attachment_ids(None) == []
    assert image_attachment_ids({"attachments": "x"}) == []
    assert image_attachment_ids({"attachments": [{"id": -1, "kind": "image"}]}) == []


def test_collects_images_from_last_n_user_turns_newest_first() -> None:
    history = [
        message("user", 1, attachments({"id": 10, "kind": "image"})),
        message("assistant", 2),
        message("user", 3, attachments({"id": 11, "kind": "image"})),
        message("assistant", 4),
        message("user", 5, "no metadata"),
        message("assistant", 6),
        message("user", 7, attachments({"id": 12, "kind": "image"})),
    ]
    # 最近 2 条用户消息：id=7、id=5（没有图片），不会再往回到 id=3。
    assert collect_message_image_ids(history, max_turns=2) == {7: [12]}

    # 最近 3 条用户消息：id=7、5、3。
    assert collect_message_image_ids(history, max_turns=3) == {7: [12], 3: [11]}


def test_collect_respects_zero_turns() -> None:
    history = [message("user", 1, attachments({"id": 10, "kind": "image"}))]
    assert collect_message_image_ids(history, max_turns=0) == {}
