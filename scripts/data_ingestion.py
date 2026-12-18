"""Day 1 - Data ingestion.

Loads every provided CSV from data/raw/, prints shape / dtypes / head for each,
profiles the fund master, validates AMFI codes across datasets and writes a
plain-text data quality report to data/processed/data_quality_report.txt.

Usage:
    python scripts/data_ingestion.py
    python scripts/data_ingestion.py --raw-dir path/to/csvs --report path/to/report.txt
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_REPORT = PROJECT_ROOT / "data" / "processed" / "data_quality_report.txt"

# dataset key -> file name inside data/raw/
DATASETS = {
    "fund_master": "01_fund_master.csv",
    "nav_history": "02_nav_history.csv",
    "aum_by_fund_house": "03_aum_by_fund_house.csv",
    "monthly_sip_inflows": "04_monthly_sip_inflows.csv",
    "category_inflows": "05_category_inflows.csv",
    "industry_folio_count": "06_industry_folio_count.csv",
    "scheme_performance": "07_scheme_performance.csv",
    "investor_transactions": "08_investor_transactions.csv",
    "portfolio_holdings": "09_portfolio_holdings.csv",
    "benchmark_indices": "10_benchmark_indices.csv",
}

# Columns that hold dates (only used to COUNT unparseable values; parsing is Day 2)
DATE_COLUMNS = {
    "fund_master": "launch_date",
    "nav_history": "date",
    "aum_by_fund_house": "date",
    "investor_transactions": "transaction_date",
    "portfolio_holdings": "portfolio_date",
    "benchmark_indices": "date",
}

# Datasets that reference funds through amfi_code
AMFI_REFERENCING = (
    "nav_history",
    "scheme_performance",
    "investor_transactions",
    "portfolio_holdings",
)

log = logging.getLogger("data_ingestion")


class Report:
    """Collects lines so they can be printed and saved to the report file."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def add(self, text: str = "") -> None:
        print(text)
        self.lines.append(text)

    def section(self, title: str) -> None:
        self.add()
        self.add("=" * 70)
        self.add(title)
        self.add("=" * 70)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


def find_file(raw_dir: Path, filename: str) -> Path | None:
    """Exact match first, then any file ending with the name (e.g. 'abc-02_nav_history.csv')."""
    exact = raw_dir / filename
    if exact.exists():
        return exact
    matches = sorted(raw_dir.glob(f"*{filename}"))
    return matches[0] if matches else None


def load_csv(path: Path) -> pd.DataFrame | None:
    """Read one CSV; amfi_code is kept as text so leading zeros / formats are never lost."""
    try:
        df = pd.read_csv(path, dtype={"amfi_code": str})
    except pd.errors.EmptyDataError:
        log.error("%s is empty", path.name)
        return None
    except (pd.errors.ParserError, UnicodeDecodeError) as exc:
        log.error("Could not parse %s: %s", path.name, exc)
        return None
    except OSError as exc:
        log.error("Could not read %s: %s", path.name, exc)
        return None
    if "amfi_code" in df.columns:
        df["amfi_code"] = df["amfi_code"].str.strip()
    return df


def profile(name: str, df: pd.DataFrame, rep: Report) -> None:
    rep.section(f"{name}  |  shape = {df.shape}")
    rep.add("dtypes:")
    rep.add(df.dtypes.to_string())
    rep.add("\nhead(3):")
    rep.add(df.head(3).to_string(index=False))
    nulls = df.isna().sum()
    nulls = nulls[nulls > 0]
    rep.add(f"\nnull values: {'none' if nulls.empty else nulls.to_dict()}")
    rep.add(f"fully duplicated rows: {int(df.duplicated().sum())}")
    date_col = DATE_COLUMNS.get(name)
    if date_col in df.columns:
        bad = int(pd.to_datetime(df[date_col], errors="coerce").isna().sum())
        rep.add(f"unparseable values in '{date_col}': {bad}")


def profile_fund_master(df: pd.DataFrame, rep: Report) -> None:
    rep.section("fund_master profile (unique values)")
    for col in ("fund_house", "category", "sub_category", "plan", "risk_category", "benchmark"):
        if col in df.columns:
            rep.add(f"{col} ({df[col].nunique()}): {sorted(df[col].dropna().unique())}")
    rep.add(f"duplicate amfi_code: {int(df['amfi_code'].duplicated().sum())}")
    if "expense_ratio_pct" in df.columns:
        out = df[~df["expense_ratio_pct"].between(0.1, 2.5)]
        rep.add(f"expense_ratio_pct outside 0.1-2.5: {len(out)}")


def check_nav(df: pd.DataFrame, rep: Report) -> None:
    rep.section("nav_history checks")
    nav = pd.to_numeric(df["nav"], errors="coerce")
    dates = pd.to_datetime(df["date"], errors="coerce")
    rep.add(f"non-numeric NAV: {int(nav.isna().sum() - df['nav'].isna().sum())}")
    rep.add(f"NAV <= 0: {int((nav <= 0).sum())}")
    rep.add(f"duplicate (amfi_code, date): {int(df.duplicated(['amfi_code', 'date']).sum())}")
    rep.add(f"weekend dates: {int((dates.dt.day_of_week >= 5).sum())}")
    rep.add(f"date range: {dates.min().date()} to {dates.max().date()}")
    per_fund = (
        df.assign(_d=dates)
        .groupby("amfi_code")["_d"]
        .agg(rows="size", first="min", last="max")
    )
    rep.add(f"funds with NAV: {len(per_fund)} | rows per fund min/max: "
            f"{per_fund['rows'].min()}/{per_fund['rows'].max()}")
    short = per_fund[per_fund["rows"] < per_fund["rows"].max() * 0.9]
    if not short.empty:
        rep.add("funds with notably fewer rows (late launch or gaps):")
        rep.add(short.to_string())


