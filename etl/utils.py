"""
etl/utils.py — Shared utilities for all ETL scripts.
"""

import os
import re
import logging
from pathlib import Path
from typing import Optional

import pandas as pd
import numpy as np
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

# ─── Paths ────────────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).parent.parent
DATA_SOURCE  = PROJECT_ROOT / "data" / "source"
DATA_RAW     = PROJECT_ROOT / "data" / "raw"
DATA_CLEAN   = PROJECT_ROOT / "data" / "clean"

for _d in (DATA_SOURCE, DATA_RAW, DATA_CLEAN):
    _d.mkdir(parents=True, exist_ok=True)

# ─── Logging ──────────────────────────────────────────────────────────────────
def get_logger(name: str) -> logging.Logger:
    load_dotenv(PROJECT_ROOT / "config" / ".env")
    logger = logging.getLogger(name)
    if not logger.handlers:
        fmt = logging.Formatter(
            "%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        logger.addHandler(sh)
        logger.setLevel(logging.INFO)
    return logger


# ─── DB Engine ────────────────────────────────────────────────────────────────
def get_engine():
    load_dotenv(PROJECT_ROOT / "config" / ".env")
    url = (
        f"postgresql+psycopg2://"
        f"{os.getenv('DB_USER','b100user')}:{os.getenv('DB_PASSWORD','b100pass')}"
        f"@{os.getenv('DB_HOST','localhost')}:{os.getenv('DB_PORT','5432')}"
        f"/{os.getenv('DB_NAME','b100intel')}"
    )
    return create_engine(url, pool_pre_ping=True, echo=False)


# ─── Year Standardisation ─────────────────────────────────────────────────────
_MONTH_MAP = {
    "jan": "Jan", "feb": "Feb", "mar": "Mar", "apr": "Apr",
    "may": "May", "jun": "Jun", "jul": "Jul", "aug": "Aug",
    "sep": "Sep", "oct": "Oct", "nov": "Nov", "dec": "Dec",
}

_SORT_MONTH = {
    "Mar": 3,  "Jun": 6,  "Sep": 9,  "Dec": 12,
    "Jan": 1,  "Feb": 2,  "Apr": 4,  "May": 5,
    "Jul": 7,  "Aug": 8,  "Oct": 10, "Nov": 11,
}


def standardise_year_label(raw: str) -> Optional[str]:
    """
    'Mar-24'   → 'Mar 2024'
    'Mar 2024' → 'Mar 2024'
    'Mar 2013' → 'Mar 2013'
    'TTM'      → 'TTM'
    'Sep 2024' → 'Sep 2024'
    Returns None for unparseable values.
    """
    if pd.isna(raw):
        return None
    raw = str(raw).strip()
    if raw.upper() in ("TTM", "LTM"):
        return "TTM"
    # "Mon-YY" → "Mon 20YY"
    m = re.match(r"^([A-Za-z]{3})[-\s](\d{2})$", raw)
    if m:
        mon, yy = m.group(1).capitalize(), m.group(2)
        yr = int("20" + yy) if int(yy) <= 30 else int("19" + yy)
        return f"{_MONTH_MAP.get(mon.lower(), mon)} {yr}"
    # "Mon YYYY" or "Mon-YYYY"
    m = re.match(r"^([A-Za-z]{3})[-\s](\d{4})$", raw)
    if m:
        mon = m.group(1).capitalize()
        return f"{_MONTH_MAP.get(mon.lower(), mon)} {m.group(2)}"
    return None


def year_label_to_fiscal_year(label) -> Optional[int]:
    if label is None or (not isinstance(label, str)):
        return None
    if label == "TTM":
        return None
    m = re.search(r"(\d{4})", label)
    return int(m.group(1)) if m else None


def year_label_to_sort_order(label) -> int:
    """Higher sort_order = more recent. TTM gets highest. None → 0."""
    if label is None or (not isinstance(label, str)):
        return 0
    if label == "TTM":
        return 999999
    m = re.match(r"([A-Za-z]{3})\s(\d{4})", label)
    if m:
        yr  = int(m.group(2))
        mon = _SORT_MONTH.get(m.group(1), 0)
        return yr * 100 + mon
    return 0


def year_label_to_quarter(label) -> str:
    if label is None or (not isinstance(label, str)):
        return "Q4"
    if label == "TTM":
        return "TTM"
    m = re.match(r"([A-Za-z]{3})\s(\d{4})", label)
    if not m:
        return "Q4"
    mon = _SORT_MONTH.get(m.group(1), 12)
    q   = {3: "Q4", 6: "Q1", 9: "Q2", 12: "Q3"}.get(mon, "Q4")
    return q


def is_half_year(label) -> bool:
    """Sep entries are half-year results for Indian fiscal (Apr-Sep)."""
    if label is None or (not isinstance(label, str)):
        return False
    return bool(re.match(r"Sep\s\d{4}", label))


# ─── Null Cleaning ────────────────────────────────────────────────────────────
def clean_nulls(df: pd.DataFrame) -> pd.DataFrame:
    return df.replace(
        to_replace=["NULL", "Null", "null", "None", "none", "NA", "N/A", ""],
        value=np.nan,
    )


# ─── Analysis String Parsing ──────────────────────────────────────────────────
_PERIOD_ALIASES = {
    "10 years": "10Y", "10 year": "10Y",
    "5 years":  "5Y",  "5 year":  "5Y",
    "3 years":  "3Y",  "3 year":  "3Y",
    "ttm":      "TTM",
    "1 year":   "TTM", "last year": "TTM",
}


def parse_analysis_string(raw: str) -> tuple[Optional[str], Optional[float]]:
    """
    '10 Years: 11%' → ('10Y', 11.0)
    '5 Years:   8%' → ('5Y', 8.0)
    'TTM:      -3%' → ('TTM', -3.0)
    """
    if pd.isna(raw):
        return None, None
    raw = str(raw).strip()
    m = re.match(r"^(.*?):\s*([-\d.]+)%", raw, re.IGNORECASE)
    if not m:
        return None, None
    period_raw = m.group(1).strip().lower()
    value      = float(m.group(2))
    period     = _PERIOD_ALIASES.get(period_raw, period_raw.upper())
    return period, value


# ─── Upsert Helper ────────────────────────────────────────────────────────────
def upsert_df(df: pd.DataFrame, table: str, conflict_cols: list[str], engine) -> int:
    """
    Naive upsert: delete matching rows then insert.
    Safe for moderate data sizes (< 100k rows per call).
    """
    if df.empty:
        return 0
    with engine.begin() as conn:
        # Build WHERE clause for conflict columns
        where = " AND ".join(f"{c} = :{c}" for c in conflict_cols)
        for _, row in df.iterrows():
            params = {c: row[c] for c in conflict_cols}
            conn.execute(text(f"DELETE FROM {table} WHERE {where}"), params)
        df.to_sql(table, conn, if_exists="append", index=False, method="multi")
    return len(df)


def safe_divide(a, b):
    """Element-wise safe division returning NaN on zero denominator."""
    with np.errstate(divide="ignore", invalid="ignore"):
        result = np.where(b != 0, a / b, np.nan)
    return result