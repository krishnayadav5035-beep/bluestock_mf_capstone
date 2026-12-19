# Data Dictionary - Bluestock MF Analytics

Database: `data/db/bluestock_mf.db` (SQLite, built by `scripts/etl_pipeline.py` from `sql/schema.sql`).
Clean CSV copies of every table are in `data/processed/clean_<table>.csv`.
Dates are ISO text (`YYYY-MM-DD`). Units are part of the column name: `_pct`, `_inr`, `_crore` (Rs 10 million), `_lakh_crore` (Rs 1 trillion), `_lakh`.

**Source files:** `01`-`10` CSVs supplied by Bluestock (`data/raw/`). Per the project brief, AMFI codes, fund names, fund houses, benchmarks, expense ratios and AUM are based on public AMFI data; NAV is anchored to real mfapi.in values and simulated forward; investor transactions are synthetic.

## dim_fund  (source: 01_fund_master.csv, 40 rows)
| Column | Type | Description |
|---|---|---|
| amfi_code | TEXT PK | AMFI scheme code (e.g. 125497 = HDFC Top 100 Direct) |
| fund_house | TEXT | AMC name |
| scheme_name | TEXT | Full scheme name |
| category | TEXT | Equity / Debt / Hybrid |
| sub_category | TEXT | Large Cap, Mid Cap, Small Cap, Liquid, ... `Index` and `Index/ETF` were merged into `Index/ETF` |
| plan | TEXT | Regular or Direct |
| launch_date | TEXT | Fund launch date |
| benchmark | TEXT | Official benchmark index |
| expense_ratio_pct | REAL | Annual expense ratio, % (valid range 0.1 - 2.5) |
| exit_load_pct | REAL | Exit load, % |
| min_sip_amount_inr / min_lumpsum_amount_inr | INTEGER | Minimum investment, Rs |
| fund_manager | TEXT | Primary fund manager |
| risk_category | TEXT | Low / Moderate / Moderately High / High / Very High |
| sebi_category_code | TEXT | Internal code (EC01 = Large Cap, EC03 = Small Cap, DC01 = Liquid ...) |

## dim_date  (generated, 1,612 rows: 2022-01-01 to 2026-05-31)
| Column | Type | Description |
|---|---|---|
| date_id | INTEGER PK | YYYYMMDD |
| full_date | TEXT | YYYY-MM-DD |
| year, quarter, month, month_name, day_of_month | | Calendar parts |
| day_of_week | INTEGER | 0 = Monday ... 6 = Sunday |
| is_weekday | INTEGER | 1 for Mon-Fri, else 0 |

## fact_nav  (source: 02_nav_history.csv, 46,000 trading-day rows -> 64,320 rows after reindexing)
| Column | Type | Description |
|---|---|---|
| amfi_code | TEXT FK | Fund |
| date_id | INTEGER FK | Calendar day |
| nav_date | TEXT | Same day as text |
| nav | REAL | NAV in Rs. Weekends and holidays carry the previous trading day's NAV (forward-fill) |
| daily_return_pct | REAL | (NAV / previous trading-day NAV - 1) x 100. NULL on filled days and on each fund's first day |
| is_filled | INTEGER | 1 if the row was forward-filled, 0 for a real trading day |

Use `WHERE is_filled = 0` for returns, volatility and Sharpe (252 trading days per year).

## fact_transactions  (source: 08_investor_transactions.csv, 32,778 rows, synthetic)
| Column | Type | Description |
|---|---|---|
| tx_id | INTEGER PK | Auto id |
| investor_id | TEXT | INV000001 - INV005000 |
| amfi_code | TEXT FK | Fund |
| date_id / transaction_date | | Transaction day |
| transaction_type | TEXT | SIP / Lumpsum / Redemption (standardised) |
| amount_inr | INTEGER | Amount in Rs, always > 0 |
| state, city | TEXT | Investor location (12 states) |
| city_tier | TEXT | T30 (top 30 cities) or B30 (beyond top 30) |
| age_group | TEXT | 18-25, 26-35, 36-45, 46-55, 56+ |
| gender | TEXT | Male / Female |
| annual_income_lakh | REAL | Annual income, Rs lakh |
| payment_mode | TEXT | UPI / Net Banking / Mandate / Cheque |
| kyc_status | TEXT | Verified / Pending |

