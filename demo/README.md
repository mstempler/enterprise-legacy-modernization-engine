# Streamlit portfolio demo

From the repository root on Python 3.12:

```sh
python -m pip install -r demo/requirements.txt
python -m unittest discover -s demo -v
python -m streamlit run demo/streamlit_app.py
```

Deploy `demo/streamlit_app.py` on Streamlit Community Cloud. No secrets or databases are required. The demo uses the checked-in synthetic fixtures and the executable Python/SQLite reference harness. The original acceptance suite runs live on that harness; the GnuCOBOL and PostgreSQL results are separate release artifacts. No production migration or formal equivalence is claimed.
