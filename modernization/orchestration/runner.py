"""CLI and programmatic mission runner stopping at the human approval checkpoint."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver

from modernization.config import (
    DEFAULT_CHECKPOINT_DB,
    PHASE3_EVIDENCE_DIR,
    ROOT,
    BudgetConfig,
    MissionConfig,
    ProviderConfig,
)
from modernization.mcp.client import MCPToolGateway
from modernization.orchestration.graph import build_modernization_graph, initial_mission_state
from modernization.providers import DeterministicOfflineProvider, ProviderRegistry


def default_provider_registry() -> ProviderRegistry:
    registry = ProviderRegistry()
    registry.register("deterministic-offline", DeterministicOfflineProvider)
    return registry


def _serialize_interrupt(interrupt_obj: Any) -> Any:
    if hasattr(interrupt_obj, "value"):
        return interrupt_obj.value
    return interrupt_obj


def run_mission(
    config: MissionConfig | None = None,
    *,
    mission_id: str = "phase3-custmnt-debtbrw",
    export_artifacts: bool = True,
) -> dict[str, Any]:
    """Execute the Phase 3 mission until the human approval gate or terminal halt."""
    cfg = config or MissionConfig()
    cfg.checkpoint_db.parent.mkdir(parents=True, exist_ok=True)
    cfg.evidence_dir.mkdir(parents=True, exist_ok=True)

    registry = default_provider_registry()
    provider = registry.create(
        cfg.provider.provider_name,
        allow_paid_apis=cfg.provider.allow_paid_apis,
    )

    init_state = initial_mission_state(
        mission_id=mission_id,
        target_programs=list(cfg.target_programs),
        provider_name=provider.name,
        mcp_transport=cfg.mcp_transport,
        budget=cfg.budget,
    )
    thread_config = {"configurable": {"thread_id": mission_id}}

    with MCPToolGateway(repo_root=cfg.repo_root, transport=cfg.mcp_transport) as gateway:
        with SqliteSaver.from_conn_string(str(cfg.checkpoint_db)) as checkpointer:
            graph = build_modernization_graph(
                mcp_gateway=gateway,
                provider=provider,
                checkpointer=checkpointer,
            )
            result = graph.invoke(init_state, config=thread_config)
            snapshot = graph.get_state(thread_config)
            mcp_calls = list(gateway.call_log)

    interrupts = [_serialize_interrupt(item) for item in result.get("__interrupt__", ())]
    paused_for_human = bool(interrupts)
    effective_status = "awaiting_human_approval" if paused_for_human else result.get("status", "unknown")

    summary = {
        "mission_id": mission_id,
        "status": effective_status,
        "paused_at_human_approval": paused_for_human,
        "next_nodes": list(snapshot.next),
        "checkpoint_id": snapshot.config.get("configurable", {}).get("checkpoint_id"),
        "checkpoint_db": str(cfg.checkpoint_db),
        "interrupt_payload": interrupts,
        "state": {**result, "__interrupt__": interrupts, "status": effective_status},
        "mcp_call_log": mcp_calls,
    }

    if export_artifacts:
        _export_phase3_artifacts(cfg.evidence_dir, summary)

    return summary


def _export_phase3_artifacts(evidence_dir: Path, summary: dict[str, Any]) -> None:
    state = summary["state"]
    (evidence_dir / "dependency-graph.json").write_text(
        json.dumps(state.get("dependency_graph", {}), indent=2) + "\n",
        encoding="utf-8",
    )
    (evidence_dir / "migration-plan.json").write_text(
        json.dumps(state.get("migration_plan", {}), indent=2) + "\n",
        encoding="utf-8",
    )
    checkpoint_snapshot = {
        "mission_id": summary["mission_id"],
        "status": summary["status"],
        "paused_at_human_approval": summary["paused_at_human_approval"],
        "next_nodes": summary["next_nodes"],
        "checkpoint_id": summary["checkpoint_id"],
        "interrupt_payload": summary["interrupt_payload"],
        "budget": {
            "steps_used": state.get("budget_steps_used"),
            "max_steps": state.get("budget_max_steps"),
            "tool_calls_used": state.get("budget_tool_calls_used"),
            "max_tool_calls": state.get("budget_max_tool_calls"),
            "budget_exceeded": state.get("budget_exceeded"),
        },
        "retry_counts": state.get("retry_counts"),
        "stage_status": state.get("stage_status"),
    }
    (evidence_dir / "checkpoint-state.json").write_text(
        json.dumps(checkpoint_snapshot, indent=2) + "\n",
        encoding="utf-8",
    )
    mission_evidence = {
        "mission_id": summary["mission_id"],
        "status": summary["status"],
        "provider": state.get("provider_name"),
        "mcp_transport": state.get("mcp_transport"),
        "target_programs": state.get("target_programs"),
        "integrity_ok": state.get("integrity_ok"),
        "discovery_report": state.get("discovery_report"),
        "semantic_report": state.get("semantic_report"),
        "architecture_design": state.get("architecture_design"),
        "verification_report": state.get("verification_report"),
        "governance_report": state.get("governance_report"),
        "audit_trail": state.get("audit_trail"),
        "mcp_call_count": len(summary["mcp_call_log"]),
        "mcp_call_log": summary["mcp_call_log"],
    }
    (evidence_dir / "mission-evidence.json").write_text(
        json.dumps(mission_evidence, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute Phase 3 Modernization Mission.")
    parser.add_argument("--mission-id", default="phase3-custmnt-debtbrw")
    parser.add_argument("--programs", nargs="+", default=["CUSTMNT", "DEBTBRW"])
    parser.add_argument("--transport", choices=("stdio", "inprocess"), default="stdio")
    parser.add_argument("--checkpoint-db", type=Path, default=DEFAULT_CHECKPOINT_DB)
    parser.add_argument("--evidence-dir", type=Path, default=PHASE3_EVIDENCE_DIR)
    parser.add_argument("--max-steps", type=int, default=25)
    parser.add_argument("--max-tool-calls", type=int, default=80)
    parser.add_argument("--max-retries", type=int, default=2)
    args = parser.parse_args()

    cfg = MissionConfig(
        repo_root=ROOT,
        target_programs=tuple(args.programs),
        mcp_transport=args.transport,
        checkpoint_db=args.checkpoint_db,
        evidence_dir=args.evidence_dir,
        budget=BudgetConfig(
            max_steps=args.max_steps,
            max_tool_calls=args.max_tool_calls,
            max_retries=args.max_retries,
        ),
        provider=ProviderConfig(provider_name="deterministic-offline", allow_paid_apis=False),
    )
    summary = run_mission(cfg, mission_id=args.mission_id, export_artifacts=True)
    print(
        json.dumps(
            {
                "mission_id": summary["mission_id"],
                "status": summary["status"],
                "paused_at_human_approval": summary["paused_at_human_approval"],
                "next_nodes": summary["next_nodes"],
                "checkpoint_id": summary["checkpoint_id"],
                "steps_used": summary["state"]["budget_steps_used"],
                "tool_calls_used": summary["state"]["budget_tool_calls_used"],
                "verification_passed": summary["state"]["verification_report"].get("passed"),
                "governance_decision": summary["state"]["governance_report"].get("decision"),
            },
            indent=2,
        )
    )
    return 0 if summary["paused_at_human_approval"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
