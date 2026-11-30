"""Real MCP server and client gateway for read-only repository intelligence."""

from modernization.mcp.client import MCPToolGateway
from modernization.mcp.service import RepositoryReadOnlyService

__all__ = ["MCPToolGateway", "RepositoryReadOnlyService"]
