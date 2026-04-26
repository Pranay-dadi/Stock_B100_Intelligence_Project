#!/usr/bin/env python3
"""
etl/03_load_to_warehouse.py
────────────────────────────
PURPOSE : Load clean CSVs into the PostgreSQL star schema warehouse.
          Runs idempotently (upsert / delete+insert).
          Load order: dims first, then facts.

USAGE   : python etl/03_load_to_warehouse.py
"""

import sys
from pathlib import Path
import pandas as pd
import numpy as np
from sqlalchemy import text
from tabulate import tabulate

sys.path.insert(0, str(Path(__file__).parent.parent))
from etl.utils import (
    DATA_CLEAN, get_logger, get_engine,
    standardise_year_label,
    year_label_to_fiscal_year, year_label_to_sort_order,
    year_label_to_quarter, is_half_year,
)

log = get_logger("03_load")


# ─── Helpers ──────────────────────────────────────────────────────────────────

def load_csv(name: str) -> pd.DataFrame:
    path = DATA_CLEAN / f"{name}.csv"
    if not path.exists():
        log.warning(f"  ⚠  {name}.csv not in data/clean/ — skipping")
        return pd.DataFrame()
    return pd.read_csv(path, low_memory=False)


def table_count(conn, table: str) -> int:
    row = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).fetchone()
    return row[0] if row else 0


def upsert(df: pd.DataFrame, table: str, conflict_cols: list, conn):
    if df.empty:
        return 0
    cols        = ", ".join(df.columns)
    placeholders = ", ".join(f":{c}" for c in df.columns)
    conflict_str = ", ".join(conflict_cols)
    update_str   = ", ".join(
        f"{c} = EXCLUDED.{c}" for c in df.columns if c not in conflict_cols
    )
    sql = (
        f"INSERT INTO {table} ({cols}) VALUES ({placeholders}) "
        f"ON CONFLICT ({conflict_str}) DO UPDATE SET {update_str}"
    )
    # KEY FIX: astype(object) lets pandas hold real None values (not NaN)
    # so NaN → None is preserved through to_dict → psycopg2 → PostgreSQL NULL
    records = (
        df.astype(object)
          .where(pd.notna(df), other=None)
          .to_dict(orient="records")
    )
    conn.execute(text(sql), records)
    return len(records)


# ─── Dimension loaders ────────────────────────────────────────────────────────

def load_dim_sector(conn):
    df = load_csv("sector_mapping")
    if df.empty:
        return
    sectors = df["sector"].dropna().unique()
    sector_rows = [
        {"sector_name": s,
         "sector_code": s.upper().replace(" ", "_")[:20],
         "description": None}
        for s in sorted(sectors)
    ]
    n = upsert(pd.DataFrame(sector_rows), "dim_sector", ["sector_name"], conn)
    log.info(f"  dim_sector   : {n} rows")


def load_dim_year(conn):
    labels = set()
    for tbl in ["balancesheet", "profitandloss", "cashflow"]:
        df = load_csv(tbl)
        if df.empty or "year_label_std" not in df.columns:
            continue
        labels.update(df["year_label_std"].dropna().unique())

    rows = []
    for lbl in sorted(labels, key=year_label_to_sort_order):
        fy = year_label_to_fiscal_year(lbl)
        rows.append({
            "year_label":   lbl,
            "fiscal_year":  int(fy) if fy is not None else None,   # Python int or None
            "quarter":      year_label_to_quarter(lbl),
            "is_ttm":       bool(lbl == "TTM"),
            "is_half_year": bool(is_half_year(lbl)),
            "sort_order":   int(year_label_to_sort_order(lbl)),     # Python int
        })

    dim_df = pd.DataFrame(rows).drop_duplicates(subset=["year_label"])
    n = upsert(dim_df, "dim_year", ["year_label"], conn)
    log.info(f"  dim_year     : {n} rows")


def load_dim_company(conn):
    df = load_csv("companies")
    if df.empty:
        return

    sectors    = pd.read_sql("SELECT sector_id, sector_name FROM dim_sector", conn)
    sector_map = dict(zip(sectors["sector_name"], sectors["sector_id"]))

    sector_df  = load_csv("sector_mapping")
    sym_sector = dict(zip(sector_df["company_id"], sector_df["sector"])) if not sector_df.empty else {}

    id_col  = "company_id" if "company_id" in df.columns else "id"
    comp_df = pd.DataFrame({
        "symbol":        df[id_col].str.strip(),
        "company_name":  df.get("company_name", df.get("name", "")),
        "sector_id":     df[id_col].str.strip().map(sym_sector).map(sector_map),
        "company_logo":  df.get("company_logo"),
        "website":       df.get("website"),
        "nse_url":       df.get("nse_profile"),
        "bse_url":       df.get("bse_profile"),
        "face_value":    pd.to_numeric(df.get("face_value"),      errors="coerce"),
        "book_value":    pd.to_numeric(df.get("book_value"),      errors="coerce"),
        "roce_pct":      pd.to_numeric(df.get("roce_percentage"), errors="coerce"),
        "roe_pct":       pd.to_numeric(df.get("roe_percentage"),  errors="coerce"),
        "about_company": df.get("about_company"),
    })
    comp_df = comp_df.dropna(subset=["symbol"])
    n = upsert(comp_df, "dim_company", ["symbol"], conn)
    log.info(f"  dim_company  : {n} rows")


