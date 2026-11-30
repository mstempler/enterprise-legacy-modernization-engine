"""Tests for LangGraph orchestration: typed state, routing, checkpoints, retries, budgets, and human gate."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from modernization.agents.base import AgentContext, BaseAgent
from modernization.config import ROOT, BudgetConfig, MissionConfig, ProviderConfig
from modernization.mcp.client import MCPToolGateway
from modernization.orchestration.graph import build_modernization_graph, initial_mission_state
from modernization.orchestration.runner import run_mission
from modernization.providers import DeterministicOfflineProvider


def _copy_baseline_tree(dst_root: Path) -> None:
    shutil.copytree(ROOT / "evidence", dst_root / "evidence")
    manifest = json.loads((ROOT / "evidence/baseline/original-sha256.json").read_text(encoding="ascii"))
    for rel in manifest:
        dst = dst_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dst)


def test_preflight_integrity_failure_halts_mission(tmp_path: Path):
    _copy_baseline_tree(tmp_path)
    (tmp_path / "legacy/cobol/DEBTBRW.cbl").write_text("TAMPERED\n", encoding="ascii")

    cfg = MissionConfig(
        repo_root=tmp_path,
        mcp_transport="inprocess",
        checkpoint_db=tmp_path / "ckpt.sqlite",
        evidence_dir=tmp_path / "phase3",
    )
    summary = run_mission(cfg, mission_id="test-tamper", export_artifacts=False)
    assert summary["paused_at_human_approval"] is False
    assert summary["status"] == "halted_error"
    assert summary["state"]["integrity_ok"] is False
    assert summary["state"]["discovery_report"] == {}


def test_budget_exhaustion_halts_graph_cleanly(tmp_path: Path):
    cfg = MissionConfig(
        repo_root=ROOT,
        mcp_transport="inprocess",
        checkpoint_db=tmp_path / "ckpt.sqlite",
        evidence_dir=tmp_path / "phase3",
        budget=BudgetConfig(max_steps=3, max_tool_calls=5, max_retries=1),
    )
    summary = run_mission(cfg, mission_id="test-budget", export_artifacts=False)
    assert summary["paused_at_human_approval"] is False
    assert summary["status"] == "halted_budget"
    assert summary["state"]["budget_exceeded"] is True


def test_bounded_verification_retry_recovers_and_reaches_human_gate(tmp_path: Path):
    class _FlakyThenPassVerification(BaseAgent):
        name = "verification"

        def __init__(self) -> None:
            self.calls = 0

        def run(self, state, ctx: AgentContext):
            self.calls += 1
            if self.calls == 1:
                return {
                    "integrity_ok": True,
                    "verification_report": {"passed": False, "failure_reasons": ["Simulated transient mismatch"]},
                }
            return {
                "integrity_ok": True,
                "verification_report": {"passed": True, "failure_reasons": []},
            }

    class _StubGov(BaseAgent):
        name = "governance"

        def run(self, state, ctx: AgentContext):
            return {
                "integrity_ok": True,
                "governance_report": {
                    "decision": "approve_for_human_gate",
                    "checks": [],
                    "threat_model": [],
                },
            }

    provider = DeterministicOfflineProvider()
    db_path = tmp_path / "retry.sqlite"
    with MCPToolGateway(repo_root=ROOT, transport="inprocess") as mcp:
        with SqliteSaver.from_conn_string(str(db_path)) as ckpt:
            graph = build_modernization_graph(
                mcp_gateway=mcp,
                provider=provider,
                checkpointer=ckpt,
                agents={"verification": _FlakyThenPassVerification(), "governance": _StubGov()},
            )
            init = initial_mission_state(
                "test-retry-pass",
                ["CUSTMNT", "DEBTBRW"],
                provider.name,
                "inprocess",
                BudgetConfig(max_steps=20, max_tool_calls=60, max_retries=2),
            )
            res = graph.invoke(init, config={"configurable": {"thread_id": "test-retry-pass"}})
            assert res["retry_counts"]["verification"] == 1
            assert "__interrupt__" in res
            assert res["verification_report"]["passed"] is True


def test_bounded_verification_retry_halts_after_max_retries(tmp_path: Path):
    class _AlwaysFailVerification(BaseAgent):
        name = "verification"

        def run(self, state, ctx: AgentContext):
            return {
                "integrity_ok": True,
                "verification_report": {"passed": False, "failure_reasons": ["Persistent failure"]},
            }

    provider = DeterministicOfflineProvider()
    db_path = tmp_path / "retry-fail.sqlite"
    with MCPToolGateway(repo_root=ROOT, transport="inprocess") as mcp:
        with SqliteSaver.from_conn_string(str(db_path)) as ckpt:
            graph = build_modernization_graph(
                mcp_gateway=mcp,
                provider=provider,
                checkpointer=ckpt,
                agents={"verification": _AlwaysFailVerification()},
            )
            init = initial_mission_state(
                "test-retry-fail",
                ["CUSTMNT", "DEBTBRW"],
                provider.name,
                "inprocess",
                BudgetConfig(max_steps=30, max_tool_calls=80, max_retries=1),
            )
            res = graph.invoke(init, config={"configurable": {"thread_id": "test-retry-fail"}})
            assert res["retry_counts"]["verification"] == 1
            assert res["status"] == "halted_error"
            assert "__interrupt__" not in res


def test_persistent_sqlite_checkpoint_and_human_gate_resume(tmp_path: Path):
    db_path = tmp_path / "persistent.sqlite"
    cfg = MissionConfig(
        repo_root=ROOT,
        mcp_transport="inprocess",
        checkpoint_db=db_path,
        evidence_dir=tmp_path / "phase3",
    )
    summary = run_mission(cfg, mission_id="thread-approve", export_artifacts=True)
    assert summary["paused_at_human_approval"] is True
    assert summary["status"] == "awaiting_human_approval"
    assert db_path.exists()

    # Reopen from persistent SQLite checkpoint in a fresh graph instance and resume approval.
    provider = DeterministicOfflineProvider()
    with MCPToolGateway(repo_root=ROOT, transport="inprocess") as mcp:
        with SqliteSaver.from_conn_string(str(db_path)) as ckpt:
            graph = build_modernization_graph(mcp_gateway=mcp, provider=provider, checkpointer=ckpt)
            tcfg = {"configurable": {"thread_id": "thread-approve"}}
            snap = graph.get_state(tcfg)
            assert snap.next == ("human_approval_gate",)
            resumed = graph.invoke(
                Command(resume={"approved": True, "reviewer": "lead-architect", "comment": "Approved for Phase 4"}),
                config=tcfg,
            )
            assert resumed["status"] == "approved_ready_for_phase4"
            assert resumed["human_approval"]["reviewer"] == "lead-architect"

    # Also test rejection path.
    summary_rej = run_mission(cfg, mission_id="thread-reject", export_artifacts=False)
    assert summary_rej["paused_at_human_approval"] is True
    with MCPToolGateway(repo_root=ROOT, transport="inprocess") as mcp:
        with SqliteSaver.from_conn_string(str(db_path)) as ckpt:
            graph = build_modernization_graph(mcp_gateway=mcp, provider=provider, checkpointer=ckpt)
            resumed_rej = graph.invoke(
                Command(resume={"approved": False, "reviewer": "security", "comment": "Hold for review"}),
                config={"configurable": {"thread_id": "thread-reject"}},
            )
            assert resumed_rej["status"] == "rejected"
