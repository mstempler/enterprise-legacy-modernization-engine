import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from decimal import Decimal

class DEBTBRW:
    def __init__(self, persistence: PostgreSQLPersistence, business_date: str, mutation: str):
        self.persistence = persistence
        self.business_date = business_date
        self.mutation = mutation

    async def deliver(self, session, key, account_id=""):
        return await self._deliver(session, await self._browse(session, key, account_id))

    async def _browse(self, session, key, account_id=""):
        if key in ("PF3", "CLEAR"):
            session.reset()
            return Screen("" if key == "PF3" else "SCREEN CLEARED. ENTER A NEW REQUEST.", {}, ended=key == "PF3")
        account_id = account_id.replace("\0", " ")[:8].rstrip(" ")
        failure = await self.persistence.fault("cics.receive")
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
        failure = await self.persistence.fault("db2.open")
        row = None
        if not failure:
            failure = await self.persistence.fault("db2.fetch")
            if not failure:
                row = await self.persistence.db.execute(self.select, {
                    "business_date": self.business_date, "REQUEST_MODE": search,
                    "REQUEST_ACCOUNT": account_id or "00000000",
                }).fetchone()
            close_failure = await self.persistence.fault("db2.close")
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
        message, event = await self.history(session)
        fields.update(event)
        return Screen(message, fields)

    async def history(self, session):
        failure = await self.persistence.fault("ims.schedule")
        if failure:
            return ims_error(failure), {}
        try:
            failure = await self.persistence.fault("ims.gu")
            if failure and failure != "GE":
                return ims_error(failure), {}
            if failure == "GE" or session.account_id not in self.roots:
                return NO_ROOT, {}
            failure = await self.persistence.fault("ims.gnp")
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
            await self.persistence.fault("ims.term")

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
