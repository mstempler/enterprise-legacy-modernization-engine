"""Tests for provider independence and all six specialized Phase 3 agents."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from modernization.agents import (
    AgentContext,
    DiscoveryDependencyAgent,
    GovernanceSecurityAgent,
    MigrationPlanningAgent,
    SemanticRulesAgent,
    TargetArchitectureAgent,
    VerificationAgent,
)
from modernization.config import ROOT
from modernization.mcp.client import MCPToolGateway
from modernization.providers import (
    DeterministicOfflineProvider,
    PaidProviderBlockedError,
    ProviderRegistry,
    ProviderRequest,
    ProviderResponse,
)


class _DummyPaidProvider:
    name = "paid-cloud-llm"
    is_offline = False
    is_paid = True

    def synthesize(self, request: ProviderRequest) -> ProviderResponse:  # pragma: no cover
        raise AssertionError("Should never be called when blocked")


class _CustomOfflineProvider:
    name = "custom-offline"
    is_offline = True
    is_paid = False

    def synthesize(self, request: ProviderRequest) -> ProviderResponse:
        return ProviderResponse(
            provider_name=self.name,
            model_id="custom-v1",
            offline=True,
            payload={"custom": True, "task": request.task_kind},
        )


def test_provider_registry_blocks_paid_and_allows_offline_swap():
    reg = ProviderRegistry()
    reg.register("deterministic-offline", DeterministicOfflineProvider)
    reg.register("paid-cloud-llm", _DummyPaidProvider)
    reg.register("custom-offline", _CustomOfflineProvider)

    with pytest.raises(PaidProviderBlockedError):
        reg.create("paid-cloud-llm", allow_paid_apis=False)

    offline = reg.create("deterministic-offline")
    assert offline.is_offline is True
    assert offline.is_paid is False

    custom = reg.create("custom-offline")
    resp = custom.synthesize(ProviderRequest(agent_name="test", task_kind="target_architecture", context={}))
    assert resp.payload["custom"] is True


def test_all_six_agents_end_to_end_inprocess():
    provider = DeterministicOfflineProvider()
    with MCPToolGateway(repo_root=ROOT, transport="inprocess") as mcp:
        ctx = AgentContext(mcp=mcp, provider=provider, tool_calls_used=0, max_tool_calls=50)
        state: dict = {"target_programs": ["CUSTMNT", "DEBTBRW"]}

        state.update(DiscoveryDependencyAgent().run(state, ctx))
        assert {p["program_id"] for p in state["discovery_report"]["programs"]} == {"CUSTMNT", "DEBTBRW"}
        assert state["dependency_graph"]["summary"]["node_count"] >= 15
        assert state["dependency_graph"]["summary"]["edge_count"] >= 20

        state.update(SemanticRulesAgent().run(state, ctx))
        rules = state["semantic_report"]["business_rules"]
        assert len(rules) == 10
        assert all(rule["evidence"]["line"] is not None for rule in rules)

        state.update(TargetArchitectureAgent().run(state, ctx))
        arch = state["architecture_design"]
        assert len(arch["bounded_contexts"]) == 2
        assert arch["offline"] is True
        assert len(arch["audit_gaps_incorporated"]) >= 3

        state.update(MigrationPlanningAgent().run(state, ctx))
        plan = state["migration_plan"]
        assert len(plan["waves"]) == 6
        assert len(plan["traceability_matrix"]) == 34
        assert plan["target_implementation_started"] is False

        state.update(VerificationAgent().run(state, ctx))
        ver = state["verification_report"]
        assert ver["passed"] is True
        assert ver["integrity"]["verified_count"] == 26
        assert ver["simulation_execution"]["counts"]["passed"] == 34
        assert ver["mutation_execution"]["killed"] == 7
        assert ver["gnucobol_host_status"]["executed_in_phase3"] is False
        assert ver["traceability_coverage"]["unmapped_cases"] == []

        state.update(GovernanceSecurityAgent().run(state, ctx))
        gov = state["governance_report"]
        assert gov["decision"] == "approve_for_human_gate"
        assert gov["target_migration_implemented"] is False
        assert len(gov["threat_model"]) >= 7
        assert ctx.tool_calls_used <= ctx.max_tool_calls


def test_governance_blocks_if_target_code_directory_exists(tmp_path: Path):
    # Copy minimal baseline needed for GovernanceSecurityAgent
    shutil.copytree(ROOT / "evidence", tmp_path / "evidence")
    for rel in (ROOT / "evidence/baseline/original-sha256.json").read_text(encoding="ascii").splitlines():
        pass
    import json
    manifest = json.loads((ROOT / "evidence/baseline/original-sha256.json").read_text(encoding="ascii"))
    for rel in manifest:
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dst)

    (tmp_path / "src").mkdir()
    provider = DeterministicOfflineProvider()
    with MCPToolGateway(repo_root=tmp_path, transport="inprocess") as mcp:
        ctx = AgentContext(mcp=mcp, provider=provider, tool_calls_used=0, max_tool_calls=20)
        state = {
            "verification_report": {"passed": True},
            "migration_plan": {"waves": [{"wave_id": f"W{i}"} for i in range(6)], "target_implementation_started": False},
            "semantic_report": {"business_rules": [{"id": f"R{i}"} for i in range(10)]},
        }
        res = GovernanceSecurityAgent().run(state, ctx)
        assert res["governance_report"]["decision"] == "block_halt"
        assert res["governance_report"]["target_migration_implemented"] is True
