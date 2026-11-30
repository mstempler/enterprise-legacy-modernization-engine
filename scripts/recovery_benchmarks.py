import json
import csv
import os
import time
import math
import statistics
import psycopg
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from fastapi.testclient import TestClient
from api import app
from engine import Modernization, CustomerSession

ROOT = Path("/repo")
URL = os.environ["DATABASE_URL"]

def connect():
    for _ in range(60):
        try:
            return psycopg.connect(URL)
        except psycopg.OperationalError:
            time.sleep(1)
    raise RuntimeError("Database unavailable")

with connect() as conn:
    conn.execute((ROOT / "target/schema.sql").read_text(encoding="utf-8-sig"))
    for table, filename in (
        ("customer", "customers"),
        ("card_account", "card-accounts"),
        ("collection_root", "collection-roots"),
        ("collection_event", "collection-events")
    ):
        path = ROOT / "evidence/baseline/original/test-data" / (filename + ".csv")
        with path.open(encoding="ascii") as stream:
            rows = list(csv.DictReader(stream))
        columns = ",".join(rows[0])
        placeholders = ",".join(["%s"] * len(rows[0]))
        with conn.cursor() as cur:
            cur.executemany(
                f"INSERT INTO modern.{table} ({columns}) VALUES ({placeholders})",
                [tuple(row.values()) for row in rows]
            )

report = {
    "environment": "local Docker / PostgreSQL / FastAPI TestClient",
    "network_latency_included": False,
    "production_capacity_claim": False,
    "benchmarks": {}
}

with TestClient(app) as client:
    for name, endpoint, payload in (
        ("customer_read", "/customer", {
            "key": "Enter", "identifier": "10000001"
        }),
        ("delinquency_browse", "/browse", {
            "key": "Enter", "identifier": "20000001"
        })
    ):
        transaction = "customer" if name == "customer_read" else "browse"
        token = client.post("/sessions", json={
            "transaction":transaction
        }).json()["session_id"]
        endpoint = f"/sessions/{token}/{transaction}"
        for _ in range(20):
            response = client.post(endpoint, json=payload)
            assert response.status_code == 200

        samples = []
        started = time.perf_counter()

        for _ in range(250):
            t = time.perf_counter()
            response = client.post(endpoint, json=payload)
            elapsed = (time.perf_counter() - t) * 1000
            assert response.status_code == 200, response.text
            body = response.json()["screen"]

            if name == "customer_read":
                assert body["message"] == "CUSTOMER FOUND."
            else:
                assert body["fields"]["account_id"] == "20000001"

            samples.append(elapsed)

        duration = time.perf_counter() - started
        ordered = sorted(samples)

        report["benchmarks"][name] = {
            "requests": len(samples),
            "errors": 0,
            "p50_ms": round(statistics.median(samples), 3),
            "p95_ms": round(ordered[math.ceil(len(samples)*0.95)-1], 3),
            "p99_ms": round(ordered[math.ceil(len(samples)*0.99)-1], 3),
            "max_ms": round(max(samples), 3),
            "requests_per_second": round(len(samples)/duration, 2)
        }

barrier = Barrier(2, timeout=15)

def concurrent_update(phone):
    engine = Modernization()
    try:
        session = CustomerSession()
        engine.customer(session, "Enter", "10000004")
        row = engine.stored("10000004")
        contact = {
            k: row[k] for k in (
                "full_name","street","city","state_cd","zip_code","phone"
            )
        }
        contact["phone"] = phone
        barrier.wait()
        result = engine.customer(session,"PF5","10000004",**contact)
        return result.message
    finally:
        engine.close()

with ThreadPoolExecutor(max_workers=2) as pool:
    results = list(pool.map(
        concurrent_update,
        ["5035550194","5035550195"]
    ))

with connect() as conn:
    version, phone = conn.execute("""
        SELECT row_version,phone FROM modern.customer
        WHERE customer_id='10000004'
    """).fetchone()

passed = (
    results.count("CUSTOMER UPDATED.") == 1
    and sum(r.startswith("RECORD CHANGED") for r in results) == 1
    and version == 8
)

report["concurrent_write"] = {
    "responses": results,
    "final_version": version,
    "final_phone": phone,
    "passed": passed
}

print(json.dumps(report, indent=2))
assert passed, "Concurrent write validation failed"
