# Bluestock Mutual Fund Analytics Capstone

End-to-end analytics project: NAV data from mfapi.in -> ETL -> SQLite -> EDA -> Performance metrics (CAGR, Sharpe, Beta, VaR) -> Dashboard -> Report.

## Folder structure

```
data/raw/         original downloaded files
data/processed/   cleaned, merged CSVs
data/db/          bluestock_mf.db (SQLite, not committed)
notebooks/        01..05 Jupyter notebooks
scripts/          etl_pipeline.py, live_nav_fetch.py, compute_metrics.py, recommender.py
sql/              schema.sql, queries.sql
dashboard/        bluestock_mf.pbix
reports/          Final_Report.pdf, Presentation.pptx
```

## Setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run order

1. `python scripts/etl_pipeline.py`
2. `sqlite3 data/db/bluestock_mf.db < sql/schema.sql`
3. Notebooks 01 -> 05 in order
4. Open `dashboard/bluestock_mf.pbix`

## Conventions

- All paths via `pathlib.Path` (no hard-coded paths)
- NAV reindexed to full calendar range, then `ffill()`
- CAGR annualised with 252 trading days
- Column names carry units (`aum_crore`, `aum_lakh_crore`)
- `*.db` is git-ignored; `sql/schema.sql` is the source of truth
