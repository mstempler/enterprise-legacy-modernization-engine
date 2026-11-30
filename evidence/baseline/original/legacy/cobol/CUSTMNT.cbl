       IDENTIFICATION DIVISION.
       PROGRAM-ID. CUSTMNT.
       ENVIRONMENT DIVISION.
       CONFIGURATION SECTION.
       SPECIAL-NAMES.
           CLASS UPPER-LETTER IS 'A' THRU 'I'
                                 'J' THRU 'R'
                                 'S' THRU 'Z'.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
           COPY DFHAID.
           COPY CUSTSET.
           EXEC SQL INCLUDE SQLCA END-EXEC.
       01  SESSION-DATA.
           05 S-TAG                 PIC X(2).
           05 S-CID                 PIC X(8).
           05 S-VERSION             PIC S9(9) COMP.
           05 S-DELETE              PIC X.
       01  HOST-DATA.
           EXEC SQL INCLUDE CUSTHOST END-EXEC.
       01  MESSAGE-TEXT             PIC X(76).
       01  CICS-RESULT              PIC S9(8) COMP.
       01  SQL-DISPLAY              PIC -9(9).
       01  ACTION-KEY               PIC X.
       LINKAGE SECTION.
       01  DFHCOMMAREA              PIC X(15).
       PROCEDURE DIVISION.
       MAIN-LOGIC.
           MOVE SPACES TO MESSAGE-TEXT
           INITIALIZE SESSION-DATA
           MOVE 'C1' TO S-TAG
           INITIALIZE HOST-DATA
           IF EIBCALEN = LENGTH OF SESSION-DATA
               MOVE DFHCOMMAREA TO SESSION-DATA
               IF S-TAG = 'C1'
                   PERFORM PROCESS-INPUT
               ELSE
                   INITIALIZE SESSION-DATA
                   MOVE 'C1' TO S-TAG
                   MOVE 'SESSION RESET. REENTER YOUR REQUEST.'
                     TO MESSAGE-TEXT
               END-IF
           END-IF
           MOVE LOW-VALUES TO CUSTO
           MOVE H-CID TO CIDO
           MOVE H-NAME TO NAMO
           MOVE H-STREET TO ADRO
           MOVE H-CITY TO CTYO
           MOVE H-STATE TO STTO
           MOVE H-ZIP TO ZIPO
           MOVE H-PHONE TO PHNO
           MOVE MESSAGE-TEXT TO MSGO
           EXEC CICS SEND MAP('CUST') MAPSET('CUSTSET')
                FROM(CUSTO) ERASE FREEKB RESP(CICS-RESULT)
           END-EXEC
           IF CICS-RESULT NOT = DFHRESP(NORMAL)
               EXEC CICS RETURN END-EXEC
           END-IF
           EXEC CICS RETURN TRANSID('CMNT') COMMAREA(SESSION-DATA)
                LENGTH(15)
           END-EXEC.

       PROCESS-INPUT.
           IF EIBAID = DFHPF3
               EXEC CICS RETURN END-EXEC
           END-IF
           IF EIBAID = DFHCLEAR
               INITIALIZE SESSION-DATA
               MOVE 'C1' TO S-TAG
               MOVE 'SCREEN CLEARED. ENTER A NEW REQUEST.'
                 TO MESSAGE-TEXT
           ELSE
               MOVE LOW-VALUES TO CUSTI
               EXEC CICS RECEIVE MAP('CUST') MAPSET('CUSTSET')
                    INTO(CUSTI) RESP(CICS-RESULT)
               END-EXEC
               EVALUATE CICS-RESULT
                 WHEN DFHRESP(NORMAL)
                   PERFORM DISPATCH-REQUEST
                 WHEN DFHRESP(MAPFAIL)
                   MOVE SPACE TO S-DELETE
                   MOVE 'NO SCREEN DATA RECEIVED. REENTER REQUEST.'
                     TO MESSAGE-TEXT
                 WHEN OTHER
                   MOVE SPACE TO S-DELETE
                   MOVE 'TERMINAL INPUT FAILED. REENTER REQUEST.'
                     TO MESSAGE-TEXT
               END-EVALUATE
           END-IF.

       DISPATCH-REQUEST.
           IF EIBAID NOT = DFHPF6
               MOVE SPACE TO S-DELETE
           END-IF
           IF CIDL > ZERO
               MOVE CIDI TO H-CID
               INSPECT H-CID REPLACING ALL LOW-VALUES BY SPACE
           END-IF
           IF NAML > ZERO
               MOVE NAMI TO H-NAME
               INSPECT H-NAME REPLACING ALL LOW-VALUES BY SPACE
           END-IF
           IF ADRL > ZERO
               MOVE ADRI TO H-STREET
               INSPECT H-STREET REPLACING ALL LOW-VALUES BY SPACE
           END-IF
           IF CTYL > ZERO
               MOVE CTYI TO H-CITY
               INSPECT H-CITY REPLACING ALL LOW-VALUES BY SPACE
           END-IF
           IF STTL > ZERO
               MOVE STTI TO H-STATE
               INSPECT H-STATE REPLACING ALL LOW-VALUES BY SPACE
           END-IF
           IF ZIPL > ZERO
               MOVE ZIPI TO H-ZIP
               INSPECT H-ZIP REPLACING ALL LOW-VALUES BY SPACE
           END-IF
           IF PHNL > ZERO
               MOVE PHNI TO H-PHONE
               INSPECT H-PHONE REPLACING ALL LOW-VALUES BY SPACE
           END-IF
           MOVE SPACE TO ACTION-KEY
           EVALUATE EIBAID
             WHEN DFHENTER MOVE 'R' TO ACTION-KEY
             WHEN DFHPF4   MOVE 'C' TO ACTION-KEY
             WHEN DFHPF5   MOVE 'U' TO ACTION-KEY
             WHEN DFHPF6   MOVE 'D' TO ACTION-KEY
           END-EVALUATE
           EVALUATE TRUE
             WHEN ACTION-KEY = SPACE
               MOVE 'USE ENTER, PF4, PF5, PF6 OR PF3.'
                 TO MESSAGE-TEXT
             WHEN H-CID IS NOT NUMERIC
             WHEN H-CID = '00000000'
               MOVE SPACE TO S-DELETE
               MOVE 'ENTER A NONZERO EIGHT-DIGIT CUSTOMER ID.'
                 TO MESSAGE-TEXT
             WHEN OTHER
               IF H-CID NOT = S-CID OR ACTION-KEY = 'R'
                   PERFORM FORGET-VERSION
               END-IF
               EVALUATE ACTION-KEY
                 WHEN 'R' PERFORM READ-CUSTOMER
                 WHEN 'C' PERFORM VALIDATE-CONTACT
                          IF MESSAGE-TEXT = SPACES
                              PERFORM CREATE-CUSTOMER
                          END-IF
                 WHEN 'U' PERFORM REQUIRE-VERSION
                          IF MESSAGE-TEXT = SPACES
                              PERFORM VALIDATE-CONTACT
                          END-IF
                          IF MESSAGE-TEXT = SPACES
                              PERFORM UPDATE-CUSTOMER
                          END-IF
                 WHEN 'D' PERFORM REQUEST-DELETE
               END-EVALUATE
           END-EVALUATE.

       FORGET-VERSION.
           MOVE SPACES TO S-CID S-DELETE
           MOVE ZERO TO S-VERSION.

       REQUIRE-VERSION.
           IF S-VERSION = ZERO OR S-CID NOT = H-CID
               MOVE 'READ THIS CUSTOMER BEFORE CHANGING IT.'
                 TO MESSAGE-TEXT
           ELSE
               MOVE S-VERSION TO H-VERSION
           END-IF.

       VALIDATE-CONTACT.
           EVALUATE TRUE
             WHEN H-NAME = SPACES
             WHEN H-STREET = SPACES
             WHEN H-CITY = SPACES
               MOVE 'NAME, STREET AND CITY ARE REQUIRED.'
                 TO MESSAGE-TEXT
             WHEN H-STATE IS NOT UPPER-LETTER
               MOVE 'STATE MUST BE TWO UPPERCASE LETTERS.'
                 TO MESSAGE-TEXT
             WHEN H-ZIP IS NOT NUMERIC
             WHEN H-ZIP = '00000'
               MOVE 'ZIP MUST BE FIVE DIGITS AND NONZERO.'
                 TO MESSAGE-TEXT
             WHEN H-PHONE IS NOT NUMERIC
               MOVE 'PHONE MUST BE TEN DIGITS.'
                 TO MESSAGE-TEXT
             WHEN H-PHONE(1:1) < '2' OR H-PHONE(4:1) < '2'
               MOVE 'PHONE AREA AND EXCHANGE MUST START WITH 2-9.'
                 TO MESSAGE-TEXT
           END-EVALUATE.

       READ-CUSTOMER.
           EXEC SQL
                SELECT FULL_NAME, STREET, CITY, STATE_CD, ZIP_CODE,
                       PHONE, ROW_VERSION
                  INTO :H-NAME, :H-STREET, :H-CITY, :H-STATE,
                       :H-ZIP, :H-PHONE, :H-VERSION
                  FROM PORT.CUSTOMER
                 WHERE CUSTOMER_ID = :H-CID AND ACTIVE_CD = 'Y'
           END-EXEC
           EVALUATE SQLCODE
             WHEN ZERO
               PERFORM REMEMBER-VERSION
               MOVE 'CUSTOMER FOUND.' TO MESSAGE-TEXT
             WHEN 100
               MOVE 'ACTIVE CUSTOMER NOT FOUND.' TO MESSAGE-TEXT
               PERFORM CLEAR-CONTACT
             WHEN OTHER
               PERFORM CLEAR-CONTACT
               PERFORM REPORT-SQL
           END-EVALUATE.

       CLEAR-CONTACT.
           MOVE SPACES TO H-NAME H-STREET H-CITY H-STATE
                          H-ZIP H-PHONE.

       CREATE-CUSTOMER.
           EXEC SQL
                INSERT INTO PORT.CUSTOMER
                    (CUSTOMER_ID, FULL_NAME, STREET, CITY, STATE_CD,
                     ZIP_CODE, PHONE, ACTIVE_CD, ROW_VERSION)
                VALUES (:H-CID, :H-NAME, :H-STREET, :H-CITY, :H-STATE,
                        :H-ZIP, :H-PHONE, 'Y', 1)
           END-EXEC
           EVALUATE SQLCODE
             WHEN ZERO
               MOVE 1 TO H-VERSION
               PERFORM COMMIT-CHANGE
               IF MESSAGE-TEXT = SPACES
                   PERFORM REMEMBER-VERSION
                   MOVE 'CUSTOMER CREATED.' TO MESSAGE-TEXT
               END-IF
             WHEN -803
               PERFORM ROLLBACK-CHANGE
               MOVE 'CUSTOMER ID ALREADY EXISTS OR WAS RETIRED.'
                 TO MESSAGE-TEXT
             WHEN OTHER
               PERFORM FAIL-WRITE
           END-EVALUATE.

       UPDATE-CUSTOMER.
           IF H-VERSION = 999999999
               MOVE 'VERSION LIMIT REACHED. CONTACT SUPPORT.'
                 TO MESSAGE-TEXT
           ELSE
               EXEC SQL
                    UPDATE PORT.CUSTOMER
                       SET FULL_NAME = :H-NAME, STREET = :H-STREET,
                           CITY = :H-CITY, STATE_CD = :H-STATE,
                           ZIP_CODE = :H-ZIP, PHONE = :H-PHONE,
                           ROW_VERSION = ROW_VERSION + 1
                     WHERE CUSTOMER_ID = :H-CID AND ACTIVE_CD = 'Y'
                       AND ROW_VERSION = :H-VERSION
               END-EXEC
               PERFORM CHECK-CHANGE
               IF MESSAGE-TEXT = SPACES
                   ADD 1 TO H-VERSION
                   PERFORM REMEMBER-VERSION
                   MOVE 'CUSTOMER UPDATED.' TO MESSAGE-TEXT
               END-IF
           END-IF.

       REQUEST-DELETE.
           PERFORM REQUIRE-VERSION
           IF MESSAGE-TEXT = SPACES
               EVALUATE TRUE
                 WHEN H-VERSION = 999999999
                   MOVE 'VERSION LIMIT REACHED. CONTACT SUPPORT.'
                     TO MESSAGE-TEXT
                 WHEN S-DELETE NOT = 'Y'
                   MOVE 'Y' TO S-DELETE
                   MOVE 'PRESS PF6 AGAIN TO RETIRE THIS CUSTOMER.'
                     TO MESSAGE-TEXT
                 WHEN OTHER
                   PERFORM DELETE-CUSTOMER
               END-EVALUATE
           END-IF.

       DELETE-CUSTOMER.
      * Keep the identifier and reject retirement if any card exists.
           MOVE SPACE TO S-DELETE
           EXEC SQL
                UPDATE PORT.CUSTOMER
                   SET ACTIVE_CD = 'N', ROW_VERSION = ROW_VERSION + 1
                 WHERE CUSTOMER_ID = :H-CID AND ACTIVE_CD = 'Y'
                   AND ROW_VERSION = :H-VERSION
                   AND NOT EXISTS
                       (SELECT 1 FROM PORT.CARD_ACCOUNT A
                         WHERE A.CUSTOMER_ID = :H-CID)
           END-EXEC
           IF SQLCODE = 100 OR (SQLCODE = ZERO AND SQLERRD(3) = 0)
               PERFORM ROLLBACK-CHANGE
               PERFORM FORGET-VERSION
               MOVE 'DELETE BLOCKED: ACCOUNT EXISTS OR REREAD NEEDED.'
                 TO MESSAGE-TEXT
           ELSE
               PERFORM CHECK-CHANGE
               IF MESSAGE-TEXT = SPACES
                   PERFORM FORGET-VERSION
                   PERFORM CLEAR-CONTACT
                   MOVE 'CUSTOMER RETIRED. ID CANNOT BE REUSED.'
                     TO MESSAGE-TEXT
               END-IF
           END-IF.

       CHECK-CHANGE.
      * The singleton key and version must identify exactly one row.
           EVALUATE TRUE
             WHEN SQLCODE = 100
             WHEN SQLCODE = ZERO AND SQLERRD(3) = ZERO
               PERFORM ROLLBACK-CHANGE
               PERFORM FORGET-VERSION
               MOVE 'RECORD CHANGED OR WAS RETIRED. READ IT AGAIN.'
                 TO MESSAGE-TEXT
             WHEN SQLCODE = ZERO AND SQLERRD(3) = 1
               PERFORM COMMIT-CHANGE
             WHEN SQLCODE = ZERO
               PERFORM ROLLBACK-CHANGE
               PERFORM FORGET-VERSION
               MOVE 'UNEXPECTED UPDATE COUNT. CHANGE ROLLED BACK.'
                 TO MESSAGE-TEXT
             WHEN OTHER
               PERFORM FAIL-WRITE
           END-EVALUATE.

       REMEMBER-VERSION.
           MOVE H-CID TO S-CID
           MOVE H-VERSION TO S-VERSION.

       COMMIT-CHANGE.
           EXEC CICS SYNCPOINT RESP(CICS-RESULT) END-EXEC
           IF CICS-RESULT NOT = DFHRESP(NORMAL)
               PERFORM ROLLBACK-CHANGE
               PERFORM FORGET-VERSION
               MOVE 'COMMIT FAILED. READ CUSTOMER TO CHECK OUTCOME.'
                 TO MESSAGE-TEXT
           END-IF.

       ROLLBACK-CHANGE.
           EXEC CICS SYNCPOINT ROLLBACK RESP(CICS-RESULT) END-EXEC
           IF CICS-RESULT NOT = DFHRESP(NORMAL)
               EXEC CICS ABEND ABCODE('CMRB') END-EXEC
           END-IF.

       FAIL-WRITE.
           PERFORM REPORT-SQL
           PERFORM ROLLBACK-CHANGE
           PERFORM FORGET-VERSION.

       REPORT-SQL.
           MOVE SQLCODE TO SQL-DISPLAY
           STRING 'DB2 REQUEST FAILED. SQLCODE ' SQL-DISPLAY
                  DELIMITED BY SIZE INTO MESSAGE-TEXT
           END-STRING.
