"""Bridge generated GnuCOBOL transactions to the offline fixture adapters."""
from contextlib import suppress
from pathlib import Path
from subprocess import PIPE, Popen
from threading import Timer

from reference.harness import CONTACT, Reference, Screen, money
from reference.translate import AIDS

BROWSE_FIELDS = ("account_id", "customer_id", *CONTACT, "balance_usd", "minimum_usd",
                 "paid_usd", "due_date", "business_date", "delinquency", "event_date",
                 "event_action", "event_outcome", "event_note")
HOST_PARAMETERS = ("H_NAME", "H_STREET", "H_CITY", "H_STATE", "H_ZIP", "H_PHONE")


class Exchange:
    def __init__(self, process):
        self.process = process

    def get(self):
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("COBOL terminated before completing the adapter exchange")
        return line.rstrip("\r\n ").replace("\0", " ").rstrip(" ")

    def put(self, *values):
        fields = [str(value) for value in values]
        if any("\n" in field or "\r" in field for field in fields):
            raise ValueError("The COBOL transport accepts only single-line fields")
        self.process.stdin.write("".join(field + "\n" for field in fields))
        self.process.stdin.flush()


class CobolReference(Reference):
    mode = "gnucobol-with-emulated-dependencies"

    def __init__(self, binaries, business_date="1988-12-30"):
        super().__init__(business_date)
        self.binaries = {name: Path(path) for name, path in binaries.items()}

    def customer(self, session, key, customer_id="", **fields):
        return self._run("CUSTMNT", session, key, (customer_id, *(fields.get(f, "") for f in CONTACT)))

    def browse(self, session, key, account_id=""):
        return self._run("DEBTBRW", session, key, (account_id,))

    def _run(self, program, session, key, inputs):
        with Popen([str(self.binaries[program])], stdin=PIPE, stdout=PIPE,
                   encoding="ascii", bufsize=1) as process:
            watchdog = Timer(10, lambda: process.kill() if process.poll() is None else None)
            watchdog.start()
            try:
                reply = self._exchange(Exchange(process), program, session, key, inputs)
                if process.wait(timeout=3) != 0:
                    raise RuntimeError(f"{program} exited with status {process.returncode}")
                return reply
            finally:
                with suppress(ProcessLookupError):
                    if process.poll() is None:
                        process.kill()
                watchdog.cancel()
                self.db.rollback()

    def _exchange(self, wire, program, session, key, inputs):
        customer = program == "CUSTMNT"
        screen = Screen("", {})
        cursor = None
        days_late = None
        parent = ""
        wire.put(AIDS.get(key, "?"))
        while True:
            op = wire.get()
            if op == "cics.start":
                if customer:
                    wire.put(15, "C1", session.customer_id, session.version, "Y" if session.armed else "")
                else:
                    wire.put(26, "D1", session.account_id, session.event_key or ("0" * 16 if session.account_id else ""))
            elif op == "cics.receive":
                failure = self.fault(op)
                wire.put({None: 0, "MAPFAIL": 36}.get(failure, 1), *inputs)
            elif op == "cics.send":
                names = ("customer_id", *CONTACT) if customer else BROWSE_FIELDS
                fields = {}
                for field in names:
                    value = wire.get().lstrip(" ") if field in ("balance_usd", "minimum_usd", "paid_usd") else wire.get()
                    if value or field == ("customer_id" if customer else "account_id"):
                        fields[field] = value
                message = wire.get()
                if "delinquency" in fields:
                    fields["days_late"] = days_late
                if key == "CLEAR" or (not customer and key == "PF5" and message.startswith("NO SCREEN DATA")):
                    fields.clear()
                screen = Screen(message, fields)
                failed = bool(self.faults.pop(op, None))
                if failed:
                    screen = Screen("", {})
                wire.put(int(failed))
            elif op == "cics.resume":
                if customer:
                    session.customer_id, session.version, session.armed = wire.get(), int(wire.get()), wire.get() == "Y"
                else:
                    session.account_id, session.event_key = wire.get(), wire.get()
                    if session.event_key == "0" * 16:
                        session.event_key = ""
                return screen
            elif op in ("cics.end", "cics.abend"):
                session.reset()
                return Screen(screen.message, screen.fields, abend="CMRB" if op == "cics.abend" else "", ended=True)
            elif op == "cics.commit":
                failure = self.fault(op)
                if failure in (None, "committed"):
                    self.db.commit()
                wire.put(1 if failure else 0)
            elif op == "cics.rollback":
                self.db.rollback()
                wire.put(1 if self.fault(op) else 0)
            elif op in ("db2.read", "db2.create", "db2.update", "db2.retire"):
                operation = op.split(".")[1]
                params = {"H_CID": wire.get()}
                if operation in ("update", "retire"):
                    params["H_VERSION"] = int(wire.get())
                if operation in ("create", "update"):
                    params.update((field, wire.get()) for field in HOST_PARAMETERS)
                code, result = self.sql(operation, params)
                if operation == "read":
                    result = result or {}
                    wire.put(code, *(result.get(field, "") for field in CONTACT), result.get("row_version", 0))
                else:
                    wire.put(code, result or 0)
            elif op == "db2.open":
                mode, anchor = wire.get(), wire.get()
                failure = self.fault(op)
                if not failure:
                    cursor = self.db.execute(self.select, {"REQUEST_MODE": mode, "REQUEST_ACCOUNT": anchor,
                                                           "business_date": self.business_date})
                wire.put(failure or 0)
            elif op == "db2.fetch":
                failure = self.fault(op)
                row = None if failure else cursor.fetchone()
                if row is None:
                    wire.put(failure or 100, *([""] * 14))
                else:
                    values = list(row)
                    values[8:11] = [money(value) for value in values[8:11]]
                    days_late = values[-1]
                    wire.put(0, *values)
            elif op == "db2.close":
                cursor.close()
                cursor = None
                wire.put(self.fault(op) or 0)
            elif op == "ims.schedule":
                wire.put(self.fault(op) or "")
            elif op == "ims.gu":
                parent = wire.get()
                wire.put(self.fault(op) or ("" if parent in self.roots else "GE"), parent)
            elif op == "ims.gnp":
                anchor = wire.get()
                failure = self.fault(op)
                event = self._next_child(parent, anchor) if not failure else None
                wire.put(failure or ("" if event else "GE"), event or "")
            elif op == "ims.term":
                wire.put(self.fault(op) or "")
            else:
                raise RuntimeError(f"Unexpected COBOL adapter operation {op!r}")

    def _next_child(self, parent, anchor):
        children = []
        for row in self.events:
            if row["account_id"] != parent:
                continue
            key = row["event_date"].replace("-", "") + row["event_sequence"]
            if key > anchor:
                children.append(key + row.get("event_action", "").ljust(8)
                                + row.get("event_outcome", "").ljust(24) + row.get("event_note", "").ljust(56))
        return min(children, default=None)
