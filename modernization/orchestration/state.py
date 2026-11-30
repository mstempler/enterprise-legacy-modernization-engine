"""Typed LangGraph state schema for the modernization mission."""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class MissionState(TypedDict):
    """Strongly-typed state persisted across LangGraph nodes and SQLite checkpoints."""

    mission_id: str
    target_programs: list[str]
    provider_name: str
    mcp_transport: str

    integrity_ok: bool
    integrity_report: dict[str, Any]

    budget_max_steps: int
    budget_steps_used: int
    budget_max_tool_calls: int
    budget_tool_calls_used: int
    budget_exceeded: bool

    retry_counts: dict[str, int]
    max_retries: int

    stage_status: dict[str, str]
    current_stage: str
    errors: Annotated[list[str], operator.add]
    audit_trail: Annotated[list[dict[str, Any]], operator.add]

    discovery_report: dict[str, Any]
    dependency_graph: dict[str, Any]
    semantic_report: dict[str, Any]
    architecture_design: dict[str, Any]
    migration_plan: dict[str, Any]
    verification_report: dict[str, Any]
    governance_report: dict[str, Any]

    human_approval: dict[str, Any]
    status: str
