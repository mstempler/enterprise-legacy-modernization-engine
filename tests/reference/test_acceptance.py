import unittest

from reference.harness import BrowseSession, CustomerSession, Reference, fixtures

NEW = dict(full_name="Ada Grant", street="12 Oak Road", city="Hartford",
           state_cd="CT", zip_code="06103", phone="8605550108")
CONTACT = tuple(NEW)
ELENA = dict(full_name="Elena Frost", street="26 Ash Street", city="Salem",
             state_cd="OR", zip_code="97301", phone="5035550104")
UPDATED = "CUSTOMER UPDATED."
CREATED = "CUSTOMER CREATED."
ARM = "PRESS PF6 AGAIN TO RETIRE THIS CUSTOMER."
BLOCKED = "DELETE BLOCKED: ACCOUNT EXISTS OR REREAD NEEDED."
DUPLICATE = "CUSTOMER ID ALREADY EXISTS OR WAS RETIRED."
MISSING = "ACTIVE CUSTOMER NOT FOUND."
LIMIT = "VERSION LIMIT REACHED. CONTACT SUPPORT."
NO_ACCOUNT = "ACCOUNT NOT FOUND OR NOT DELINQUENT."
NO_ROOT = "NO COLLECTION HISTORY ROOT FOR ACCOUNT."
EMPTY = "NO COLLECTION EVENTS AS OF BUSINESS DATE."
END = "NO MORE COLLECTION EVENTS AS OF BUSINESS DATE."
UNCERTAIN = "COMMIT FAILED. READ CUSTOMER TO CHECK OUTCOME."


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.ref = Reference()
        self.addCleanup(self.ref.close)
        self.customer = CustomerSession()
        self.browse = BrowseSession()

    def cm(self, key, cid, fields=None, *, session=None):
        return self.ref.customer(session or self.customer, key, cid, **(fields or {}))

    def db(self, key="Enter", account=""):
        return self.ref.browse(self.browse, key, account)

    def expect_row(self, cid, contact, active, version):
        self.assertEqual(self.ref.stored(cid), dict(contact, customer_id=cid,
                                                    active_cd=active, row_version=version))

    def check_event(self, screen, date, action, outcome, note):
        self.assertEqual(
            {key: val for key, val in screen.fields.items() if key.startswith("event_")},
            dict(event_date=date, event_action=action, event_outcome=outcome, event_note=note),
        )

    def check_blank_history(self, screen):
        self.assertFalse(any(key.startswith("event_") for key in screen.fields), screen)

    def test_C01(self):
        contact = dict(full_name="Nora Ellison", street="18 Cedar Lane", city="Fairview",
                       state_cd="OH", zip_code="44022", phone="2165550101")
        screen = self.cm("Enter", "10000001")
        self.assertEqual(screen.message, "CUSTOMER FOUND.")
        self.assertEqual(screen.fields, dict(contact, customer_id="10000001"))
        self.expect_row("10000001", contact, "Y", 3)
        self.assertEqual(self.customer.version, 3)

    def test_C02(self):
        self.assertEqual(self.cm("PF4", "10000008", NEW).message, CREATED)
        self.expect_row("10000008", NEW, "Y", 1)
        self.assertEqual(self.customer.version, 1)
        self.assertEqual(self.cm("Enter", "10000008").fields, dict(NEW, customer_id="10000008"))

    def test_C03(self):
        self.assertEqual(self.cm("PF4", "10000008", NEW).message, CREATED)
        self.assertEqual(self.cm("PF4", "10000008", dict(NEW, full_name="Ada West")).message, DUPLICATE)
        self.expect_row("10000008", NEW, "Y", 1)

    def test_C04(self):
        self.cm("Enter", "10000004")
        changed = dict(ELENA, phone="5035550194")
        self.assertEqual(self.cm("PF5", "10000004", changed).message, UPDATED)
        self.expect_row("10000004", changed, "Y", 8)
        self.assertEqual(self.customer.version, 8)

    def test_C05(self):
        self.assertEqual(self.cm("PF5", "10000004", ELENA).message,
                         "READ THIS CUSTOMER BEFORE CHANGING IT.")
        self.expect_row("10000004", ELENA, "Y", 7)

    def test_C06(self):
        second = CustomerSession()
        self.cm("Enter", "10000004")
        self.cm("Enter", "10000004", session=second)
        changed = dict(ELENA, phone="5035550194")
        self.assertEqual(self.cm("PF5", "10000004", changed).message, UPDATED)
        self.assertEqual(self.cm("PF5", "10000004", dict(ELENA, city="Portland"), session=second).message,
                         "RECORD CHANGED OR WAS RETIRED. READ IT AGAIN.")
        self.assertEqual(second.version, 0)
        self.expect_row("10000004", changed, "Y", 8)

    def test_C07(self):
        cid = "10000005"
        before = self.ref.stored(cid)
        self.cm("Enter", cid)
        self.assertEqual(self.cm("PF6", cid).message, ARM)
        self.assertEqual(self.ref.stored(cid), before)
        self.cm("Enter", cid)
        self.assertEqual(self.cm("PF6", cid).message, ARM)
        self.assertEqual(self.ref.stored(cid), before)
        self.assertEqual(self.cm("PF6", cid).message, "CUSTOMER RETIRED. ID CANNOT BE REUSED.")
        self.assertEqual(self.ref.stored(cid), dict(before, active_cd="N", row_version=2))
        self.assertEqual(self.cm("Enter", cid).message, MISSING)
        self.assertEqual(self.cm("PF4", cid, NEW).message, DUPLICATE)
        self.assertEqual(self.ref.stored(cid), dict(before, active_cd="N", row_version=2))

    def test_C08(self):
        cid = "10000001"
        before = self.ref.stored(cid)
        self.cm("Enter", cid)
        self.assertEqual(self.cm("PF6", cid).message, ARM)
        self.assertEqual(self.cm("PF6", cid).message, BLOCKED)
        self.assertEqual(self.ref.stored(cid), before)
        self.assertEqual((before["active_cd"], before["row_version"]), ("Y", 3))

    def test_C09(self):
        cases = (
            ("00000000", {}, "ENTER A NONZERO EIGHT-DIGIT CUSTOMER ID."),
            ("10000008", {"city": ""}, "NAME, STREET AND CITY ARE REQUIRED."),
            ("10000008", {"state_cd": "ct"}, "STATE MUST BE TWO UPPERCASE LETTERS."),
            ("10000008", {"zip_code": "00000"}, "ZIP MUST BE FIVE DIGITS AND NONZERO."),
            ("10000008", {"phone": "8601550108"}, "PHONE AREA AND EXCHANGE MUST START WITH 2-9."),
        )
        for cid, changes, message in cases:
            with self.subTest(cid=cid, changes=changes):
                self.assertEqual(self.cm("PF4", cid, dict(NEW, **changes)).message, message)
                self.assertIsNone(self.ref.stored(cid))
        self.assertEqual(self.ref.db.execute("SELECT count(*) FROM CUSTOMER").fetchone()[0], 7)

    def test_C10(self):
        cid = "10000006"
        before = self.ref.stored(cid)
        screen = self.cm("Enter", cid, NEW)
        self.assertEqual(screen.message, MISSING)
        self.assertEqual(screen.fields, {"customer_id": cid})
        self.assertEqual(self.ref.stored(cid), before)
        self.assertEqual((before["active_cd"], before["row_version"]), ("N", 4))

    def test_C11(self):
        cid = "10000007"
        screen = self.cm("Enter", cid)
        self.assertEqual(screen.message, "CUSTOMER FOUND.")
        before = self.ref.stored(cid)
        self.assertEqual(self.customer.version, 999999999)
        self.assertEqual(self.cm("PF5", cid, dict(NEW, full_name="Changed")).message, LIMIT)
        for _ in range(2):
            self.assertEqual(self.cm("PF6", cid).message, LIMIT)
        self.assertEqual(self.ref.stored(cid), before)
        self.assertEqual((before["active_cd"], before["row_version"]), ("Y", 999999999))

    def test_C12(self):
        cid = "10000005"
        before = self.ref.stored(cid)
        self.cm("Enter", cid)
        self.assertEqual(self.cm("PF6", cid).message, ARM)
        other = CustomerSession()
        self.cm("Enter", cid, session=other)
        contact = {key: before[key] for key in CONTACT}
        contact["phone"] = "3035550195"
        self.assertEqual(self.cm("PF5", cid, contact, session=other).message, UPDATED)
        self.assertEqual(self.cm("PF6", cid).message, BLOCKED)
        self.expect_row(cid, contact, "Y", 2)

    def test_C13(self):
        self.ref.db.execute("DELETE FROM CARD_ACCOUNT WHERE CUSTOMER_ID='10000002' AND ACCOUNT_STATE <> 'C'")
        self.ref.db.commit()
        removed = {"20000003", "20000004", "20000011"}
        self.ref.roots.difference_update(removed)
        self.ref.events = [event for event in self.ref.events if event["account_id"] not in removed]
        cid = "10000002"
        self.assertEqual([tuple(row) for row in self.ref.db.execute(
            "SELECT ACCOUNT_ID, ACCOUNT_STATE FROM CARD_ACCOUNT WHERE CUSTOMER_ID=?", (cid,)
        )], [("20000010", "C")])
        before = self.ref.stored(cid)
        self.cm("Enter", cid)
        self.assertEqual(self.cm("PF6", cid).message, ARM)
        self.assertEqual(self.cm("PF6", cid).message, BLOCKED)
        self.assertEqual(self.ref.stored(cid), before)

    def test_C14(self):
        cid = "10000004"
        changed = dict(ELENA, phone="5035550194")
        self.cm("Enter", cid)
        self.ref.faults["db2.update"] = -911
        self.assertEqual(self.cm("PF5", cid, changed).message, "DB2 REQUEST FAILED. SQLCODE -000000911")
        self.assertEqual(self.ref.calls[-2:], ["db2.update", "cics.rollback"])
        self.expect_row(cid, ELENA, "Y", 7)
        for failure, expected, version in (("rejected", ELENA, 7), ("committed", changed, 8)):
            with self.subTest(outcome=failure):
                self.cm("Enter", cid)
                self.ref.faults["cics.commit"] = failure
                self.assertEqual(self.cm("PF5", cid, changed).message, UNCERTAIN)
                self.assertEqual(self.customer.version, 0)
                self.assertEqual(self.cm("Enter", cid).fields, dict(expected, customer_id=cid))
                self.expect_row(cid, expected, "Y", version)

    def test_D01(self):
        rows = fixtures("expected-browse")
        self.assertEqual(len(rows), 7)
        for index, expected in enumerate(rows, start=1):
            with self.subTest(order=index):
                self.assertEqual(int(expected.pop("order")), index)
                history = expected.pop("first_history_result")
                expected["days_late"] = int(expected["days_late"])
                screen = self.db("Enter" if index == 1 else "PF8")
                self.assertEqual({key: screen.fields[key] for key in expected}, expected)
                self.assertEqual(screen.fields["business_date"], "1988-12-30")
                if history in ("EMPTY ROOT", "NO ROOT"):
                    self.assertEqual(screen.message, EMPTY if history == "EMPTY ROOT" else NO_ROOT)
                    self.check_blank_history(screen)
                else:
                    self.assertEqual(screen.fields["event_outcome"], history)
        screen = self.db("PF8")
        self.assertEqual(screen.message, "NO MORE ELIGIBLE ACCOUNTS.")
        self.assertEqual(set(screen.fields), {"account_id"})
        self.assertEqual(self.browse.account_id, "20000007")

    def test_D02(self):
        account = "20000001"
        self.check_event(self.db("Enter", account), "1988-12-29", "CALL", "NO ANSWER", "No contact on first attempt")
        self.check_event(self.db("PF5", account), "1988-12-29", "LETTER", "NOTICE MAILED", "First reminder sent")
        self.check_event(self.db("PF5", account), "1988-12-30", "CALL", "PROMISE TO PAY",
                         "Customer stated payment on January 3")
        screen = self.db("PF5", account)
        self.assertEqual(screen.message, END)
        self.check_blank_history(screen)
        self.assertEqual(self.browse.event_key, "1988123000000001")

    def test_D03(self):
        for account, message, name in (("20000002", EMPTY, "Nora Ellison"), ("20000003", NO_ROOT, "Victor Hale")):
            screen = self.db("Enter", account)
            self.assertEqual(screen.message, message)
            self.assertEqual(screen.fields["full_name"], name)
            self.assertIn("balance_usd", screen.fields)
            self.check_blank_history(screen)

    def test_D04(self):
        reasons = ["due today", "minimum met", "closed", "zero balance", "future due", "credit"]
        for number, reason in enumerate(reasons, 20000008):
            with self.subTest(reason=reason):
                screen = self.db("Enter", str(number))
                self.assertEqual(screen.message, NO_ACCOUNT)
                self.assertEqual(screen.fields, {"account_id": str(number)})

    def test_D05(self):
        screen = self.db("Enter", "20000004")
        keys = ("full_name", "balance_usd", "minimum_usd", "paid_usd")
        self.assertEqual(tuple(screen.fields[k] for k in keys), ("Victor Hale", "99999999999.99", "1000.00", "10.05"))
        self.check_event(screen, "1988-11-15", "CALL", "WRONG NUMBER", "Phone verification requested")
        screen = self.db("PF5", "20000004")
        self.assertEqual(screen.message, END)
        self.check_blank_history(screen)

    def test_D06(self):
        account = "20000007"
        self.check_event(self.db("Enter", account), "1988-11-01", "CALL", "CONTACT MADE", "Reviewed past-due amount")
        self.check_event(self.db("PF5", account), "1988-12-10", "LETTER", "NOTICE MAILED", "Second reminder sent")

    def test_D07(self):
        account = "20000001"
        self.db("Enter", account)
        self.ref.db.execute("UPDATE CARD_ACCOUNT SET PAID_TO_DATE=12500 WHERE ACCOUNT_ID=?", (account,))
        self.ref.db.commit()
        screen = self.db("PF5", account)
        self.assertEqual(screen.message, NO_ACCOUNT)
        self.assertEqual(screen.fields, {"account_id": account})

    def test_D08(self):
        account = "20000001"
        self.ref.faults["ims.schedule"] = "AI"
        screen = self.db("Enter", account)
        self.assertEqual(screen.message, "COLLECTION HISTORY UNAVAILABLE. IMS STATUS AI")
        self.assertEqual(screen.fields["balance_usd"], "2475.38")
        self.check_blank_history(screen)
        self.assertEqual(self.browse.event_key, "")
        self.check_event(self.db("PF5", account), "1988-12-29", "CALL", "NO ANSWER", "No contact on first attempt")

    def test_D09(self):
        self.db("Enter", "20000001")
        for operation in ("db2.open", "db2.fetch", "db2.close"):
            with self.subTest(operation=operation):
                self.ref.calls.clear()
                self.ref.faults[operation] = -904
                screen = self.db("PF8")
                self.assertEqual(screen.message, "DB2 BROWSE FAILED. SQLCODE -000000904")
                self.assertEqual(screen.fields, {"account_id": "20000001"})
                self.assertEqual(self.browse.account_id, "20000001")
                self.assertEqual(self.browse.event_key, "1988122900000001")
                self.assertFalse(any(call.startswith("ims.") for call in self.ref.calls))
        self.assertEqual(self.db("PF8").fields["account_id"], "20000002")

    def test_B01_retirement_cancellation(self):
        cid = "10000005"
        self.cm("Enter", cid)
        self.assertEqual(self.cm("PF6", cid).message, ARM)
        self.ref.faults["cics.receive"] = "MAPFAIL"
        self.assertEqual(self.cm("PF6", cid).message, "NO SCREEN DATA RECEIVED. REENTER REQUEST.")
        self.assertEqual(self.cm("PF6", cid).message, ARM)
        self.cm("PF7", cid)
        self.assertEqual(self.cm("PF6", cid).message, ARM)
        self.assertEqual(self.ref.stored(cid)["row_version"], 1)
        self.cm("CLEAR", cid)
        self.assertEqual(self.cm("PF6", cid).message, "READ THIS CUSTOMER BEFORE CHANGING IT.")
        self.assertTrue(self.cm("PF3", cid).ended)

    def test_B02_version_boundary(self):
        cid = "10000004"
        self.ref.db.execute("UPDATE CUSTOMER SET ROW_VERSION=999999998 WHERE CUSTOMER_ID=?", (cid,))
        self.ref.db.commit()
        self.cm("Enter", cid)
        self.assertEqual(self.cm("PF5", cid, ELENA).message, UPDATED)
        self.expect_row(cid, ELENA, "Y", 999999999)
        self.assertEqual(self.cm("PF5", cid, ELENA).message, LIMIT)

    def test_B03_rollback_abend(self):
        cid = "10000004"
        self.cm("Enter", cid)
        self.ref.faults.update({"cics.commit": "rejected", "cics.rollback": "IO"})
        screen = self.cm("PF5", cid, dict(ELENA, city="Portland"))
        self.assertEqual((screen.abend, screen.ended, screen.fields), ("CMRB", True, {}))

    def test_B04_leap_day(self):
        self.ref.business_date = "1988-03-01"
        account = "20000001"
        self.ref.db.execute("UPDATE CARD_ACCOUNT SET DUE_DATE='1988-02-29' WHERE ACCOUNT_ID=?", (account,))
        self.ref.db.commit()
        screen = self.db("Enter", account)
        self.assertEqual((screen.fields["days_late"], screen.fields["delinquency"]), (1, "01-29 DAYS LATE"))
        self.assertEqual(screen.message, EMPTY)
        self.check_blank_history(screen)

    def test_B05_ims_retry_current_position(self):
        account = "20000001"
        self.db("Enter", account)
        for operation in ("ims.gu", "ims.gnp"):
            self.ref.faults[operation] = "AJ"
            screen = self.db("PF5", account)
            self.assertEqual(screen.message, "COLLECTION HISTORY UNAVAILABLE. IMS STATUS AJ")
            self.check_blank_history(screen)
            self.assertEqual(self.browse.event_key, "1988122900000001")
        self.assertEqual(self.db("PF5", account).fields["event_outcome"], "NOTICE MAILED")

    def test_B06_invalid_history_key(self):
        self.ref.events.append(dict(account_id="20000002", event_date="1988-12-20",
                                    event_sequence="00000000"))
        screen = self.db("Enter", "20000002")
        self.assertEqual(screen.message, "INVALID COLLECTION EVENT KEY.")
        self.check_blank_history(screen)
        self.assertEqual(self.browse.event_key, "")

    def test_B07_inactive_customer(self):
        self.ref.db.execute("UPDATE CUSTOMER SET ACTIVE_CD='N' WHERE CUSTOMER_ID='10000001'")
        self.ref.db.commit()
        self.assertEqual(self.db("Enter", "20000001").message, NO_ACCOUNT)
        self.assertEqual(self.db().fields["account_id"], "20000003")

    def test_B08_input_and_cursor_reset(self):
        self.assertEqual(self.db("Enter", "00000000").message, "ENTER A NONZERO EIGHT-DIGIT ACCOUNT ID.")
        self.db("Enter", "20000004")
        self.assertEqual(self.db("PF5", "20000001").message, "SELECT AN ACCOUNT BEFORE BROWSING HISTORY.")
        self.db("CLEAR")
        self.assertEqual(self.db("PF8").fields["account_id"], "20000001")

    def test_B09_fetch_error_precedence(self):
        self.ref.faults.update({"db2.fetch": -911, "db2.close": -904})
        self.assertEqual(self.db().message, "DB2 BROWSE FAILED. SQLCODE -000000911")
        self.assertEqual(self.ref.calls[-2:], ["db2.fetch", "db2.close"])

    def test_B10_next_account_insert_below_anchor(self):
        self.db("Enter", "20000004")
        self.ref.db.execute("""
            INSERT INTO CARD_ACCOUNT
            SELECT '10001000', CUSTOMER_ID, ACCOUNT_STATE,
                   CURRENT_BALANCE, MINIMUM_DUE, PAID_TO_DATE, DUE_DATE
              FROM CARD_ACCOUNT WHERE ACCOUNT_ID='20000001'
        """)
        self.ref.db.commit()
        self.assertEqual(self.db("PF8").fields["account_id"], "20000005")
        self.assertEqual(self.db().fields["account_id"], "10001000")

    def test_B11_lost_commit_acknowledgment(self):
        cid = "10000004"
        self.cm("Enter", cid)
        self.ref.faults["cics.send"] = "IO"
        changed = dict(ELENA, city="Portland")
        screen = self.cm("PF5", cid, changed)
        self.assertEqual((screen.message, screen.fields, screen.ended), ("", {}, True))
        self.assertEqual(self.customer.version, 0)
        self.assertEqual(self.cm("Enter", cid).fields, dict(changed, customer_id=cid))
        self.expect_row(cid, changed, "Y", 8)


if __name__ == "__main__":
    unittest.main()
