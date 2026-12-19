-- Bluestock Mutual Fund Analytics - SQLite star schema
-- Dates are stored as ISO text (YYYY-MM-DD) because SQLite has no DATE type.
-- Units are part of column names: *_crore, *_lakh_crore, *_lakh, *_inr, *_pct.
--
-- Rebuild by hand:  sqlite3 data/db/bluestock_mf.db < sql/schema.sql
-- (scripts/etl_pipeline.py runs this file automatically.)

PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS fact_category_inflows;
DROP TABLE IF EXISTS fact_folio_count;
DROP TABLE IF EXISTS fact_sip_industry;
DROP TABLE IF EXISTS fact_aum;
DROP TABLE IF EXISTS fact_benchmark;
DROP TABLE IF EXISTS fact_portfolio;
DROP TABLE IF EXISTS fact_performance;
DROP TABLE IF EXISTS fact_transactions;
DROP TABLE IF EXISTS fact_nav;
DROP TABLE IF EXISTS dim_date;
DROP TABLE IF EXISTS dim_fund;

-- ---------------------------------------------------------------- dimensions

CREATE TABLE dim_fund (
    amfi_code             TEXT PRIMARY KEY,
    fund_house            TEXT NOT NULL,
    scheme_name           TEXT NOT NULL,
    category              TEXT NOT NULL CHECK (category IN ('Equity', 'Debt', 'Hybrid')),
    sub_category          TEXT NOT NULL,
    plan                  TEXT NOT NULL CHECK (plan IN ('Regular', 'Direct')),
    launch_date           TEXT,
    benchmark             TEXT,
    expense_ratio_pct     REAL CHECK (expense_ratio_pct BETWEEN 0.1 AND 2.5),
    exit_load_pct         REAL CHECK (exit_load_pct >= 0),
    min_sip_amount_inr    INTEGER,
    min_lumpsum_amount_inr INTEGER,
    fund_manager          TEXT,
    risk_category         TEXT NOT NULL,
    sebi_category_code    TEXT
);

CREATE TABLE dim_date (
    date_id      INTEGER PRIMARY KEY,          -- YYYYMMDD
    full_date    TEXT NOT NULL UNIQUE,         -- YYYY-MM-DD
    year         INTEGER NOT NULL,
    quarter      INTEGER NOT NULL,
    month        INTEGER NOT NULL,
    month_name   TEXT NOT NULL,
    day_of_month INTEGER NOT NULL,
    day_of_week  INTEGER NOT NULL,             -- 0 = Monday
    is_weekday   INTEGER NOT NULL CHECK (is_weekday IN (0, 1))
);

-- --------------------------------------------------------------------- facts

-- One row per fund per CALENDAR day. Weekends/holidays are forward-filled and
-- marked is_filled = 1. daily_return_pct exists only on real trading days
-- (is_filled = 0) so that 252-day annualisation stays correct.
CREATE TABLE fact_nav (
    amfi_code        TEXT    NOT NULL REFERENCES dim_fund (amfi_code),
    date_id          INTEGER NOT NULL REFERENCES dim_date (date_id),
    nav_date         TEXT    NOT NULL,
    nav              REAL    NOT NULL CHECK (nav > 0),
    daily_return_pct REAL,
    is_filled        INTEGER NOT NULL DEFAULT 0 CHECK (is_filled IN (0, 1)),
    PRIMARY KEY (amfi_code, date_id)
);
CREATE INDEX idx_nav_date ON fact_nav (nav_date);

