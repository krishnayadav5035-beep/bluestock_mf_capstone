-- Bluestock MF - 10 analytical queries (SQLite)
-- Run one at a time in DB Browser for SQLite, or:
--   sqlite3 -header -column data/db/bluestock_mf.db < sql/queries.sql

-- Q1. Top 5 funds by scheme AUM (Rs crore)
SELECT f.scheme_name, f.fund_house, p.scheme_aum_crore
FROM fact_performance p
JOIN dim_fund f ON f.amfi_code = p.amfi_code
ORDER BY p.scheme_aum_crore DESC
LIMIT 5;

-- Q2. Average NAV per month for the 5 Day-1 Bluechip funds (trading days only)
SELECT f.scheme_name,
       substr(n.nav_date, 1, 7) AS month,
       ROUND(AVG(n.nav), 4)     AS avg_nav
FROM fact_nav n
JOIN dim_fund f ON f.amfi_code = n.amfi_code
WHERE n.is_filled = 0
  AND n.amfi_code IN ('119551', '120503', '118632', '119092', '120841')
GROUP BY f.scheme_name, month
ORDER BY f.scheme_name, month;

-- Q3. SIP inflow year-on-year growth (December of each year, Rs crore)
SELECT cur.month,
       cur.sip_inflow_crore,
       prev.sip_inflow_crore AS prev_year_inflow_crore,
       ROUND((cur.sip_inflow_crore - prev.sip_inflow_crore) * 100.0
             / prev.sip_inflow_crore, 2) AS yoy_growth_pct
FROM fact_sip_industry cur
JOIN fact_sip_industry prev
  ON prev.month = (CAST(substr(cur.month, 1, 4) AS INTEGER) - 1) || substr(cur.month, 5)
WHERE substr(cur.month, 6, 2) = '12'
ORDER BY cur.month;

-- Q4. Transactions by state: count and total amount (Rs), excluding redemptions
SELECT state,
       COUNT(*)                    AS transactions,
       SUM(amount_inr)             AS total_amount_inr,
       ROUND(AVG(amount_inr), 0)   AS avg_amount_inr
FROM fact_transactions
WHERE transaction_type IN ('SIP', 'Lumpsum')
GROUP BY state
ORDER BY total_amount_inr DESC;

-- Q5. Funds with expense ratio below 1% (lowest first)
SELECT scheme_name, fund_house, plan, expense_ratio_pct
FROM dim_fund
WHERE expense_ratio_pct < 1
ORDER BY expense_ratio_pct;

-- Q6. Fund-house AUM growth: Mar 2022 vs Dec 2025 (Rs lakh crore)
SELECT a.fund_house,
       a.aum_lakh_crore AS aum_mar_2022_lakh_crore,
       b.aum_lakh_crore AS aum_dec_2025_lakh_crore,
       ROUND((b.aum_lakh_crore - a.aum_lakh_crore) * 100.0 / a.aum_lakh_crore, 1) AS growth_pct
FROM fact_aum a
JOIN fact_aum b ON b.fund_house = a.fund_house
WHERE a.aum_date = '2022-03-31' AND b.aum_date = '2025-12-31'
ORDER BY growth_pct DESC;

-- Q7. Average 3-year return, Sharpe and risk by sub-category (flagged funds excluded)
SELECT f.sub_category,
       COUNT(*)                         AS funds,
       ROUND(AVG(p.return_3yr_pct), 2)  AS avg_return_3yr_pct,
       ROUND(AVG(p.sharpe_ratio), 2)    AS avg_sharpe,
       ROUND(AVG(p.std_dev_ann_pct), 2) AS avg_std_dev_pct
FROM fact_performance p
JOIN dim_fund f ON f.amfi_code = p.amfi_code
WHERE p.anomaly_flag IS NULL
GROUP BY f.sub_category
ORDER BY avg_return_3yr_pct DESC;

-- Q8. Transaction mix by age group: SIP vs Lumpsum vs Redemption (Rs)
SELECT age_group,
       SUM(CASE WHEN transaction_type = 'SIP'        THEN amount_inr ELSE 0 END) AS sip_inr,
       SUM(CASE WHEN transaction_type = 'Lumpsum'    THEN amount_inr ELSE 0 END) AS lumpsum_inr,
       SUM(CASE WHEN transaction_type = 'Redemption' THEN amount_inr ELSE 0 END) AS redemption_inr
FROM fact_transactions
GROUP BY age_group
ORDER BY age_group;

-- Q9. T30 vs B30 city split of SIP amount
SELECT city_tier,
       COUNT(*)        AS sip_transactions,
       SUM(amount_inr) AS sip_amount_inr,
       ROUND(SUM(amount_inr) * 100.0 /
             (SELECT SUM(amount_inr) FROM fact_transactions WHERE transaction_type = 'SIP'), 1) AS share_pct
FROM fact_transactions
WHERE transaction_type = 'SIP'
GROUP BY city_tier;

-- Q10. Sector weight across all equity fund portfolios (average weight per fund)
SELECT sector,
       COUNT(DISTINCT amfi_code)  AS funds_holding,
       ROUND(AVG(weight_pct), 2)  AS avg_weight_pct,
       ROUND(SUM(market_value_crore), 0) AS total_market_value_crore
FROM fact_portfolio
GROUP BY sector
ORDER BY avg_weight_pct DESC;
