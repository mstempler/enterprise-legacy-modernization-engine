"""Agent 6: Governance, Scope Guard, and Threat Modeling."""
from __future__ import annotations

from typing import Any

from modernization.agents.base import AgentContext, BaseAgent
from modernization.providers.base import ProviderRequest


class GovernanceSecurityAgent(BaseAgent):
    """Evaluates policy compliance, threat model, and approval-gate readiness."""

    name = "governance"

    def run(self, state: dict[str, Any], ctx: AgentContext) -> dict[str, Any]:
        integrity = ctx.call_mcp("verify_integrity")
        verification = state.get("verification_report", {})
        plan = state.get("migration_plan", {})
        semantics = state.get("semantic_report", {})

        # Verify no target implementation artifacts were created under forbidden Phase 4 paths.
        repo_root = ctx.mcp.repo_root
        target_impl_absent = not any(
            (repo_root / candidate).exists()
            for candidate in ("src", "target", "services", "app", "modernized")
        )

        req = ProviderRequest(
            agent_name=self.name,
            task_kind="governance_audit",
            context={
                "integrity_ok": bool(integrity["integrity_ok"]),
                "verification_passed": bool(verification.get("passed", False)),
                "provider_offline": bool(getattr(ctx.provider, "is_offline", False) and not getattr(ctx.provider, "is_paid", True)),
                "migration_not_implemented": target_impl_absent and not plan.get("target_implementation_started", False),
                "business_rule_count": len(semantics.get("business_rules", [])),
                "wave_count": len(plan.get("waves", [])),
            },
            constraints=("Enforce zero paid APIs", "Enforce human approval gate before Phase 4"),
        )
        resp = ctx.provider.synthesize(req)
        return {
            "integrity_ok": bool(integrity["integrity_ok"]),
            "governance_report": {
                **resp.payload,
                "provider_used": resp.provider_name,
                "target_migration_implemented": not target_impl_absent,
            },
        }