CREATE TABLE fact_transactions (
    tx_id               INTEGER PRIMARY KEY AUTOINCREMENT,
    investor_id         TEXT    NOT NULL,
    amfi_code           TEXT    NOT NULL REFERENCES dim_fund (amfi_code),
    date_id             INTEGER NOT NULL REFERENCES dim_date (date_id),
    transaction_date    TEXT    NOT NULL,
    transaction_type    TEXT    NOT NULL CHECK (transaction_type IN ('SIP', 'Lumpsum', 'Redemption')),
    amount_inr          INTEGER NOT NULL CHECK (amount_inr > 0),
    state               TEXT,
    city                TEXT,
    city_tier           TEXT CHECK (city_tier IN ('T30', 'B30')),
    age_group           TEXT,
    gender              TEXT,
    annual_income_lakh  REAL,
    payment_mode        TEXT,
    kyc_status          TEXT CHECK (kyc_status IN ('Verified', 'Pending'))
);
CREATE INDEX idx_tx_amfi     ON fact_transactions (amfi_code);
CREATE INDEX idx_tx_date     ON fact_transactions (date_id);
CREATE INDEX idx_tx_investor ON fact_transactions (investor_id);
CREATE INDEX idx_tx_state    ON fact_transactions (state);

-- Scheme-level snapshot supplied by the company (no date in the source file).
-- scheme_aum_crore is per scheme in Rs crore - NOT the fund-house AUM in fact_aum.
CREATE TABLE fact_performance (
    amfi_code           TEXT PRIMARY KEY REFERENCES dim_fund (amfi_code),
    return_1yr_pct      REAL,
    return_3yr_pct      REAL,
    return_5yr_pct      REAL,
    benchmark_3yr_pct   REAL,
    alpha               REAL,
    beta                REAL,
    sharpe_ratio        REAL,
    sortino_ratio       REAL,
    std_dev_ann_pct     REAL,
    max_drawdown_pct    REAL,
    scheme_aum_crore    REAL,
    expense_ratio_pct   REAL,
    morningstar_rating  INTEGER,
    risk_grade          TEXT,
    anomaly_flag        TEXT                   -- e.g. 'sharpe_gt_3'; NULL when clean
);

CREATE TABLE fact_portfolio (
    amfi_code          TEXT NOT NULL REFERENCES dim_fund (amfi_code),
    stock_symbol       TEXT NOT NULL,
    stock_name         TEXT,
    sector             TEXT,
    weight_pct         REAL CHECK (weight_pct > 0 AND weight_pct <= 100),
    market_value_crore REAL,
    current_price_inr  REAL,
    portfolio_date     TEXT,
    PRIMARY KEY (amfi_code, stock_symbol)
);

-- Daily index closes (trading days only, as supplied).
CREATE TABLE fact_benchmark (
    index_name  TEXT NOT NULL,
    date_id     INTEGER NOT NULL REFERENCES dim_date (date_id),
    index_date  TEXT NOT NULL,
    close_value REAL NOT NULL CHECK (close_value > 0),
    PRIMARY KEY (index_name, date_id)
);

-- Fund-house AUM. aum_lakh_crore = Rs lakh crore; aum_crore = Rs crore (x 100,000).
CREATE TABLE fact_aum (
    fund_house      TEXT NOT NULL,
    aum_date        TEXT NOT NULL,
    aum_lakh_crore  REAL NOT NULL,
    aum_crore       REAL NOT NULL,
    num_schemes     INTEGER,
    PRIMARY KEY (fund_house, aum_date)
);

CREATE TABLE fact_sip_industry (
    month                      TEXT PRIMARY KEY,   -- YYYY-MM
    sip_inflow_crore           REAL,
    active_sip_accounts_crore  REAL,
    new_sip_accounts_lakh      REAL,
    sip_aum_lakh_crore         REAL,
    yoy_growth_pct             REAL                -- NULL for the first 12 months
);

CREATE TABLE fact_category_inflows (
    month             TEXT NOT NULL,
    category          TEXT NOT NULL,
    net_inflow_crore  REAL,
    PRIMARY KEY (month, category)
);

CREATE TABLE fact_folio_count (
    month                TEXT PRIMARY KEY,
    total_folios_crore   REAL,
    equity_folios_crore  REAL,
    debt_folios_crore    REAL,
    hybrid_folios_crore  REAL,
    others_folios_crore  REAL
);
