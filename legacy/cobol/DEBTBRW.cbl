       IDENTIFICATION DIVISION.
       PROGRAM-ID. DEBTBRW.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
           COPY DFHAID.
           COPY DEBTSET.
           EXEC SQL INCLUDE SQLCA END-EXEC.
           COPY COLLSEG.
       01  SESSION-DATA.
           05 S-TAG                 PIC X(2).
           05 S-ACCOUNT             PIC X(8).
           05 S-EVENT               PIC X(16).
       01  CUSTOMER-HOST.
           EXEC SQL INCLUDE CUSTHOST END-EXEC.
           EXEC SQL INCLUDE CARDHOST END-EXEC.
       01  REQUEST-MODE             PIC X.
       01  REQUEST-ACCOUNT          PIC X(8).
       01  ACCOUNT-FOUND            PIC X.
       01  EVENT-FOUND              PIC X.
       01  FETCH-CODE               PIC S9(9) COMP.
       01  MESSAGE-TEXT             PIC X(76).
       01  CICS-RESULT              PIC S9(8) COMP.
       01  SQL-DISPLAY              PIC -9(9).
       01  EDITED-MONEY             PIC ZZZZZZZZZZ9.99.
       01  DELINQUENCY-BAND         PIC X(15).
       01  HISTORY-DATE             PIC X(10).
       01  AS-OF-KEY                PIC X(8).
           EXEC SQL DECLARE ELIGIBLE CURSOR FOR
                SELECT A.ACCOUNT_ID, C.CUSTOMER_ID, C.FULL_NAME,
                       C.STREET, C.CITY, C.STATE_CD, C.ZIP_CODE,
                       C.PHONE, A.CURRENT_BALANCE, A.MINIMUM_DUE,
                       A.PAID_TO_DATE, CHAR(A.DUE_DATE, ISO),
                       CHAR(CURRENT DATE, ISO),
                       DAYS(CURRENT DATE) - DAYS(A.DUE_DATE)
                  FROM PORT.CARD_ACCOUNT A, PORT.CUSTOMER C
                 WHERE A.CUSTOMER_ID = C.CUSTOMER_ID
                   AND C.ACTIVE_CD = 'Y'
                   AND A.ACCOUNT_STATE = 'O'
                   AND A.CURRENT_BALANCE > 0
                   AND A.MINIMUM_DUE > A.PAID_TO_DATE
                   AND A.DUE_DATE < CURRENT DATE
                   AND ((:REQUEST-MODE = 'S'
                         AND A.ACCOUNT_ID = :REQUEST-ACCOUNT)
                     OR (:REQUEST-MODE = 'N'
                         AND A.ACCOUNT_ID > :REQUEST-ACCOUNT))
                 ORDER BY A.ACCOUNT_ID
           END-EXEC.
       LINKAGE SECTION.
       01  DFHCOMMAREA              PIC X(26).
       PROCEDURE DIVISION.
       MAIN-LOGIC.
           MOVE SPACES TO MESSAGE-TEXT
           INITIALIZE SESSION-DATA
           MOVE 'D1' TO S-TAG
           MOVE SPACE TO ACCOUNT-FOUND EVENT-FOUND REQUEST-ACCOUNT
           IF EIBCALEN = LENGTH OF SESSION-DATA
               MOVE DFHCOMMAREA TO SESSION-DATA
               IF S-TAG = 'D1'
                   PERFORM PROCESS-INPUT
               ELSE
                   INITIALIZE SESSION-DATA
                   MOVE 'D1' TO S-TAG
                   MOVE 'SESSION RESET. REENTER YOUR REQUEST.'
                     TO MESSAGE-TEXT
               END-IF
           END-IF
           MOVE LOW-VALUES TO DEBTO
           MOVE REQUEST-ACCOUNT TO ACCO
           IF REQUEST-ACCOUNT = '00000000'
               MOVE SPACES TO ACCO
           END-IF
           IF ACCOUNT-FOUND = 'Y'
               PERFORM FORMAT-ACCOUNT
           END-IF
           IF EVENT-FOUND = 'Y'
               PERFORM FORMAT-EVENT
           END-IF
           MOVE MESSAGE-TEXT TO MSGO
           EXEC CICS SEND MAP('DEBT') MAPSET('DEBTSET')
                FROM(DEBTO) ERASE FREEKB RESP(CICS-RESULT)
           END-EXEC
           IF CICS-RESULT NOT = DFHRESP(NORMAL)
               EXEC CICS RETURN END-EXEC
           END-IF
           EXEC CICS RETURN TRANSID('DBRW') COMMAREA(SESSION-DATA)
                LENGTH(26)
           END-EXEC.

       PROCESS-INPUT.
           IF EIBAID = DFHPF3
               EXEC CICS RETURN END-EXEC
           END-IF
           IF EIBAID = DFHCLEAR
               INITIALIZE SESSION-DATA
               MOVE 'D1' TO S-TAG
               MOVE 'SCREEN CLEARED. ENTER A NEW REQUEST.'
                 TO MESSAGE-TEXT
           ELSE
               MOVE LOW-VALUES TO DEBTI
               EXEC CICS RECEIVE MAP('DEBT') MAPSET('DEBTSET')
                    INTO(DEBTI) RESP(CICS-RESULT)
               END-EXEC
               EVALUATE CICS-RESULT
                 WHEN DFHRESP(NORMAL)
                   PERFORM DISPATCH-REQUEST
                 WHEN DFHRESP(MAPFAIL)
                   IF EIBAID = DFHENTER OR EIBAID = DFHPF8
                       MOVE ZERO TO ACCL
                       PERFORM DISPATCH-REQUEST
                   ELSE
                       MOVE 'NO SCREEN DATA. SELECT AN ACCOUNT.'
                         TO MESSAGE-TEXT
                   END-IF
                 WHEN OTHER
                   MOVE 'TERMINAL INPUT FAILED. REENTER REQUEST.'
                     TO MESSAGE-TEXT
               END-EVALUATE
           END-IF.

       DISPATCH-REQUEST.
           IF ACCL > ZERO
               MOVE ACCI TO REQUEST-ACCOUNT
               INSPECT REQUEST-ACCOUNT
                   REPLACING ALL LOW-VALUES BY SPACE
           END-IF
           EVALUATE EIBAID
             WHEN DFHENTER
               EVALUATE TRUE
                 WHEN REQUEST-ACCOUNT = SPACES
                   MOVE '00000000' TO REQUEST-ACCOUNT
                   MOVE 'N' TO REQUEST-MODE
                   PERFORM START-ACCOUNT
                 WHEN REQUEST-ACCOUNT IS NUMERIC
                      AND REQUEST-ACCOUNT NOT = '00000000'
                   MOVE 'S' TO REQUEST-MODE
                   PERFORM START-ACCOUNT
                 WHEN OTHER
                   MOVE 'ENTER A NONZERO EIGHT-DIGIT ACCOUNT ID.'
                     TO MESSAGE-TEXT
               END-EVALUATE
             WHEN DFHPF8
               MOVE 'N' TO REQUEST-MODE
               MOVE S-ACCOUNT TO REQUEST-ACCOUNT
               IF REQUEST-ACCOUNT = SPACES
                   MOVE '00000000' TO REQUEST-ACCOUNT
               END-IF
               PERFORM START-ACCOUNT
             WHEN DFHPF5
               IF S-ACCOUNT = SPACES OR
                  REQUEST-ACCOUNT NOT = S-ACCOUNT
                   MOVE 'SELECT AN ACCOUNT BEFORE BROWSING HISTORY.'
                     TO MESSAGE-TEXT
               ELSE
                   MOVE 'S' TO REQUEST-MODE
                   PERFORM FIND-ACCOUNT
                   IF ACCOUNT-FOUND = 'Y'
                       PERFORM READ-HISTORY
                   END-IF
               END-IF
             WHEN OTHER
               MOVE 'USE ENTER, PF8, PF5 OR PF3.' TO MESSAGE-TEXT
           END-EVALUATE.

       START-ACCOUNT.
           PERFORM FIND-ACCOUNT
           IF ACCOUNT-FOUND = 'Y'
               MOVE H-ACCOUNT TO S-ACCOUNT
               MOVE ALL '0' TO S-EVENT
               PERFORM READ-HISTORY
           END-IF.

       FIND-ACCOUNT.
      * No cursor or database position survives a terminal wait.
           EXEC SQL OPEN ELIGIBLE END-EXEC
           IF SQLCODE NOT = ZERO
               PERFORM REPORT-SQL
           ELSE
               EXEC SQL FETCH ELIGIBLE
                    INTO :H-ACCOUNT, :H-CID, :H-NAME, :H-STREET,
                         :H-CITY, :H-STATE, :H-ZIP, :H-PHONE,
                         :H-BALANCE, :H-MINIMUM, :H-PAID, :H-DUE,
                         :H-AS-OF, :H-DAYS-LATE
               END-EXEC
               MOVE SQLCODE TO FETCH-CODE
               EXEC SQL CLOSE ELIGIBLE END-EXEC
               EVALUATE TRUE
                 WHEN FETCH-CODE NOT = ZERO AND FETCH-CODE NOT = 100
                   MOVE FETCH-CODE TO SQLCODE
                   PERFORM REPORT-SQL
                 WHEN SQLCODE NOT = ZERO
                   PERFORM REPORT-SQL
                 WHEN FETCH-CODE = 100
                   IF REQUEST-MODE = 'S'
                       MOVE 'ACCOUNT NOT FOUND OR NOT DELINQUENT.'
                         TO MESSAGE-TEXT
                   ELSE
                       MOVE 'NO MORE ELIGIBLE ACCOUNTS.'
                         TO MESSAGE-TEXT
                   END-IF
                 WHEN OTHER
                   MOVE 'Y' TO ACCOUNT-FOUND
               END-EVALUATE
           END-IF.

       READ-HISTORY.
           MOVE H-AS-OF(1:4) TO AS-OF-KEY(1:4)
           MOVE H-AS-OF(6:2) TO AS-OF-KEY(5:2)
           MOVE H-AS-OF(9:2) TO AS-OF-KEY(7:2)
           EXEC DLI SCHD PSB(COLLPSB) NODHABEND END-EXEC
           IF DIBSTAT = SPACES
               PERFORM GET-HISTORY
               EXEC DLI TERM END-EXEC
           ELSE
               PERFORM REPORT-IMS
           END-IF.

       GET-HISTORY.
           EXEC DLI GU USING PCB(1)
                SEGMENT(COLLACCT) INTO(ACCOUNT-ROOT)
                WHERE(ACCTKEY=H-ACCOUNT) FIELDLENGTH(8)
           END-EXEC
           EVALUATE DIBSTAT
             WHEN SPACES
               PERFORM GET-NEXT-EVENT
             WHEN 'GE'
               MOVE 'NO COLLECTION HISTORY ROOT FOR ACCOUNT.'
                 TO MESSAGE-TEXT
             WHEN OTHER
               PERFORM REPORT-IMS
           END-EVALUATE.

       GET-NEXT-EVENT.
      * Restart at the parent and use the last displayed child key.
           EXEC DLI GNP USING PCB(1)
                SEGMENT(COLLEVNT) INTO(COLLECTION-EVENT)
                WHERE(EVNTKEY > S-EVENT) FIELDLENGTH(16)
           END-EXEC
           EVALUATE DIBSTAT
             WHEN SPACES
               EVALUATE TRUE
                 WHEN EVENT-DATE IS NOT NUMERIC
                 WHEN EVENT-SEQUENCE IS NOT NUMERIC
                 WHEN EVENT-SEQUENCE = '00000000'
                   MOVE 'INVALID COLLECTION EVENT KEY.'
                     TO MESSAGE-TEXT
                 WHEN EVENT-DATE > AS-OF-KEY
                   PERFORM NO-MORE-EVENTS
                 WHEN OTHER
                   MOVE EVENT-KEY TO S-EVENT
                   MOVE 'Y' TO EVENT-FOUND
                   MOVE 'PF5 SHOWS THE NEXT COLLECTION EVENT.'
                     TO MESSAGE-TEXT
               END-EVALUATE
             WHEN 'GE'
               PERFORM NO-MORE-EVENTS
             WHEN OTHER
               PERFORM REPORT-IMS
           END-EVALUATE.

       NO-MORE-EVENTS.
           IF S-EVENT = ALL '0'
               MOVE 'NO COLLECTION EVENTS AS OF BUSINESS DATE.'
                 TO MESSAGE-TEXT
           ELSE
               MOVE 'NO MORE COLLECTION EVENTS AS OF BUSINESS DATE.'
                 TO MESSAGE-TEXT
           END-IF.

       FORMAT-ACCOUNT.
           MOVE H-ACCOUNT TO ACCO
           MOVE H-CID TO CUSO
           MOVE H-NAME TO CNMO
           MOVE H-STREET TO CADO
           MOVE H-CITY TO CCTO
           MOVE H-STATE TO CSTO
           MOVE H-ZIP TO CZPO
           MOVE H-PHONE TO CPHO
           MOVE H-BALANCE TO EDITED-MONEY
           MOVE EDITED-MONEY TO BALO
           MOVE H-MINIMUM TO EDITED-MONEY
           MOVE EDITED-MONEY TO MINO
           MOVE H-PAID TO EDITED-MONEY
           MOVE EDITED-MONEY TO PMTO
           MOVE H-DUE TO DUEO
           MOVE H-AS-OF TO ASDO
           EVALUATE TRUE
             WHEN H-DAYS-LATE < 30 MOVE '01-29 DAYS LATE'
                                      TO DELINQUENCY-BAND
             WHEN H-DAYS-LATE < 60 MOVE '30-59 DAYS LATE'
                                      TO DELINQUENCY-BAND
             WHEN H-DAYS-LATE < 90 MOVE '60-89 DAYS LATE'
                                      TO DELINQUENCY-BAND
             WHEN OTHER            MOVE '90+ DAYS LATE'
                                      TO DELINQUENCY-BAND
           END-EVALUATE
           MOVE DELINQUENCY-BAND TO DLQO.

       FORMAT-EVENT.
           MOVE '0000-00-00' TO HISTORY-DATE
           MOVE EVENT-DATE(1:4) TO HISTORY-DATE(1:4)
           MOVE EVENT-DATE(5:2) TO HISTORY-DATE(6:2)
           MOVE EVENT-DATE(7:2) TO HISTORY-DATE(9:2)
           MOVE HISTORY-DATE TO HDTO
           MOVE EVENT-ACTION TO HACO
           MOVE EVENT-OUTCOME TO HOUO
           MOVE EVENT-NOTE TO HNTO.

       REPORT-SQL.
           MOVE SQLCODE TO SQL-DISPLAY
           STRING 'DB2 BROWSE FAILED. SQLCODE ' SQL-DISPLAY
                  DELIMITED BY SIZE INTO MESSAGE-TEXT
           END-STRING.

       REPORT-IMS.
           STRING 'COLLECTION HISTORY UNAVAILABLE. IMS STATUS '
                  DIBSTAT DELIMITED BY SIZE INTO MESSAGE-TEXT
           END-STRING.
