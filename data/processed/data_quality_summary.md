\# Data Quality Summary (Day 1)



\- 10 CSVs loaded: 40 funds, 10 AMCs, 46,000 NAV rows

&#x20; (1,150 per fund, 2022-01-03 to 2026-05-29), 32,778 transactions.

\- All AMFI codes in nav\_history, scheme\_performance and

&#x20; investor\_transactions exist in fund\_master. Holdings cover 34 funds

&#x20; (the 6 debt/liquid funds have none).

\- NAV has no nulls, duplicates, zero/negative values or weekend dates.

&#x20; It has business days only, so Day 2 will reindex and forward-fill.

\- yoy\_growth\_pct is null for the first 12 months (expected).

\- Anomalies: liquid funds show Sharpe above 3 (suspicious),

&#x20; April 2025 new SIP accounts is 46 lakh versus a median of \~9 lakh,

&#x20; SIP AUM jumps from 9.7 to 13.0 lakh crore in Jan 2025, and some SIP

&#x20; inflow values repeat in consecutive months.

\- Naming/units: sub\_category has both "Index" and "Index/ETF";

&#x20; AUM appears in both lakh crore and crore, so units must stay in

&#x20; column names.

\- Live NAV from mfapi.in fetched for 6 schemes (5 key + HDFC Top 100).

