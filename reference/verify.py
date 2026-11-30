"""Run the offline baseline and record observed results as JSON."""
import argparse
import hashlib
import importlib
import io
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from reference.harness import ROOT, Reference
from reference.translate import PROGRAMS, build, translate

EVIDENCE = ROOT / "evidence/baseline"
MUTATIONS = {
    "stale-write": "C06",
    "ignore-closed-link": "C13",
    "due-today": "D04",
    "minimum-met": "D04",
    "drop-cents": "D05",
    "future-event": "D02",
    "commit-on-rollback": "C14",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_frozen():
    manifest = json.loads((EVIDENCE / "original-sha256.json").read_text(encoding="ascii"))
    snapshot = EVIDENCE / "original"
    if {p.relative_to(snapshot).as_posix() for p in snapshot.rglob("*") if p.is_file()} != set(manifest):
        raise ValueError("Frozen snapshot and manifest paths differ")
    for path, expected in manifest.items():
        for candidate in (ROOT / path, snapshot / path):
            if digest(candidate.read_bytes()) != expected:
                raise ValueError(f"Original SHA-256 mismatch for {candidate}")
    return len(manifest)


class Results(unittest.TextTestResult):
    def __init__(self, *args):
        super().__init__(*args)
        self.records = {}

    def startTest(self, test):
        super().startTest(test)
        self.started = time.perf_counter()
        self.records[test.id()] = {"status": "passed"}

    def stopTest(self, test):
        self.records[test.id()]["seconds"] = round(time.perf_counter() - self.started, 6)
        super().stopTest(test)

    def addFailure(self, test, error):
        super().addFailure(test, error)
        self.records[test.id()].update(status="failed", detail=self.failures[-1][1])

    def addError(self, test, error):
        super().addError(test, error)
        self.records[test.id()].update(status="error", detail=self.errors[-1][1])

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.records[test.id()].update(status="skipped", detail=reason)

    def addSubTest(self, test, subtest, error):
        super().addSubTest(test, subtest, error)
        if error:
            record = self.records[test.id()]
            status = "failed" if issubclass(error[0], test.failureException) else "error"
            if record["status"] != "error":
                record["status"] = status
            record.setdefault("subtest_details", []).append(self._exc_info_to_string(error, subtest))


def run_suite(factory, case=None):
    tests_dir = ROOT / "tests/reference"
    sys.path.insert(0, str(tests_dir))
    try:
        tests = importlib.import_module("test_acceptance")
        original = tests.Reference
        tests.Reference = factory
        try:
            loader = unittest.TestLoader()
            suite = (loader.loadTestsFromName("Acceptance.test_" + case, tests) if case
                     else loader.loadTestsFromTestCase(tests.Acceptance))
            started = time.perf_counter()
            result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=Results).run(suite)
        finally:
            tests.Reference = original
    finally:
        sys.path.pop(0)
    return {
        "seconds": round(time.perf_counter() - started, 6),
        "counts": {status: sum(row["status"] == status for row in result.records.values())
                   for status in ("passed", "failed", "error", "skipped")},
        "tests": result.records,
    }


def command(*args):
    try:
        result = subprocess.run(args, capture_output=True, timeout=15)
        return {"exit_code": result.returncode,
                "stdout": decode_probe(result.stdout), "stderr": decode_probe(result.stderr)}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"error": str(error)}


def decode_probe(value):
    encoding = "utf-16-le" if b"\0" in value else "utf-8"
    return value.decode(encoding, errors="replace").strip()


def summarize(report):
    for mode, run in report["runs"].items():
        print(mode, run.get("counts", {}))
        if "reason" in run:
            print(run["reason"])
    if report["mutations"]:
        print("Mutation results", {name: row["result"] for name, row in report["mutations"].items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("simulation", "cobol", "auto"), default="auto")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    count = verify_frozen()
    trace = json.loads((EVIDENCE / "traceability.json").read_text(encoding="utf-8-sig"))
    expected = {row["case"] for row in trace["cases"]}
    authored = set(re.findall(r"^\| ([CD][0-9]{2}) \|",
                             (EVIDENCE / "original/test-data/expected-results.md").read_text(), re.M))
    if expected != authored or len(expected) != 23:
        raise ValueError("Traceability does not match the independent acceptance specification")
    environment = {
        "platform": platform.platform(), "python": sys.version.splitlines()[0],
        "sqlite": sqlite3.sqlite_version, "cobc": command("cobc", "--version") if shutil.which("cobc") else None,
        "docker_client": command("docker", "--version") if shutil.which("docker") else None,
        "docker_engine": command("docker", "info", "--format", "{{.ServerVersion}}") if shutil.which("docker") else None,
    }
    if os.name == "nt":
        environment["wsl_distributions"] = command("wsl", "-l", "-q")
        if shutil.which("docker"):
            environment["docker_desktop_linux_engine"] = command(
                "docker", "-H", "npipe:////./pipe/dockerDesktopLinuxEngine", "info", "--format", "{{.ServerVersion}}")
    for endpoint in ("docker_engine", "docker_desktop_linux_engine"):
        probe = environment.get(endpoint)
        if probe is not None:
            probe["operational"] = bool(probe.get("exit_code") == 0 and probe.get("stdout"))
    report = {
        "frozen_artifacts_verified": count,
        "environment": environment,
        "generated_cobol_sha256": {name: digest(translate(name).encode("ascii")) for name in PROGRAMS},
        "runs": {}, "mutations": {}, "requirements": {},
    }
    failed = False
    if args.backend != "cobol":
        baseline = run_suite(lambda mutation=None: Reference())
        report["runs"][Reference.mode] = baseline
        failed |= bool(baseline["counts"]["failed"] or baseline["counts"]["error"])
        for name, case in MUTATIONS.items():
            run = run_suite(lambda mutation=None: Reference(mutation=name), case)
            checks = run["counts"]
            outcome = ("error" if checks["error"] else "killed" if checks["failed"] else "survived")
            report["mutations"][name] = {"result": outcome, "case": case, **run}
            failed |= outcome != "killed"
    if args.backend != "simulation":
        from reference.cobol import CobolReference

        if environment["cobc"] is None:
            report["runs"][CobolReference.mode] = {
                "reason": "cobc unavailable; GnuCOBOL compilation and execution were not performed",
                "counts": {"passed": 0, "failed": 0, "error": 0, "skipped": len(trace["test_methods"])},
                "tests": {entry: {"status": "skipped", "detail": "cobc unavailable"}
                          for entry in trace["test_methods"]},
            }
            failed |= args.backend == "cobol"
        else:
            with tempfile.TemporaryDirectory(dir=ROOT) as directory:
                try:
                    binaries = build(Path(directory))
                except (OSError, subprocess.SubprocessError) as error:
                    report["runs"][CobolReference.mode] = {"reason": str(error), "stage": "compile"}
                    failed = True
                else:
                    run = run_suite(lambda mutation=None: CobolReference(binaries))
                    report["runs"][CobolReference.mode] = run
                    failed |= bool(run["counts"]["failed"] or run["counts"]["error"] or run["counts"]["skipped"])
    for mode, run in report["runs"].items():
        records = run.get("tests", {})
        if set(records) != set(trace["test_methods"]):
            failed = True
        cases = {test.rsplit(".test_", 1)[-1] for test, result in records.items() if result["status"] == "passed"}
        report["requirements"][mode] = {"acceptance_executed_and_passed": sorted(expected & cases),
                                         "acceptance_not_passed": sorted(expected - cases),
                                         "supplemental_passed": sorted(cases - expected)}
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summarize(report)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
