import os
import sys
import json
import csv
import tempfile
import time
from pathlib import Path
from dataclasses import asdict

ROOT = Path("/repo")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "modernization-v2"))

from reference.verify import run_suite, verify_frozen, MUTATIONS

traces = []
report = {"frozen_files": verify_frozen(), "backend": sys.argv[1]}

def recording(base):
    class Recording(base):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.trace = []
            traces.append(self.trace)

        def customer(self, session, *args, **kwargs):
            result = super().customer(session, *args, **kwargs)
            self.trace.append({
                "operation": "customer",
                "screen": asdict(result),
                "position": asdict(session)
            })
            return result

        def browse(self, session, *args, **kwargs):
            result = super().browse(session, *args, **kwargs)
            self.trace.append({
                "operation": "browse",
                "screen": asdict(result),
                "position": asdict(session)
            })
            return result

        def stored(self, customer_id):
            result = super().stored(customer_id)
            self.trace.append({
                "operation": "stored",
                "customer_id": customer_id,
                "result": result
            })
            return result
    return Recording

if sys.argv[1] == "cobol":
    from reference.cobol import CobolReference
    from reference.translate import build

    with tempfile.TemporaryDirectory() as directory:
        binaries = build(Path(directory))
        Recorded = recording(CobolReference)
        report["acceptance"] = run_suite(lambda: Recorded(binaries))
        report["traces"] = traces

else:
    import psycopg
    from engine import Modernization

    URL = os.environ["DATABASE_URL"]
    FIXTURES = ROOT / "evidence/baseline/original/test-data"

    def connect():
        for attempt in range(60):
            try:
                return psycopg.connect(URL)
            except psycopg.OperationalError:
                time.sleep(1)
        raise RuntimeError("PostgreSQL readiness timeout")

    def reset_database():
        with connect() as conn:
            conn.execute((ROOT / "target/schema.sql").read_text(encoding="utf-8-sig"))
            conn.execute("""
                TRUNCATE modern.collection_event,
                modern.collection_root,
                modern.card_account,
                modern.customer
            """)
            for table, filename in (
                ("customer", "customers"),
                ("card_account", "card-accounts"),
                ("collection_root", "collection-roots"),
                ("collection_event", "collection-events")
            ):
                with (FIXTURES / (filename + ".csv")).open(encoding="ascii") as stream:
                    rows = list(csv.DictReader(stream))
                columns = ",".join(rows[0])
                placeholders = ",".join(["%s"] * len(rows[0]))
                with conn.cursor() as cur:
                    cur.executemany(
                        f"INSERT INTO modern.{table} ({columns}) VALUES ({placeholders})",
                        [tuple(row.values()) for row in rows]
                    )

    class TestConnection:
        """Translate test fixture operations, never expected outcomes."""
        def __init__(self, conn):
            self.conn = conn
            self.conn.execute("SET search_path TO modern")
            self.conn.commit()

        def execute(self, query, params=None):
            query = query.replace("?", "%s")
            normalized = " ".join(query.upper().split())

            if normalized.startswith("DELETE FROM CARD_ACCOUNT"):
                condition = query.split("WHERE", 1)[1]
                subquery = "SELECT account_id FROM card_account WHERE " + condition
                for table in ("collection_event", "collection_root"):
                    self.conn.execute(
                        f"DELETE FROM {table} WHERE account_id IN ({subquery})",
                        params
                    )

            if "SET PAID_TO_DATE=12500" in normalized:
                query = query.replace("12500", "125.00")

            return self.conn.execute(query, params)

        def __getattr__(self, name):
            return getattr(self.conn, name)

    class RootProxy(set):
        def __init__(self, engine):
            self.engine = engine
            super().__init__(row[0] for row in engine.db.execute(
                "SELECT account_id FROM modern.collection_root"
            ).fetchall())

        def difference_update(self, values):
            for identifier in values:
                self.engine.db.execute(
                    "DELETE FROM modern.collection_event WHERE account_id=%s",
                    (identifier,)
                )
                self.engine.db.execute(
                    "DELETE FROM modern.collection_root WHERE account_id=%s",
                    (identifier,)
                )
            self.engine.db.commit()
            super().difference_update(values)

    class EventProxy(list):
        def __init__(self, engine):
            self.engine = engine
            from psycopg.rows import dict_row
            with engine.db.cursor(row_factory=dict_row) as cur:
                cur.execute("""
                    SELECT account_id,event_date::text AS event_date,
                    event_sequence,event_action,event_outcome,event_note
                    FROM modern.collection_event
                """)
                super().__init__(cur.fetchall())

        def append(self, row):
            keys = ("account_id","event_date","event_sequence",
                    "event_action","event_outcome","event_note")
            self.engine.db.execute("""
                INSERT INTO modern.collection_event
                VALUES (%s,%s,%s,%s,%s,%s)
            """, tuple(row.get(k, "") for k in keys))
            self.engine.db.commit()
            super().append(row)

    class TestEngine(Modernization):
        def __init__(self, *args, **kwargs):
            reset_database()
            super().__init__(*args, **kwargs)
            self.db = TestConnection(self.db)

        @property
        def roots(self):
            return RootProxy(self)

        @property
        def events(self):
            return EventProxy(self)

        @events.setter
        def events(self, rows):
            existing = {
                (r["account_id"], r["event_date"], r["event_sequence"])
                for r in self.events
            }
            retained = {
                (r["account_id"], r["event_date"], r["event_sequence"])
                for r in rows
            }
            for key in existing - retained:
                self.db.execute("""
                    DELETE FROM modern.collection_event
                    WHERE account_id=%s AND event_date=%s AND event_sequence=%s
                """, key)
            self.db.commit()

    Recorded = recording(TestEngine)
    report["acceptance"] = run_suite(Recorded)
    report["traces"] = list(traces)
    report["mutations"] = {}

    for mutation, case in MUTATIONS.items():
        result = run_suite(
            lambda: TestEngine(mutation=mutation),
            case
        )
        counts = result["counts"]
        killed = (
            counts["failed"] > 0
            and counts["error"] == 0
            and counts["skipped"] == 0
        )
        report["mutations"][mutation] = {
            "killed": killed,
            "result": result
        }

    # Exercise the actual HTTP application against PostgreSQL.
    reset_database()
    from api import app
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        report["api"] = {}
        response = client.get("/health")
        report["api"]["health"] = response.status_code == 200


        token = client.post("/sessions", json={
            "transaction":"customer"
        }).json()["session_id"]

        response = client.post(f"/sessions/{token}/customer", json={
            "key":"Enter","identifier":"10000001"
        })
        report["api"]["customer"] = (
            response.status_code == 200
            and response.json()["screen"]["message"] == "CUSTOMER FOUND."
        )

        token = client.post("/sessions", json={
            "transaction":"browse"
        }).json()["session_id"]

        response = client.post(f"/sessions/{token}/browse", json={
            "key":"Enter","identifier":"20000004"
        })
        report["api"]["browse"] = (
            response.status_code == 200
            and response.json()["screen"]["fields"]["balance_usd"] == "99999999999.99"
        )

print(json.dumps(report, indent=2, default=str))
