"""Agent 1: Discovery and Dependency Analysis."""
from __future__ import annotations

from typing import Any

from modernization.agents.base import AgentContext, BaseAgent


class DiscoveryDependencyAgent(BaseAgent):
    """Discovers repository inventory, entry points, subsystems, and dependency graph via MCP."""

    name = "discovery"

    def run(self, state: dict[str, Any], ctx: AgentContext) -> dict[str, Any]:
        target_programs = list(state.get("target_programs", ["CUSTMNT", "DEBTBRW"]))
        inventory = ctx.call_mcp("repo_inventory")
        dep_graph = ctx.call_mcp("get_dependency_graph", {"programs": target_programs})

        sample_inspections = {}
        for rel_path in (
            "legacy/cobol/CUSTMNT.cbl",
            "legacy/cobol/DEBTBRW.cbl",
            "legacy/db2/PORTDDL.sql",
            "legacy/ims/COLLDB.dbd",
            "legacy/ims/COLLPSB.psb",
        ):
            src = ctx.call_mcp("inspect_source", {"path": rel_path, "start_line": 1, "end_line": 60})
            sample_inspections[rel_path] = {
                "sha256": src["sha256"],
                "frozen": src["frozen"],
                "total_lines": src["total_lines"],
            }

        parsed_programs = dep_graph["parsed_details"]["programs"]
        program_summaries = []
        for prog in parsed_programs:
            sql_blocks = [b for b in prog["exec_blocks"] if b["kind"] == "SQL"]
            cics_blocks = [b for b in prog["exec_blocks"] if b["kind"] == "CICS"]
            dli_blocks = [b for b in prog["exec_blocks"] if b["kind"] == "DLI"]
            program_summaries.append(
                {
                    "program_id": prog["program_id"],
                    "source": prog["source"],
                    "line_count": prog["line_count"],
                    "paragraph_count": len(prog["paragraphs"]),
                    "paragraphs": [p["name"] for p in prog["paragraphs"]],
                    "copybooks": [c["name"] for c in prog["copybooks"]],
                    "exec_counts": {
                        "SQL": len(sql_blocks),
                        "CICS": len(cics_blocks),
                        "DLI": len(dli_blocks),
                    },
                }
            )

        coupling_points = [
            {
                "resource": "PORT.CUSTOMER",
                "coupling": "CUSTMNT writes (INSERT/UPDATE/RETIRE); DEBTBRW reads via inner join with PORT.CARD_ACCOUNT",
                "risk": "Active flag and ROW_VERSION synchronization; retirement blocked if any CARD_ACCOUNT exists",
            },
            {
                "resource": "PORT.CARD_ACCOUNT",
                "coupling": "CUSTMNT checks existence (NOT EXISTS); DEBTBRW filters open delinquent accounts",
                "risk": "Upstream origination must share FOR UPDATE lock protocol on CUSTOMER row",
            },
            {
                "resource": "COLLDB / COLLPSB",
                "coupling": "DEBTBRW reads IMS segments after DB2 cursor close; CUSTMNT does not touch IMS",
                "risk": "Two-store temporal skew between DB2 CS read and IMS DL/I read",
            },
        ]

        return {
            "discovery_report": {
                "target_programs": target_programs,
                "inventory_summary": {
                    "total_files": inventory["total_files"],
                    "frozen_files_in_scope": inventory["frozen_files_in_scope"],
                    "category_counts": inventory["category_counts"],
                },
                "programs": program_summaries,
                "db2_tables": dep_graph["parsed_details"]["db2_ddl"]["tables"],
                "db2_indexes": dep_graph["parsed_details"]["db2_ddl"]["indexes"],
                "ims_dbd": dep_graph["parsed_details"]["ims_dbd"],
                "ims_psb": dep_graph["parsed_details"]["ims_psb"],
                "coupling_points": coupling_points,
                "inspected_checksums": sample_inspections,
            },
            "dependency_graph": {
                "programs_scope": dep_graph["programs_scope"],
                "summary": dep_graph["summary"],
                "nodes": dep_graph["nodes"],
                "edges": dep_graph["edges"],
            },
        }
