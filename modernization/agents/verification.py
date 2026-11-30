"""Agent 5: Verification and Baseline Equivalence Audit."""
from __future__ import annotations

from typing import Any

from modernization.agents.base import AgentContext, BaseAgent


class VerificationAgent(BaseAgent):
    """Executes controlled baseline verification, integrity checks, and traceability coverage audit."""

    name = "verification"

    def run(self, state: dict[str, Any], ctx: AgentContext) -> dict[str, Any]:
        integrity = ctx.call_mcp("verify_integrity")
        baseline_run = ctx.call_mcp("run_baseline_verification", {"backend": "simulation"})
        baseline_evidence = ctx.call_mcp("get_evidence", {"artifact": "summary"})

        plan = state.get("migration_plan", {})
        matrix = plan.get("traceability_matrix", [])
        unmapped_cases = [
            row["case_id"]
            for row in matrix
            if not row.get("business_rules") or not row.get("migration_waves")
        ]

        sim_counts = baseline_run["simulation"]["counts"]
        sim_ok = sim_counts["passed"] == 34 and sim_counts["failed"] == 0 and sim_counts["error"] == 0
        mutations_ok = baseline_run["all_mutations_killed"] and len(baseline_run["mutations"]) == 7
        coverage_ok = len(matrix) == 34 and not unmapped_cases
        integrity_ok = bool(integrity["integrity_ok"]) and integrity["verified_count"] == 26

        passed = integrity_ok and sim_ok and mutations_ok and coverage_ok
        failure_reasons = []
        if not integrity_ok:
            failure_reasons.append("Frozen baseline SHA-256 verification failed")
        if not sim_ok:
            failure_reasons.append(f"Simulation suite did not pass 34/34: {sim_counts}")
        if not mutations_ok:
            failure_reasons.append("One or more targeted mutations survived")
        if not coverage_ok:
            failure_reasons.append(f"Incomplete traceability coverage; unmapped={unmapped_cases}")

        return {
            "integrity_ok": integrity_ok,
            "integrity_report": integrity,
            "verification_report": {
                "passed": passed,
                "failure_reasons": failure_reasons,
                "integrity": {
                    "integrity_ok": integrity_ok,
                    "verified_count": integrity["verified_count"],
                    "expected_count": integrity["expected_count"],
                },
                "simulation_execution": {
                    "counts": sim_counts,
                    "seconds": baseline_run["simulation"]["seconds"],
                    "cli_exit_code": baseline_run["cli_exit_code"],
                },
                "mutation_execution": {
                    "total_mutations": len(baseline_run["mutations"]),
                    "killed": sum(1 for m in baseline_run["mutations"].values() if m["result"] == "killed"),
                    "details": {k: v["result"] for k, v in baseline_run["mutations"].items()},
                },
                "gnucobol_host_status": {
                    "executed_in_phase3": False,
                    "baseline_recorded_reason": baseline_evidence.get("gnucobol_status"),
                    "note": "No GnuCOBOL execution claimed in Phase 3; cobc unavailable on this Windows host.",
                },
                "traceability_coverage": {
                    "total_oracle_cases": len(matrix),
                    "mapped_cases": len(matrix) - len(unmapped_cases),
                    "unmapped_cases": unmapped_cases,
                },
            },
        }
