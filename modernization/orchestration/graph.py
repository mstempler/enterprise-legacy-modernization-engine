"""LangGraph state machine with typed state, conditional routing, budgets, retries, and SQLite checkpoints."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from modernization.agents import (
    AgentContext,
    BudgetExhaustedError,
    DiscoveryDependencyAgent,
    GovernanceSecurityAgent,
    MigrationPlanningAgent,
    SemanticRulesAgent,
    TargetArchitectureAgent,
    VerificationAgent,
)
from modernization.config import BudgetConfig
from modernization.mcp.client import MCPToolGateway
from modernization.orchestration.state import MissionState
from modernization.providers.base import AnalysisProvider


def initial_mission_state(
    mission_id: str,
    target_programs: list[str],
    provider_name: str,
    mcp_transport: str,
    budget: BudgetConfig | None = None,
) -> MissionState:
    """Create a deterministic initial MissionState."""
    cfg = budget or BudgetConfig()
    return MissionState(
        mission_id=mission_id,
        target_programs=list(target_programs),
        provider_name=provider_name,
        mcp_transport=mcp_transport,
        integrity_ok=False,
        integrity_report={},
        budget_max_steps=cfg.max_steps,
        budget_steps_used=0,
        budget_max_tool_calls=cfg.max_tool_calls,
        budget_tool_calls_used=0,
        budget_exceeded=False,
        retry_counts={"verification": 0, "governance": 0},
        max_retries=cfg.max_retries,
        stage_status={},
        current_stage="init",
        errors=[],
        audit_trail=[],
        discovery_report={},
        dependency_graph={},
        semantic_report={},
        architecture_design={},
        migration_plan={},
        verification_report={},
        governance_report={},
        human_approval={"status": "pending"},
        status="running",
    )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_modernization_graph(
    *,
    mcp_gateway: MCPToolGateway,
    provider: AnalysisProvider,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    agents: dict[str, Any] | None = None,
) -> Any:
    """Compile the Phase 3 LangGraph workflow with persistent checkpoints and human gate."""
    agent_map = {
        "discovery": DiscoveryDependencyAgent(),
        "semantics": SemanticRulesAgent(),
        "architecture": TargetArchitectureAgent(),
        "planning": MigrationPlanningAgent(),
        "verification": VerificationAgent(),
        "governance": GovernanceSecurityAgent(),
        **(agents or {}),
    }

    def _run_stage(stage_name: str, state: MissionState) -> dict[str, Any]:
        steps_used = state["budget_steps_used"] + 1
        if steps_used > state["budget_max_steps"]:
            return {
                "current_stage": stage_name,
                "budget_steps_used": steps_used,
                "budget_exceeded": True,
                "status": "halted_budget",
                "errors": [f"Step budget exceeded at stage {stage_name} ({steps_used}/{state['budget_max_steps']})"],
                "audit_trail": [{"stage": stage_name, "outcome": "halted_budget", "timestamp": _utc_now()}],
            }

        ctx = AgentContext(
            mcp=mcp_gateway,
            provider=provider,
            tool_calls_used=state["budget_tool_calls_used"],
            max_tool_calls=state["budget_max_tool_calls"],
        )
        try:
            updates = agent_map[stage_name].run(dict(state), ctx)
        except BudgetExhaustedError as exc:
            stage_status = dict(state["stage_status"])
            stage_status[stage_name] = "halted_budget"
            return {
                "current_stage": stage_name,
                "budget_steps_used": steps_used,
                "budget_tool_calls_used": ctx.tool_calls_used,
                "budget_exceeded": True,
                "stage_status": stage_status,
                "status": "halted_budget",
                "errors": [str(exc)],
                "audit_trail": [{"stage": stage_name, "outcome": "halted_budget", "calls": ctx.calls_made, "timestamp": _utc_now()}],
            }

        stage_status = dict(state["stage_status"])
        stage_status[stage_name] = "completed"
        return {
            **updates,
            "current_stage": stage_name,
            "budget_steps_used": steps_used,
            "budget_tool_calls_used": ctx.tool_calls_used,
            "budget_exceeded": False,
            "stage_status": stage_status,
            "audit_trail": [
                {
                    "stage": stage_name,
                    "outcome": "completed",
                    "tool_calls": len(ctx.calls_made),
                    "tools": [c["tool"] for c in ctx.calls_made],
                    "timestamp": _utc_now(),
                }
            ],
        }

    def preflight_integrity(state: MissionState) -> dict[str, Any]:
        steps_used = state["budget_steps_used"] + 1
        if steps_used > state["budget_max_steps"]:
            return {
                "current_stage": "preflight_integrity",
                "budget_steps_used": steps_used,
                "budget_exceeded": True,
                "status": "halted_budget",
                "errors": ["Step budget exceeded before preflight"],
            }
        ctx = AgentContext(
            mcp=mcp_gateway,
            provider=provider,
            tool_calls_used=state["budget_tool_calls_used"],
            max_tool_calls=state["budget_max_tool_calls"],
        )
        try:
            report = ctx.call_mcp("verify_integrity")
        except BudgetExhaustedError as exc:
            return {
                "current_stage": "preflight_integrity",
                "budget_steps_used": steps_used,
                "budget_tool_calls_used": ctx.tool_calls_used,
                "budget_exceeded": True,
                "status": "halted_budget",
                "errors": [str(exc)],
            }
        ok = bool(report.get("integrity_ok"))
        stage_status = dict(state["stage_status"])
        stage_status["preflight_integrity"] = "completed" if ok else "failed"
        return {
            "current_stage": "preflight_integrity",
            "integrity_ok": ok,
            "integrity_report": report,
            "budget_steps_used": steps_used,
            "budget_tool_calls_used": ctx.tool_calls_used,
            "stage_status": stage_status,
            "errors": [] if ok else ["Frozen baseline SHA-256 verification failed during preflight"],
            "audit_trail": [{"stage": "preflight_integrity", "integrity_ok": ok, "timestamp": _utc_now()}],
        }

    def prepare_verification_retry(state: MissionState) -> dict[str, Any]:
        retries = dict(state["retry_counts"])
        retries["verification"] = retries.get("verification", 0) + 1
        return {
            "retry_counts": retries,
            "budget_steps_used": state["budget_steps_used"] + 1,
            "audit_trail": [{"stage": "verification_retry", "attempt": retries["verification"], "timestamp": _utc_now()}],
        }

    def prepare_governance_retry(state: MissionState) -> dict[str, Any]:
        retries = dict(state["retry_counts"])
        retries["governance"] = retries.get("governance", 0) + 1
        return {
            "retry_counts": retries,
            "budget_steps_used": state["budget_steps_used"] + 1,
            "audit_trail": [{"stage": "governance_retry", "attempt": retries["governance"], "timestamp": _utc_now()}],
        }

    def human_approval_gate(state: MissionState) -> dict[str, Any]:
        plan = state.get("migration_plan", {})
        verification = state.get("verification_report", {})
        governance = state.get("governance_report", {})
        prompt_payload = {
            "checkpoint": "PHASE_3_HUMAN_APPROVAL_GATE",
            "mission_id": state["mission_id"],
            "target_programs": state["target_programs"],
            "verification_passed": verification.get("passed", False),
            "governance_decision": governance.get("decision"),
            "migration_waves": [w["wave_id"] for w in plan.get("waves", [])],
            "instruction": "Approve before starting Phase 4 target implementation. No target migration has been implemented.",
        }
        decision = interrupt(prompt_payload)
        approved = bool(isinstance(decision, dict) and decision.get("approved"))
        approval_record = {
            "status": "approved" if approved else "rejected",
            "reviewer": decision.get("reviewer", "human-reviewer") if isinstance(decision, dict) else "human-reviewer",
            "comment": decision.get("comment", "") if isinstance(decision, dict) else str(decision),
            "decided_at": _utc_now(),
        }
        return {
            "current_stage": "human_approval_gate",
            "human_approval": approval_record,
            "status": "approved" if approved else "rejected",
            "audit_trail": [{"stage": "human_approval_gate", **approval_record}],
        }

    def finalize_approved(state: MissionState) -> dict[str, Any]:
        return {
            "current_stage": "finalize_approved",
            "status": "approved_ready_for_phase4",
            "audit_trail": [{"stage": "finalize_approved", "note": "Human approval recorded; target migration remains deferred to Phase 4.", "timestamp": _utc_now()}],
        }

    def halt_mission(state: MissionState) -> dict[str, Any]:
        final_status = state["status"]
        if final_status == "running":
            final_status = "halted_budget" if state["budget_exceeded"] else "halted_error"
        return {
            "current_stage": "halt_mission",
            "status": final_status,
            "audit_trail": [{"stage": "halt_mission", "status": final_status, "timestamp": _utc_now()}],
        }

    # Conditional routing functions
    def route_after_preflight(state: MissionState) -> str:
        if state["budget_exceeded"] or not state["integrity_ok"]:
            return "halt_mission"
        return "discovery_agent"

    def route_budget_or(next_node: str):
        def _router(state: MissionState) -> str:
            return "halt_mission" if state["budget_exceeded"] else next_node
        return _router

    def route_after_verification(state: MissionState) -> str:
        if state["budget_exceeded"]:
            return "halt_mission"
        if state.get("verification_report", {}).get("passed"):
            return "governance_agent"
        if state["retry_counts"].get("verification", 0) < state["max_retries"]:
            return "prepare_verification_retry"
        return "halt_mission"

    def route_after_governance(state: MissionState) -> str:
        if state["budget_exceeded"]:
            return "halt_mission"
        decision = state.get("governance_report", {}).get("decision")
        if decision == "approve_for_human_gate":
            return "human_approval_gate"
        if decision == "retry_remediation" and state["retry_counts"].get("governance", 0) < state["max_retries"]:
            return "prepare_governance_retry"
        return "halt_mission"

    def route_after_human_gate(state: MissionState) -> str:
        if state.get("human_approval", {}).get("status") == "approved":
            return "finalize_approved"
        return "halt_mission"

    builder = StateGraph(MissionState)
    builder.add_node("preflight_integrity", preflight_integrity)
    builder.add_node("discovery_agent", lambda s: _run_stage("discovery", s))
    builder.add_node("semantics_agent", lambda s: _run_stage("semantics", s))
    builder.add_node("architecture_agent", lambda s: _run_stage("architecture", s))
    builder.add_node("planning_agent", lambda s: _run_stage("planning", s))
    builder.add_node("verification_agent", lambda s: _run_stage("verification", s))
    builder.add_node("governance_agent", lambda s: _run_stage("governance", s))
    builder.add_node("prepare_verification_retry", prepare_verification_retry)
    builder.add_node("prepare_governance_retry", prepare_governance_retry)
    builder.add_node("human_approval_gate", human_approval_gate)
    builder.add_node("finalize_approved", finalize_approved)
    builder.add_node("halt_mission", halt_mission)

    builder.add_edge(START, "preflight_integrity")
    builder.add_conditional_edges("preflight_integrity", route_after_preflight)
    builder.add_conditional_edges("discovery_agent", route_budget_or("semantics_agent"))
    builder.add_conditional_edges("semantics_agent", route_budget_or("architecture_agent"))
    builder.add_conditional_edges("architecture_agent", route_budget_or("planning_agent"))
    builder.add_conditional_edges("planning_agent", route_budget_or("verification_agent"))
    builder.add_conditional_edges("verification_agent", route_after_verification)
    builder.add_edge("prepare_verification_retry", "planning_agent")
    builder.add_conditional_edges("governance_agent", route_after_governance)
    builder.add_edge("prepare_governance_retry", "planning_agent")
    builder.add_conditional_edges("human_approval_gate", route_after_human_gate)
    builder.add_edge("finalize_approved", END)
    builder.add_edge("halt_mission", END)

    return builder.compile(checkpointer=checkpointer)
