# Release Architecture

## Architecture principles

- Preserve original business semantics.
- Separate reference execution from target implementation.
- Keep original artifacts immutable.
- Require evidence before approving migration stages.
- Isolate validation databases from operational environments.
- Avoid external AI API dependencies during verification.

## Components

### Reference execution

GnuCOBOL executes adapted legacy programs with emulated
CICS, DB2 and IMS dependencies.

### Orchestration

LangGraph coordinates discovery, semantics, architecture,
planning, verification and governance agents.

MCP provides engineering tool interfaces.
Checkpointing preserves mission state.
Human approval controls migration progression.

### Modernized implementation

Python implements transaction behavior.
PostgreSQL provides relational persistence, decimal arithmetic
and optimistic concurrency control.
FastAPI exposes session-oriented transactions.

### Verification

The acceptance suite exercises both implementations.
Differential traces compare observed screens and state.
Mutation tests demonstrate detection of selected regressions.

### Release boundaries

The validated release is a laboratory candidate.
It is not approved for production deployment.

Outstanding production concerns include authentication,
distributed sessions, API concurrency, observability,
dependency supply-chain assurance, cutover and rollback planning.
