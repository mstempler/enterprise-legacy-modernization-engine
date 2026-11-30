"""Agent 4: Traceable Migration Planning."""
from __future__ import annotations

from typing import Any

from modernization.agents.base import AgentContext, BaseAgent
from modernization.providers.base import ProviderRequest


class MigrationPlanningAgent(BaseAgent):
    """Generates a traceable wave-based migration plan mapped to legacy paragraphs and acceptance IDs."""

    name = "planning"

    def run(self, state: dict[str, Any], ctx: AgentContext) -> dict[str, Any]:
        trace = ctx.call_mcp("get_evidence", {"artifact": "traceability"})["data"]
        semantics = state.get("semantic_report", {})
        architecture = state.get("architecture_design", {})

        req = ProviderRequest(
            agent_name=self.name,
            task_kind="migration_plan",
            context={
                "acceptance_cases": trace["cases"],
                "supplemental_cases": trace["supplemental"],
                "business_rules": semantics.get("business_rules", []),
                "bounded_contexts": architecture.get("bounded_contexts", []),
            },
            constraints=("Stop at human approval checkpoint before Wave 1/Wave 2 implementation",),
        )
        resp = ctx.provider.synthesize(req)
        plan = dict(resp.payload)

        case_to_waves: dict[str, list[str]] = {}
        for wave in plan["waves"]:
            for cid in [*wave["acceptance_cases"], *wave["supplemental_cases"]]:
                case_to_waves.setdefault(cid, []).append(wave["wave_id"])

        rules_by_case: dict[str, list[str]] = {}
        for rule in semantics.get("business_rules", []):
            for cid in [*rule.get("acceptance_cases", []), *rule.get("supplemental_cases", [])]:
                rules_by_case.setdefault(cid, []).append(rule["id"])

        traceability_matrix = []
        for case in trace["cases"]:
            cid = case["case"]
            traceability_matrix.append(
                {
                    "case_id": cid,
                    "source": case["source"],
                    "paragraphs": case["paragraphs"],
                    "business_rules": rules_by_case.get(cid, []),
                    "migration_waves": case_to_waves.get(cid, []),
                    "acceptance_test": case["test"],
                }
            )
        for supp in trace["supplemental"]:
            sid = supp["test"].rsplit(".test_", 1)[-1]
            traceability_matrix.append(
                {
                    "case_id": sid,
                    "source": supp["source"],
                    "paragraphs": supp["paragraphs"],
                    "business_rules": rules_by_case.get(sid, []),
                    "migration_waves": case_to_waves.get(sid, []),
                    "acceptance_test": supp["test"],
                }
            )

        plan["traceability_matrix"] = traceability_matrix
        plan["provider_used"] = resp.provider_name
        return {"migration_plan": plan}
