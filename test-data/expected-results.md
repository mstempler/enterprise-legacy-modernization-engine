# Independent business expectations

Start each case from the baseline fixtures unless the case gives a sequence.
Use a DB2 business date of **1988-12-30** for browse cases. These values
are acceptance expectations, written separately from the transaction code.

## Customer maintenance

| Case | Operator steps | Expected persisted result |
| --- | --- | --- |
| C01 | Read `10000001` | Shows Nora Ellison and all original contact fields. Row remains active at version 3. |
| C02 | PF4 with `10000008`, Ada Grant, 12 Oak Road, Hartford, CT, 06103, 8605550108 | Creates an active row at version 1. Enter on that ID returns the same fields, including the ZIP leading zero. |
| C03 | Repeat C02 after creation, changing the name to Ada West | Duplicate-ID message. Ada Grant remains at version 1. |
| C04 | Read `10000004` and change phone to `5035550194`, then PF5 | Phone changes to 5035550194. Other fields stay the same and version advances from 7 to 8. |
| C05 | Type ID `10000004` on a new session and press PF5 | Read-required message. The row stays at version 7. |
| C06 | Two terminals read `10000004`. A applies C04. B changes the city to Portland and presses PF5 | A wins. B receives the stale-record message. Salem and A's phone remain at version 8. |
| C07 | Read `10000005` and press PF6 once. Then read it again and press PF6 twice | First PF6 leaves version 1 active. Only the confirmed pair retires it at version 2. Subsequent read has no active result and PF4 with the same ID is rejected. |
| C08 | Read `10000001` and press PF6 twice | Rejected because accounts exist. Row remains active at version 3. |
| C09 | PF4 with otherwise valid C02 data and each of `00000000` ID, blank city, `ct` state, `00000` ZIP, `8601550108` phone | Each submitted form is rejected. No new row is created. |
| C10 | Read retired `10000006` | No active result. Tombstone remains retired at version 4. |
| C11 | Read `10000007`, then attempt PF5 and PF6 | Version limit feedback. Contact fields, active state and version remain unchanged. |
| C12 | A reads `10000005` and arms PF6. B reads and updates its phone. A confirms PF6 | Delete rejected. B's active row and its incremented version persist. |
| C13 | Read `10000002` and confirm PF6 | Delete rejected even though a closed account is among the linked accounts. To isolate the closed-only rule, use a fresh fixture copy and remove its other accounts and corresponding IMS history before this case. |
| C14 | Force DB2 UPDATE failure after a valid read | No successful-change message. For a confirmed rollback, the original row remains. On a syncpoint failure, reread DB2 to determine the persisted outcome. |

## Delinquency and history

| Case | Operator steps | Expected result |
| --- | --- | --- |
| D01 | Blank Enter, then PF8 until end | The seven rows in `expected-browse.csv` in order. An eighth request shows end of browse. Account and history details clear. |
| D02 | Enter `20000001`, then PF5 three times | First event is CALL / NO ANSWER on Dec 29. Next is LETTER / NOTICE MAILED on Dec 29, then CALL / PROMISE TO PAY on Dec 30. Fourth request shows end and clears the event. Jan 2 never appears. |
| D03 | Enter `20000002`, then `20000003` | Both display DB2 details. The first has a root with no events. The second has no root. Messages distinguish them. |
| D04 | Enter each of `20000008` through `20000013` | All excluded. Reasons in order are due today, minimum met, closed account, zero balance, future due date and credit balance. |
| D05 | Enter `20000004` | Shows Victor Hale, 99999999999.99 USD, 1000.00 minimum and 10.05 paid without truncation or rounding. History shows WRONG NUMBER, then end. |
| D06 | Enter `20000007` and press PF5 | Shows CONTACT MADE on Nov 1, then NOTICE MAILED on Dec 10. |
| D07 | Select `20000001`. In a separate unit of work set its paid amount to 125.00 and commit. Press PF5 | The reselected account is now ineligible. No contact, amounts or history are displayed. |
| D08 | Force PSB scheduling failure for `20000001` | DB2 details remain visible. History is blank and the message identifies IMS status. A later PF5 retries the first event if the dependency recovers. |
| D09 | Force SQL OPEN, FETCH or CLOSE to fail | Database error with SQLCODE, no accepted result, and no IMS lookup. The last successful account anchor remains unchanged. |
