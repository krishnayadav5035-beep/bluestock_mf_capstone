"""Day 1 - Fetch live NAV history from the mfapi.in REST API.

Downloads the full NAV history for each scheme code and saves one raw CSV per
scheme to data/raw/live_nav_<code>.csv  (columns: amfi_code, scheme_name, date, nav).

Usage:
    python scripts/live_nav_fetch.py                     # the 5 default Bluechip schemes
    python scripts/live_nav_fetch.py --codes 125497 119551
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = PROJECT_ROOT / "data" / "raw"
API_URL = "https://api.mfapi.in/mf/{code}"
REQUEST_TIMEOUT_SEC = 30
PAUSE_BETWEEN_CALLS_SEC = 0.5

# Schemes named in the Day 1 task list
DEFAULT_CODES = {
    "119551": "SBI Bluechip",
    "120503": "ICICI Pru Bluechip",
    "118632": "Nippon India Large Cap",
    "119092": "Axis Bluechip",
    "120841": "Kotak Bluechip",
}

log = logging.getLogger("live_nav_fetch")


def build_session() -> requests.Session:
    """HTTP session that retries transient failures with exponential backoff."""
    retry = Retry(
        total=4,
        backoff_factor=1.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers["User-Agent"] = "bluestock-mf-capstone/1.0"
    return session


def parse_response(payload: object, code: str) -> pd.DataFrame:
    """Turn the mfapi.in JSON payload into a clean DataFrame. Raises ValueError if malformed."""
    if not isinstance(payload, dict) or not payload.get("data"):
        raise ValueError(f"unexpected or empty response for {code}")
    meta = payload.get("meta") or {}
    df = pd.DataFrame(payload["data"])
    if not {"date", "nav"} <= set(df.columns):
        raise ValueError(f"response for {code} is missing date/nav fields")
    df["date"] = pd.to_datetime(df["date"], format="%d-%m-%Y", errors="coerce")
    df["nav"] = pd.to_numeric(df["nav"], errors="coerce")
    df = (
        df.dropna(subset=["date", "nav"])
        .drop_duplicates("date")
        .sort_values("date")
        .reset_index(drop=True)
    )
    if df.empty:
        raise ValueError(f"no valid NAV rows for {code}")
    df.insert(0, "scheme_name", meta.get("scheme_name", ""))
    df.insert(0, "amfi_code", str(code))
    return df[["amfi_code", "scheme_name", "date", "nav"]]


def fetch_nav(session: requests.Session, code: str) -> pd.DataFrame:
    response = session.get(API_URL.format(code=code), timeout=REQUEST_TIMEOUT_SEC)
    response.raise_for_status()
    return parse_response(response.json(), code)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--codes", nargs="+", default=list(DEFAULT_CODES))
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    session = build_session()
    failed: list[str] = []

    for i, code in enumerate(args.codes):
        if i:
            time.sleep(PAUSE_BETWEEN_CALLS_SEC)
        try:
            df = fetch_nav(session, code)
        except (requests.RequestException, ValueError) as exc:
            log.error("scheme %s failed: %s", code, exc)
            failed.append(code)
            continue
        out_path = args.out_dir / f"live_nav_{code}.csv"
        df.to_csv(out_path, index=False, date_format="%Y-%m-%d")
        log.info("scheme %s: %d rows (%s to %s) -> %s", code, len(df),
                 df["date"].min().date(), df["date"].max().date(), out_path.name)

    if failed:
        log.error("failed schemes: %s", ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
