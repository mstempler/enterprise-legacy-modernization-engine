
CREATE SCHEMA IF NOT EXISTS modern;

CREATE TABLE IF NOT EXISTS modern.customer (
    customer_id VARCHAR(8) PRIMARY KEY,
    full_name VARCHAR(30) NOT NULL,
    street VARCHAR(32) NOT NULL,
    city VARCHAR(20) NOT NULL,
    state_cd VARCHAR(2) NOT NULL,
    zip_code VARCHAR(5) NOT NULL,
    phone VARCHAR(10) NOT NULL,
    active_cd CHAR(1) NOT NULL CHECK (active_cd IN ('Y','N')),
    row_version INTEGER NOT NULL
        CHECK (row_version BETWEEN 1 AND 999999999)
);

CREATE TABLE IF NOT EXISTS modern.card_account (
    account_id VARCHAR(8) PRIMARY KEY,
    customer_id VARCHAR(8) NOT NULL
        REFERENCES modern.customer(customer_id),
    account_state CHAR(1) NOT NULL,
    current_balance NUMERIC(13,2) NOT NULL,
    minimum_due NUMERIC(13,2) NOT NULL,
    paid_to_date NUMERIC(13,2) NOT NULL,
    due_date DATE NOT NULL
);

CREATE INDEX IF NOT EXISTS card_customer_idx
    ON modern.card_account(customer_id, account_id);

CREATE TABLE IF NOT EXISTS modern.collection_root (
    account_id VARCHAR(8) PRIMARY KEY
        REFERENCES modern.card_account(account_id)
);

CREATE TABLE IF NOT EXISTS modern.collection_event (
    account_id VARCHAR(8) NOT NULL
        REFERENCES modern.collection_root(account_id),
    event_date DATE NOT NULL,
    event_sequence VARCHAR(8) NOT NULL,
    event_action VARCHAR(8) NOT NULL,
    event_outcome VARCHAR(24) NOT NULL,
    event_note VARCHAR(56) NOT NULL,
    PRIMARY KEY(account_id,event_date,event_sequence)
);
