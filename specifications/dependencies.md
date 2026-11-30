# Dependency mapping and data contracts

| Entry point | Load module and BMS | DB2 objects | IMS objects |
| --- | --- | --- | --- |
| CMNT | CUSTMNT, CUSTSET/CUST | CUSTMNT plan and DBRM. CUSTOMER select, insert and update. CARD_ACCOUNT read for retirement guard. | None |
| DBRW | DEBTBRW, DEBTSET/DEBT | DEBTBRW plan and DBRM. Read-only join of CARD_ACCOUNT and CUSTOMER. | COLLPSB PCB 1, COLLDB, COLLACCT root and COLLEVNT child |
| Both | CICS EIB, DFHAID, symbolic BMS maps and command translation | SQLCA, DB2 CICS attachment and DSNCLI | DEBTBRW also uses the translator-supplied DIB |

## Integration keys and layouts

| Contract | Definition |
| --- | --- |
| DB2 customer key | Nonzero eight-digit CHAR(8). Immutable, including after retirement. |
| DB2 account key | Nonzero eight-digit CHAR(8). Immutable and never reused. CUSTOMER_ID is a foreign key. |
| Relational money | DECIMAL(13,2), signed. COBOL uses S9(11)V99 COMP-3. Balance can be negative for a credit. Minimum due and posted payments must be nonnegative. |
| Date | DB2 DATE, displayed as YYYY-MM-DD. The active statement's due date, minimum and cumulative applied payments must be updated together by the upstream writer. |
| IMS root | COLLACCT, 8 bytes. ACCTKEY at byte 1 maps to CARD_ACCOUNT.ACCOUNT_ID. |
| IMS child | COLLEVNT, 104 bytes. EVNTKEY at byte 1 is YYYYMMDD plus an eight-digit positive sequence, unique per parent. Action starts at byte 17 (8 bytes), outcome at 25 (24 bytes), note at 49 (56 bytes). |
| CMNT COMMAREA | 15 bytes. Tag C1 (2), customer key (8), signed binary fullword version (4), delete flag (1). |
| DBRW COMMAREA | 26 bytes. Tag D1 (2), account key (8) and last displayed event key (16). |

COMMAREAs contain no contact data or money. The programs only resume a
session when the supplied length and tag match. The 3270 data path uses
named BMS fields with a 12-byte TIOA prefix. The generated symbolic maps
are the build inputs. Checked-in copies document the expected base
layout for offline review.

## Ownership and invariants

- The DB2 foreign key guards against missing customer rows. It does
  not test the customer's active flag. An upstream account writer
  must lock the customer row for update, confirm it is active, and
  retain the lock through account insertion and commit. Customer
  retirement and account origination must use this shared locking
  protocol. Any external contact writer must also advance ROW_VERSION.
- Account status values O and C denote open and closed. Customer
  active codes are Y and N. Upstream writers enforce these domains,
  identifier format, nonnegative payment components and statement
  consistency. The DB2 DDL enforces keys, types and nullability.
- Collection writers enforce parent-key correspondence and valid
  calendar dates, pad fixed character fields and preserve chronological
  keys. No cross-database foreign key exists. A missing root is allowed.
  IMS does not participate in a customer write.
- Plan isolation is repeatable read for CMNT and cursor stability for
  DBRW. The applicable lock behavior depends on the installed subsystem
  and upstream writer implementation.
