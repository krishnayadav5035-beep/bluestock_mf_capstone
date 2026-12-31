"""Build derived tables used by the Power BI dashboard.

Writes four CSV files to data/processed/:
  dash_fund_metrics.csv, dash_nav_rebased.csv,
  dash_benchmark_rebased.csv, dash_sip_vs_nifty.csv
"""
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "db" / "bluestock_mf.db"
OUT_DIR = ROOT / "data" / "processed"
RISK_FREE = 0.065


def main():
    con = sqlite3.connect(DB_PATH)
    funds = pd.read_sql("SELECT * FROM dim_fund", con)
    perf = pd.read_sql("SELECT amfi_code, scheme_aum_crore FROM fact_performance", con)
    nav_all = pd.read_sql("SELECT amfi_code, nav_date, nav, is_filled FROM fact_nav",
                          con, parse_dates=["nav_date"])
    bench = pd.read_sql("SELECT index_name, index_date, close_value FROM fact_benchmark",
                        con, parse_dates=["index_date"])
    sip = pd.read_sql("SELECT month, sip_inflow_crore FROM fact_sip_industry", con)
    con.close()

    # 1. Per-fund risk and return metrics (real NAV days only, 252-day year)
    real = nav_all[nav_all["is_filled"] == 0]
    nav_real = real.pivot(index="nav_date", columns="amfi_code", values="nav")
    ret = nav_real.pct_change().dropna()
    excess = ret - RISK_FREE / 252
    metrics = pd.DataFrame({
        "cagr_pct": ((1 + ret).prod() ** (252 / len(ret)) - 1) * 100,
        "volatility_pct": ret.std() * np.sqrt(252) * 100,
        "sharpe": excess.mean() / excess.std() * np.sqrt(252),
        "var_95_pct": ret.quantile(0.05) * 100,
        "cvar_95_pct": ret.apply(lambda s: s[s <= s.quantile(0.05)].mean()) * 100,
        "max_drawdown_pct": (nav_real / nav_real.cummax() - 1).min() * 100,
    })
    keep = ["amfi_code", "scheme_name", "fund_house", "category", "sub_category",
            "plan", "risk_category", "expense_ratio_pct"]
    fund_metrics = (funds[keep].merge(perf, on="amfi_code", how="left")
                    .merge(metrics.reset_index(), on="amfi_code", how="left"))
    fund_metrics.round(2).to_csv(OUT_DIR / "dash_fund_metrics.csv", index=False)

    # 2. NAV of every fund rebased to 100 (full calendar, includes forward-filled days)
    nav_full = nav_all.pivot(index="nav_date", columns="amfi_code", values="nav")
    nav_rebased = (nav_full / nav_full.iloc[0] * 100).round(2)
    (nav_rebased.reset_index()
     .melt(id_vars="nav_date", var_name="amfi_code", value_name="nav_rebased")
     .to_csv(OUT_DIR / "dash_nav_rebased.csv", index=False))

    # 3. Benchmarks rebased to 100
    bw = bench.pivot(index="index_date", columns="index_name", values="close_value")
    bw = (bw / bw.iloc[0] * 100).round(2)
    (bw.reset_index()
     .melt(id_vars="index_date", var_name="index_name", value_name="index_rebased")
     .dropna().to_csv(OUT_DIR / "dash_benchmark_rebased.csv", index=False))

    # 4. Monthly SIP inflow next to the Nifty 50 month-end close
    nifty = bench[bench["index_name"] == "NIFTY50"].sort_values("index_date").copy()
    nifty["month"] = nifty["index_date"].dt.strftime("%Y-%m")
    nifty_m = nifty.groupby("month")["close_value"].last().rename("nifty50_close").reset_index()
    sip_nifty = sip.merge(nifty_m, on="month", how="left")
    sip_nifty.round(2).to_csv(OUT_DIR / "dash_sip_vs_nifty.csv", index=False)

    print("fund_metrics:", fund_metrics.shape, "| nav_rebased:", nav_rebased.shape,
          "| benchmarks:", list(bw.columns), "| sip_nifty:", sip_nifty.shape,
          "| nifty missing:", int(sip_nifty["nifty50_close"].isna().sum()))


if __name__ == "__main__":
    main()