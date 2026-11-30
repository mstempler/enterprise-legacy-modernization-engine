import asyncio
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from psycopg import sql
from psycopg.rows import dict_row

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

class PostgreSQLModernization:
    mode = "python-simulation-with-postgresql"

    def __init__(self, database_url, business_date=DATE, mutation=None):
        self.business_date = date.fromisoformat(business_date).isoformat()
        self.mutation = mutation
        self.persistence = PostgreSQLPersistence(database_url)
        self.persistence.connect()
        self.roots = set()
        self.events = []
        self.calls = []
        self.faults = {}

    async def close(self):
        await self.persistence.close()

    async def stored(self, customer_id):
        return await self.persistence.customer_lookup(customer_id)

    async def fault(self, operation):
        self.calls.append(operation)
        return self.faults.pop(operation, None)

    async def sql(self, operation, parameters):
        failure = self.fault("db2." + operation)
        if failure is not None:
            return failure, None
        try:
            if operation == "read":
                row = await self.persistence.customer_lookup(parameters["H_CID"])
                return (0, dict(row)) if row else (100, None)
            elif operation == "create":
                await self.persistence.customer_creation(**parameters)
                return 0, 1
            elif operation == "update":
                await self.persistence.customer_update(**parameters)
                return 0, 1
            elif operation == "retire":
                await self.persistence.customer_retirement(parameters["H_CID"])
                return 0, 1
        except psycopg.Error as error:
            if operation != "create" or error.pgcode != "23505":
                raise
            return -803, None
        return 0, 1

    async def _customer_screen(self, message, customer_id, contact=None, **kwargs):
        return Screen(message, {"customer_id": customer_id, **{key: value for key, value in (contact or {}).items() if value}}, **kwargs)

    async def customer(self, session, key, customer_id="", **fields):
        return await self._deliver(session, await self._customer(session, key, customer_id, **fields))

    async def _customer(self, session, key, customer_id="", **fields):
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
            code, row = await self.sql("read", parameters)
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
        code, count = await self.sql(operation, parameters)
        if code == 0 and count == 1:
            failure = self.fault("cics.commit")
            if not failure:
                await self.persistence.connection.commit()
                if operation == "retire":
                    session.reset()
                    return self._customer_screen(RETIRED, customer_id)
                session.customer_id = customer_id
                session.version = 1 if operation == "create" else session.version + 1
                return self._customer_screen(CREATED if operation == "create" else UPDATED, customer_id, contact)
            if failure == "committed":
                await self.persistence.connection.commit()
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
            await self.persistence.connection.commit()
        else:
            await self.persistence.connection.rollback()
        if rollback_failure:
            session.reset()
            return Screen("", {}, abend="CMRB", ended=True)
        if message != DUPLICATE:
            session.reset()
        return self._customer_screen(message, customer_id, contact)

    async def _deliver(self, session, screen):
        if not screen.ended and self.faults.pop("cics.send", None):
            session.reset()
            return Screen("", {}, ended=True)
        return screen
