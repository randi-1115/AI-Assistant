"""帮我写作模式：提示词与 mode 规范化。"""

from __future__ import annotations

from app.ai.prompts.creation_modes import WRITING_MODE_PROMPT
from app.ai.prompts.system import BASE_SYSTEM_PROMPT, get_system_prompt
from app.services.chat_service import _normalize_chat_mode


def test_writing_prompt_contains_five_intents() -> None:
    prompt = get_system_prompt("write")
    assert BASE_SYSTEM_PROMPT in prompt
    assert WRITING_MODE_PROMPT in prompt
    for keyword in ("文章创作", "润色", "续写", "大纲", "总结"):
        assert keyword in prompt
    assert "翻译" not in prompt


def test_chat_and_inactive_modes_fall_back_to_base() -> None:
    assert get_system_prompt("chat") == BASE_SYSTEM_PROMPT
    assert get_system_prompt("polish") == BASE_SYSTEM_PROMPT
    assert get_system_prompt("translate") == BASE_SYSTEM_PROMPT
    assert get_system_prompt("unknown") == BASE_SYSTEM_PROMPT


def test_normalize_chat_mode() -> None:
    assert _normalize_chat_mode("chat") == "chat"
    assert _normalize_chat_mode("write") == "write"
    assert _normalize_chat_mode("polish") == "polish"
    assert _normalize_chat_mode("not-a-mode") == "chat"
    assert _normalize_chat_mode(None) == "chat"
