"""Read-only repository intelligence and controlled verification service backing the MCP server."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from modernization.config import (
    BLOCKED_PATH_PARTS,
    ROOT,
    classify_repo_path,
    resolve_safe_repo_path,
)
from modernization.parsers import build_dependency_graph

MAX_INSPECT_LINES = 400
MAX_INSPECT_BYTES = 65_536


class RepositoryReadOnlyService:
    """Strictly read-only service implementing the six Phase 3 MCP capabilities."""

    def __init__(self, repo_root: Path | None = None) -> None:
        self.repo_root = (repo_root or ROOT).resolve()
        self.baseline_dir = self.repo_root / "evidence" / "baseline"

    def _manifest(self) -> dict[str, str]:
        manifest_path = self.baseline_dir / "original-sha256.json"
        return json.loads(manifest_path.read_text(encoding="ascii"))

    @staticmethod
    def _sha256(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def repo_inventory(self, category: str | None = None) -> dict[str, Any]:
        """List repository artifacts with categories, byte sizes, and frozen-manifest status."""
        manifest = self._manifest()
        items: list[dict[str, Any]] = []
        for path in sorted(self.repo_root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(self.repo_root)
            if any(part in BLOCKED_PATH_PARTS or part.startswith(".") for part in rel.parts):
                continue
            rel_posix = rel.as_posix()
            cat = classify_repo_path(rel_posix)
            if category and cat != category:
                continue
            items.append(
                {
                    "path": rel_posix,
                    "category": cat,
                    "size_bytes": path.stat().st_size,
                    "frozen": rel_posix in manifest,
                }
            )
        counts: dict[str, int] = {}
        for item in items:
            counts[item["category"]] = counts.get(item["category"], 0) + 1
        return {
            "repo_root": str(self.repo_root),
            "filter_category": category,
            "total_files": len(items),
            "frozen_files_in_scope": sum(1 for item in items if item["frozen"]),
            "category_counts": counts,
            "files": items,
        }

    def inspect_source(self, path: str, start_line: int = 1, end_line: int = 200) -> dict[str, Any]:
        """Read-only, line-bounded, path-jailed source inspection."""
        if start_line < 1 or end_line < start_line:
            raise ValueError(f"Invalid line range: start_line={start_line}, end_line={end_line}")
        if end_line - start_line + 1 > MAX_INSPECT_LINES:
            end_line = start_line + MAX_INSPECT_LINES - 1

        target = resolve_safe_repo_path(self.repo_root, path)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"File not found: {path}")

        raw_bytes = target.read_bytes()
        if b"\x00" in raw_bytes[:1024]:
            raise ValueError(f"Binary file inspection is not permitted: {path}")
        if len(raw_bytes) > MAX_INSPECT_BYTES and start_line == 1 and end_line == MAX_INSPECT_LINES:
            pass  # Line slicing still bounds returned payload.

        text = raw_bytes.decode("utf-8", errors="replace")
        all_lines = text.splitlines()
        total_lines = len(all_lines)
        bounded_end = min(end_line, total_lines)
        selected = [
            {"line": idx, "text": all_lines[idx - 1]}
            for idx in range(start_line, bounded_end + 1)
        ]
        rel_posix = target.relative_to(self.repo_root).as_posix()
        manifest = self._manifest()
        return {
            "path": rel_posix,
            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "frozen": rel_posix in manifest,
            "total_lines": total_lines,
            "start_line": start_line,
            "end_line": bounded_end,
            "truncated": bounded_end < total_lines,
            "lines": selected,
        }

    def get_dependency_graph(self, programs: list[str] | None = None) -> dict[str, Any]:
        """Retrieve deterministic parsed dependency graph across COBOL, BMS, copybooks, DB2, IMS, and JCL."""
        return build_dependency_graph(self.repo_root, programs_filter=programs)

    def run_baseline_verification(
        self,
        backend: str = "simulation",
        case: str | None = None,
    ) -> dict[str, Any]:
        """Execute controlled read-only baseline verification without modifying frozen files."""
        if backend not in ("simulation", "auto"):
            raise ValueError(f"Controlled execution only permits 'simulation' or 'auto', got {backend!r}")

        if case:
            from reference.harness import Reference
            from reference.verify import run_suite

            integrity = self.verify_integrity()
            suite = run_suite(lambda mutation=None: Reference(), case=case)
            return {
                "mode": "targeted_case",
                "case": case,
                "integrity_ok": integrity["integrity_ok"],
                "suite": suite,
            }

        cmd = [sys.executable, "-B", "-m", "reference.verify", "--backend", backend]
        proc = subprocess.run(
            cmd,
            cwd=str(self.repo_root),
            capture_output=True,
            text=True,
            timeout=60,
        )
        from reference.harness import Reference
        from reference.verify import MUTATIONS, run_suite

        integrity = self.verify_integrity()
        baseline_suite = run_suite(lambda mutation=None: Reference())
        mutation_summary: dict[str, Any] = {}
        for mut_name, mut_case in MUTATIONS.items():
            mut_run = run_suite(lambda mutation=None, _m=mut_name: Reference(mutation=_m), mut_case)
            counts = mut_run["counts"]
            outcome = "error" if counts["error"] else "killed" if counts["failed"] else "survived"
            mutation_summary[mut_name] = {"case": mut_case, "result": outcome, "counts": counts}

        return {
            "mode": f"controlled_verify_{backend}",
            "cli_exit_code": proc.returncode,
            "cli_stdout": proc.stdout.strip(),
            "cli_stderr": proc.stderr.strip(),
            "integrity_ok": integrity["integrity_ok"],
            "frozen_artifacts_verified": integrity["verified_count"],
            "simulation": {
                "counts": baseline_suite["counts"],
                "seconds": baseline_suite["seconds"],
                "test_ids": sorted(baseline_suite["tests"]),
            },
            "mutations": mutation_summary,
            "all_mutations_killed": all(m["result"] == "killed" for m in mutation_summary.values()),
        }

    def get_evidence(self, artifact: str = "summary") -> dict[str, Any]:
        """Retrieve verified baseline evidence artifacts safely (read-only)."""
        artifact_map = {
            "audit": self.baseline_dir / "audit.md",
            "results": self.baseline_dir / "results.json",
            "traceability": self.baseline_dir / "traceability.json",
            "reproducibility": self.baseline_dir / "reproducibility.json",
            "sha256": self.baseline_dir / "original-sha256.json",
            "example-observed": self.baseline_dir / "example-observed.json",
        }
        if artifact == "summary":
            results = json.loads(artifact_map["results"].read_text(encoding="utf-8"))
            repro = json.loads(artifact_map["reproducibility"].read_text(encoding="utf-8"))
            trace = json.loads(artifact_map["traceability"].read_text(encoding="utf-8-sig"))
            return {
                "frozen_artifacts_verified": results.get("frozen_artifacts_verified"),
                "environment": results.get("environment"),
                "generated_cobol_sha256": results.get("generated_cobol_sha256"),
                "simulation_counts": results.get("runs", {})
                .get("python-simulation-with-source-sql", {})
                .get("counts"),
                "gnucobol_status": results.get("runs", {})
                .get("gnucobol-with-emulated-dependencies", {})
                .get("reason"),
                "mutation_results": {
                    k: v.get("result") for k, v in results.get("mutations", {}).items()
                },
                "reproducibility": repro,
                "acceptance_case_count": len(trace.get("cases", [])),
                "supplemental_case_count": len(trace.get("supplemental", [])),
            }
        if artifact not in artifact_map:
            raise ValueError(f"Unknown evidence artifact {artifact!r}; valid: {sorted([*artifact_map, 'summary'])}")
        target = artifact_map[artifact]
        raw = target.read_text(encoding="utf-8-sig")
        if target.suffix == ".json":
            return {"artifact": artifact, "path": target.relative_to(self.repo_root).as_posix(), "data": json.loads(raw)}
        return {"artifact": artifact, "path": target.relative_to(self.repo_root).as_posix(), "text": raw}

    def verify_integrity(self) -> dict[str, Any]:
        """Verify SHA-256 checksums for all 26 frozen legacy artifacts in root and snapshot trees."""
        manifest = self._manifest()
        snapshot = self.baseline_dir / "original"
        snapshot_paths = {p.relative_to(snapshot).as_posix() for p in snapshot.rglob("*") if p.is_file()}
        manifest_paths = set(manifest)

        mismatches: list[dict[str, Any]] = []
        verified: list[str] = []

        extra_snapshot = sorted(snapshot_paths - manifest_paths)
        missing_snapshot = sorted(manifest_paths - snapshot_paths)
        for rel in sorted(manifest_paths):
            expected = manifest[rel]
            root_file = self.repo_root / rel
            snap_file = snapshot / rel
            root_ok = root_file.exists() and self._sha256(root_file) == expected
            snap_ok = snap_file.exists() and self._sha256(snap_file) == expected
            if root_ok and snap_ok:
                verified.append(rel)
            else:
                mismatches.append(
                    {
                        "path": rel,
                        "expected_sha256": expected,
                        "root_sha256": self._sha256(root_file) if root_file.exists() else None,
                        "snapshot_sha256": self._sha256(snap_file) if snap_file.exists() else None,
                    }
                )

        integrity_ok = not mismatches and not extra_snapshot and not missing_snapshot and len(verified) == len(manifest)
        return {
            "integrity_ok": integrity_ok,
            "expected_count": len(manifest),
            "verified_count": len(verified),
            "mismatches": mismatches,
            "extra_snapshot_files": extra_snapshot,
            "missing_snapshot_files": missing_snapshot,
            "verified_paths": verified,
        }
