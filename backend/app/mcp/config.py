"""MCP server 配置加载与安全解析。

配置文件是 operator 控制的，不等同于模型输入：command/args 只在进程启动时
使用，模型永远不能提供或修改。子进程环境只取安全 allowlist，避免把 LLM/DB/
搜索密钥泄露给第三方 MCP server。
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import BACKEND_DIR, Settings


class MCPConfigError(ValueError):
    """配置不可用；消息只包含路径/字段，不包含文件内容。"""


class MCPServerConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    command: str = Field(min_length=1)
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    cwd: str | None = None
    enabled: bool = True
    allowed_tools: list[str] = Field(default_factory=list)
    allowed_resources: list[str] = Field(default_factory=list)
    allowed_prompts: list[str] = Field(default_factory=list)
    timeout_seconds: float | None = Field(default=None, gt=0)
    description: str | None = None


class MCPConfig(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    mcp_servers: dict[str, MCPServerConfig] = Field(
        default_factory=dict, alias="mcpServers"
    )


@dataclass(frozen=True, slots=True)
class ResolvedMCPServer:
    name: str
    command: str
    args: list[str]
    env: dict[str, str]
    cwd: str | None
    enabled: bool
    allowed_tools: frozenset[str]
    allowed_resources: tuple[str, ...]
    allowed_prompts: frozenset[str]
    timeout_seconds: float | None
    description: str | None = None


# 只放启动 Node/Python/npx 所需的环境变量；绝不继承后端业务密钥。
SAFE_ENV_KEYS = frozenset(
    {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "TMPDIR",
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "COMSPEC",
        "PATHEXT",
        "HOMEDRIVE",
        "HOMEPATH",
        "PROGRAMFILES",
        "PROGRAMDATA",
        "SYSTEMDRIVE",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
    }
)


def default_config_path(settings: Settings) -> Path:
    path = Path(settings.mcp_servers_file).expanduser()
    if not path.is_absolute():
        path = BACKEND_DIR / path
    return path


def _expand_placeholders(value: str, backend_dir: Path) -> str:
    return value.replace("${PYTHON}", sys.executable).replace(
        "${BACKEND_DIR}", str(backend_dir)
    )


def build_child_env(extra: dict[str, str]) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in SAFE_ENV_KEYS and value
    }
    env.update({str(key): str(value) for key, value in extra.items()})
    # 这台 Windows 的 locale 是 cp936；MCP 协议固定 UTF-8，必须显式覆盖。
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def load_mcp_config(path: Path) -> MCPConfig:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MCPConfigError(f"读取 MCP 配置失败：{path}（{type(exc).__name__}）") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MCPConfigError(
            f"MCP 配置不是合法 JSON：{path}（line {exc.lineno}）"
        ) from exc
    try:
        return MCPConfig.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0] if exc.errors() else {}
        location = ".".join(str(item) for item in first.get("loc", ())) or "root"
        raise MCPConfigError(
            f"MCP 配置字段不合法：{path}（{location}: {first.get('msg', 'invalid')}）"
        ) from exc


def resolve_servers(
    config: MCPConfig,
    *,
    config_path: Path,
    backend_dir: Path = BACKEND_DIR,
) -> list[ResolvedMCPServer]:
    resolved: list[ResolvedMCPServer] = []
    for name, server in config.mcp_servers.items():
        command = _expand_placeholders(server.command, backend_dir).strip()
        if not command:
            raise MCPConfigError(f"MCP server {name!r} 的 command 为空")
        args = [_expand_placeholders(arg, backend_dir) for arg in server.args]
        cwd: str | None = None
        if server.cwd:
            expanded_cwd = _expand_placeholders(server.cwd, backend_dir)
            path = Path(expanded_cwd).expanduser()
            if not path.is_absolute():
                path = config_path.parent / path
            cwd = str(path)
        resolved.append(
            ResolvedMCPServer(
                name=name,
                command=command,
                args=args,
                env=build_child_env(server.env),
                cwd=cwd,
                enabled=server.enabled,
                allowed_tools=frozenset(server.allowed_tools),
                allowed_resources=tuple(server.allowed_resources),
                allowed_prompts=frozenset(server.allowed_prompts),
                timeout_seconds=server.timeout_seconds,
                description=server.description,
            )
        )
    return resolved
