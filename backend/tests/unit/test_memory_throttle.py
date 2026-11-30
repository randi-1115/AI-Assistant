"""提炼节流：消息数、时间间隔、默认开启。"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.services.memory_selection import is_extraction_due

NOW = datetime(2026, 11, 28, 12, 0, 0)


def due(**overrides) -> bool:
    params = {
        "enabled": True,
        "now": NOW,
        "last_extracted_at": None,
        "new_user_messages": 2,
        "min_messages": 2,
        "min_interval": 60,
    }
    params.update(overrides)
    return is_extraction_due(**params)


def test_disabled_never_extracts() -> None:
    assert not due(enabled=False)
    assert not due(enabled=False, last_extracted_at=None, new_user_messages=99)


def test_message_threshold() -> None:
    assert not due(new_user_messages=1)
    assert due(new_user_messages=2)


def test_no_previous_extraction_is_due() -> None:
    assert due(last_extracted_at=None)


def test_interval_threshold() -> None:
    assert not due(last_extracted_at=NOW - timedelta(seconds=59))
    assert due(last_extracted_at=NOW - timedelta(seconds=60))
    assert due(last_extracted_at=NOW - timedelta(minutes=10))
