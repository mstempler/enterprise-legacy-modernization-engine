# Mainframe integration and verification

## Historical reference point

The design targets a late-1988 MVS/XA installation with CICS/MVS 2.1,
VS COBOL II, DB2 Version 2 Release 1 static plans and CICS local DL/I
access to an IMS full-function HDAM database. The JCL uses separate
SQL precompilation, command translation, COBOL compilation and
link-edit steps. Site release and service levels determine the
supported combinations and exact product options.

- IBM's CICS history identifies CICS/MVS 2.1 with 1987. The follow-on
  2.1.2 programmer's reference documents the command-level model.
  [IBM CICS history](https://www.redbooks.ibm.com/redbooks/pdfs/sg247952.pdf)
  [IBM CICS/MVS programmer's reference](https://bitsavers.trailing-edge.com/pdf/ibm/370/CICS_MVS/SC33-0512-1_CICS_MVS_Version_2.1.2_Application_Programmers_Reference_Mar1991.pdf)
- IBM's compiler table dates VS COBOL II Release 3 to December 1988.
  [IBM compiler history](https://www.ibm.com/docs/en/cobol-zos/6.3.0?topic=information-cobol-compilers-by-name-version)
- IBM DB2's Version 2 reference identifies referential integrity in
  Release 1 and documents date functions and static SQL syntax.
  [IBM DB2 Version 2 SQL reference](https://bitsavers.trailing-edge.com/pdf/ibm/370/DB2/SC26-4380-1_IBM_DATABASE_2_Version_2_SQL_Reference_Release_2_198909.pdf)
- The IBM DL/I API guide documents the schedule, parent and child
  retrieval model and VS COBOL II conventions. It is a later source
  for interface semantics. Validate availability and syntax against
  the installed translator and IMS release.
  [IBM EXEC DLI guide](https://public.dhe.ibm.com/software/data/ims/shelf/v9pdf/DFSAPCG0.pdf)

## Jobs and inputs

| Job | Staged input | Expected output |
| --- | --- | --- |
| MAPS | BMS members in PORT.BMS | CUSTSET and DEBTSET in PORT.GENMAP and PORT.LOAD |
| BUILD | Programs in PORT.COBOL, host/segment copybooks in PORT.COPY, generated BMS copybooks in PORT.GENMAP | CUSTMNT and DEBTBRW load modules and DBRMs |
| DB2SETUP | DDL staged as member PORT.SQL(PORTDDL), then DBRMs | PORTDB tables and indexes, CUSTMNT and DEBTBRW plans |
| IMSGEN | COLLDB and COLLPSB members in PORT.IMS.SOURCE | DBDLIB, PSBLIB and ACBLIB entries |

Use the file stem as the member name. Transfer source as text with the
site EBCDIC code page and preserve the fixed columns. COBOL, BMS, IMS
macro and JCL decks use 80-byte card-image records when staged to MVS.
Preserve continuation indicators in assembler column 72. Stage the
checked-in BMS copybooks separately if reviewing them offline. BUILD
expects the generated maps to precede any reference copies in the
compiler search order. SQL INCLUDE resolves the host declarations and
SQLCA during DB2 precompilation.

The JCL assumes site-allocated libraries, a JOB accounting value and
classes, target catalog and storage groups, subsystem ID, product loads,
build utilities and an authorized DSNTIAD execution plan. Substitute
the installed names and confirm the local assembler and linkage editor
options. For a rebuild against an existing schema, use the BIND step
without resubmitting table creation.

Before a terminal run, install CMNT and DBRW in the CICS transaction
definitions, the programs and map sets in the program definitions, and
PORT.LOAD in the DFHRPL concatenation. Configure the DB2 attachment
resource control table to map each transaction to its plan. Configure
the local DL/I PDIR/DDIR with COLLPSB and COLLDB, make the generated ACB
available, and allocate the HDAM data set on COLLDATA using the site's
IMS procedure. Install the site's application authorization and DB2
plan privileges. Operator access controls and CICS region definitions
are supplied by the installation.

## Fixture loading and reference date

Load customers before card accounts. Preserve text IDs, ZIP leading
zeros and exact decimal cents. Convert collection root IDs to fixed
8-byte records. Each event payload concatenates an 8-byte YYYYMMDD
date, its 8-byte sequence, its 8-byte action, 24-byte outcome and
56-byte note. Right-pad the text fields with EBCDIC blanks. Load
children below their corresponding root with the site's IMS initial
load procedure. The CSV files are portable fixture inputs. The site
supplies the DB2/IMS loaders and IMS data set initialization.

The expected results assume 1988-12-30. Run these cases under a
controlled reference date or substitute that date at the DB2 date
boundary in a test harness. The source uses the actual DB2 CURRENT
DATE during a deployed terminal request.

## What remains to verify on a mainframe

Verify the exact IBM release and maintenance levels, symbolic map
layout and 3270 AID/MDT behavior, translator and linkage instructions,
plan bind compatibility, IMS SSA qualification and PSB scheduling,
and CICS/DB2 backout under duplicate, timeout and syncpoint conditions.
Fatal IMS attachment failures can follow the region's normal abend
path. The source explicitly handles returned status codes. The
installation must supply account-writer serialization, dataset and
region configuration, and product authorization. A site build should
exercise all cases in the acceptance fixture, including two-terminal
version conflicts and end-of-browse handling.
