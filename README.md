# Mainframe modernization source baseline

This repository contains a **reconstructed reference implementation** for
a late-1988 IBM MVS/XA credit-card servicing workload. It provides source,
data contracts and independent business expectations for a modernization
portfolio. It has no historical production provenance. Mainframe
assembly, compilation, bind and transaction execution remain unverified.

| CICS transaction | Program | Role |
| --- | --- | --- |
| `CMNT` | `CUSTMNT` | Create, read and update consumer contact records, and retire customers without linked card accounts. |
| `DBRW` | `DEBTBRW` | Browse delinquent accounts, select an account by ID, and review collection events. |

The reference stack uses VS COBOL II fixed-format source, CICS/MVS 2.1
command-level transactions and 24×80 BMS maps, DB2 Version 2 static SQL
and an IMS full-function database accessed through CICS DL/I. JCL covers
map assembly, application preparation, DB2 schema and plan setup, and IMS
database definition generation. The programs use pseudo-conversations.
Each terminal round trip starts a new CICS task, passing only session keys
and tokens in the COMMAREA.

DB2 owns customer contact information and current card balances. IMS
owns collection events under each account key. Customer writes use CICS
syncpoints and optimistic version checks. The browse opens, fetches and
closes a DB2 cursor per request, then retrieves IMS history separately.
The two reads can observe different points in time.

## Repository guide

| Path | Contents |
| --- | --- |
| `legacy/cobol/` | Both transaction programs |
| `legacy/copybooks/` | DB2 host variables, IMS segment layouts and symbolic BMS map references |
| `legacy/bms/` | Physical and symbolic map-generation sources |
| `legacy/db2/` | Customer and card-account DDL |
| `legacy/ims/` | Collection database and read-only PSB definitions |
| `legacy/jcl/` | Period-oriented job templates with site values |
| `specifications/` | Operator workflows, validation, transaction semantics and dependency contracts |
| `test-data/` | Synthetic data and independently specified expected results |
| `docs/` | Build and integration notes, historical references and validation scope |

## Modernization scope

The baseline captures externally observable behavior for a later
migration. Compare replacement workflows against the operator actions,
state transitions, decimal cents, due-date boundaries, history order and
failure outcomes in the specifications and fixtures. Account origination,
payment posting, collection entry and historical account snapshots are
upstream or out of scope. This phase contains legacy source and reference
data only.

Start with the [functional specifications](specifications/functional.md),
[dependency map](specifications/dependencies.md) and
[expected business results](test-data/expected-results.md). See the
[integration notes](docs/mainframe-integration.md) for the site-specific
work required before a real mainframe run.

## Third-party MCP review

[![M8ven MCP review](https://m8ven.ai/badge/mcp/mstempler-enterprise-legacy-modernization-engine-je929q?v=079f35dadd681b9dee0070f2dde7122c&variant=verified)](https://m8ven.ai/mcp/mstempler-enterprise-legacy-modernization-engine-je929q?s=readme)

M8ven reviewed the MCP tool surface. This review is separate from the
project's functional-equivalence tests and does not certify the migration.
