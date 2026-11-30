"""MCP 配置加载、占位符、cwd 与安全环境变量。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from app.mcp.config import (
    MCPConfigError,
    build_child_env,
    load_mcp_config,
    resolve_servers,
)


def test_load_and_resolve_placeholders_and_relative_cwd(tmp_path: Path) -> None:
    config_path = tmp_path / "mcp_servers.json"
    config_path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "demo": {
                        "command": "${PYTHON}",
                        "args": ["${BACKEND_DIR}/scripts/demo.py"],
                        "cwd": "subdir",
                        "env": {"DEMO_TOKEN": "x"},
                        "allowed_tools": ["echo"],
                        "allowed_resources": ["demo://"],
                        "allowed_prompts": ["explain"],
                        "timeout_seconds": 7,
                        "description": "demo",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    config = load_mcp_config(config_path)
    servers = resolve_servers(
        config, config_path=config_path, backend_dir=Path("C:/backend")
    )
    server = servers[0]

    assert server.name == "demo"
    assert server.command == sys.executable
    assert server.args == [f"{Path('C:/backend')}/scripts/demo.py"]
    assert server.cwd == str(tmp_path / "subdir")
    assert server.env["DEMO_TOKEN"] == "x"
    assert server.env["PYTHONIOENCODING"] == "utf-8"
    assert server.env["PYTHONUTF8"] == "1"
    assert server.allowed_tools == frozenset({"echo"})
    assert server.timeout_seconds == 7


def test_child_env_filters_backend_secrets(monkeypatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "secret")
    monkeypatch.setenv("DATABASE_URL", "mysql://secret")
    monkeypatch.setenv("PATH", "C:/bin")
    env = build_child_env({"EXTRA": "1"})
    assert "LLM_API_KEY" not in env
    assert "DATABASE_URL" not in env
    assert env["PATH"] == "C:/bin"
    assert env["EXTRA"] == "1"
    assert env["PYTHONIOENCODING"] == "utf-8"


def test_invalid_json_and_fields_raise_config_error(tmp_path: Path) -> None:
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not json", encoding="utf-8")
    with pytest.raises(MCPConfigError):
        load_mcp_config(bad_json)

    bad_field = tmp_path / "bad-field.json"
    bad_field.write_text(
        json.dumps({"mcpServers": {"demo": {"command": ""}}}), encoding="utf-8"
    )
    with pytest.raises(MCPConfigError):
        load_mcp_config(bad_field)

    missing = tmp_path / "missing.json"
    with pytest.raises(MCPConfigError):
        load_mcp_config(missing)


def test_empty_command_is_rejected(tmp_path: Path) -> None:
    config_path = tmp_path / "mcp_servers.json"
    config_path.write_text(
        json.dumps({"mcpServers": {"demo": {"command": "   "}}}), encoding="utf-8"
    )
    config = load_mcp_config(config_path)
    with pytest.raises(MCPConfigError):
        resolve_servers(config, config_path=config_path)
