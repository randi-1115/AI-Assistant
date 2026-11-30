"""系统提示词拼装顺序与上下文预算。"""

from __future__ import annotations

from app.ai.prompts.creation_modes import WRITING_MODE_PROMPT
from app.ai.prompts.system import AGENT_TOOL_PROMPT, BASE_SYSTEM_PROMPT
from app.core.config import get_settings
from app.services.chat_service import _compose_system_prompt, _context_budget


def test_memory_block_is_between_base_prompt_and_rag() -> None:
    prompt = _compose_system_prompt(
        memory_block="【关于用户的长期记忆】\n- 用户偏好中文",
        rag_block="RAG_BLOCK",
        agent_mode="auto",
        attachment_count=0,
    )
    assert prompt.index(BASE_SYSTEM_PROMPT) < prompt.index("【关于用户的长期记忆】")
    assert prompt.index("【关于用户的长期记忆】") < prompt.index("RAG_BLOCK")
    assert prompt.index("RAG_BLOCK") < prompt.index(AGENT_TOOL_PROMPT)


def test_writing_mode_prompt_comes_before_memory_and_rag() -> None:
    prompt = _compose_system_prompt(
        mode="write",
        memory_block="【关于用户的长期记忆】\n- 用户偏好中文",
        rag_block="RAG_BLOCK",
        agent_mode="off",
        attachment_count=0,
    )
    assert prompt.index(BASE_SYSTEM_PROMPT) < prompt.index(WRITING_MODE_PROMPT)
    assert prompt.index(WRITING_MODE_PROMPT) < prompt.index("【关于用户的长期记忆】")
    assert prompt.index("【关于用户的长期记忆】") < prompt.index("RAG_BLOCK")
    assert AGENT_TOOL_PROMPT not in prompt


def test_missing_memory_block_is_not_injected() -> None:
    prompt = _compose_system_prompt(
        memory_block=None,
        rag_block=None,
        agent_mode="off",
        attachment_count=0,
    )
    assert prompt == BASE_SYSTEM_PROMPT


def test_context_budget_shrinks_with_longer_prompt() -> None:
    settings = get_settings()
    short = _context_budget(
        settings, "short", search_mode="off", agent_mode="off"
    )
    long = _context_budget(
        settings, "x" * 100, search_mode="off", agent_mode="off"
    )
    assert short == settings.context_max_chars - len("short")
    assert long == settings.context_max_chars - 100
    assert long < short
