import json
from pathlib import Path
from itertools import zip_longest

folder = Path("evidence/equivalence")

def load(name):
    return json.loads((folder / name).read_text(encoding="utf-8-sig"))

target = load("postgresql.json")
cobol = load("cobol.json")

def accepted(report):
    counts = report["acceptance"]["counts"]
    return (
        counts["passed"] == 34
        and not any(counts[k] for k in ("failed","error","skipped"))
    )

differences = []
missing = object()

for i, (left, right) in enumerate(zip_longest(
    target["traces"], cobol["traces"], fillvalue=missing
)):
    if left is missing or right is missing:
        differences.append({"test_index": i, "error": "missing trace"})
        continue

    for j, (a, b) in enumerate(zip_longest(left, right, fillvalue=missing)):
        if a != b:
            differences.append({
                "test_index": i,
                "operation_index": j,
                "postgresql": None if a is missing else a,
                "cobol": None if b is missing else b
            })

mutants = target["mutations"]
killed = sum(m["killed"] for m in mutants.values())

summary = {
    "postgresql_acceptance": target["acceptance"]["counts"],
    "cobol_acceptance": cobol["acceptance"]["counts"],
    "mutations_killed": killed,
    "mutations_total": len(mutants),
    "api_checks": target["api"],
    "differential_mismatches": len(differences),
    "target_trace_operations": sum(map(len,target["traces"])),
    "cobol_trace_operations": sum(map(len,cobol["traces"])),
    "frozen_files": target["frozen_files"],
    "api_cost_usd": 0,
    "published": False,
    "phase4_functional_gate": accepted(target) and all(target["api"].values()),
    "phase5_equivalence_gate": (
        accepted(target) and accepted(cobol)
        and killed == 7 and len(mutants) == 7 and not differences
    ),
    "limitations": [
        "Shared source-derived business logic",
        "GnuCOBOL with emulated mainframe dependencies",
        "Finite test coverage, not formal equivalence proof",
        "API session security hardening remains pending"
    ]
}

(folder / "differences.json").write_text(
    json.dumps(differences, indent=2, default=str)
)
(folder / "summary.json").write_text(json.dumps(summary, indent=2))

print(json.dumps(summary, indent=2))

for backend, report in (("POSTGRESQL",target),("COBOL",cobol)):
    for name, result in report["acceptance"]["tests"].items():
        if result["status"] != "passed":
            print(backend, name, json.dumps(result))

for name, result in mutants.items():
    if not result["killed"]:
        print("MUTATION NOT KILLED:",name,json.dumps(result))

for difference in differences[:10]:
    print("DIFFERENTIAL MISMATCH:",json.dumps(difference))