## fact_performance  (source: 07_scheme_performance.csv, 40 rows)
Supplied snapshot of risk and return metrics (no date in the source). Day 4 recomputes these from NAV history.
| Column | Type | Description |
|---|---|---|
| amfi_code | TEXT PK/FK | Fund |
| return_1yr_pct | REAL | 1-year absolute return, % |
| return_3yr_pct / return_5yr_pct | REAL | 3 / 5-year CAGR, % |
| benchmark_3yr_pct | REAL | Benchmark 3-year CAGR, % |
| alpha | REAL | Excess return vs benchmark |
| beta | REAL | Sensitivity to the market (1.0 = market) |
| sharpe_ratio / sortino_ratio | REAL | Risk-adjusted return |
| std_dev_ann_pct | REAL | Annualised standard deviation, % |
| max_drawdown_pct | REAL | Worst peak-to-trough fall, % (negative) |
| scheme_aum_crore | REAL | **Scheme-level** AUM, Rs crore. Not comparable with fund-house AUM in `fact_aum` |
| expense_ratio_pct | REAL | Expense ratio, % |
| morningstar_rating | INTEGER | 1-5 (simulated from Sharpe per the brief) |
| risk_grade | TEXT | Risk label |
| anomaly_flag | TEXT | Added by ETL. `sharpe_gt_3` marks the 3 liquid funds with Sharpe 5-7 (implausible); NULL when clean |

## fact_portfolio  (source: 09_portfolio_holdings.csv, 322 rows, 34 equity funds, as of 2025-12-31)
| Column | Type | Description |
|---|---|---|
| amfi_code | TEXT FK | Fund (part of PK) |
| stock_symbol | TEXT | NSE symbol (part of PK) |
| stock_name, sector | TEXT | Company and sector |
| weight_pct | REAL | Weight in the fund, % (sums to ~100 per fund) |
| market_value_crore | REAL | Holding value, Rs crore (source name: market_value_cr) |
| current_price_inr | REAL | Share price, Rs |
| portfolio_date | TEXT | Holdings date |

## fact_benchmark  (source: 10_benchmark_indices.csv, 8,050 rows)
| Column | Type | Description |
|---|---|---|
| index_name | TEXT | NIFTY50, NIFTY100, NIFTY_MIDCAP150, NIFTY500, BSE_SMALLCAP, CRISIL_LIQUID, CRISIL_GILT |
| date_id / index_date | | Trading day (not forward-filled) |
| close_value | REAL | Index closing value |

## fact_aum  (source: 03_aum_by_fund_house.csv, 90 rows)
| Column | Type | Description |
|---|---|---|
| fund_house | TEXT | AMC (10 largest) |
| aum_date | TEXT | Reporting date. Only 9 irregular dates exist between Mar 2022 and Dec 2025 (nothing for Jun/Sep 2025) |
| aum_lakh_crore | REAL | Fund-house AUM, Rs lakh crore |
| aum_crore | REAL | Same value in Rs crore (lakh crore x 100,000) |
| num_schemes | INTEGER | Number of schemes |

## fact_sip_industry  (source: 04_monthly_sip_inflows.csv, 48 rows)
| Column | Type | Description |
|---|---|---|
| month | TEXT PK | YYYY-MM |
| sip_inflow_crore | REAL | Monthly SIP inflow, Rs crore |
| active_sip_accounts_crore | REAL | Active SIP accounts, crore |
| new_sip_accounts_lakh | REAL | New registrations, lakh (Apr 2025 = 46.0 looks like an outlier) |
| sip_aum_lakh_crore | REAL | SIP AUM, Rs lakh crore (jumps 9.70 -> 13.00 in Jan 2025, a definition change) |
| yoy_growth_pct | REAL | YoY growth of inflow, %. NULL for the first 12 months |

## fact_category_inflows  (source: 05_category_inflows.csv, 144 rows, Apr 2024 - Mar 2025)
| Column | Type | Description |
|---|---|---|
| month, category | TEXT | Composite PK |
| net_inflow_crore | REAL | Net inflow, Rs crore |

## fact_folio_count  (source: 06_industry_folio_count.csv, 21 rows)
| Column | Type | Description |
|---|---|---|
| month | TEXT PK | YYYY-MM (irregular spacing in the source) |
| total / equity / debt / hybrid / others_folios_crore | REAL | Folios in crore |

## Cleaning rules applied
- Text columns trimmed; duplicates dropped on the natural key of each table.
- `amfi_code` read as text and checked against `dim_fund`; orphan rows would be dropped.
- NAV: dates parsed, NAV > 0 enforced, reindexed to every calendar day per fund and forward-filled.
- Transactions: type and KYC values standardised, amount > 0 enforced, invalid rows dropped (none found).
- Performance: numeric check plus anomaly flags (negative Sharpe, Sharpe > 3, expense ratio outside 0.1-2.5%, positive drawdown).
