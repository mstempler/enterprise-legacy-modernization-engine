"""MCP client gateway supporting real stdio transport and fast in-process calls."""
from __future__ import annotations

import asyncio
import json
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from threading import Thread
from typing import Any, Literal

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from modernization.config import ROOT
from modernization.mcp.service import RepositoryReadOnlyService


class _StdioMCPBridge:
    """Runs an async MCP stdio ClientSession on a dedicated background event loop thread."""

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: Thread | None = None
        self._session: ClientSession | None = None
        self._stack: AsyncExitStack | None = None
        self._ready_exc: BaseException | None = None

    def start(self) -> None:
        started = asyncio.Event() if False else __import__("threading").Event()

        async def _lifecycle() -> None:
            self._stop_event = asyncio.Event()
            try:
                await self._connect()
                started.set()
                await self._stop_event.wait()
            except BaseException as exc:
                self._ready_exc = exc
                started.set()
                raise
            finally:
                await self._disconnect()

        def _worker() -> None:
            loop = asyncio.new_event_loop()
            self._loop = loop
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(_lifecycle())
            except BaseException as exc:
                self._ready_exc = exc
                started.set()
            finally:
                loop.close()

        self._thread = Thread(target=_worker, daemon=True)
        self._thread.start()
        started.wait(timeout=30)
        if self._ready_exc is not None:
            raise RuntimeError(f"Failed to start MCP stdio server: {self._ready_exc}") from self._ready_exc
        if self._session is None:
            raise RuntimeError("Timed out starting MCP stdio server")

    async def _connect(self) -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-B", "-m", "modernization.mcp.server", "--repo-root", str(self.repo_root)],
            cwd=str(self.repo_root),
        )
        self._stack = AsyncExitStack()
        read_stream, write_stream = await self._stack.enter_async_context(stdio_client(params))
        self._session = await self._stack.enter_async_context(ClientSession(read_stream, write_stream))
        await self._session.initialize()

    async def _disconnect(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()
            self._stack = None
        self._session = None

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._loop is None or self._session is None:
            raise RuntimeError("MCP stdio bridge is not connected")
        fut = asyncio.run_coroutine_threadsafe(
            self._call_tool_async(name, arguments or {}),
            self._loop,
        )
        return fut.result(timeout=90)

    def list_tools(self) -> list[str]:
        if self._loop is None or self._session is None:
            raise RuntimeError("MCP stdio bridge is not connected")
        fut = asyncio.run_coroutine_threadsafe(self._session.list_tools(), self._loop)
        result = fut.result(timeout=30)
        return [tool.name for tool in result.tools]

    async def _call_tool_async(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        assert self._session is not None
        result = await self._session.call_tool(name, arguments)
        if getattr(result, "isError", False):
            msg = "".join(getattr(c, "text", str(c)) for c in getattr(result, "content", []))
            raise RuntimeError(f"MCP tool {name!r} failed: {msg}")
        structured = getattr(result, "structuredContent", None)
        if isinstance(structured, dict):
            return structured
        for item in getattr(result, "content", []):
            text = getattr(item, "text", None)
            if text:
                return json.loads(text)
        return {}

    def close(self) -> None:
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._stop_event.set)
        if self._thread is not None:
            self._thread.join(timeout=30)
            if self._thread.is_alive():
                raise RuntimeError("MCP shutdown timed out")
        if self._ready_exc is not None:
            raise RuntimeError("MCP lifecycle failed") from self._ready_exc


class MCPToolGateway:
    """Unified gateway used by all Phase 3 agents to invoke MCP tools."""

    def __init__(
        self,
        repo_root: Path | None = None,
        transport: Literal["stdio", "inprocess"] = "stdio",
    ) -> None:
        self.repo_root = (repo_root or ROOT).resolve()
        self.transport = transport
        self._service = RepositoryReadOnlyService(self.repo_root)
        self._bridge: _StdioMCPBridge | None = None
        self.call_log: list[dict[str, Any]] = []

    def __enter__(self) -> MCPToolGateway:
        if self.transport == "stdio":
            self._bridge = _StdioMCPBridge(self.repo_root)
            self._bridge.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._bridge is not None:
            self._bridge.close()
            self._bridge = None

    def list_tools(self) -> list[str]:
        if self._bridge is not None:
            return self._bridge.list_tools()
        return [
            "repo_inventory",
            "inspect_source",
            "get_dependency_graph",
            "run_baseline_verification",
            "get_evidence",
            "verify_integrity",
        ]

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = arguments or {}
        if self._bridge is not None:
            output = self._bridge.call_tool(name, args)
        else:
            handlers = {
                "repo_inventory": self._service.repo_inventory,
                "inspect_source": self._service.inspect_source,
                "get_dependency_graph": self._service.get_dependency_graph,
                "run_baseline_verification": self._service.run_baseline_verification,
                "get_evidence": self._service.get_evidence,
                "verify_integrity": self._service.verify_integrity,
            }
            if name not in handlers:
                raise KeyError(f"Unknown MCP tool {name!r}")
            output = handlers[name](**args)
        self.call_log.append({"tool": name, "arguments": args, "transport": self.transport})
        return output
