"""Interactive engineering portfolio. Uses only the repository's synthetic reference."""
import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import streamlit as st

DEMO = Path(__file__).resolve().parent
sys.path[:0] = [str(p) for p in (DEMO, DEMO.parent) if str(p) not in sys.path]

from demo_engine import REFERENCE_DATE, acceptance, eligibility_source, run_browse, run_concurrent_update
from reference.harness import NO_ROOT

st.set_page_config(page_title="Enterprise Legacy Modernization", page_icon="🖥️", layout="wide")

st.caption("ENGINEERING PORTFOLIO  /  MAINFRAME MODERNIZATION")
st.title("Modernize the system. Preserve the behavior.")
st.markdown(
    "Explore a reconstructed credit-card servicing workload: see how a one-cent payment "
    "changes eligibility, try a concurrent update, and run the repository’s acceptance suite."
)

browse, writes, evidence = st.tabs(["Delinquency browse", "Concurrent update", "Verification & source"])

with browse:
    left, right = st.columns(2)
    with left:
        as_of = st.date_input(
            "Business date", value=REFERENCE_DATE,
            min_value=date(1988, 8, 1), max_value=date(1989, 3, 31),
            help="The reference harness binds this date in the COBOL-embedded DB2 query.",
        )
    with right:
        pay = st.checkbox("Apply a $0.01 payment to account 20000001")
        st.caption("At the reference date, one cent is the difference between delinquent and current.")
    rows = run_browse(as_of, paid=pay)
    st.metric("Eligible accounts", len(rows))
    if rows:
        st.dataframe([{
            "Account": r["account_id"], "Customer": r["full_name"],
            "Balance (USD)": f'${Decimal(r["balance_usd"]):,.2f}',
            "Minimum (USD)": f'${Decimal(r["minimum_usd"]):,.2f}',
            "Paid (USD)": f'${Decimal(r["paid_usd"]):,.2f}',
            "Due date": r["due_date"], "Days overdue": r["days_late"],
            "Delinquency band": r["delinquency"],
        } for r in rows], hide_index=True, width="stretch")
        selected = st.selectbox("Inspect collection history for an account", [r["account_id"] for r in rows])
        item = next(r for r in rows if r["account_id"] == selected)
        if item["events"]:
            st.dataframe([{
                "Date": e["event_date"], "Action": e["event_action"],
                "Outcome": e["event_outcome"], "Note": e["event_note"],
            } for e in item["events"]], hide_index=True, width="stretch")
        else:
            st.info("No collection record exists for this account."
                    if item["history_status"] == NO_ROOT
                    else "A collection record exists, but has no events by this date.")
    else:
        st.info("No accounts qualify on this business date.")

with writes:
    st.subheader("Can a stale write overwrite a newer change?")
    st.write("Two operator sessions read the same synthetic customer. Operator A updates the "
             "phone. Operator B then tries to change the city using the old record version.")
    if st.button("Run concurrent update"):
        version, message_a, message_b, final = run_concurrent_update()
        st.dataframe([
            {"Step": "Both read", "Result": f"Both received version {version}"},
            {"Step": "Operator A writes", "Result": message_a},
            {"Step": "Operator B writes", "Result": message_b},
            {"Step": "Persisted state", "Result": f'Version {final["row_version"]} | {final["city"]} | {final["phone"]}'},
        ], hide_index=True, width="stretch")
        if final["row_version"] == version + 1 and final["city"] == "Salem" and final["phone"] == "5035550194":
            st.success("The first update persisted. The stale update did not overwrite it.")
        else:
            st.error("The persisted result did not match the expected behavior.")

with evidence:
    st.subheader("Run the original acceptance suite")
    st.write("These tests run here against the repository’s existing Python/SQLite reference "
             "harness and fixture data. That harness uses SQL extracted from the COBOL CICS source.")
    if st.button("Run acceptance suite", type="primary"):
        report = acceptance()
        counts = report["counts"]
        summary = f'{counts["passed"]}/{len(report["tests"])} tests passed'
        if counts["passed"] == len(report["tests"]) and counts["passed"] > 0:
            st.success(summary)
        else:
            st.error(summary)
        st.dataframe([
            {"Case": name.rsplit(".test_", 1)[-1], "Result": result["status"].upper(),
             "Seconds": result["seconds"]}
            for name, result in report["tests"].items()
        ], hide_index=True, width="stretch")
    st.subheader("Recorded release results")
    st.caption("Separate runs checked into GitHub. These are not rerun by the web app.")
    snapshot = json.loads((DEMO.parent / "evidence/equivalence/summary.json").read_text())
    a, b, c = st.columns(3)
    a.metric("GnuCOBOL acceptance", f'{snapshot["cobol_acceptance"]["passed"]} passed')
    b.metric("PostgreSQL acceptance", f'{snapshot["postgresql_acceptance"]["passed"]} passed')
    c.metric("Differential mismatches", f'{snapshot["differential_mismatches"]} / {snapshot["target_trace_operations"]}')
    with st.expander("Show original DBRW SQL cursor"):
        st.code(eligibility_source(), language="sql")
    st.markdown(
        "[GitHub repository](https://github.com/mstempler/enterprise-legacy-modernization-engine) · "
        "[Recorded equivalence report](https://github.com/mstempler/enterprise-legacy-modernization-engine/blob/main/evidence/equivalence/summary.json)"
    )

st.caption("Synthetic data only. This demo does not connect to a live mainframe or PostgreSQL. "
           "The recorded runs use emulated mainframe dependencies and do not prove production equivalence.")
