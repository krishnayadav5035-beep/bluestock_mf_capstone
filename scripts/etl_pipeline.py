"""Day 2 - ETL pipeline: clean the 10 raw datasets and load them into SQLite.

Steps
  1. Extract : read data/raw/01..10_*.csv
  2. Transform: clean each dataset, write data/processed/clean_*.csv
  3. Load    : build data/db/bluestock_mf.db from sql/schema.sql via SQLAlchemy
  4. Verify  : compare row counts of the database against the cleaned data

Usage:
    python scripts/etl_pipeline.py
    python scripts/etl_pipeline.py --raw-dir data/raw --db data/db/bluestock_mf.db
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import URL, Engine

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
DB_PATH = PROJECT_ROOT / "data" / "db" / "bluestock_mf.db"
SCHEMA_PATH = PROJECT_ROOT / "sql" / "schema.sql"

RAW_FILES = {
    "fund_master": "01_fund_master.csv",
    "nav": "02_nav_history.csv",
    "aum": "03_aum_by_fund_house.csv",
    "sip": "04_monthly_sip_inflows.csv",
    "category_inflows": "05_category_inflows.csv",
    "folio": "06_industry_folio_count.csv",
    "performance": "07_scheme_performance.csv",
    "transactions": "08_investor_transactions.csv",
    "portfolio": "09_portfolio_holdings.csv",
    "benchmark": "10_benchmark_indices.csv",
}

TX_TYPE_MAP = {"sip": "SIP", "lumpsum": "Lumpsum", "lump sum": "Lumpsum",
               "redemption": "Redemption", "redeem": "Redemption"}
KYC_MAP = {"verified": "Verified", "pending": "Pending"}

log = logging.getLogger("etl_pipeline")


# ------------------------------------------------------------------ helpers
def read_raw(raw_dir: Path, filename: str) -> pd.DataFrame:
    """Read one raw CSV (exact name, or any file ending with it). amfi_code stays text."""
    path = raw_dir / filename
    if not path.exists():
        matches = sorted(raw_dir.glob(f"*{filename}"))
        if not matches:
            raise FileNotFoundError(f"{filename} not found in {raw_dir}")
        path = matches[0]
    df = pd.read_csv(path, dtype={"amfi_code": str})
    if "amfi_code" in df.columns:
        df["amfi_code"] = df["amfi_code"].str.strip()
    return df


def strip_text(df: pd.DataFrame) -> pd.DataFrame:
    """Trim whitespace in every text column."""
    for col in df.columns:
        if not pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_datetime64_any_dtype(df[col]):
            df[col] = df[col].astype("object").where(df[col].isna(), df[col].astype(str).str.strip())
    return df


def date_id(series: pd.Series) -> pd.Series:
    return series.dt.strftime("%Y%m%d").astype(int)


def iso(series: pd.Series) -> pd.Series:
    return series.dt.strftime("%Y-%m-%d")


# --------------------------------------------------------------- transforms
def clean_fund_master(df: pd.DataFrame) -> pd.DataFrame:
    df = strip_text(df.copy())
    df = df.drop_duplicates("amfi_code")
    df["launch_date"] = iso(pd.to_datetime(df["launch_date"], errors="coerce"))
    # "Index" (UTI) and "Index/ETF" (Nippon) share SEBI code EI01 -> one label
    df["sub_category"] = df["sub_category"].replace({"Index": "Index/ETF"})
    df = df.rename(columns={"min_sip_amount": "min_sip_amount_inr",
                            "min_lumpsum_amount": "min_lumpsum_amount_inr"})
    return df.reset_index(drop=True)


def clean_nav(df: pd.DataFrame, valid_codes: set[str]) -> pd.DataFrame:
    """Dedupe, validate, reindex to the full calendar range per fund and forward-fill."""
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["nav"] = pd.to_numeric(df["nav"], errors="coerce")
    before = len(df)
    df = df[df["amfi_code"].isin(valid_codes)].dropna(subset=["date", "nav"])
    df = df[df["nav"] > 0]
    df = df.drop_duplicates(["amfi_code", "date"], keep="last")
    df = df.sort_values(["amfi_code", "date"]).reset_index(drop=True)
    log.info("nav: %d raw rows -> %d valid trading-day rows", before, len(df))

    # daily return on REAL trading days only (needed for 252-day annualisation)
    prev_nav = df.groupby("amfi_code")["nav"].shift(1)
    df["daily_return_pct"] = (df["nav"] / prev_nav - 1) * 100

    wide = df.pivot(index="date", columns="amfi_code", values="nav")
    full_range = pd.date_range(wide.index.min(), wide.index.max(), freq="D")
    wide = wide.reindex(full_range)
    filled_mask = wide.isna()
    wide = wide.ffill()                      # weekends / holidays take the last NAV

    long = wide.stack().rename("nav").reset_index()
    long.columns = ["date", "amfi_code", "nav"]
    flags = filled_mask.stack().rename("is_filled").reset_index()
    flags.columns = ["date", "amfi_code", "is_filled"]
    long = long.merge(flags, on=["date", "amfi_code"])
    long = long.merge(df[["amfi_code", "date", "daily_return_pct"]],
                      on=["amfi_code", "date"], how="left")
    long["is_filled"] = long["is_filled"].astype(int)
    long = long.sort_values(["amfi_code", "date"]).reset_index(drop=True)
    long.attrs["trading_rows"] = len(df)
    return long


def clean_transactions(df: pd.DataFrame, valid_codes: set[str]) -> pd.DataFrame:
    df = strip_text(df.copy())
    before = len(df)
    df["transaction_date"] = pd.to_datetime(df["transaction_date"], errors="coerce")
    df["transaction_type"] = df["transaction_type"].str.lower().map(TX_TYPE_MAP)
    df["kyc_status"] = df["kyc_status"].str.lower().map(KYC_MAP)
    df["amount_inr"] = pd.to_numeric(df["amount_inr"], errors="coerce")
    df["city_tier"] = df["city_tier"].str.upper()

    bad = (df["transaction_date"].isna() | df["transaction_type"].isna()
           | df["kyc_status"].isna() | ~(df["amount_inr"] > 0)
           | ~df["amfi_code"].isin(valid_codes))
    if bad.any():
        log.warning("transactions: dropping %d invalid rows", int(bad.sum()))
    df = df[~bad].drop_duplicates()
    df["amount_inr"] = df["amount_inr"].astype(int)
    log.info("transactions: %d raw rows -> %d clean rows", before, len(df))
    return df.sort_values(["transaction_date", "investor_id"]).reset_index(drop=True)


def clean_performance(df: pd.DataFrame, valid_codes: set[str]) -> pd.DataFrame:
    df = strip_text(df.copy())
    df = df[df["amfi_code"].isin(valid_codes)].drop_duplicates("amfi_code")
    numeric = ["return_1yr_pct", "return_3yr_pct", "return_5yr_pct", "benchmark_3yr_pct",
               "alpha", "beta", "sharpe_ratio", "sortino_ratio", "std_dev_ann_pct",
               "max_drawdown_pct", "aum_crore", "expense_ratio_pct"]
    for col in numeric:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    flags = pd.Series("", index=df.index)
    rules = {
        "negative_sharpe": df["sharpe_ratio"] < 0,
        "sharpe_gt_3": df["sharpe_ratio"] > 3,
        "expense_out_of_range": ~df["expense_ratio_pct"].between(0.1, 2.5),
        "non_numeric_value": df[numeric].isna().any(axis=1),
        "positive_drawdown": df["max_drawdown_pct"] > 0,
    }
    for name, mask in rules.items():
        flags = flags.where(~mask, flags + name + ";")
    df["anomaly_flag"] = flags.str.rstrip(";").replace("", pd.NA)
    log.info("performance: %d funds, %d flagged", len(df), int(df["anomaly_flag"].notna().sum()))
    df = df.rename(columns={"aum_crore": "scheme_aum_crore"})
    return df.drop(columns=["scheme_name", "fund_house", "category", "plan"]).reset_index(drop=True)


def clean_portfolio(df: pd.DataFrame, valid_codes: set[str]) -> pd.DataFrame:
    df = strip_text(df.copy())
    df = df[df["amfi_code"].isin(valid_codes)]
    df["portfolio_date"] = iso(pd.to_datetime(df["portfolio_date"], errors="coerce"))
    df = df.drop_duplicates(["amfi_code", "stock_symbol"])
    return df.rename(columns={"market_value_cr": "market_value_crore"}).reset_index(drop=True)


def clean_benchmark(df: pd.DataFrame) -> pd.DataFrame:
    df = strip_text(df.copy())
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["close_value"] = pd.to_numeric(df["close_value"], errors="coerce")
    df = df.dropna(subset=["date", "close_value"])
    df = df[df["close_value"] > 0].drop_duplicates(["index_name", "date"])
    return df.sort_values(["index_name", "date"]).reset_index(drop=True)


def clean_aum(df: pd.DataFrame) -> pd.DataFrame:
    df = strip_text(df.copy())
    df["date"] = iso(pd.to_datetime(df["date"], errors="coerce"))
    mismatch = (df["aum_lakh_crore"] * 100_000 - df["aum_crore"]).abs() > 1
    if mismatch.any():
        log.warning("aum: %d rows where aum_crore != aum_lakh_crore x 100000", int(mismatch.sum()))
    df = df.drop_duplicates(["fund_house", "date"]).rename(columns={"date": "aum_date"})
    return df.reset_index(drop=True)


def clean_simple(df: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    return strip_text(df.copy()).drop_duplicates(keys).reset_index(drop=True)


def build_dim_date(frames_dates: list[pd.Series]) -> pd.DataFrame:
    start = min(s.min() for s in frames_dates).replace(day=1)
    end = max(s.max() for s in frames_dates) + pd.offsets.MonthEnd(0)
    days = pd.date_range(start, end, freq="D")
    dim = pd.DataFrame({"full_date": days})
    dim["date_id"] = date_id(dim["full_date"])
    dim["year"] = dim["full_date"].dt.year
    dim["quarter"] = dim["full_date"].dt.quarter
    dim["month"] = dim["full_date"].dt.month
    dim["month_name"] = dim["full_date"].dt.strftime("%B")
    dim["day_of_month"] = dim["full_date"].dt.day
    dim["day_of_week"] = dim["full_date"].dt.day_of_week
    dim["is_weekday"] = (dim["day_of_week"] < 5).astype(int)
    dim["full_date"] = iso(dim["full_date"])
    return dim[["date_id", "full_date", "year", "quarter", "month", "month_name",
                "day_of_month", "day_of_week", "is_weekday"]]


# --------------------------------------------------------------------- load
def make_engine(db_path: Path) -> Engine:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(URL.create("sqlite", database=str(db_path)))

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):          # SQLite ignores FKs unless asked
        dbapi_conn.execute("PRAGMA foreign_keys = ON")

    return engine


def create_schema(engine: Engine, schema_path: Path) -> None:
    sql = schema_path.read_text(encoding="utf-8")
    raw = engine.raw_connection()
    try:
        raw.executescript(sql)
        raw.commit()
    finally:
        raw.close()


def load_tables(engine: Engine, tables: dict[str, pd.DataFrame]) -> None:
    for name, df in tables.items():          # dict order = parents before children
        df.to_sql(name, engine, if_exists="append", index=False, chunksize=5000)
        log.info("loaded %-22s %7d rows", name, len(df))


def verify(engine: Engine, tables: dict[str, pd.DataFrame]) -> bool:
    ok = True
    log.info("%-22s %10s %10s", "table", "expected", "in_db")
    with engine.connect() as conn:
        for name, df in tables.items():
            n = conn.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar_one()
            status = "OK" if n == len(df) else "MISMATCH"
            ok &= n == len(df)
            log.info("%-22s %10d %10d  %s", name, len(df), n, status)
        fk = conn.execute(text("PRAGMA foreign_key_check")).fetchall()
        if fk:
            log.error("foreign key violations: %d", len(fk))
            ok = False
    return ok


# --------------------------------------------------------------------- main
def run(raw_dir: Path, processed_dir: Path, db_path: Path, schema_path: Path) -> int:
    raw = {key: read_raw(raw_dir, fname) for key, fname in RAW_FILES.items()}

    fund = clean_fund_master(raw["fund_master"])
    codes = set(fund["amfi_code"])
    nav = clean_nav(raw["nav"], codes)
    trades = clean_transactions(raw["transactions"], codes)
    perf = clean_performance(raw["performance"], codes)
    port = clean_portfolio(raw["portfolio"], codes)
    bench = clean_benchmark(raw["benchmark"])
    aum = clean_aum(raw["aum"])
    sip = clean_simple(raw["sip"], ["month"])
    cat = clean_simple(raw["category_inflows"], ["month", "category"])
    folio = clean_simple(raw["folio"], ["month"])

    dim_date = build_dim_date([nav["date"], trades["transaction_date"], bench["date"]])

    # clean CSVs (flat-file backup for Power BI / Tableau)
    processed_dir.mkdir(parents=True, exist_ok=True)
    nav_out = nav.assign(nav_date=iso(nav["date"]), date_id=date_id(nav["date"]))
    nav_out = nav_out[["amfi_code", "date_id", "nav_date", "nav", "daily_return_pct", "is_filled"]]
    tx_out = trades.assign(date_id=date_id(trades["transaction_date"]),
                           transaction_date=iso(trades["transaction_date"]))
    tx_out = tx_out[["investor_id", "amfi_code", "date_id", "transaction_date", "transaction_type",
                     "amount_inr", "state", "city", "city_tier", "age_group", "gender",
                     "annual_income_lakh", "payment_mode", "kyc_status"]]
    bench_out = bench.assign(date_id=date_id(bench["date"]), index_date=iso(bench["date"]))
    bench_out = bench_out[["index_name", "date_id", "index_date", "close_value"]]

    tables = {
        "dim_fund": fund,
        "dim_date": dim_date,
        "fact_nav": nav_out,
        "fact_transactions": tx_out,
        "fact_performance": perf,
        "fact_portfolio": port,
        "fact_benchmark": bench_out,
        "fact_aum": aum,
        "fact_sip_industry": sip,
        "fact_category_inflows": cat,
        "fact_folio_count": folio,
    }
    for name, df in tables.items():
        df.to_csv(processed_dir / f"clean_{name}.csv", index=False)
    log.info("wrote %d clean CSVs to %s", len(tables), processed_dir)

    if db_path.exists():
        db_path.unlink()                    # rebuild from scratch: the script is re-runnable
    engine = make_engine(db_path)
    create_schema(engine, schema_path)
    load_tables(engine, tables)
    ok = verify(engine, tables)

    real = int((nav_out["is_filled"] == 0).sum())
    log.info("fact_nav: %d trading-day rows + %d forward-filled calendar rows",
             real, len(nav_out) - real)
    if real != nav.attrs.get("trading_rows", real):
        log.error("trading-day NAV rows do not match the cleaned source")
        ok = False
    engine.dispose()
    log.info("All row counts match." if ok else "VERIFICATION FAILED")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--schema", type=Path, default=SCHEMA_PATH)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        return run(args.raw_dir, args.processed_dir, args.db, args.schema)
    except (FileNotFoundError, ValueError, KeyError) as exc:
        log.error("ETL failed: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
