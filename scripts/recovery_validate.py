import os
import csv
import json
import time
import psycopg
from pathlib import Path
from engine import Modernization, CustomerSession, BrowseSession
from fastapi.testclient import TestClient
from api import app

root = Path("/repo")
report = {"status": "running", "checks": {}, "api_cost_usd": 0}

try:
    for attempt in range(60):
        try:
            conn = psycopg.connect(os.environ["DATABASE_URL"])
            break
        except psycopg.OperationalError:
            time.sleep(2)
    else:
        raise RuntimeError("PostgreSQL readiness timeout")

    with conn:
        conn.execute((root / "target/schema.sql").read_text(encoding="utf-8-sig"))
        for table, filename in [
            ("customer","customers"),
            ("card_account","card-accounts"),
            ("collection_root","collection-roots"),
            ("collection_event","collection-events")
        ]:
            path = root / "evidence/baseline/original/test-data" / (filename + ".csv")
            with path.open(encoding="ascii") as stream:
                rows = list(csv.DictReader(stream))
            columns = list(rows[0])
            query = (
                "INSERT INTO modern." + table + "(" + ",".join(columns) +
                ") VALUES (" + ",".join(["%s"] * len(columns)) + ")"
            )
            with conn.cursor() as cursor:
                cursor.executemany(query, [tuple(r.values()) for r in rows])
            count = conn.execute("SELECT count(*) FROM modern." + table).fetchone()[0]
            assert count == len(rows)
            report["checks"][table] = count

    engine = Modernization()
    try:
        session = CustomerSession()
        screen = engine.customer(session, "Enter", "10000001")
        assert screen.message == "CUSTOMER FOUND.", screen
        assert session.version == 3
        report["checks"]["customer_read"] = "passed"

        browse = BrowseSession()
        screen = engine.browse(browse, "Enter", "20000004")
        assert screen.fields["balance_usd"] == "99999999999.99", screen
        report["checks"]["decimal_precision"] = "passed"

        screen = engine.browse(BrowseSession(), "Enter", "20000001")
        assert screen.fields["event_outcome"] == "NO ANSWER", screen
        report["checks"]["relational_history"] = "passed"

        first, second = CustomerSession(), CustomerSession()
        engine.customer(first, "Enter", "10000004")
        engine.customer(second, "Enter", "10000004")
        row = engine.stored("10000004")
        contact = {k: row[k] for k in ("full_name","street","city","state_cd","zip_code","phone")}
        contact["phone"] = "5035550194"
        assert engine.customer(first,"PF5","10000004",**contact).message == "CUSTOMER UPDATED."
        assert engine.customer(second,"PF5","10000004",**contact).message.startswith("RECORD CHANGED")
        report["checks"]["optimistic_concurrency"] = "passed"

        session = CustomerSession()
        engine.customer(session,"Enter","10000001")
        engine.customer(session,"PF6","10000001")
        assert engine.customer(session,"PF6","10000001").message.startswith("DELETE BLOCKED")
        report["checks"]["guarded_retirement"] = "passed"
    finally:
        engine.close()

    client = TestClient(app)
    assert client.get("/health").json()["backend"] == "postgresql"
    response = client.post("/customer", json={"key":"Enter","identifier":"10000001"})
    assert response.status_code == 200, response.text
    assert response.json()["screen"]["message"] == "CUSTOMER FOUND."
    report["checks"]["real_api"] = "passed"
    report["status"] = "passed"

except Exception as exc:
    report["status"] = "blocked"
    report["error"] = repr(exc)
    raise
finally:
    print(json.dumps(report, indent=2))
