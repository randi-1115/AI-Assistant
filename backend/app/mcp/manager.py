"""MCP Stdio 进程管理与调用。

每个 server 一个专用 worker 任务，独占 SDK 的 `stdio_client`/`ClientSession`
上下文；外部请求通过队列进入 worker，worker 串行执行并回填 future。这样：
- 不会在请求任务里进出 anyio cancel scope；
- 同一 server 的调用天然串行；
- shutdown 时能统一终止子进程并 fail 掉未完成的调用。
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError
from mcp.types import Prompt, Resource, Tool as MCPTool
from pydantic import AnyUrl

from app.core.config import Settings, get_settings
from app.mcp.config import (
    MCPConfigError,
    ResolvedMCPServer,
    default_config_path,
    load_mcp_config,
    resolve_servers,
)
from app.mcp.errors import (
    MCPCallFailed,
    MCPNotAllowed,
    MCPProtocolError,
    MCPUnavailable,
)
from app.mcp.naming import build_tool_name

logger = logging.getLogger(__name__)

ServerState = Literal["disabled", "starting", "ready", "failed", "stopped"]

MAX_DESCRIPTION_CHARS = 1500
MAX_ERROR_CHARS = 500
MAX_PAGES = 100


def _safe_error(exc: BaseException) -> str:
    message = str(exc).strip() or type(exc).__name__
    return message[:MAX_ERROR_CHARS]


@dataclass(slots=True)
class MCPToolSpec:
    server: str
    original_name: str
    model_name: str
    description: str
    input_schema: dict[str, Any]
    timeout_seconds: float | None = None


@dataclass(slots=True)
class MCPResourceSpec:
    server: str
    uri: str
    name: str
    description: str | None = None
    mime_type: str | None = None


@dataclass(slots=True)
class MCPPromptSpec:
    server: str
    name: str
    description: str | None = None
    arguments: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class _Command:
    future: asyncio.Future[Any]
    method: str
    payload: dict[str, Any]


class _ServerWorker:
    def __init__(self, spec: ResolvedMCPServer, settings: Settings) -> None:
        self.spec = spec
        self.settings = settings
        self.state: ServerState = "starting"
        self.error: str | None = None
        self.tools: list[MCPToolSpec] = []
        self.resources: list[MCPResourceSpec] = []
        self.prompts: list[MCPPromptSpec] = []
        self.supports_resources = False
        self.supports_prompts = False
        self._queue: asyncio.Queue[_Command | None] = asyncio.Queue()
        self._ready = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    @property
    def timeout_seconds(self) -> float:
        if self.spec.timeout_seconds is not None:
            return min(self.spec.timeout_seconds, self.settings.mcp_call_timeout_seconds)
        return self.settings.mcp_call_timeout_seconds

    async def start(self) -> None:
        self._task = asyncio.create_task(
            self._run(), name=f"mcp-server-{self.spec.name}"
        )
        try:
            await asyncio.wait_for(
                self._ready.wait(), timeout=self.settings.mcp_startup_timeout_seconds
            )
        except TimeoutError as exc:
            self.state = "failed"
            self.error = "MCP server 启动超时"
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001 - 清理路径
                pass
            raise MCPUnavailable(self.error) from exc
        if self.state != "ready":
            raise MCPUnavailable(self.error or "MCP server 启动失败")

    async def stop(self) -> None:
        if self._task is None:
            self.state = "stopped"
            return
        if not self._task.done():
            await self._queue.put(None)
        try:
            await asyncio.wait_for(self._task, timeout=5.0)
        except TimeoutError:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001 - 清理路径
                pass
        except Exception as exc:  # noqa: BLE001 - stop 不能把异常抛给 lifespan
            logger.warning("停止 MCP server 时出现异常 name=%s error=%s", self.spec.name, _safe_error(exc))
        self.state = "stopped"

    async def request(self, method: str, **payload: Any) -> Any:
        if self.state != "ready":
            raise MCPUnavailable(self.error or f"MCP server {self.spec.name} 不可用")
        loop = asyncio.get_running_loop()
        future: asyncio.Future[Any] = loop.create_future()
        await self._queue.put(_Command(future=future, method=method, payload=payload))
        return await future

    async def _run(self) -> None:
        params = StdioServerParameters(
            command=self.spec.command,
            args=list(self.spec.args),
            env=dict(self.spec.env),
            cwd=self.spec.cwd,
            encoding="utf-8",
            encoding_error_handler="strict",
        )
        try:
            async with stdio_client(params, errlog=sys.stderr) as (read, write):
                async with ClientSession(read, write) as session:
                    initialized = await session.initialize()
                    await self._discover(session, initialized)
                    self.state = "ready"
                    self._ready.set()
                    while True:
                        command = await self._queue.get()
                        if command is None:
                            break
                        await self._handle_command(session, command)
            if self.state != "failed":
                self.state = "stopped"
        except asyncio.CancelledError:
            self.state = "stopped"
            self._fail_pending(MCPUnavailable("MCP server 已停止"))
            raise
        except Exception as exc:  # noqa: BLE001 - 不能把子进程错误抛进聊天
            self.state = "failed"
            self.error = _safe_error(exc)
            logger.exception(
                "MCP server 异常退出 name=%s error=%s", self.spec.name, self.error
            )
            self._fail_pending(MCPUnavailable(self.error))
        finally:
            self._ready.set()

    async def _handle_command(self, session: ClientSession, command: _Command) -> None:
        if command.future.cancelled():
            return
        try:
            result = await asyncio.wait_for(
                self._dispatch(session, command.method, command.payload),
                timeout=self.timeout_seconds,
            )
            if not command.future.cancelled():
                command.future.set_result(result)
        except TimeoutError:
            if not command.future.cancelled():
                command.future.set_exception(TimeoutError("MCP 调用超时"))
        except McpError as exc:
            if not command.future.cancelled():
                command.future.set_exception(
                    MCPCallFailed(_safe_error(exc))
                )
        except (
            anyio.BrokenResourceError,
            anyio.ClosedResourceError,
            anyio.EndOfStream,
            OSError,
        ) as exc:
            if not command.future.cancelled():
                command.future.set_exception(MCPUnavailable(_safe_error(exc)))
            raise
        except Exception as exc:  # noqa: BLE001
            if not command.future.cancelled():
                command.future.set_exception(MCPProtocolError(_safe_error(exc)))

    async def _dispatch(
        self, session: ClientSession, method: str, payload: dict[str, Any]
    ) -> Any:
        if method == "call_tool":
            return await session.call_tool(
                payload["name"], payload.get("arguments") or {}
            )
        if method == "list_resources":
            return await self._list_all_resources(session)
        if method == "read_resource":
            return await session.read_resource(AnyUrl(payload["uri"]))
        if method == "list_prompts":
            return await self._list_all_prompts(session)
        if method == "get_prompt":
            return await session.get_prompt(
                payload["name"], payload.get("arguments")
            )
        raise MCPProtocolError(f"未知 MCP 方法：{method}")

    async def _discover(self, session: ClientSession, initialized: Any) -> None:
        capabilities = getattr(initialized, "capabilities", None)
        self.supports_resources = bool(getattr(capabilities, "resources", None))
        self.supports_prompts = bool(getattr(capabilities, "prompts", None))

        tools = await self._list_all_tools(session)
        for tool in tools:
            if self.spec.allowed_tools and tool.name not in self.spec.allowed_tools:
                continue
            schema = self._normalize_schema(tool.inputSchema)
            if schema is None:
                logger.warning(
                    "跳过 MCP 工具：inputSchema 不是 object 或过大 server=%s tool=%s",
                    self.spec.name,
                    tool.name,
                )
                continue
            description = (tool.description or "").strip()
            if not description:
                description = f"MCP tool {tool.name} from {self.spec.name}"
            self.tools.append(
                MCPToolSpec(
                    server=self.spec.name,
                    original_name=tool.name,
                    model_name="",
                    description=description[:MAX_DESCRIPTION_CHARS],
                    input_schema=schema,
                    timeout_seconds=self.spec.timeout_seconds,
                )
            )
            if len(self.tools) >= self.settings.mcp_max_tools:
                break

        if self.supports_resources:
            try:
                resources = await self._list_all_resources(session)
            except Exception as exc:  # noqa: BLE001 - 资源失败不拖垮工具
                logger.warning(
                    "MCP 资源列表失败 name=%s error=%s", self.spec.name, _safe_error(exc)
                )
                resources = []
            for resource in resources:
                uri = str(resource.uri)
                if self.spec.allowed_resources and not any(
                    uri.startswith(prefix) for prefix in self.spec.allowed_resources
                ):
                    continue
                self.resources.append(
                    MCPResourceSpec(
                        server=self.spec.name,
                        uri=uri,
                        name=resource.name or uri,
                        description=resource.description,
                        mime_type=resource.mimeType,
                    )
                )

        if self.supports_prompts:
            try:
                prompts = await self._list_all_prompts(session)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "MCP prompt 列表失败 name=%s error=%s", self.spec.name, _safe_error(exc)
                )
                prompts = []
            for prompt in prompts:
                if self.spec.allowed_prompts and prompt.name not in self.spec.allowed_prompts:
                    continue
                arguments = [
                    {
                        "name": item.name,
                        "description": item.description,
                        "required": bool(item.required),
                    }
                    for item in (prompt.arguments or [])
                ]
                self.prompts.append(
                    MCPPromptSpec(
                        server=self.spec.name,
                        name=prompt.name,
                        description=prompt.description,
                        arguments=arguments,
                    )
                )

    def _normalize_schema(self, schema: Any) -> dict[str, Any] | None:
        if not isinstance(schema, dict):
            return None
        if schema.get("type") not in (None, "object"):
            return None
        normalized = dict(schema)
        normalized["type"] = "object"
        normalized.setdefault("properties", {})
        try:
            size = len(json.dumps(normalized, ensure_ascii=False, default=str))
        except (TypeError, ValueError):
            return None
        if size > self.settings.mcp_max_schema_chars:
            return None
        return normalized

    @staticmethod
    async def _list_all_tools(session: ClientSession) -> list[MCPTool]:
        tools: list[MCPTool] = []
        cursor: str | None = None
        for _ in range(MAX_PAGES):
            result = await session.list_tools(cursor=cursor)
            tools.extend(result.tools)
            cursor = result.nextCursor
            if not cursor:
                break
        return tools

    @staticmethod
    async def _list_all_resources(session: ClientSession) -> list[Resource]:
        resources: list[Resource] = []
        cursor: str | None = None
        for _ in range(MAX_PAGES):
            result = await session.list_resources(cursor=cursor)
            resources.extend(result.resources)
            cursor = result.nextCursor
            if not cursor:
                break
        return resources

    @staticmethod
    async def _list_all_prompts(session: ClientSession) -> list[Prompt]:
        prompts: list[Prompt] = []
        cursor: str | None = None
        for _ in range(MAX_PAGES):
            result = await session.list_prompts(cursor=cursor)
            prompts.extend(result.prompts)
            cursor = result.nextCursor
            if not cursor:
                break
        return prompts

    def _fail_pending(self, error: Exception) -> None:
        while True:
            try:
                command = self._queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            if command is None:
                continue
            if not command.future.done():
                command.future.set_exception(error)


class MCPManager:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        config_path: Path | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.config_path = config_path or default_config_path(self.settings)
        self.config_error: str | None = None
        self.servers: dict[str, _ServerWorker] = {}
        self._resolved: dict[str, ResolvedMCPServer] = {}
        self._all_tools: list[MCPToolSpec] = []
        self._started = False

    @property
    def enabled(self) -> bool:
        return self.settings.mcp_enabled

    @property
    def has_tools(self) -> bool:
        return bool(self._all_tools) or self.has_resource_meta or self.has_prompt_meta

    @property
    def has_resource_meta(self) -> bool:
        return any(
            worker.state == "ready" and worker.supports_resources
            for worker in self.servers.values()
        )

    @property
    def has_prompt_meta(self) -> bool:
        return any(
            worker.state == "ready" and worker.supports_prompts
            for worker in self.servers.values()
        )

    async def start(self) -> None:
        if self._started:
            return
        self.servers = {}
        self._all_tools = []
        self.config_error = None
        try:
            config = load_mcp_config(self.config_path)
            resolved = resolve_servers(config, config_path=self.config_path)
        except MCPConfigError as exc:
            self._started = True
            # MCP 关闭时配置文件缺失/损坏不是错误；启用时才暴露给状态页。
            if self.settings.mcp_enabled:
                self.config_error = str(exc)
                logger.warning("MCP 配置不可用：%s", self.config_error)
            return

        if len(resolved) > self.settings.mcp_max_servers:
            logger.warning(
                "MCP server 数量超过 MCP_MAX_SERVERS=%s，忽略后面的配置",
                self.settings.mcp_max_servers,
            )
            resolved = resolved[: self.settings.mcp_max_servers]

        self._resolved = {server.name: server for server in resolved}
        if not self.settings.mcp_enabled:
            self._started = True
            return

        enabled = [server for server in resolved if server.enabled]
        for server in enabled:
            self.servers[server.name] = _ServerWorker(server, self.settings)
        if self.servers:
            results = await asyncio.gather(
                *(worker.start() for worker in self.servers.values()),
                return_exceptions=True,
            )
            for name, result in zip(self.servers, results):
                if isinstance(result, BaseException):
                    logger.warning("MCP server 启动失败 name=%s error=%s", name, _safe_error(result))

        self._assign_model_names()
        self._started = True

    async def stop(self) -> None:
        if not self._started:
            return
        if self.servers:
            await asyncio.gather(
                *(worker.stop() for worker in self.servers.values()),
                return_exceptions=True,
            )
        self._all_tools = []
        self._started = False

    def tools(self) -> list[MCPToolSpec]:
        return list(self._all_tools)

    def server_names(self) -> list[str]:
        return [name for name, worker in self.servers.items() if worker.state == "ready"]

    def server_spec(self, name: str) -> ResolvedMCPServer | None:
        return self._resolved.get(name)

    def is_server_ready(self, name: str) -> bool:
        worker = self.servers.get(name)
        return worker is not None and worker.state == "ready"

    def unavailable_reason(self, name: str) -> str | None:
        worker = self.servers.get(name)
        if worker is None:
            return "MCP server 未启用"
        if worker.state != "ready":
            return worker.error or f"MCP server {name} 当前不可用"
        return None

    async def call_tool(
        self, server: str, tool: str, arguments: dict[str, Any]
    ) -> Any:
        worker = self._ready_worker(server)
        spec = self._resolved.get(server)
        if spec and spec.allowed_tools and tool not in spec.allowed_tools:
            raise MCPNotAllowed(
                f"MCP 工具未授权：{server}/{tool}", code="mcp_tool_not_allowed"
            )
        return await worker.request("call_tool", name=tool, arguments=arguments)

    async def list_resources(self, server: str) -> list[MCPResourceSpec]:
        worker = self._ready_worker(server)
        raw = await worker.request("list_resources")
        spec = self._resolved.get(server)
        prefixes = spec.allowed_resources if spec else ()
        items: list[MCPResourceSpec] = []
        for resource in raw:
            uri = str(resource.uri)
            if prefixes and not any(uri.startswith(prefix) for prefix in prefixes):
                continue
            items.append(
                MCPResourceSpec(
                    server=server,
                    uri=uri,
                    name=resource.name or uri,
                    description=resource.description,
                    mime_type=resource.mimeType,
                )
            )
        return items

    async def read_resource(self, server: str, uri: str) -> Any:
        worker = self._ready_worker(server)
        spec = self._resolved.get(server)
        if spec and spec.allowed_resources and not any(
            uri.startswith(prefix) for prefix in spec.allowed_resources
        ):
            raise MCPNotAllowed(
                f"MCP 资源未授权：{uri}", code="mcp_resource_not_allowed"
            )
        return await worker.request("read_resource", uri=uri)

    async def list_prompts(self, server: str) -> list[MCPPromptSpec]:
        worker = self._ready_worker(server)
        raw = await worker.request("list_prompts")
        spec = self._resolved.get(server)
        allowed = spec.allowed_prompts if spec else frozenset()
        items: list[MCPPromptSpec] = []
        for prompt in raw:
            if allowed and prompt.name not in allowed:
                continue
            arguments = [
                {
                    "name": item.name,
                    "description": item.description,
                    "required": bool(item.required),
                }
                for item in (prompt.arguments or [])
            ]
            items.append(
                MCPPromptSpec(
                    server=server,
                    name=prompt.name,
                    description=prompt.description,
                    arguments=arguments,
                )
            )
        return items

    async def get_prompt(
        self, server: str, name: str, arguments: dict[str, str] | None
    ) -> Any:
        worker = self._ready_worker(server)
        spec = self._resolved.get(server)
        if spec and spec.allowed_prompts and name not in spec.allowed_prompts:
            raise MCPNotAllowed(
                f"MCP prompt 未授权：{server}/{name}",
                code="mcp_prompt_not_allowed",
            )
        return await worker.request("get_prompt", name=name, arguments=arguments)

    def status(self) -> dict[str, Any]:
        servers: list[dict[str, Any]] = []
        for name, spec in self._resolved.items():
            worker = self.servers.get(name)
            if not spec.enabled:
                state: ServerState = "disabled"
            elif worker is None:
                state = "disabled" if not self.settings.mcp_enabled else "stopped"
            else:
                state = worker.state
            exposed = (
                [tool for tool in worker.tools if tool.model_name]
                if worker
                else []
            )
            servers.append(
                {
                    "name": name,
                    "state": state,
                    "description": spec.description,
                    "tool_count": len(exposed),
                    "resource_count": len(worker.resources) if worker else 0,
                    "prompt_count": len(worker.prompts) if worker else 0,
                    "tools": [tool.original_name for tool in exposed],
                    "error": worker.error if worker else None,
                }
            )
        return {
            "enabled": self.settings.mcp_enabled,
            "config_error": self.config_error,
            "servers": servers,
        }

    def _ready_worker(self, server: str) -> _ServerWorker:
        worker = self.servers.get(server)
        if worker is None or worker.state != "ready":
            raise MCPUnavailable(
                self.unavailable_reason(server) or f"MCP server {server} 不可用"
            )
        return worker

    def _assign_model_names(self) -> None:
        used: set[str] = set()
        selected: list[MCPToolSpec] = []
        for worker in self.servers.values():
            if worker.state != "ready":
                continue
            for spec in worker.tools:
                if len(selected) >= self.settings.mcp_max_tools:
                    break
                try:
                    spec.model_name = build_tool_name(
                        spec.server, spec.original_name, used
                    )
                except ValueError as exc:
                    logger.warning("跳过 MCP 工具命名：%s", exc)
                    continue
                selected.append(spec)
        self._all_tools = selected


_manager: MCPManager | None = None


def get_mcp_manager() -> MCPManager:
    global _manager
    if _manager is None:
        _manager = MCPManager(get_settings())
    return _manager


def reset_mcp_manager() -> None:
    """测试辅助：丢掉进程级 singleton。"""
    global _manager
    _manager = None
