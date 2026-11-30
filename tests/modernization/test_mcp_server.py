"""Tests for the Phase 3 read-only MCP server and path-jailed service."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from modernization.config import ROOT
from modernization.mcp.client import MCPToolGateway
from modernization.mcp.server import create_mcp_server
from modernization.mcp.service import RepositoryReadOnlyService


def test_mcp_server_registers_six_read_only_tools():
    server = create_mcp_server(ROOT)
    tools = {t.name: t for t in server._tool_manager.list_tools()}
    expected = {
        "repo_inventory",
        "inspect_source",
        "get_dependency_graph",
        "run_baseline_verification",
        "get_evidence",
        "verify_integrity",
    }
    assert expected.issubset(tools.keys())
    for name in expected:
        ann = tools[name].annotations
        assert ann is not None
        assert ann.read_only_hint is True
        assert ann.destructive_hint is False


def test_mcp_six_capabilities_via_gateway():
    with MCPToolGateway(repo_root=ROOT, transport="inprocess") as gw:
        assert set(gw.list_tools()) == {
            "repo_inventory",
            "inspect_source",
            "get_dependency_graph",
            "run_baseline_verification",
            "get_evidence",
            "verify_integrity",
        }

        inv = gw.call_tool("repo_inventory", {"category": "cobol"})
        assert inv["total_files"] == 2
        assert {f["path"] for f in inv["files"]} == {"legacy/cobol/CUSTMNT.cbl", "legacy/cobol/DEBTBRW.cbl"}

        src = gw.call_tool("inspect_source", {"path": "legacy/cobol/CUSTMNT.cbl", "start_line": 1, "end_line": 20})
        assert src["frozen"] is True
        assert src["start_line"] == 1
        assert src["end_line"] == 20
        assert "CUSTMNT" in src["lines"][1]["text"]

        dg = gw.call_tool("get_dependency_graph", {"programs": ["CUSTMNT", "DEBTBRW"]})
        assert dg["programs_scope"] == ["CUSTMNT", "DEBTBRW"]
        node_ids = {n["id"] for n in dg["nodes"]}
        assert {"CUSTMNT", "DEBTBRW", "PORT.CUSTOMER", "PORT.CARD_ACCOUNT", "COLLDB", "COLLPSB"}.issubset(node_ids)

        ev = gw.call_tool("get_evidence", {"artifact": "summary"})
        assert ev["frozen_artifacts_verified"] == 26
        assert ev["simulation_counts"]["passed"] == 34

        integ = gw.call_tool("verify_integrity")
        assert integ["integrity_ok"] is True
        assert integ["verified_count"] == 26

        ver = gw.call_tool("run_baseline_verification", {"backend": "simulation", "case": "C01"})
        assert ver["integrity_ok"] is True
        assert ver["suite"]["counts"]["passed"] == 1


def test_mcp_rejects_traversal_hidden_and_missing_paths():
    svc = RepositoryReadOnlyService(ROOT)
    with pytest.raises(ValueError):
        svc.inspect_source("../secret.txt")
    with pytest.raises(ValueError):
        svc.inspect_source("C:/Windows/System32/drivers/etc/hosts")
    with pytest.raises(ValueError):
        svc.inspect_source(".git/config")
    with pytest.raises(ValueError):
        svc.inspect_source(".venv/pyvenv.cfg")
    with pytest.raises(FileNotFoundError):
        svc.inspect_source("legacy/cobol/NONEXISTENT.cbl")


def test_verify_integrity_detects_tampering_on_copy(tmp_path: Path):
    shutil.copytree(ROOT / "evidence", tmp_path / "evidence")
    manifest = json.loads((ROOT / "evidence/baseline/original-sha256.json").read_text(encoding="ascii"))
    for rel in manifest:
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dst)

    svc = RepositoryReadOnlyService(tmp_path)
    assert svc.verify_integrity()["integrity_ok"] is True

    tampered = tmp_path / "legacy/cobol/CUSTMNT.cbl"
    tampered.write_text(tampered.read_text(encoding="ascii") + "\n", encoding="ascii")
    res = svc.verify_integrity()
    assert res["integrity_ok"] is False
    assert res["verified_count"] == 25
    assert res["mismatches"][0]["path"] == "legacy/cobol/CUSTMNT.cbl"
