#!/usr/bin/env python3
"""
etl/01_extract_from_excel.py
────────────────────────────
PURPOSE : Read the 7 source Excel files from data/source/ and save each
          table as a clean CSV in data/raw/.

USAGE   : python etl/01_extract_from_excel.py
"""

import sys
from pathlib import Path
import pandas as pd
from tabulate import tabulate

sys.path.insert(0, str(Path(__file__).parent.parent))
from etl.utils import DATA_SOURCE, DATA_RAW, get_logger

log = get_logger("01_extract")

# ─── Table configuration ──────────────────────────────────────────────────────
TABLES = {
    "companies":      {"file": "companies.xlsx",     "index_col": "id"},
    "analysis":       {"file": "analysis.xlsx",      "index_col": "id"},
    "balancesheet":   {"file": "balancesheet.xlsx",  "index_col": "id"},
    "profitandloss":  {"file": "profitandloss.xlsx", "index_col": "id"},
    "cashflow":       {"file": "cashflow.xlsx",      "index_col": "id"},
    "prosandcons":    {"file": "prosandcons.xlsx",    "index_col": "id"},
    "documents":      {"file": "documents.xlsx",     "index_col": "id"},
}


def extract_table(table_name: str, cfg: dict) -> pd.DataFrame:
    src_path = DATA_SOURCE / cfg["file"]
    if not src_path.exists():
        log.warning(f"  ⚠  Source file not found: {src_path}")
        return pd.DataFrame()

    log.info(f"  Reading {cfg['file']} …")
    try:
        df = pd.read_excel(src_path, dtype=str, engine="openpyxl",header=1)
    except Exception as e:
        log.error(f"  ✗  Failed to read {cfg['file']}: {e}")
        return pd.DataFrame()

    # Normalise column names: lowercase, strip whitespace
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]

    # Companies table: id column is the symbol (e.g. 'ABB')
    if table_name == "companies" and "id" in df.columns:
        df = df.rename(columns={"id": "company_id"})

    log.info(f"     → {len(df):,} rows × {len(df.columns)} cols")
    return df


def run():
    log.info("=" * 60)
    log.info("STEP 01 — Extract from Excel")
    log.info("=" * 60)

    summary = []
    for table_name, cfg in TABLES.items():
        log.info(f"\n[{table_name}]")
        df = extract_table(table_name, cfg)
        if df.empty:
            summary.append((table_name, 0, 0, "SKIPPED"))
            continue

        out_path = DATA_RAW / f"{table_name}.csv"
        df.to_csv(out_path, index=False, encoding="utf-8")
        log.info(f"     ✓  Saved → {out_path.relative_to(Path.cwd()) if out_path.is_relative_to(Path.cwd()) else out_path}")
        summary.append((table_name, len(df), len(df.columns), "OK"))

    log.info("\n" + "=" * 60)
    log.info("EXTRACTION SUMMARY")
    log.info("=" * 60)
    print(tabulate(summary, headers=["Table", "Rows", "Cols", "Status"], tablefmt="simple"))
    log.info("Step 01 complete.\n")


if __name__ == "__main__":
    run()