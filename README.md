# Bluestock Mutual Fund Analytics Capstone

End-to-end analytics project on Indian mutual fund data: raw CSVs -> cleaning -> SQLite star schema -> performance metrics -> EDA -> advanced analytics -> Power BI dashboard.

Note: the dataset is simulated, so NAV series are independent of each other and some patterns (e.g. flat state totals) are artefacts of the data.

## Folder structure
- `data/raw/` original files, `data/processed/` cleaned CSVs, `data/db/` SQLite database (not in Git)
- `scripts/` ETL and metric scripts
- `sql/` `schema.sql` (star schema, 11 tables) and `queries.sql` (10 queries)
- `notebooks/` analysis notebooks (see mapping below)
- `dashboard/` `bluestock_mf.pbix` (shared via Drive, not in Git)
- `reports/` charts, final report and presentation

## How to run
1. `python -m venv .venv` then activate it, and `pip install -r requirements.txt`
2. `python scripts/data_ingestion.py` (load and profile raw data)
3. `python scripts/etl_pipeline.py` (clean 10 datasets and load SQLite)
4. `python scripts/live_nav_fetch.py` (live NAV from mfapi.in for 5 schemes)
5. `python scripts/compute_metrics.py` (dashboard metric tables in `data/processed/dash_*.csv`)
6. `python scripts/recommender.py` (fund recommendations by risk appetite)

## Deliverables mapping
| Rubric item | File |
|---|---|
| D1 ETL pipeline | `scripts/etl_pipeline.py`, `scripts/data_ingestion.py` |
| D2 SQLite database | `sql/schema.sql`, `sql/queries.sql`, `data/db/bluestock_mf.db` |
| D3 EDA | `notebooks/EDA_Analysis.ipynb` |
| D4 Performance metrics | `notebooks/Performance_Analytics.ipynb` (CAGR, Sharpe, drawdown) |
| D5 Dashboard | `dashboard/bluestock_mf.pbix`, `Dashboard.pdf` |
| D6 Advanced analytics | `notebooks/Advanced_Analytics.ipynb` (VaR/CVaR, rolling Sharpe, cohorts, HHI, recommender) |
| D7 Report and slides | `reports/Final_Report.pdf`, `reports/Presentation.pptx` |

## Key choices
- CAGR uses 252 trading days on real NAV days; Sharpe uses a 6.5% risk-free rate.
- VaR/CVaR are historical, 95%.
- Data files and the `.db` are not committed to Git.