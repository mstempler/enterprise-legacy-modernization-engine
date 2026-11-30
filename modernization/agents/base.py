"""Shared agent base, MCP budget tracker, and execution context."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from modernization.mcp.client import MCPToolGateway
from modernization.providers.base import AnalysisProvider


class BudgetExhaustedError(RuntimeError):
    """Raised when an agent would exceed the mission tool-call or step budget."""


@dataclass
class AgentContext:
    """Runtime dependencies and mutable budget counters passed to each agent execution."""

    mcp: MCPToolGateway
    provider: AnalysisProvider
    tool_calls_used: int
    max_tool_calls: int
    calls_made: list[dict[str, Any]] = field(default_factory=list)

    def call_mcp(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.tool_calls_used >= self.max_tool_calls:
            raise BudgetExhaustedError(
                f"Tool-call budget exhausted ({self.tool_calls_used}/{self.max_tool_calls}) before {tool_name}"
            )
        self.tool_calls_used += 1
        result = self.mcp.call_tool(tool_name, arguments)
        self.calls_made.append({"tool": tool_name, "arguments": arguments or {}})
        return result


class BaseAgent:
    """Base class for all six specialized Phase 3 agents."""

    name: str = "base"

    def run(self, state: dict[str, Any], ctx: AgentContext) -> dict[str, Any]:
        raise NotImplementedError