# ─── Fact loaders ─────────────────────────────────────────────────────────────

def _get_year_id_map(conn) -> dict:
    rows = conn.execute(text("SELECT year_label, year_id FROM dim_year")).fetchall()
    return {r[0]: r[1] for r in rows}


def _get_valid_symbols(conn) -> set:
    """Return set of symbols that exist in dim_company — FK safe."""
    rows = conn.execute(text("SELECT symbol FROM dim_company")).fetchall()
    return {r[0] for r in rows}


def load_fact_profit_loss(conn, year_map: dict, valid_symbols: set):
    df = load_csv("profitandloss")
    if df.empty:
        return

    df["year_id"] = df["year_label_std"].map(year_map)
    df = df.dropna(subset=["company_id", "year_id"])
    df = df.rename(columns={
        "company_id":      "symbol",
        "opm_percentage":  "opm_pct",
        "tax_percentage":  "tax_pct",
        "dividend_payout": "dividend_payout_pct",
    })
    df = df[df["symbol"].isin(valid_symbols)]  # FK guard

    keep = ["symbol", "year_id", "sales", "expenses", "operating_profit", "opm_pct",
            "other_income", "interest", "depreciation", "profit_before_tax",
            "tax_pct", "net_profit", "eps", "dividend_payout_pct"]
    keep = [c for c in keep if c in df.columns]
    df   = df[keep].copy()

    for col in keep[2:]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["year_id"] = df["year_id"].astype(float).astype("Int64")

    n = upsert(df, "fact_profit_loss", ["symbol", "year_id"], conn)
    log.info(f"  fact_profit_loss  : {n} rows")


def load_fact_balance_sheet(conn, year_map: dict, valid_symbols: set):
    df = load_csv("balancesheet")
    if df.empty:
        return

    df["year_id"] = df["year_label_std"].map(year_map)
    df = df.dropna(subset=["company_id", "year_id"])
    df = df.rename(columns={"company_id": "symbol", "other_asset": "other_assets"})
    df = df[df["symbol"].isin(valid_symbols)]  # FK guard

    keep = ["symbol", "year_id", "equity_capital", "reserves", "borrowings",
            "other_liabilities", "total_liabilities", "fixed_assets", "cwip",
            "investments", "other_assets", "total_assets"]
    keep = [c for c in keep if c in df.columns]
    df   = df[keep].copy()

    for col in keep[2:]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["year_id"] = df["year_id"].astype(float).astype("Int64")

    n = upsert(df, "fact_balance_sheet", ["symbol", "year_id"], conn)
    log.info(f"  fact_balance_sheet: {n} rows")


def load_fact_cash_flow(conn, year_map: dict, valid_symbols: set):
    df = load_csv("cashflow")
    if df.empty:
        return

    df["year_id"] = df["year_label_std"].map(year_map)
    df = df.dropna(subset=["company_id", "year_id"])
    df = df.rename(columns={"company_id": "symbol"})
    df = df[df["symbol"].isin(valid_symbols)]  # FK guard

    keep = ["symbol", "year_id", "operating_activity", "investing_activity",
            "financing_activity", "net_cash_flow"]
    keep = [c for c in keep if c in df.columns]
    df   = df[keep].copy()

    for col in keep[2:]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["year_id"] = df["year_id"].astype(float).astype("Int64")

    n = upsert(df, "fact_cash_flow", ["symbol", "year_id"], conn)
    log.info(f"  fact_cash_flow    : {n} rows")


def load_fact_analysis(conn, valid_symbols: set):   # ← add valid_symbols param
    df = load_csv("analysis")
    if df.empty:
        return

    df   = df.rename(columns={"company_id": "symbol"})
    keep = ["symbol", "period_label", "compounded_sales_growth_pct",
            "compounded_profit_growth_pct", "stock_price_cagr_pct", "roe_pct"]
    keep = [c for c in keep if c in df.columns]
    df   = df[keep].dropna(subset=["symbol", "period_label"]).copy()
    df   = df[df["symbol"].isin(valid_symbols)]  # ← FK guard (same as other loaders)

    for col in keep[2:]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    n = upsert(df, "fact_analysis", ["symbol", "period_label"], conn)
    log.info(f"  fact_analysis     : {n} rows")


