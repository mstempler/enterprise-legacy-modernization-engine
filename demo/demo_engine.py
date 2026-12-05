"""Presentation adapters for the repository's existing executable reference."""
from contextlib import closing
from datetime import date
from threading import Lock

from reference.harness import (
    BROWSE_END, EMPTY, END, EVENT, NO_ROOT, BrowseSession, CustomerSession,
    Reference, source_sql,
)
from reference.verify import run_suite

REFERENCE_DATE = date(1988, 12, 30)
SUITE_LOCK = Lock()


def eligibility_source():
    return next(sql for sql in source_sql("DEBTBRW") if sql.startswith("DECLARE"))


def run_browse(as_of=REFERENCE_DATE, paid=False):
    with closing(Reference(business_date=as_of.isoformat())) as engine:
        if paid:
            # Apply an illustrative, transient fixture adjustment, not a payment transaction.
            engine.db.execute("UPDATE CARD_ACCOUNT SET PAID_TO_DATE = PAID_TO_DATE + 1 "
                              "WHERE ACCOUNT_ID = ?", ("20000001",))
            engine.db.commit()
        results = []
        cursor = BrowseSession()
        screen = engine.browse(cursor, "Enter")
        while screen.message != BROWSE_END:
            if screen.message not in {EVENT, NO_ROOT, EMPTY}:
                raise RuntimeError("Unexpected reference browse outcome.")
            fields = screen.fields
            aid = fields["account_id"]
            details = BrowseSession()
            current = engine.browse(details, "Enter", aid)
            events = []
            while current.message == EVENT:
                events.append({key: value for key, value in current.fields.items()
                               if key.startswith("event_")})
                current = engine.browse(details, "PF5", aid)
            if current.message not in {NO_ROOT, EMPTY, END}:
                raise RuntimeError("Unexpected reference history outcome.")
            results.append({**fields, "events": events, "history_status": current.message})
            screen = engine.browse(cursor, "PF8")
        return results


def run_concurrent_update():
    with closing(Reference()) as engine:
        a, b = CustomerSession(), CustomerSession()
        cid = "10000004"
        first = engine.customer(a, "Enter", cid)
        second = engine.customer(b, "Enter", cid)
        start_version = a.version
        fields_a = {k: v for k, v in first.fields.items() if k != "customer_id"}
        fields_b = {k: v for k, v in second.fields.items() if k != "customer_id"}
        write_a = engine.customer(a, "PF5", cid, **{**fields_a, "phone": "5035550194"})
        write_b = engine.customer(b, "PF5", cid, **{**fields_b, "city": "Portland"})
        final = engine.stored(cid)
        return start_version, write_a.message, write_b.message, final


def acceptance():
    with SUITE_LOCK:
        return run_suite(Reference)
