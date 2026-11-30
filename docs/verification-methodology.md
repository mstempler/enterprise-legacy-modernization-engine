# Phase 2 verification methodology

Run from the repository root with Python 3.11 or later. The offline harness uses the standard library and its bundled SQLite. The optional compiler path requires GnuCOBOL 3.x and its native build toolchain. No IBM products are required for these commands.

| Purpose | Command |
| --- | --- |
| Run the acceptance and boundary suite directly | `python -B -m unittest discover -s tests/reference -v` |
| Verify hashes, run the simulation and targeted mutations, and attempt GnuCOBOL if installed | `python -B -m reference.verify --report evidence/baseline/results.json` |
| Require GnuCOBOL and fail if the compiler is missing, the source does not compile, or a case fails | `python -B -m reference.verify --backend cobol` |
| Run only the simulation and targeted mutations | `python -B -m reference.verify --backend simulation` |
| Replay a request sequence against fresh fixtures | `python -B -m reference.replay reference/example-request.json` |

For a Linux Docker engine, build the compiler image and bind-mount the repository. The mounted directory requires write access for a temporary build directory. The Debian-based image installs GnuCOBOL and Python from the distribution repositories. The verification report records the versions observed at run time.

```text
docker build -t legacy-reference -f reference/Dockerfile .
docker run --rm --mount "type=bind,source=${PWD},target=/baseline" legacy-reference --backend cobol
```

The mount syntax above is for PowerShell or a POSIX shell. Docker image tags and apt package versions can change. For an identical compiler environment, retain the image digest and package versions from a successful image build.

## Frozen inputs and independent expectations

The manifest protects the original 26 files and a byte-for-byte copy of each file in `evidence/baseline/original/`. The verifier compares both trees with the SHA-256 manifest before running, and the adapters read the frozen copies. Git attributes disable text conversion for these paths. The original overview and integration documents retain their pre-Phase-2 content.

The golden datasets are the original customer, card, root and event CSVs. The independent oracle is `expected-results.md` and `expected-browse.csv`. The acceptance tests encode those expectations directly. Some assertions cover additional observable details, including message strings specified by the source, unchanged fields, history notes, and session positions. The seven-row browse expectation comes from the independent CSV. The harness never rewrites that oracle.

Each test gets a fresh SQLite database, an explicit business date and new session objects. Case C13 removes the other accounts and their IMS records to isolate the closed-only guard. Case D07 commits an upstream change between terminal requests. Two-terminal scenarios interleave logical units of work in a single process and check persisted rows. Each one-shot fault is consumed at its named dependency boundary.

The JSON Schema in `reference/contract.schema.json` describes replay requests at `$defs/request` and responses at `$defs/response`. The CLI reads these structures without a third-party schema validator. Submit printable ASCII and send the current contact fields on each write. A named terminal retains its position between steps. Step faults apply only to that step. Response fields omit blank detail fields. The available ID field may be empty, and elapsed days are DB2 host diagnostics used by the tests. Amounts are decimal strings with two places. Dates use ISO format. The example replay output in the evidence directory is an observed transcript.

## Execution backends

| Boundary | Offline behavior |
| --- | --- |
| CICS | The simulation models AID dispatch, map input, per-terminal state, acknowledgment and injected syncpoint outcomes. The compiler path supplies AIDs and field values, sends map field values back, and round trips the COMMAREA values through native COBOL storage. |
| DB2 | SQLite executes SQL extracted from the frozen CUSTMNT and DEBTBRW sources. The adapter resolves the schema prefix, SQL INTO hosts, business date, DB2 date formatting and calendar days. Storage uses signed integer cents. The compiler path passes values back into the original packed decimal host variables and runs original COBOL numeric editing. |
| IMS | In-memory roots and sorted child keys implement schedule, parent lookup, next child and termination. In the compiler path COBOL receives the original segment layout and applies the original history control and formatting. |
| Transaction outcomes | An injected failed commit has two explicit variants, one with rollback and one where commit has already persisted. Rollback failure returns CMRB. A failed send after commit ends the session, and a fresh read can see the durable row. |

The simulation runs Python transaction control and exact SQLite predicates. The optional translator creates free-format programs from the fixed-format source and substitutes adapter exchanges for the external EXEC statements. It retains the original transaction paragraphs, numeric declarations and checked-in map/segment layouts. The subprocess adapter starts one transaction per request. Its watchdog kills a stalled child and rolls back any pending SQLite change. Actual COBOL execution requires successful compilation and observed test results from the GnuCOBOL backend. Source generation alone establishes only that the translator recognized the frozen statements.

## Evidence and interpretation

`evidence/baseline/traceability.json` maps all 23 acceptance IDs and supplemental checks to source paragraphs, tests and expectations. `results.json` contains per-test statuses, elapsed times, runtime versions, generated source hashes and mutation outcomes. The mutation runner invokes the intended unchanged test for each seeded fault and reports a kill only on an assertion failure. Exceptions are recorded as errors. The seven mutations cover stale updates, closed-only guards, due today, minimum met, lost cents, future history and rollback persistence. This is a targeted sensitivity check of the simulation and shared SQLite predicates.

See [the artifact audit](../evidence/baseline/audit.md) for review findings and [the captured results](../evidence/baseline/results.json) for the actual run. Timings apply to this local harness and include fixture setup. Determinism concerns observed outputs and test outcomes. Wall-clock times and host details vary. Passing cases establish sampled behavior under the recorded model. Formal equivalence, historical execution, locking fidelity and IBM subsystem behavior remain unverified.
