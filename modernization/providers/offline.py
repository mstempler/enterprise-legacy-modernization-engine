"""Deterministic offline provider grounded strictly in parsed repository facts."""
from __future__ import annotations

from typing import Any

from modernization.providers.base import ProviderRequest, ProviderResponse


class DeterministicOfflineProvider:
    """Zero-network, zero-cost, deterministic synthesis provider for Phase 3."""

    name = "deterministic-offline"
    model_id = "rule-grounded-static-synthesizer-v1"
    is_offline = True
    is_paid = False

    def synthesize(self, request: ProviderRequest) -> ProviderResponse:
        handlers = {
            "target_architecture": self._design_architecture,
            "migration_plan": self._build_migration_plan,
            "governance_audit": self._evaluate_governance,
        }
        if request.task_kind not in handlers:
            raise ValueError(f"Unsupported task_kind {request.task_kind!r}")
        payload = handlers[request.task_kind](request.context)
        return ProviderResponse(
            provider_name=self.name,
            model_id=self.model_id,
            offline=True,
            payload=payload,
            metadata={"agent": request.agent_name, "task_kind": request.task_kind},
        )

    def _design_architecture(self, ctx: dict[str, Any]) -> dict[str, Any]:
        programs = ctx.get("programs", [])
        rules = ctx.get("business_rules", [])
        audit_risks = ctx.get("audit_risks", [])
        db2_tables = ctx.get("db2_tables", [])
        ims_segments = ctx.get("ims_segments", [])

        return {
            "architecture_style": "Modular Monolith / Bounded-Context Services with Strangler-Fig Edge",
            "target_stack": {
                "runtime": "Python 3.13+ (or equivalent strongly-typed service layer) behind HTTP/JSON API",
                "relational_store": "PostgreSQL (ACID transactions, DECIMAL(13,2) / integer-cents storage, optimistic ROW_VERSION)",
                "collection_history_store": "Relational or append-only event table preserving (ACCOUNT_ID, EVENT_DATE, EVENT_SEQUENCE) ascending order",
                "ui_boundary": "Stateless REST/JSON + OpenAPI contract replacing 24x80 3270 BMS maps (CUSTSET, DEBTSET)",
                "session_replacement": "Explicit client state tokens (ETag/row_version, two-step delete_confirmation_token, keyset cursor)",
            },
            "bounded_contexts": [
                {
                    "name": "CustomerMaintenanceContext",
                    "legacy_origin": "CMNT / CUSTMNT",
                    "responsibilities": [
                        "Create, read, update, and logically retire consumer contact records",
                        "Preserve 8-digit nonzero customer IDs and leading-zero 5-digit ZIP codes as fixed text",
                        "Enforce US contact syntactic validation and optimistic ROW_VERSION concurrency up to 999,999,999",
                        "Block retirement when any linked CARD_ACCOUNT (open or closed) exists",
                    ],
                    "api_endpoints": [
                        {"method": "GET", "path": "/api/v1/customers/{customer_id}", "legacy_aid": "Enter"},
                        {"method": "POST", "path": "/api/v1/customers", "legacy_aid": "PF4"},
                        {"method": "PUT", "path": "/api/v1/customers/{customer_id}", "legacy_aid": "PF5"},
                        {"method": "POST", "path": "/api/v1/customers/{customer_id}/retire-intent", "legacy_aid": "PF6 (step 1)"},
                        {"method": "DELETE", "path": "/api/v1/customers/{customer_id}", "legacy_aid": "PF6 (step 2)"},
                    ],
                    "isolation_requirement": "SERIALIZABLE or FOR UPDATE lock protocol shared with upstream account origination",
                },
                {
                    "name": "DelinquencyBrowseContext",
                    "legacy_origin": "DBRW / DEBTBRW",
                    "responsibilities": [
                        "Read-only join of active customers and open delinquent card accounts",
                        "Exact decimal-cent delinquency eligibility (CURRENT_BALANCE > 0, MINIMUM_DUE > PAID_TO_DATE, DUE_DATE < business_date)",
                        "Deterministic keyset pagination ordered by ACCOUNT_ID ascending",
                        "Chronological collection history traversal ordered by YYYYMMDD + 8-digit sequence <= business_date",
                    ],
                    "api_endpoints": [
                        {"method": "GET", "path": "/api/v1/delinquent-accounts", "legacy_aid": "Enter (blank) / PF8"},
                        {"method": "GET", "path": "/api/v1/delinquent-accounts/{account_id}", "legacy_aid": "Enter (account_id)"},
                        {"method": "GET", "path": "/api/v1/delinquent-accounts/{account_id}/events", "legacy_aid": "PF5"},
                    ],
                    "isolation_requirement": "READ COMMITTED (preserving DB2 CS point-in-time read separation from history)",
                },
            ],
            "data_mapping": {
                "db2_tables_mapped": [t.get("name") for t in db2_tables],
                "ims_segments_mapped": [s.get("name") for s in ims_segments],
                "money_representation": "Exact integer cents internally, formatted as two-decimal fixed string matching PIC S9(11)V99 COMP-3",
                "commarea_elimination": "15-byte C1 and 26-byte D1 COMMAREAs mapped to stateless request headers/tokens without storing PII in session state",
            },
            "fault_and_consistency_model": {
                "syncpoint_replacement": "ACID database transaction with explicit idempotency/reread guidance on ambiguous transport failure",
                "uncertain_commit_handling": "Expose explicit 'ambiguous_commit' outcome instructing client to re-GET resource (matches Case C14 and B11)",
                "degraded_history_mode": "If collection history store is unavailable, return DB2 account/customer summary with explicit history_unavailable status (matches Case D08)",
            },
            "coverage_summary": {
                "programs_analyzed": programs,
                "business_rules_incorporated": len(rules),
                "open_mainframe_gaps_carried": len(audit_risks),
            },
        }

    def _build_migration_plan(self, ctx: dict[str, Any]) -> dict[str, Any]:
        cases = ctx.get("acceptance_cases", [])
        supplemental = ctx.get("supplemental_cases", [])
        rules = ctx.get("business_rules", [])
        case_ids = [c["case"] for c in cases]
        supp_ids = [s["test"].rsplit(".test_", 1)[-1] for s in supplemental]
        cmnt_cases = [c for c in case_ids if c.startswith("C")]
        dbrw_cases = [c for c in case_ids if c.startswith("D")]

        waves = [
            {
                "wave_id": "W0",
                "title": "Baseline Freeze & Contract Test Harness Readiness",
                "target_scope": ["SHARED", "CUSTMNT", "DEBTBRW"],
                "dependencies": [],
                "deliverables": [
                    "Verified SHA-256 frozen baseline (26 files)",
                    "JSON contract schema validation and deterministic 1988-12-30 clock injection",
                    "MCP read-only verification gate integrated into CI",
                ],
                "acceptance_cases": sorted(case_ids),
                "supplemental_cases": sorted(supp_ids),
                "rollback_trigger": "Any SHA-256 mismatch or baseline acceptance/mutation regression",
                "exit_criteria": "34/34 reference tests pass and 7/7 mutations killed prior to any target code",
            },
            {
                "wave_id": "W1",
                "title": "Target Relational Schema, Constraints & Golden Data Migration",
                "target_scope": ["PORT.CUSTOMER", "PORT.CARD_ACCOUNT", "COLLDB"],
                "dependencies": ["W0"],
                "deliverables": [
                    "Target PostgreSQL DDL preserving CHAR(8) IDs, CHAR(5) ZIP, DECIMAL(13,2), ACTIVE_CD, ROW_VERSION",
                    "Check constraints strengthening legacy writer invariants (positive sequence, valid states O/C and Y/N)",
                    "Collection root & event schema preserving (ACCOUNT_ID, EVENT_DATE, EVENT_SEQUENCE) uniqueness",
                    "Shared lock protocol specification for account origination vs customer retirement",
                ],
                "acceptance_cases": ["C02", "C08", "C13", "D01", "D03", "D05"],
                "supplemental_cases": ["B06_invalid_history_key", "B07_inactive_customer"],
                "rollback_trigger": "Loss of leading zeros, decimal truncation on 99999999999.99, or sequence collision",
                "exit_criteria": "100% golden fixture row parity and foreign-key/sequence invariant checks pass",
            },
            {
                "wave_id": "W2",
                "title": "CUSTMNT (CMNT) Service & Optimistic Concurrency Implementation",
                "target_scope": ["CUSTMNT"],
                "dependencies": ["W1"],
                "deliverables": [
                    "Customer CRUD & logical retirement service matching CUSTMNT paragraphs",
                    "Syntactic contact validation (ID, required fields, state, ZIP, phone exchange 2-9)",
                    "Optimistic ROW_VERSION check, version cap 999,999,999 guard, and two-step retire confirmation",
                    "Closed-account retirement guard and explicit rollback/uncertain-commit response mapping",
                ],
                "acceptance_cases": cmnt_cases,
                "supplemental_cases": [
                    "B01_retirement_cancellation",
                    "B02_version_boundary",
                    "B03_rollback_abend",
                    "B11_lost_commit_acknowledgment",
                ],
                "rollback_trigger": "Any stale update overwrite, retired-ID reuse, or closed-account deletion",
                "exit_criteria": "All C01-C14 and B01-B03, B11 cases pass parity against Reference oracle",
            },
            {
                "wave_id": "W3",
                "title": "DEBTBRW (DBRW) Delinquency Browse & Collection History Implementation",
                "target_scope": ["DEBTBRW"],
                "dependencies": ["W1"],
                "deliverables": [
                    "Delinquency eligibility query (active customer, state O, balance > 0, paid < min, due < business_date)",
                    "Delinquency band calculator (01-29, 30-59, 60-89, 90+ DAYS LATE) including leap-day calendar days",
                    "Keyset account pagination and chronological history advance with <= business_date filtering",
                    "Degraded history isolation preserving DB2 summary when collection store errors",
                ],
                "acceptance_cases": dbrw_cases,
                "supplemental_cases": [
                    "B04_leap_day",
                    "B05_ims_retry_current_position",
                    "B06_invalid_history_key",
                    "B07_inactive_customer",
                    "B08_input_and_cursor_reset",
                    "B09_fetch_error_precedence",
                    "B10_next_account_insert_below_anchor",
                ],
                "rollback_trigger": "Due-today false positive, future event leak, or decimal rounding discrepancy",
                "exit_criteria": "All D01-D09 and B04-B10 cases pass parity against expected-browse.csv & Reference",
            },
            {
                "wave_id": "W4",
                "title": "Dual-Run Differential Verification & Mutation Testing",
                "target_scope": ["CUSTMNT", "DEBTBRW"],
                "dependencies": ["W2", "W3"],
                "deliverables": [
                    "Differential replay harness comparing target API responses against reference/contract.schema.json",
                    "Fault-injection suite covering DB2 SQLCODEs, commit uncertainty, rollback failure, and IMS status codes",
                    "Target mutation suite verifying stale-write, closed-link, due-today, minimum-met, cents, future-event, rollback kills",
                ],
                "acceptance_cases": sorted(case_ids),
                "supplemental_cases": sorted(supp_ids),
                "rollback_trigger": "Differential mismatch on any contract field, message, or persisted row state",
                "exit_criteria": "Zero differential mismatches across all 34 tests + 7/7 target mutations killed",
            },
            {
                "wave_id": "W5",
                "title": "Controlled Strangler Cutover & Mainframe Verification Sign-Off",
                "target_scope": ["CUSTMNT", "DEBTBRW"],
                "dependencies": ["W4"],
                "deliverables": [
                    "Canary routing for DBRW (read-only) followed by CMNT (read/write) with shared lock coordination",
                    "Reconciliation audit verifying zero retired-ID reuse or cross-store anomalies",
                    "Explicit resolution/acceptance of open mainframe gaps (EBCDIC collation, CICS 3270 MDT/FSET, GnuCOBOL/mainframe run)",
                ],
                "acceptance_cases": sorted(case_ids),
                "supplemental_cases": sorted(supp_ids),
                "rollback_trigger": "Reconciliation drift or elevated latency/error rate at cutover boundary",
                "exit_criteria": "Human governance sign-off and production parity audit passed",
            },
        ]

        return {
            "plan_version": "1.0.0",
            "status": "PROPOSED_PENDING_HUMAN_APPROVAL",
            "target_implementation_started": False,
            "waves": waves,
            "traceability_summary": {
                "total_business_rules_mapped": len(rules),
                "acceptance_cases_covered": len(case_ids),
                "supplemental_cases_covered": len(supp_ids),
            },
        }

    def _evaluate_governance(self, ctx: dict[str, Any]) -> dict[str, Any]:
        integrity_ok = bool(ctx.get("integrity_ok"))
        verification_passed = bool(ctx.get("verification_passed"))
        provider_offline = bool(ctx.get("provider_offline"))
        migration_not_implemented = bool(ctx.get("migration_not_implemented"))
        rule_count = int(ctx.get("business_rule_count", 0))
        wave_count = int(ctx.get("wave_count", 0))

        checks = [
            {"id": "GOV-01", "control": "Frozen baseline integrity (26 SHA-256 files)", "passed": integrity_ok},
            {"id": "GOV-02", "control": "Acceptance & mutation verification gate", "passed": verification_passed},
            {"id": "GOV-03", "control": "Zero paid API / strict offline provider compliance", "passed": provider_offline},
            {"id": "GOV-04", "control": "Phase 3 scope boundary (target migration not implemented)", "passed": migration_not_implemented},
            {"id": "GOV-05", "control": "Traceable rules and migration waves generated", "passed": rule_count >= 10 and wave_count >= 5},
        ]

        if not integrity_ok:
            decision = "block_halt"
            rationale = "Frozen baseline integrity check failed; mission must halt immediately."
        elif not verification_passed or rule_count < 10 or wave_count < 5:
            decision = "retry_remediation"
            rationale = "Verification or planning coverage incomplete; route back for bounded remediation."
        elif not provider_offline or not migration_not_implemented:
            decision = "block_halt"
            rationale = "Policy violation detected (paid provider or unauthorized target code emission)."
        else:
            decision = "approve_for_human_gate"
            rationale = "All Phase 3 automated governance, security, and verification controls passed; ready for human approval checkpoint."

        threats = [
            {
                "id": "TM-01",
                "stride": "Tampering",
                "asset": "Frozen legacy baseline & golden fixtures",
                "risk": "Unauthorized modification of COBOL/DDL/CSV artifacts corrupting equivalence oracle",
                "mitigation": "Dual-copy SHA-256 verification before and after mission; read-only MCP tool annotations",
                "status": "MITIGATED",
            },
            {
                "id": "TM-02",
                "stride": "Elevation of Privilege / Path Traversal",
                "asset": "MCP Server inspect_source & repo_inventory",
                "risk": "Path traversal (../) or reading sensitive host/git/venv/credential files",
                "mitigation": "resolve_safe_repo_path jail check via Path.is_relative_to + blocked hidden dirs",
                "status": "MITIGATED",
            },
            {
                "id": "TM-03",
                "stride": "Information Disclosure",
                "asset": "Customer PII (FULL_NAME, STREET, CITY, ZIP, PHONE)",
                "risk": "Exposure of customer PII in logs, checkpoints, or error traces during migration",
                "mitigation": "Phase 3 processes schema/rules/synthetic fixtures only; Phase 4 target must enforce TLS, encryption at rest, and PII redaction in logs",
                "status": "CONTROL_SPECIFIED_FOR_PHASE_4",
            },
            {
                "id": "TM-04",
                "stride": "Tampering / Race Condition (TOCTOU)",
                "asset": "PORT.CUSTOMER retirement vs PORT.CARD_ACCOUNT origination",
                "risk": "Account inserted for customer being concurrently retired (audit finding on shared lock protocol)",
                "mitigation": "Enforce row-level FOR UPDATE lock protocol and NOT EXISTS check inside single ACID transaction",
                "status": "CONTROL_SPECIFIED_FOR_PHASE_4",
            },
            {
                "id": "TM-05",
                "stride": "Repudiation / Ambiguous Commit",
                "asset": "CUSTMNT syncpoint & lost terminal acknowledgment (C14, B11)",
                "risk": "Client retries non-idempotent mutation or loses track of persisted version",
                "mitigation": "Optimistic ROW_VERSION check + explicit ambiguous-commit status + client reread rule",
                "status": "CONTROL_SPECIFIED_FOR_PHASE_4",
            },
            {
                "id": "TM-06",
                "stride": "Denial of Service / Unbounded Agent Loops",
                "asset": "Autonomous LangGraph multi-agent orchestration",
                "risk": "Infinite retry loops or runaway MCP tool calls exhausting compute/budget",
                "mitigation": "Explicit BudgetConfig (max_steps, max_tool_calls) and bounded retry_counts enforced on every graph transition",
                "status": "MITIGATED",
            },
            {
                "id": "TM-07",
                "stride": "Elevation / Unauthorized Production Change",
                "asset": "Target migration execution (Phase 4)",
                "risk": "Autonomous engine generating/deploying target code without human sign-off",
                "mitigation": "Mandatory LangGraph interrupt() human approval gate persisted in SQLite checkpoint",
                "status": "MITIGATED",
            },
        ]

        return {
            "decision": decision,
            "rationale": rationale,
            "checks": checks,
            "threat_model": threats,
            "open_equivalence_disclaimers": [
                "GnuCOBOL (cobc) is unavailable on the recorded Windows host; GnuCOBOL compilation/execution is not claimed here.",
                "Actual IBM MVS/XA mainframe compilation, BMS 3270 hardware MDT/FSET, DB2 RR/CS lock contention, and EBCDIC collation remain open verification gaps.",
            ],
        }
