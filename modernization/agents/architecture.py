"""Agent 3: Target Architecture Design."""
from __future__ import annotations

from typing import Any

from modernization.agents.base import AgentContext, BaseAgent
from modernization.providers.base import ProviderRequest


class TargetArchitectureAgent(BaseAgent):
    """Synthesizes provider-independent target architecture from discovery, semantics, and audit gaps."""

    name = "architecture"

    def run(self, state: dict[str, Any], ctx: AgentContext) -> dict[str, Any]:
        audit_text = ctx.call_mcp("get_evidence", {"artifact": "audit"})["text"]
        audit_risks = [
            line.strip()
            for line in audit_text.splitlines()
            if line.strip().startswith("- ")
        ]
        discovery = state.get("discovery_report", {})
        semantics = state.get("semantic_report", {})

        req = ProviderRequest(
            agent_name=self.name,
            task_kind="target_architecture",
            context={
                "programs": state.get("target_programs", []),
                "business_rules": semantics.get("business_rules", []),
                "db2_tables": discovery.get("db2_tables", []),
                "ims_segments": discovery.get("ims_dbd", {}).get("segments", []),
                "audit_risks": audit_risks,
            },
            constraints=(
                "No target implementation code in Phase 3",
                "Preserve exact decimal cents, optimistic versioning, and closed-account delete block",
            ),
        )
        resp = ctx.provider.synthesize(req)
        return {
            "architecture_design": {
                **resp.payload,
                "provider_used": resp.provider_name,
                "model_id": resp.model_id,
                "offline": resp.offline,
                "audit_gaps_incorporated": audit_risks,
            }
        }
