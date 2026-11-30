"""Real MCP server exposing read-only mainframe modernization tools via mcp.server.mcpserver."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from modernization.config import ROOT
from modernization.mcp.service import RepositoryReadOnlyService

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)


def create_mcp_server(repo_root: Path | None = None) -> MCPServer:
    """Create and configure the read-only MCPServer instance."""
    service = RepositoryReadOnlyService(repo_root=repo_root or ROOT)
    server = MCPServer(
        name="mainframe-modernization-mcp",
        instructions=(
            "Read-only MCP server for Phase 3 mainframe modernization discovery, "
            "source inspection, dependency analysis, baseline verification, evidence retrieval, "
            "and SHA-256 integrity checks."
        ),
    )

    @server.tool(
        name="repo_inventory",
        description="List repository artifacts with categories, sizes, and frozen-manifest status.",
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def repo_inventory(category: str | None = None) -> dict[str, Any]:
        return service.repo_inventory(category=category)

    @server.tool(
        name="inspect_source",
        description="Read-only, line-bounded, path-jailed source inspection for allowed repository files.",
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def inspect_source(path: str, start_line: int = 1, end_line: int = 200) -> dict[str, Any]:
        return service.inspect_source(path=path, start_line=start_line, end_line=end_line)

    @server.tool(
        name="get_dependency_graph",
        description="Retrieve deterministic dependency graph across COBOL, BMS, copybooks, DB2, IMS, and JCL.",
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def get_dependency_graph(programs: list[str] | None = None) -> dict[str, Any]:
        return service.get_dependency_graph(programs=programs)

    @server.tool(
        name="run_baseline_verification",
        description="Execute controlled read-only baseline simulation and mutation verification.",
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def run_baseline_verification(backend: str = "simulation", case: str | None = None) -> dict[str, Any]:
        return service.run_baseline_verification(backend=backend, case=case)

    @server.tool(
        name="get_evidence",
        description="Retrieve verified baseline evidence artifacts (summary, audit, results, traceability, reproducibility, sha256).",
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def get_evidence(artifact: str = "summary") -> dict[str, Any]:
        return service.get_evidence(artifact=artifact)

    @server.tool(
        name="verify_integrity",
        description="Verify SHA-256 checksums of all 26 frozen legacy baseline artifacts.",
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def verify_integrity() -> dict[str, Any]:
        return service.verify_integrity()

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Phase 3 read-only MCP server.")
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    args = parser.parse_args()
    server = create_mcp_server(repo_root=args.repo_root)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
