"""Replay terminal requests against fresh frozen fixture data."""
import argparse
import json
import tempfile
from dataclasses import asdict
from pathlib import Path

from reference.cobol import CobolReference
from reference.harness import BrowseSession, CustomerSession, Reference, ROOT
from reference.translate import build
from reference.verify import verify_frozen


def replay(engine, steps):
    sessions = {}
    results = []
    for step in steps:
        transaction, name, key = (step[field] for field in ("transaction", "session", "key"))
        terminal = (transaction, name)
        engine.faults.update(step.get("faults", {}))
        if transaction == "CMNT":
            session = sessions.setdefault(terminal, CustomerSession())
            screen = engine.customer(session, key, step.get("customer_id", ""), **step.get("contact", {}))
        elif transaction == "DBRW":
            session = sessions.setdefault(terminal, BrowseSession())
            screen = engine.browse(session, key, step.get("account_id", ""))
        else:
            raise ValueError(f"Unknown transaction {transaction!r}")
        engine.faults.clear()
        results.append(dict(transaction=transaction, session=name, **asdict(screen), position=asdict(session)))
    return {"mode": engine.mode, "business_date": engine.business_date, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--backend", choices=("simulation", "cobol"), default="simulation")
    args = parser.parse_args()
    verify_frozen()
    inputs = json.loads(args.request.read_text(encoding="utf-8-sig"))
    with tempfile.TemporaryDirectory(dir=ROOT) as directory:
        arguments = {"business_date": inputs.get("business_date", "1988-12-30")}
        engine = (CobolReference(build(Path(directory)), **arguments) if args.backend == "cobol"
                  else Reference(**arguments))
        try:
            print(json.dumps(replay(engine, inputs["steps"]), indent=2))
        finally:
            engine.close()


if __name__ == "__main__":
    main()