def load_fact_pros_cons(conn, valid_symbols: set):   # ← add valid_symbols param
    df = load_csv("prosandcons")
    if df.empty:
        return

    df = df.rename(columns={"company_id": "symbol"})
    df = df.dropna(subset=["symbol", "insight_text"])
    df = df[df["symbol"].isin(valid_symbols)]  # ← FK guard
    df["confidence"] = 1.0

    keep = ["symbol", "is_pro", "insight_text", "source", "confidence"]
    df   = df[keep]

    for sym in df["symbol"].unique().tolist():
        conn.execute(
            text("DELETE FROM fact_pros_cons WHERE symbol = :s AND source = 'MANUAL'"),
            {"s": sym}
        )

    df.to_sql("fact_pros_cons", conn, if_exists="append", index=False, method="multi")
    log.info(f"  fact_pros_cons    : {len(df)} rows")


def load_dim_document(conn, valid_symbols: set):   # ← add valid_symbols param
    df = load_csv("documents")
    if df.empty:
        return
    df = df.rename(columns={"company_id": "symbol"})
    df = df.dropna(subset=["symbol", "year"])
    df = df[df["symbol"].isin(valid_symbols)]  # ← FK guard
    n  = upsert(df, "dim_document", ["symbol", "year"], conn)
    log.info(f"  dim_document      : {n} rows")


# ─── Data Quality Checks ──────────────────────────────────────────────────────

def run_dq_checks(conn):
    checks = [
        ("dim_company row count",
         "SELECT COUNT(*) FROM dim_company", "> 0"),
        ("dim_year row count",
         "SELECT COUNT(*) FROM dim_year", "> 0"),
        ("Orphan P&L rows",
         "SELECT COUNT(*) FROM fact_profit_loss pl "
         "LEFT JOIN dim_company dc ON pl.symbol = dc.symbol "
         "WHERE dc.symbol IS NULL", "= 0"),
        ("Orphan BS rows",
         "SELECT COUNT(*) FROM fact_balance_sheet bs "
         "LEFT JOIN dim_company dc ON bs.symbol = dc.symbol "
         "WHERE dc.symbol IS NULL", "= 0"),
        ("NULL sales in P&L (non-TTM)",
         "SELECT COUNT(*) FROM fact_profit_loss pl "
         "JOIN dim_year dy ON pl.year_id = dy.year_id "
         "WHERE pl.sales IS NULL AND dy.is_ttm = FALSE", "< 50"),
        ("Companies with no P&L",
         "SELECT COUNT(*) FROM dim_company dc "
         "LEFT JOIN fact_profit_loss pl ON dc.symbol = pl.symbol "
         "WHERE pl.symbol IS NULL", "< 20"),
    ]
    results = []
    for name, sql, expectation in checks:
        val      = conn.execute(text(sql)).fetchone()[0]
        op, thresh = expectation.split()
        thresh   = int(thresh)
        passed   = (val > thresh if op == ">" else
                    val == thresh if op == "==" or op == "=" else
                    val < thresh if op == "<" else 
                    False)
        results.append((name, val, expectation, "✓ PASS" if passed else "✗ FAIL"))

    log.info("\n" + "=" * 60)
    log.info("DATA QUALITY CHECKS")
    log.info("=" * 60)
    print(tabulate(results, headers=["Check", "Value", "Expectation", "Result"],
                   tablefmt="simple"))


# ─── Main ─────────────────────────────────────────────────────────────────────

def run():
    log.info("=" * 60)
    log.info("STEP 03 — Load to Warehouse")
    log.info("=" * 60)

    engine = get_engine()

    with engine.begin() as conn:
        log.info("\n── Dimensions ──")
        load_dim_sector(conn)
        load_dim_year(conn)
        load_dim_company(conn)

        log.info("\n── Facts ──")
        year_map      = _get_year_id_map(conn)
        valid_symbols = _get_valid_symbols(conn)
        log.info(f"  year_map loaded: {len(year_map)} periods")
        log.info(f"  valid symbols  : {len(valid_symbols)}")

        load_fact_profit_loss(conn, year_map, valid_symbols)
        load_fact_balance_sheet(conn, year_map, valid_symbols)
        load_fact_cash_flow(conn, year_map, valid_symbols)
        load_fact_analysis(conn, valid_symbols)
        load_fact_pros_cons(conn, valid_symbols)
        load_dim_document(conn, valid_symbols)

        log.info("\n── Final Row Counts ──")
        tables = ["dim_company", "dim_year", "dim_sector",
                  "fact_profit_loss", "fact_balance_sheet",
                  "fact_cash_flow", "fact_analysis",
                  "fact_pros_cons", "dim_document"]
        counts = [(t, table_count(conn, t)) for t in tables]
        print(tabulate(counts, headers=["Table", "Rows"], tablefmt="simple"))

        run_dq_checks(conn)

    log.info("\nStep 03 complete.\n")


if __name__ == "__main__":
    run()