"""提炼结果解析：严格 JSON、容错、去重、数量/长度上限。"""

from __future__ import annotations

from app.services.memory_selection import parse_extraction_response


def parse(raw: str, *, max_items: int = 3, max_chars: int = 500):
    return parse_extraction_response(
        raw, max_items=max_items, max_content_chars=max_chars
    )


def test_parses_object_shape() -> None:
    items = parse(
        '{"memories":[{"content":"用户偏好中文回答","category":"preference","importance":0.9}]}'
    )
    assert items is not None
    assert len(items) == 1
    assert items[0].content == "用户偏好中文回答"
    assert items[0].category == "preference"
    assert items[0].importance == 0.9


def test_parses_bare_array_and_code_fence() -> None:
    items = parse(
        '```json\n[{"content":"用户使用 Python","category":"fact","importance":0.6}]\n```'
    )
    assert items is not None
    assert [item.content for item in items] == ["用户使用 Python"]


def test_invalid_json_returns_none() -> None:
    assert parse("抱歉，我无法提取") is None
    assert parse('{"memories": [}') is None
    assert parse('{"other": []}') is None


def test_valid_empty_result_returns_empty_list() -> None:
    assert parse('{"memories": []}') == []


def test_invalid_items_are_dropped_and_category_falls_back() -> None:
    items = parse(
        '{"memories":['
        '{"content":"  用户偏好简洁  ","category":"unknown","importance":0.8},'
        '{"content":""},'
        '{"content":123},'
        '{"content":"用户目标","category":"goal"}'
        "]}"
    )
    assert items is not None
    assert [item.content for item in items] == ["用户偏好简洁", "用户目标"]
    assert items[0].category == "other"
    assert items[0].importance == 0.8
    assert items[1].importance == 0.5


def test_importance_is_clamped_and_content_truncated() -> None:
    items = parse(
        '{"memories":['
        '{"content":"' + "长" * 100 + '","category":"fact","importance":5},'
        '{"content":"短","category":"fact","importance":-2}'
        "]}",
        max_chars=10,
    )
    assert items is not None
    assert len(items[0].content) == 10
    assert items[0].importance == 1.0
    assert items[1].importance == 0.0


def test_response_dedupes_and_respects_max_items() -> None:
    items = parse(
        '{"memories":['
        '{"content":"用户使用 Python","category":"fact","importance":0.5},'
        '{"content":"用户使用 python。","category":"fact","importance":0.5},'
        '{"content":"用户喜欢猫","category":"preference","importance":0.5},'
        '{"content":"用户喜欢狗","category":"preference","importance":0.5}'
        "]}",
        max_items=2,
    )
    assert items is not None
    assert [item.content for item in items] == ["用户使用 Python", "用户喜欢猫"]
