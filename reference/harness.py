"""Deterministic offline simulation of the legacy transactions."""
import csv
import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "evidence/baseline/original/test-data"
CONTACT = ("full_name", "street", "city", "state_cd", "zip_code", "phone")
WIDTHS = (30, 32, 20, 2, 5, 10)
DATE = "1988-12-30"
FOUND = "CUSTOMER FOUND."
MISSING = "ACTIVE CUSTOMER NOT FOUND."
UPDATED = "CUSTOMER UPDATED."
CREATED = "CUSTOMER CREATED."
DUPLICATE = "CUSTOMER ID ALREADY EXISTS OR WAS RETIRED."
REREAD = "READ THIS CUSTOMER BEFORE CHANGING IT."
STALE = "RECORD CHANGED OR WAS RETIRED. READ IT AGAIN."
LIMIT = "VERSION LIMIT REACHED. CONTACT SUPPORT."
ARM = "PRESS PF6 AGAIN TO RETIRE THIS CUSTOMER."
BLOCKED = "DELETE BLOCKED: ACCOUNT EXISTS OR REREAD NEEDED."
RETIRED = "CUSTOMER RETIRED. ID CANNOT BE REUSED."
UNCERTAIN = "COMMIT FAILED. READ CUSTOMER TO CHECK OUTCOME."
NO_ACCOUNT = "ACCOUNT NOT FOUND OR NOT DELINQUENT."
BROWSE_END = "NO MORE ELIGIBLE ACCOUNTS."
NO_ROOT = "NO COLLECTION HISTORY ROOT FOR ACCOUNT."
EMPTY = "NO COLLECTION EVENTS AS OF BUSINESS DATE."
END = "NO MORE COLLECTION EVENTS AS OF BUSINESS DATE."
EVENT = "PF5 SHOWS THE NEXT COLLECTION EVENT."


def fixtures(name):
    with (GOLDEN / (name + ".csv")).open(encoding="ascii", newline="") as stream:
        return list(csv.DictReader(stream))


def cents(value):
    amount = Decimal(value) * 100
    if amount != amount.to_integral_value() or abs(amount) > 9999999999999:
        raise ValueError(value)
    return int(amount)


def money(value):
    return f"{Decimal(value).scaleb(-2):.2f}"


def source_sql(program):
    source = (GOLDEN.parent / "legacy/cobol" / (program + ".cbl")).read_text()
    return [" ".join(match.split()) for match in re.findall(
        r"EXEC SQL\s+(.*?)\s+END-EXEC", source, re.S
    )]


def sqlite_sql(statement):
    statement = re.sub(r" INTO :H-[\w-]+(?:, :H-[\w-]+)*(?= FROM )", "", statement)
    statement = statement.replace("PORT.", "")
    statement = statement.replace("CHAR(A.DUE_DATE, ISO)", "A.DUE_DATE")
    statement = statement.replace("CHAR(CURRENT DATE, ISO)", ":business_date")
    statement = statement.replace("CURRENT DATE", ":business_date")
    statement = re.sub(r":([A-Z][A-Z-]+)", lambda m: m[0].replace("-", "_"), statement)
    return statement


@dataclass
class CustomerSession:
    customer_id: str = ""
    version: int = 0
    armed: bool = False

    def reset(self):
        self.customer_id, self.version, self.armed = "", 0, False


@dataclass
class BrowseSession:
    account_id: str = ""
    event_key: str = ""

    def reset(self):
        self.account_id, self.event_key = "", ""


@dataclass(frozen=True)
class Screen:
    message: str
    fields: dict
    abend: str = ""
    ended: bool = False


