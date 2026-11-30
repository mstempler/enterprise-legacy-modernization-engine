"""Configuration, path jailing, and budget settings for the modernization engine."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
BASELINE_EVIDENCE_DIR = ROOT / "evidence" / "baseline"
PHASE3_EVIDENCE_DIR = ROOT / "evidence" / "phase3"
DEFAULT_CHECKPOINT_DB = PHASE3_EVIDENCE_DIR / "checkpoints.sqlite"

BLOCKED_PATH_PARTS = frozenset({".git", ".venv", "__pycache__", ".pytest_cache", ".env"})
ALLOWED_CATEGORIES = (
    "cobol",
    "copybook",
    "bms",
    "db2",
    "ims",
    "jcl",
    "spec",
    "test-data",
    "reference",
    "tests",
    "evidence",
    "docs",
    "modernization",
    "other",
)


@dataclass(frozen=True)
class BudgetConfig:
    """Execution and retry bounds enforced by LangGraph orchestration."""

    max_steps: int = 25
    max_tool_calls: int = 80
    max_retries: int = 2


@dataclass(frozen=True)
class ProviderConfig:
    """Provider selection configuration (strictly offline by default)."""

    provider_name: str = "deterministic-offline"
    allow_paid_apis: bool = False


@dataclass(frozen=True)
class MissionConfig:
    """Top-level configuration for a Phase 3 modernization mission."""

    repo_root: Path = ROOT
    target_programs: tuple[str, ...] = ("CUSTMNT", "DEBTBRW")
    mcp_transport: Literal["stdio", "inprocess"] = "stdio"
    checkpoint_db: Path = DEFAULT_CHECKPOINT_DB
    evidence_dir: Path = PHASE3_EVIDENCE_DIR
    budget: BudgetConfig = field(default_factory=BudgetConfig)
    provider: ProviderConfig = field(default_factory=ProviderConfig)


def classify_repo_path(rel_path: str) -> str:
    """Categorize a repository-relative POSIX path deterministically."""
    normalized = rel_path.replace("\\", "/").lstrip("./")
    if normalized.startswith("evidence/"):
        return "evidence"
    if normalized.startswith("legacy/cobol/") or normalized.endswith(".cbl"):
        return "cobol"
    if normalized.startswith("legacy/copybooks/") or normalized.endswith(".cpy"):
        return "copybook"
    if normalized.startswith("legacy/bms/") or normalized.endswith(".bms"):
        return "bms"
    if normalized.startswith("legacy/db2/") or normalized.endswith(".sql"):
        return "db2"
    if normalized.startswith("legacy/ims/") or normalized.endswith((".dbd", ".psb")):
        return "ims"
    if normalized.startswith("legacy/jcl/") or normalized.endswith(".jcl"):
        return "jcl"
    if normalized.startswith("specifications/"):
        return "spec"
    if normalized.startswith("test-data/"):
        return "test-data"
    if normalized.startswith("reference/"):
        return "reference"
    if normalized.startswith("tests/"):
        return "tests"
    if normalized.startswith("evidence/"):
        return "evidence"
    if normalized.startswith("docs/"):
        return "docs"
    if normalized.startswith("modernization/"):
        return "modernization"
    return "other"


def resolve_safe_repo_path(repo_root: Path, candidate: str) -> Path:
    """Resolve a relative path strictly inside repo_root, blocking traversal and hidden dirs."""
    if not candidate or candidate.startswith("/") or "\\" in candidate and ":" in candidate:
        raise ValueError(f"Absolute or drive-qualified path rejected: {candidate!r}")
    root_resolved = repo_root.resolve()
    target = (root_resolved / candidate).resolve()
    if not target.is_relative_to(root_resolved):
        raise ValueError(f"Path traversal outside repository rejected: {candidate!r}")
    rel_parts = target.relative_to(root_resolved).parts
    if any(part in BLOCKED_PATH_PARTS or part.startswith(".env") for part in rel_parts):
        raise ValueError(f"Access to restricted path rejected: {candidate!r}")
    return target
