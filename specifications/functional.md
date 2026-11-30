# Functional specifications

## CMNT · Consumer customer maintenance

The 3270 form takes customer ID, full name, street, city, state, ZIP and
phone. PF3 ends the session and CLEAR resets it. Enter reads an active
record by ID and replaces the contact fields with the stored values.
A missing active row clears the contact fields. Reads retain the
customer ID and row version in the session for a later write.

| Key | Operation | Business result |
| --- | --- | --- |
| Enter | Read | Load the active customer and its version. |
| PF4 | Create | Insert a new active customer at version 1. Existing and retired IDs both prevent creation. |
| PF5 | Update | Replace all contact fields for the active customer at the retained version and increment the version. |
| PF6 | Delete | Arm confirmation on the first press, then retire on the second. The write requires the same active version and zero linked accounts, including closed accounts. |

A successful create or update supplies a fresh version token. An
intervening key cancels pending deletion, as does a failed map receive.
A version conflict clears the token and requires a reread. A customer
whose version has reached 999,999,999 can be read but cannot be updated
or retired. Delete is logical. The row retains its contact data, changes
its active code to N, increments its version, and permanently reserves
the ID. No cascade or purge is performed.

Create and update require a nonzero eight-digit ID, nonblank name,
street and city, exactly two uppercase state letters, a nonzero
five-digit ZIP and a ten-digit phone. The first digits of the phone
area code and exchange must be 2–9. State and ZIP checks are syntactic.
The screen supports US-format contact details in its defined widths.

The change is acknowledged only after CICS SYNCPOINT succeeds. Failed
writes roll back. An uncertain commit asks the operator to reread
before retrying. Rollback failure abends with `CMRB`. A lost terminal
response after a successful commit may leave the operator without the
acknowledgment. A fresh read shows the persisted result.

## DBRW · Delinquent card accounts

Use blank Enter for the first account, or type an eight-digit account ID
and press Enter to select it. PF8 returns the next eligible account by
ascending account ID after the last successful selection. PF5 advances
the history for the selected account after checking the screen's account
ID and reselecting the account. Selection or a successful PF8 restarts
history at its first eligible event. PF3 exits and CLEAR resets the
position. A customer with multiple eligible accounts appears once per
account. Browse keys are retained after a failed or empty DB2 request.
Blank Enter can restart the account sequence.

An eligible account belongs to an active customer, has state O (open),
has a positive current balance, has received less than its statement
minimum, and has a due date before DB2 CURRENT DATE. Date comparisons
use calendar days. One cent short qualifies. The date on screen is the
DB2 business date for that read. A due date equal to that date has no
delinquency. Current balance, minimum due and paid-to-date are distinct
stored USD amounts with two decimal places.

| Days past due | Status |
| --- | --- |
| 1–29 | 01-29 DAYS LATE |
| 30–59 | 30-59 DAYS LATE |
| 60–89 | 60-89 DAYS LATE |
| 90 or more | 90+ DAYS LATE |

The account screen shows the customer ID and contact information,
account ID, three amounts, due date, delinquency band and business
date. The history area shows one event's date, action, outcome and note.
The event date and its within-day sequence establish ascending order.
Only events on or before that read's business date are displayed.
An absent IMS root, an empty eligible history, and a failed IMS lookup
have separate feedback. An IMS failure keeps the DB2 portion visible
and leaves the event key unchanged. A failed or empty DB2 result
suppresses contact, balance and history detail.

Both account and event positions are key-based. Changes on another
task can affect later requests. Accounts or events inserted below the
last returned key require a restart to be seen. Browse is read-only.