def check_scheme_performance(df: pd.DataFrame, rep: Report) -> None:
    rep.section("scheme_performance checks")
    rep.add(f"negative Sharpe: {int((df['sharpe_ratio'] < 0).sum())}")
    high = df[df["sharpe_ratio"] > 3]
    rep.add(f"Sharpe > 3 (suspicious): {len(high)} -> {high['scheme_name'].tolist()}")
    out = df[~df["expense_ratio_pct"].between(0.1, 2.5)]
    rep.add(f"expense_ratio_pct outside 0.1-2.5: {len(out)}")
    rep.add(f"max_drawdown_pct > 0 (should be negative): {int((df['max_drawdown_pct'] > 0).sum())}")


def check_sip(df: pd.DataFrame, rep: Report) -> None:
    rep.section("monthly_sip_inflows checks")
    med = df["new_sip_accounts_lakh"].median()
    spikes = df[df["new_sip_accounts_lakh"] > 3 * med]
    rep.add(f"new_sip_accounts_lakh outliers (>3x median {med}): "
            f"{spikes[['month', 'new_sip_accounts_lakh']].to_dict('records')}")
    jump = df["sip_aum_lakh_crore"].diff()
    big = df.loc[jump > 2, ["month", "sip_aum_lakh_crore"]]
    rep.add(f"month-on-month sip_aum_lakh_crore jumps > 2: {big.to_dict('records')}")
    rep.add(f"repeated consecutive sip_inflow_crore values: "
            f"{df.loc[df['sip_inflow_crore'].diff() == 0, 'month'].tolist()}")


def check_transactions(df: pd.DataFrame, rep: Report) -> None:
    rep.section("investor_transactions checks")
    for col in ("transaction_type", "kyc_status", "city_tier", "age_group", "payment_mode"):
        if col in df.columns:
            rep.add(f"{col}: {df[col].value_counts(dropna=False).to_dict()}")
    amount = pd.to_numeric(df["amount_inr"], errors="coerce")
    rep.add(f"amount_inr <= 0 or non-numeric: {int((~(amount > 0)).sum())}")
    rep.add(f"unique investors: {df['investor_id'].nunique()}")


def check_holdings(df: pd.DataFrame, rep: Report) -> None:
    rep.section("portfolio_holdings checks")
    sums = df.groupby("amfi_code")["weight_pct"].sum()
    off = sums[(sums - 100).abs() > 1]
    rep.add(f"funds with holdings: {len(sums)}")
    rep.add(f"funds whose weights do not sum to ~100%: {len(off)}")
    if not off.empty:
        rep.add(off.round(2).to_string())


def check_benchmarks(df: pd.DataFrame, rep: Report) -> None:
    rep.section("benchmark_indices checks")
    rep.add(f"index_name counts: {df['index_name'].value_counts().to_dict()}")


def validate_amfi_codes(frames: dict[str, pd.DataFrame], rep: Report) -> None:
    rep.section("AMFI code validation against fund_master")
    master = set(frames["fund_master"]["amfi_code"])
    rep.add(f"codes in fund_master: {len(master)}")
    for name in AMFI_REFERENCING:
        if name not in frames:
            rep.add(f"{name}: SKIPPED (file not loaded)")
            continue
        codes = set(frames[name]["amfi_code"])
        orphans = sorted(codes - master)
        rep.add(f"{name}: {len(codes)} codes, orphans not in master: {orphans or 'none'}")
    if "nav_history" in frames:
        missing = sorted(master - set(frames["nav_history"]["amfi_code"]))
        rep.add(f"fund_master codes with NO NAV history: {missing or 'none'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    rep = Report()
    frames: dict[str, pd.DataFrame] = {}
    missing: list[str] = []

    for name, filename in DATASETS.items():
        path = find_file(args.raw_dir, filename)
        if path is None:
            log.warning("missing: %s (expected in %s)", filename, args.raw_dir)
            missing.append(filename)
            continue
        df = load_csv(path)
        if df is None:
            missing.append(filename)
            continue
        frames[name] = df
        profile(name, df, rep)

    if missing:
        rep.section("MISSING / UNREADABLE FILES")
        rep.add("\n".join(missing))

    if "fund_master" not in frames or "nav_history" not in frames:
        log.error("fund_master and nav_history are required to continue")
        rep.save(args.report)
        return 1

    profile_fund_master(frames["fund_master"], rep)
    check_nav(frames["nav_history"], rep)
    if "scheme_performance" in frames:
        check_scheme_performance(frames["scheme_performance"], rep)
    if "monthly_sip_inflows" in frames:
        check_sip(frames["monthly_sip_inflows"], rep)
    if "investor_transactions" in frames:
        check_transactions(frames["investor_transactions"], rep)
    if "portfolio_holdings" in frames:
        check_holdings(frames["portfolio_holdings"], rep)
    if "benchmark_indices" in frames:
        check_benchmarks(frames["benchmark_indices"], rep)
    validate_amfi_codes(frames, rep)

    rep.save(args.report)
    log.info("Loaded %d/%d datasets. Report saved to %s", len(frames), len(DATASETS), args.report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
