"""Smoke and behavior tests for the public entry point."""
import unittest
from datetime import date
from pathlib import Path

from streamlit.testing.v1 import AppTest

from demo_engine import acceptance, run_browse, run_concurrent_update


class DemoTests(unittest.TestCase):
    def test_reference_acceptance(self):
        self.assertEqual(acceptance()["counts"], {"passed": 34, "failed": 0, "error": 0, "skipped": 0})

    def test_date_control_changes_eligibility(self):
        self.assertFalse(run_browse(date(1988, 8, 1)))
        self.assertIn("20000008", [r["account_id"] for r in run_browse(date(1988, 12, 31))])

    def test_concurrent_update(self):
        version, _, response, stored = run_concurrent_update()
        self.assertIn("RECORD CHANGED", response)
        self.assertEqual(stored["row_version"], version + 1)
        self.assertEqual(stored["city"], "Salem")
        self.assertEqual(stored["phone"], "5035550194")

    def test_app_visitor_flow(self):
        app = AppTest.from_file(str(Path(__file__).with_name("streamlit_app.py"))).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[0].value, "7")
        app.selectbox[0].set_value("20000002").run()
        self.assertIn("no events", app.info[0].value)
        app.selectbox[0].set_value("20000003").run()
        self.assertIn("No collection record", app.info[0].value)
        app.checkbox[0].set_value(True).run()
        self.assertEqual(app.metric[0].value, "6")
        app.button[0].click().run()
        self.assertIn("did not overwrite", app.success[0].value)
        app.button[1].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.success[0].value, "34/34 tests passed")
