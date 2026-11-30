# Enterprise Legacy Modernization Engine

**Behavior-preserving modernization of transaction-oriented mainframe applications.**

An executable engineering laboratory combining legacy systems analysis,
agent orchestration, deterministic migration, differential verification
and containerized delivery.

## Engineering results

| Verification gate | Observed result |
|---|---:|
| Preserved baseline artifacts | 26 |
| GnuCOBOL acceptance tests | 34/34 |
| PostgreSQL acceptance tests | 34/34 |
| Differential operations | 147 |
| Observed divergences | 0 |
| Detected mutations | 7/7 |
| API security checks | 18/18 |
| Benchmark requests | 500 |
| Benchmark errors | 0 |
| Customer read p95 | 21.71 ms |
| Delinquency browse p95 | 30.64 ms |
| Concurrent-write protection | Passed |

## Business problem

Legacy modernization requires more than translating source code.
It must preserve transaction semantics, financial precision,
state transitions, failure handling and business invariants.

This laboratory demonstrates an evidence-driven approach to
reducing migration risk before production cutover.

## Architecture

```mermaid
flowchart TD
    A[COBOL CICS DB2 IMS artifacts] --> B[Discovery and semantic analysis]
    B --> C[LangGraph orchestration]
    C <--> D[MCP engineering tools]
    C --> E[Human approval gate]
    E --> F[Deterministic modernization]
    F --> G[Python FastAPI PostgreSQL]
    A --> H[GnuCOBOL reference runtime]
    G --> I[Differential verification]
    H --> I
    I --> J[Acceptance and mutation gates]
    J --> K[Containerized release candidate]
```

## Engineering capabilities

- Legacy dependency discovery and semantic analysis.
- Six-agent LangGraph workflow with MCP tool integration.
- Checkpointed orchestration and human approval.
- Transactional migration to PostgreSQL.
- Optimistic concurrency and decimal financial precision.
- Differential execution and mutation testing.
- Server-controlled API sessions.
- Containerized verification and CI configuration.

## Repository guide

| Directory | Purpose |
|---|---|
| `legacy/` | Reconstructed mainframe source |
| `specifications/` | Functional and dependency specifications |
| `reference/` | Executable reference implementation |
| `modernization/` | Agent orchestration and MCP integration |
| `modernization-v2/` | Validated modernization implementation |
| `target/` | PostgreSQL schema and migration assets |
| `tests/` | Acceptance and orchestration tests |
| `scripts/` | Engineering and verification utilities |
| `evidence/` | Recorded verification results |
| `docs/` | Architecture and technical documentation |

## Reproduce the reference

From the repository root, with Docker installed:

```bash
docker build -t legacy-reference -f reference/Dockerfile .
docker run --rm legacy-reference --backend cobol
```

## Build the modernized release

```bash
docker build -t modernization-release:local -f modernization-v2/Dockerfile.release .
```

The full verification procedure is defined in
`.github/workflows/modernization-validation.yml`.

## Evidence

- [Differential verification](evidence/equivalence/summary.json)
- [API security](evidence/hardening/security.json)
- [Local benchmarks](evidence/hardening/benchmarks.json)
- [Architecture](docs/release-architecture.md)
- [Engineering case study](docs/engineering-case-study.md)
- [Release evidence manifest](evidence/release/manifest.json)

## Scope and limitations

This is a reconstructed engineering laboratory, not a customer
production migration. Mainframe dependencies are emulated.

The observed equivalence is limited to the executed test suite.
It is not a mathematical proof or independent production certification.

The agent workflow orchestrates analysis and planning.
The validated implementation uses deterministic transformation,
not fully autonomous AI code generation.

Benchmarks use local FastAPI TestClient and PostgreSQL.
They exclude external network latency and do not establish
production throughput or scalability.

The API uses single-process in-memory sessions and a global lock.
Production use requires identity authentication, TLS, distributed
session management, rate limiting and operational monitoring.

Remote CI execution remains pending until the workflow runs on GitHub.
