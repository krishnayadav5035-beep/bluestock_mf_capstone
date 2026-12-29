"""Simple fund recommender: top 3 funds by Sharpe ratio within a risk grade.

Usage:
    python scripts/recommender.py          # all three risk appetites
    python scripts/recommender.py High     # one risk appetite
"""
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "db" / "bluestock_mf.db"
RISK_FREE = 0.065
GRADES = {
    "Low": ["Low"],
    "Moderate": ["Moderate"],
    "High": ["Moderately High", "High", "Very High"],
}


def load_scores():
    """Return dim_fund with annualised Sharpe and CAGR added."""
    con = sqlite3.connect(DB_PATH)
    funds = pd.read_sql(
        "SELECT amfi_code, scheme_name, plan, risk_category, expense_ratio_pct FROM dim_fund", con)
    nav = pd.read_sql(
        "SELECT amfi_code, nav_date, nav FROM fact_nav WHERE is_filled = 0",
        con, parse_dates=["nav_date"])
    con.close()

    ret = nav.pivot(index="nav_date", columns="amfi_code", values="nav").pct_change().dropna()
    excess = ret - RISK_FREE / 252
    sharpe = excess.mean() / excess.std() * np.sqrt(252)
    cagr = ((1 + ret).prod() ** (252 / len(ret)) - 1) * 100

    funds["sharpe"] = funds["amfi_code"].map(sharpe)
    funds["cagr_pct"] = funds["amfi_code"].map(cagr)
    return funds


def recommend(risk_appetite, n=3, funds=None):
    """Top n funds by Sharpe within the matching risk grade."""
    key = risk_appetite.strip().capitalize()
    if key not in GRADES:
        raise ValueError(f"risk_appetite must be one of {list(GRADES)}")
    funds = load_scores() if funds is None else funds
    pool = funds[funds["risk_category"].isin(GRADES[key])]
    cols = ["scheme_name", "plan", "risk_category", "sharpe", "cagr_pct", "expense_ratio_pct"]
    return pool.sort_values("sharpe", ascending=False).head(n)[cols].round(2).reset_index(drop=True)


if __name__ == "__main__":
    scores = load_scores()
    wanted = [sys.argv[1]] if len(sys.argv) > 1 else list(GRADES)
    for grade in wanted:
        print(f"\nTop 3 funds for {grade.capitalize()} risk appetite")
        print(recommend(grade, funds=scores).to_string())