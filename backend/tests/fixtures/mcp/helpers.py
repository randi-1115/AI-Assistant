"""MCP 测试共享配置：启动本机 Python 的离线 fake server。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.core.config import Settings

BACKEND_DIR = Path(__file__).resolve().parents[3]
FAKE_SERVER = BACKEND_DIR / "tests" / "fixtures" / "mcp" / "fake_server.py"


def write_mcp_config(
    path: Path,
    *,
    allowed_tools: list[str] | None = None,
    allowed_resources: list[str] | None = None,
    allowed_prompts: list[str] | None = None,
) -> Path:
    payload = {
        "mcpServers": {
            "demo": {
                "command": sys.executable,
                "args": [str(FAKE_SERVER)],
                "cwd": str(BACKEND_DIR),
                "enabled": True,
                "allowed_tools": allowed_tools
                if allowed_tools is not None
                else ["echo", "add", "fail", "slow"],
                "allowed_resources": allowed_resources
                if allowed_resources is not None
                else ["demo://"],
                "allowed_prompts": allowed_prompts
                if allowed_prompts is not None
                else ["explain"],
                "timeout_seconds": 10,
                "description": "test fake server",
            }
        }
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def make_mcp_settings(config_path: Path, **overrides) -> Settings:
    values = {
        "_env_file": None,
        "database_url": "mysql+aiomysql://u:p@127.0.0.1:3306/db",
        "mcp_enabled": True,
        "mcp_servers_file": str(config_path),
        "tools_enabled": "",
    }
    values.update(overrides)
    return Settings(**values)