class Reference:
    mode = "python-simulation-with-source-sql"

    def __init__(self, business_date=DATE, mutation=None):
        self.business_date = date.fromisoformat(business_date).isoformat()
        self.mutation = mutation
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.create_function("DAYS", 1, lambda s: date.fromisoformat(s).toordinal())
        self.db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE CUSTOMER (
                CUSTOMER_ID TEXT PRIMARY KEY, FULL_NAME TEXT NOT NULL,
                STREET TEXT NOT NULL, CITY TEXT NOT NULL, STATE_CD TEXT NOT NULL,
                ZIP_CODE TEXT NOT NULL, PHONE TEXT NOT NULL, ACTIVE_CD TEXT NOT NULL,
                ROW_VERSION INTEGER NOT NULL
            );
            CREATE TABLE CARD_ACCOUNT (
                ACCOUNT_ID TEXT PRIMARY KEY, CUSTOMER_ID TEXT NOT NULL REFERENCES CUSTOMER,
                ACCOUNT_STATE TEXT NOT NULL, CURRENT_BALANCE INTEGER NOT NULL,
                MINIMUM_DUE INTEGER NOT NULL, PAID_TO_DATE INTEGER NOT NULL, DUE_DATE TEXT NOT NULL
            );
        """)
        for row in fixtures("customers"):
            self.db.execute("INSERT INTO CUSTOMER VALUES (?,?,?,?,?,?,?,?,?)", tuple(row.values()))
        for row in fixtures("card-accounts"):
            for field in ("current_balance", "minimum_due", "paid_to_date"):
                row[field] = cents(row[field])
            self.db.execute("INSERT INTO CARD_ACCOUNT VALUES (?,?,?,?,?,?,?)", tuple(row.values()))
        self.db.commit()
        self.roots = {row["account_id"] for row in fixtures("collection-roots")}
        self.events = fixtures("collection-events")
        self.calls = []
        self.faults = {}
        statements = source_sql("CUSTMNT")
        self.statements = {
            "read": sqlite_sql(next(s for s in statements if s.startswith("SELECT"))),
            "create": sqlite_sql(next(s for s in statements if s.startswith("INSERT"))),
        }
        updates = [sqlite_sql(s) for s in statements if s.startswith("UPDATE")]
        self.statements.update(update=updates[0], retire=updates[1])
        select = next(s for s in source_sql("DEBTBRW") if s.startswith("DECLARE"))
        self.select = sqlite_sql(select.split(" CURSOR FOR ", 1)[1])
        if mutation == "stale-write":
            self.statements["update"] = updates[0].replace(" AND ROW_VERSION = :H_VERSION", "")
        if mutation == "ignore-closed-link":
            self.statements["retire"] = updates[1].replace("A.CUSTOMER_ID = :H_CID", "A.CUSTOMER_ID = :H_CID AND A.ACCOUNT_STATE = 'O'")
        if mutation == "due-today":
            self.select = self.select.replace("A.DUE_DATE < ", "A.DUE_DATE <= ")
        if mutation == "minimum-met":
            self.select = self.select.replace("A.MINIMUM_DUE > ", "A.MINIMUM_DUE >= ")

    def close(self):
        self.db.close()

    def stored(self, customer_id):
        row = self.db.execute("SELECT * FROM CUSTOMER WHERE CUSTOMER_ID = ?", (customer_id,)).fetchone()
        return {k.lower(): row[k] for k in row.keys()} if row else None

    def fault(self, operation):
        self.calls.append(operation)
        return self.faults.pop(operation, None)

    def sql(self, operation, parameters):
        failure = self.fault("db2." + operation)
        if failure is not None:
            return failure, None
        try:
            cursor = self.db.execute(self.statements[operation], parameters)
        except sqlite3.IntegrityError as error:
            if operation != "create" or error.sqlite_errorname != "SQLITE_CONSTRAINT_PRIMARYKEY":
                raise
            return -803, None
        if operation == "read":
            row = cursor.fetchone()
            return (0, dict(zip(CONTACT + ("row_version",), row))) if row else (100, None)
        return 0, cursor.rowcount

    def _customer_screen(self, message, customer_id, contact=None, **kwargs):
        return Screen(message, {"customer_id": customer_id, **{key: value for key, value in (contact or {}).items() if value}}, **kwargs)

    def customer(self, session, key, customer_id="", **fields):
        return self._deliver(session, self._customer(session, key, customer_id, **fields))

    def _customer(self, session, key, customer_id="", **fields):
        if key in ("PF3", "CLEAR"):
            session.reset()
            return Screen("" if key == "PF3" else "SCREEN CLEARED. ENTER A NEW REQUEST.", {}, ended=key == "PF3")
        failure = self.fault("cics.receive")
        if failure:
            session.armed = False
            message = ("NO SCREEN DATA RECEIVED. REENTER REQUEST." if failure == "MAPFAIL"
                       else "TERMINAL INPUT FAILED. REENTER REQUEST.")
            return self._customer_screen(message, "")
        contact = {field: fields.get(field, "").replace("\0", " ")[:width].rstrip(" ")
                   for field, width in zip(CONTACT, WIDTHS)}
        customer_id = customer_id.replace("\0", " ")[:8].rstrip(" ")
        if key != "PF6":
            session.armed = False
        if key not in ("Enter", "PF4", "PF5", "PF6"):
            return self._customer_screen("USE ENTER, PF4, PF5, PF6 OR PF3.", customer_id, contact)
        if not valid_id(customer_id):
            session.armed = False
            return self._customer_screen("ENTER A NONZERO EIGHT-DIGIT CUSTOMER ID.", customer_id, contact)
        if customer_id != session.customer_id or key == "Enter":
            session.reset()
        parameters = dict(zip(("H_NAME", "H_STREET", "H_CITY", "H_STATE", "H_ZIP", "H_PHONE"), contact.values()))
        parameters.update(H_CID=customer_id, H_VERSION=session.version)
        if key == "Enter":
            code, row = self.sql("read", parameters)
            if code != 0:
                message = MISSING if code == 100 else sql_error("REQUEST", code)
                return self._customer_screen(message, customer_id)
            session.customer_id, session.version = customer_id, row.pop("row_version")
            return self._customer_screen(FOUND, customer_id, row)
        if key != "PF4" and not session.version:
            return self._customer_screen(REREAD, customer_id, contact)
        if key in ("PF4", "PF5"):
            message = validate(contact)
            if message:
                return self._customer_screen(message, customer_id, contact)
        if key != "PF4" and session.version == 999999999:
            return self._customer_screen(LIMIT, customer_id, contact)
        if key == "PF6" and not session.armed:
            session.armed = True
            return self._customer_screen(ARM, customer_id, contact)
        operation = {"PF4": "create", "PF5": "update", "PF6": "retire"}[key]
        session.armed = False
        code, count = self.sql(operation, parameters)
        if code == 0 and count == 1:
            failure = self.fault("cics.commit")
            if not failure:
                self.db.commit()
                if operation == "retire":
                    session.reset()
                    return self._customer_screen(RETIRED, customer_id)
                session.customer_id = customer_id
                session.version = 1 if operation == "create" else session.version + 1
                return self._customer_screen(CREATED if operation == "create" else UPDATED, customer_id, contact)
            if failure == "committed":
                self.db.commit()
            message = UNCERTAIN
        elif code == -803 and operation == "create":
            message = DUPLICATE
        elif code == 100 or (code == 0 and count == 0):
            message = BLOCKED if operation == "retire" else STALE
        elif code == 0:
            message = "UNEXPECTED UPDATE COUNT. CHANGE ROLLED BACK."
        else:
            message = sql_error("REQUEST", code)
        rollback_failure = self.fault("cics.rollback")
        if self.mutation == "commit-on-rollback":
            self.db.commit()
        else:
            self.db.rollback()
        if rollback_failure:
            session.reset()
            return Screen("", {}, abend="CMRB", ended=True)
        if message != DUPLICATE:
            session.reset()
        return self._customer_screen(message, customer_id, contact)

    def _deliver(self, session, screen):
        if not screen.ended and self.faults.pop("cics.send", None):
            session.reset()
            return Screen("", {}, ended=True)
        return screen

    def browse(self, session, key, account_id=""):
        return self._deliver(session, self._browse(session, key, account_id))

    def _browse(self, session, key, account_id=""):
        if key in ("PF3", "CLEAR"):
            session.reset()
            return Screen("" if key == "PF3" else "SCREEN CLEARED. ENTER A NEW REQUEST.", {}, ended=key == "PF3")
        account_id = account_id.replace("\0", " ")[:8].rstrip(" ")
        failure = self.fault("cics.receive")
        if failure:
            if failure == "MAPFAIL" and key in ("Enter", "PF8"):
                account_id = ""
            elif failure == "MAPFAIL":
                return Screen("NO SCREEN DATA. SELECT AN ACCOUNT.", {})
            else:
                return Screen("TERMINAL INPUT FAILED. REENTER REQUEST.", {})
        if key == "PF8":
            account_id = session.account_id
        elif key == "PF5":
            if not session.account_id or account_id != session.account_id:
                return Screen("SELECT AN ACCOUNT BEFORE BROWSING HISTORY.", {"account_id": account_id})
        elif key != "Enter":
            return Screen("USE ENTER, PF8, PF5 OR PF3.", {"account_id": account_id})
        elif account_id and not valid_id(account_id):
            return Screen("ENTER A NONZERO EIGHT-DIGIT ACCOUNT ID.", {"account_id": "" if account_id == "00000000" else account_id})
        search = "N" if key == "PF8" or not account_id else "S"
        failure = self.fault("db2.open")
        row = None
        if not failure:
            failure = self.fault("db2.fetch")
            if not failure:
                row = self.db.execute(self.select, {
                    "business_date": self.business_date, "REQUEST_MODE": search,
                    "REQUEST_ACCOUNT": account_id or "00000000",
                }).fetchone()
            close_failure = self.fault("db2.close")
            failure = failure or close_failure
        if failure:
            return Screen(sql_error("BROWSE", failure), {"account_id": account_id})
        if row is None:
            return Screen(NO_ACCOUNT if search == "S" else BROWSE_END, {"account_id": account_id})
        names = ("account_id", "customer_id", *CONTACT, "balance_usd", "minimum_usd",
                 "paid_usd", "due_date", "business_date", "days_late")
        fields = dict(zip(names, row))
        for field in ("balance_usd", "minimum_usd", "paid_usd"):
            fields[field] = money(fields[field])
        if self.mutation == "drop-cents":
            fields["balance_usd"] = fields["balance_usd"].split(".")[0] + ".00"
        days = fields["days_late"]
        fields["delinquency"] = next(label for stop, label in (
            (30, "01-29 DAYS LATE"), (60, "30-59 DAYS LATE"), (90, "60-89 DAYS LATE"),
            (float("inf"), "90+ DAYS LATE"),
        ) if days < stop)
        if key != "PF5":
            session.account_id, session.event_key = fields["account_id"], ""
        message, event = self.history(session)
        fields.update(event)
        return Screen(message, fields)

    def history(self, session):
        failure = self.fault("ims.schedule")
        if failure:
            return ims_error(failure), {}
        try:
            failure = self.fault("ims.gu")
            if failure and failure != "GE":
                return ims_error(failure), {}
            if failure == "GE" or session.account_id not in self.roots:
                return NO_ROOT, {}
            failure = self.fault("ims.gnp")
            if failure and failure != "GE":
                return ims_error(failure), {}
            empty = END if session.event_key else EMPTY
            if failure == "GE":
                return empty, {}
            children = ((row["event_date"].replace("-", "") + row["event_sequence"], row)
                        for row in self.events if row["account_id"] == session.account_id)
            advance = min((pair for pair in children if pair[0] > session.event_key),
                          default=None, key=lambda pair: pair[0])
            if advance is None:
                return empty, {}
            key, row = advance
            if not re.fullmatch("[0-9]{16}", key) or key[8:] == "00000000":
                return "INVALID COLLECTION EVENT KEY.", {}
            if key[:8] > self.business_date.replace("-", "") and self.mutation != "future-event":
                return empty, {}
            session.event_key = key
            return EVENT, {field: row[field] for field in ("event_date", "event_action", "event_outcome", "event_note")}
        finally:
            self.fault("ims.term")


def valid_id(value):
    return bool(re.fullmatch("[0-9]{8}", value)) and value != "00000000"


def validate(fields):
    if not all(fields[k] for k in CONTACT[:3]):
        return "NAME, STREET AND CITY ARE REQUIRED."
    if not re.fullmatch("[A-Z]{2}", fields["state_cd"]):
        return "STATE MUST BE TWO UPPERCASE LETTERS."
    if not re.fullmatch("[0-9]{5}", fields["zip_code"]) or fields["zip_code"] == "00000":
        return "ZIP MUST BE FIVE DIGITS AND NONZERO."
    phone = fields["phone"]
    if not re.fullmatch("[0-9]{10}", phone):
        return "PHONE MUST BE TEN DIGITS."
    if phone[0] < "2" or phone[3] < "2":
        return "PHONE AREA AND EXCHANGE MUST START WITH 2-9."
    return ""


def sql_error(operation, code):
    return f"DB2 {operation} FAILED. SQLCODE {'-' if code < 0 else ' '}{abs(code):09d}"


def ims_error(code):
    return f"COLLECTION HISTORY UNAVAILABLE. IMS STATUS {code}"
