import json
import os
import sys
import csv
import time
import psycopg
from pathlib import Path
from fastapi.testclient import TestClient
from api import app, SESSIONS

ROOT = Path("/repo")
URL = os.environ["DATABASE_URL"]

for attempt in range(60):
    try:
        conn = psycopg.connect(URL)
        break
    except psycopg.OperationalError:
        time.sleep(1)
else:
    raise RuntimeError("Database unavailable")

with conn:
    conn.execute((ROOT / "target/schema.sql").read_text(encoding="utf-8-sig"))

    for table, filename in (
        ("customer","customers"),
        ("card_account","card-accounts"),
        ("collection_root","collection-roots"),
        ("collection_event","collection-events")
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

checks = {}

with TestClient(app) as client:

    def check(name, condition):
        checks[name] = bool(condition)
        assert condition, name

    def session(transaction):
        response = client.post("/sessions", json={"transaction":transaction})
        assert response.status_code == 201, response.text
        return response.json()["session_id"]

    def execute(token, transaction, **payload):
        return client.post(
            f"/sessions/{token}/{transaction}", json=payload
        )

    check("database_health", client.get("/health").status_code == 200)

    first = session("customer")
    second = session("customer")
    browse = session("browse")

    check("unique_session_tokens", len({first,second,browse}) == 3)

    read = execute(first,"customer",key="Enter",identifier="10000004")

    check("customer_read", read.status_code == 200)
    check("customer_found", read.json()["screen"]["message"] == "CUSTOMER FOUND.")

    check("unknown_session", execute(
        "invalid","customer",key="Enter"
    ).status_code == 404)

    check("transaction_isolation", execute(
        first,"browse",key="Enter"
    ).status_code == 409)

    check("forged_position_rejected", execute(
        first,"customer",key="PF5",position={"version":7}
    ).status_code == 422)

    check("unknown_contact_field_rejected", execute(
        first,"customer",key="PF5",contact={"active_cd":"N"}
    ).status_code == 422)

    check("oversized_input_rejected", execute(
        first,"customer",key="Enter",identifier="123456789"
    ).status_code == 422)

    check("fault_injection_rejected", execute(
        first,"customer",key="Enter",faults={"db2.update":-911}
    ).status_code == 422)

    check("mutation_injection_rejected", execute(
        first,"customer",key="Enter",mutation="stale-write"
    ).status_code == 422)

    result = execute(browse,"browse",key="Enter",identifier="20000004")
    check("browse", result.status_code == 200)
    check("decimal_precision",
        result.json()["screen"]["fields"]["balance_usd"] == "99999999999.99")

    contact = {
        "full_name":"Elena Frost",
        "street":"26 Ash Street",
        "city":"Salem",
        "state_cd":"OR",
        "zip_code":"97301",
        "phone":"5035550194"
    }

    isolated = execute(
        second,"customer",key="PF5",identifier="10000004",contact=contact
    )

    check("unread_session_cannot_update",
        isolated.status_code == 200
        and isolated.json()["screen"]["message"] != "CUSTOMER UPDATED.")

    updated = execute(
        first,"customer",key="PF5",identifier="10000004",contact=contact
    )

    check("authorized_session_update",
        updated.status_code == 200
        and updated.json()["screen"]["message"] == "CUSTOMER UPDATED.")

    check("session_close",
        client.delete(f"/sessions/{first}").status_code == 200)

    check("closed_session_rejected", execute(
        first,"customer",key="Enter"
    ).status_code == 404)

    SESSIONS[second]["expires"] = time.monotonic() - 1

    check("expired_session_rejected", execute(
        second,"customer",key="Enter"
    ).status_code == 404)

print(json.dumps({
    "status":"passed",
    "checks":checks,
    "passed":sum(checks.values()),
    "total":len(checks),
    "limitations":[
        "Single-process in-memory sessions",
        "Bearer session tokens are not identity authentication",
        "Global lock serializes API transactions",
        "Production deployment requires authentication, TLS and rate limiting"
    ]
}, indent=2))
