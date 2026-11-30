       01  ACCOUNT-ROOT.
           05 ROOT-ACCOUNT          PIC X(8).
       01  COLLECTION-EVENT.
           05 EVENT-KEY.
              10 EVENT-DATE         PIC X(8).
              10 EVENT-SEQUENCE     PIC X(8).
           05 EVENT-ACTION           PIC X(8).
           05 EVENT-OUTCOME          PIC X(24).
           05 EVENT-NOTE             PIC X(56).
