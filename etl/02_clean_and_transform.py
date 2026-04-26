#!/usr/bin/env python3
"""
etl/02_clean_and_transform.py
──────────────────────────────
PURPOSE : Clean & standardise raw CSVs → data/clean/
          - Year normalisation
          - Null handling
          - Analysis string parsing
          - Sector classification
          - Computed columns (debt_to_equity, margins, etc.)

USAGE   : python etl/02_clean_and_transform.py
"""

import sys
from pathlib import Path
import pandas as pd
import numpy as np
from tabulate import tabulate

sys.path.insert(0, str(Path(__file__).parent.parent))
from etl.utils import (
    DATA_RAW, DATA_CLEAN, get_logger,
    clean_nulls, standardise_year_label,
    year_label_to_fiscal_year, year_label_to_sort_order,
    year_label_to_quarter, is_half_year,
    parse_analysis_string, safe_divide,
)

log = get_logger("02_clean")

# ─── Sector mapping for all 100 Nifty companies ───────────────────────────────
SECTOR_MAP = {
    # IT
    "TCS": "IT", "INFY": "IT", "WIPRO": "IT", "HCLTECH": "IT",
    "TECHM": "IT", "LTIM": "IT", "MPHASIS": "IT", "PERSISTENT": "IT",
    # Banking
    "HDFCBANK": "Banking", "ICICIBANK": "Banking", "AXISBANK": "Banking",
    "KOTAKBANK": "Banking", "SBIN": "Banking", "BANKBARODA": "Banking",
    "CANBK": "Banking", "INDUSINDBK": "Banking", "FEDERALBNK": "Banking",
    "IDFCFIRSTB": "Banking", "BANDHANBNK": "Banking", "PNB": "Banking",
    # NBFC
    "BAJFINANCE": "NBFC", "BAJAJFINSV": "NBFC", "CHOLAFIN": "NBFC",
    "MUTHOOTFIN": "NBFC", "HDFCLIFE": "NBFC",
    # Insurance
    "SBILIFE": "Insurance", "ICICIPRULI": "Insurance", "ICICIGI": "Insurance",
    "HDFCAMC": "Insurance",
    # Energy / Oil & Gas
    "RELIANCE": "Energy", "ONGC": "Energy", "BPCL": "Energy",
    "IOC": "Energy", "GAIL": "Energy", "HINDPETRO": "Energy",
    "ATGL": "Energy",
    # Power / Renewable
    "ADANIPOWER": "Power", "ADANIGREEN": "Power", "ADANIENSOL": "Power",
    "NTPC": "Power", "POWERGRID": "Power", "TATAPOWER": "Power",
    "NHPC": "Power", "SJVN": "Power",
    # Adani Group / Ports / Infra
    "ADANIENT": "Conglomerate", "ADANIPORTS": "Ports",
    "AMBUJACEM": "Cement",
    # Cement
    "ULTRACEMCO": "Cement", "SHREECEM": "Cement",
    # Pharma
    "SUNPHARMA": "Pharma", "DRREDDY": "Pharma", "CIPLA": "Pharma",
    "DIVISLAB": "Pharma", "TORNTPHARM": "Pharma", "ALKEM": "Pharma",
    "LUPIN": "Pharma", "AUROPHARMA": "Pharma",
    # Healthcare
    "APOLLOHOSP": "Healthcare", "MAXHEALTH": "Healthcare",
    "FORTIS": "Healthcare", "MEDANTA": "Healthcare",
    # FMCG / Consumer
    "HINDUNILVR": "FMCG", "ITC": "FMCG", "NESTLEIND": "FMCG",
    "BRITANNIA": "FMCG", "DABUR": "FMCG", "MARICO": "FMCG",
    "GODREJCP": "FMCG", "COLPAL": "FMCG",
    # Auto
    "BAJAJ-AUTO": "Auto", "MARUTI": "Auto", "TATAMOTORS": "Auto",
    "M&M": "Auto", "HEROMOTOCO": "Auto", "EICHERMOT": "Auto",
    "TVSMOTOR": "Auto", "BOSCHLTD": "Auto",
    # Paints
    "ASIANPAINT": "Paints", "BERGEPAINT": "Paints",
    # Capital Goods / Defence
    "BEL": "Capital Goods", "BHEL": "Capital Goods", "ABB": "Capital Goods",
    "SIEMENS": "Capital Goods", "HAVELLS": "Capital Goods",
    "CUMMINSIND": "Capital Goods",
    # Telecom
    "BHARTIARTL": "Telecom", "IDEA": "Telecom",
    # Finance / Holding
    "BAJAJHLDNG": "Holding Company",
    # Metals
    "TATASTEEL": "Metals", "JSWSTEEL": "Metals", "HINDALCO": "Metals",
    "COALINDIA": "Metals", "VEDL": "Metals", "SAIL": "Metals",
    # Real Estate
    "DLF": "Real Estate", "GODREJPROP": "Real Estate",
    # Others
    "LT": "Engineering", "ULTRACEMCO": "Cement",
    "TITAN": "Consumer Goods", "PIDILITIND": "Specialty Chemicals",
    "DMART": "Retail", "NYKAA": "Retail", "ZOMATO": "Internet",
    "PAYTM": "Internet",
}


# ─── Cleaners ─────────────────────────────────────────────────────────────────

def clean_companies(df: pd.DataFrame) -> pd.DataFrame:
    df = clean_nulls(df.copy())
    df["company_name"] = df["company_name"].str.strip().str.replace(r"[\r\n]+", " ", regex=True)
    df["sector"] = df["company_id"].map(SECTOR_MAP).fillna("Other")

    numeric_cols = ["face_value", "book_value", "roce_percentage", "roe_percentage"]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def clean_analysis(df: pd.DataFrame) -> pd.DataFrame:
    df = clean_nulls(df.copy())
    rows = []
    for _, row in df.iterrows():
        company_id = row.get("company_id")
        for col in ["compounded_sales_growth", "compounded_profit_growth",
                    "stock_price_cagr", "roe"]:
            if col not in row:
                continue
            period, value = parse_analysis_string(str(row[col]))
            if period:
                rows.append({
                    "company_id":   company_id,
                    "metric":       col,
                    "period_label": period,
                    "value_pct":    value,
                })

    clean = pd.DataFrame(rows)

    # Pivot to wide: one row per (company_id, period_label)
    if clean.empty:
        return clean

    pivot = clean.pivot_table(
        index=["company_id", "period_label"],
        columns="metric",
        values="value_pct",
        aggfunc="first",
    ).reset_index()
    pivot.columns.name = None
    pivot = pivot.rename(columns={
        "compounded_sales_growth":  "compounded_sales_growth_pct",
        "compounded_profit_growth": "compounded_profit_growth_pct",
        "stock_price_cagr":         "stock_price_cagr_pct",
        "roe":                      "roe_pct",
    })
    return pivot


def _add_year_cols(df: pd.DataFrame) -> pd.DataFrame:
    """Add year_label_std, fiscal_year, sort_order, quarter, is_half_year."""
    df["year_label_std"] = df["year"].apply(standardise_year_label)
    df["fiscal_year"]    = df["year_label_std"].apply(year_label_to_fiscal_year)
    df["sort_order"]     = df["year_label_std"].apply(year_label_to_sort_order)
    df["quarter"]        = df["year_label_std"].apply(year_label_to_quarter)
    df["is_ttm"]         = df["year_label_std"] == "TTM"
    df["is_half_year"]   = df["year_label_std"].apply(is_half_year)
    return df


def clean_balancesheet(df: pd.DataFrame) -> pd.DataFrame:
    df = clean_nulls(df.copy())
    df = _add_year_cols(df)
    num_cols = ["equity_capital", "reserves", "borrowings", "other_liabilities",
                "total_liabilities", "fixed_assets", "cwip", "investments",
                "other_asset", "total_assets"]
    for col in num_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Computed columns
    net_worth          = df["equity_capital"].fillna(0) + df["reserves"].fillna(0)
    df["debt_to_equity"] = safe_divide(df["borrowings"].values, net_worth.values)
    df["equity_ratio"]   = safe_divide(net_worth.values, df["total_assets"].fillna(0).values)
    return df


def clean_profitandloss(df: pd.DataFrame) -> pd.DataFrame:
    df = clean_nulls(df.copy())
    df = _add_year_cols(df)
    num_cols = ["sales", "expenses", "operating_profit", "opm_percentage",
                "other_income", "interest", "depreciation",
                "profit_before_tax", "tax_percentage", "net_profit",
                "eps", "dividend_payout"]
    for col in num_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df["net_profit_margin_pct"] = safe_divide(
        df["net_profit"].values, df["sales"].values) * 100
    df["expense_ratio_pct"] = safe_divide(
        df["expenses"].values, df["sales"].values) * 100
    df["interest_coverage"] = safe_divide(
        df["operating_profit"].values, df["interest"].values)
    return df


def clean_cashflow(df: pd.DataFrame) -> pd.DataFrame:
    df = clean_nulls(df.copy())
    df = _add_year_cols(df)
    num_cols = ["operating_activity", "investing_activity",
                "financing_activity", "net_cash_flow"]
    for col in num_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df["free_cash_flow"] = (
        df["operating_activity"].fillna(0) + df["investing_activity"].fillna(0)
    )
    return df


def clean_prosandcons(df: pd.DataFrame) -> pd.DataFrame:
    df = clean_nulls(df.copy())
    rows = []
    for _, row in df.iterrows():
        cid = row.get("company_id")
        if pd.notna(row.get("pros")):
            rows.append({"company_id": cid, "is_pro": True,
                         "insight_text": str(row["pros"]).strip(), "source": "MANUAL"})
        if pd.notna(row.get("cons")):
            rows.append({"company_id": cid, "is_pro": False,
                         "insight_text": str(row["cons"]).strip(), "source": "MANUAL"})
    return pd.DataFrame(rows)


def clean_documents(df: pd.DataFrame) -> pd.DataFrame:
    df = clean_nulls(df.copy())
    df["year"] = pd.to_numeric(df.get("year", df.get("Year", None)), errors="coerce")
    df = df.dropna(subset=["year"])
    df["year"] = df["year"].astype(int)
    url_col = "annual_report" if "annual_report" in df.columns else "Annual_Report"
    if url_col in df.columns:
        df = df.rename(columns={url_col: "report_url"})
    return df[["company_id", "year", "report_url"]]


# ─── Main ─────────────────────────────────────────────────────────────────────

CLEANERS = {
    "companies":     clean_companies,
    "analysis":      clean_analysis,
    "balancesheet":  clean_balancesheet,
    "profitandloss": clean_profitandloss,
    "cashflow":      clean_cashflow,
    "prosandcons":   clean_prosandcons,
    "documents":     clean_documents,
}


def run():
    log.info("=" * 60)
    log.info("STEP 02 — Clean & Transform")
    log.info("=" * 60)

    # Save sector mapping file
    sector_df = pd.DataFrame(
        [{"company_id": k, "sector": v} for k, v in SECTOR_MAP.items()]
    )
    sector_df.to_csv(DATA_CLEAN / "sector_mapping.csv", index=False)
    log.info(f"\nSector mapping saved ({len(sector_df)} companies)")

    summary = []
    for table_name, cleaner in CLEANERS.items():
        raw_path = DATA_RAW / f"{table_name}.csv"
        if not raw_path.exists():
            log.warning(f"  ⚠  {table_name}.csv not found in data/raw/ — skipping")
            summary.append((table_name, 0, "SKIPPED"))
            continue

        log.info(f"\n[{table_name}]")
        raw_df = pd.read_csv(raw_path, dtype=str, low_memory=False)
        log.info(f"  Raw  : {len(raw_df):,} rows")

        try:
            clean_df = cleaner(raw_df)
            out_path = DATA_CLEAN / f"{table_name}.csv"
            clean_df.to_csv(out_path, index=False, encoding="utf-8")
            log.info(f"  Clean: {len(clean_df):,} rows → {out_path.name}")
            summary.append((table_name, len(clean_df), "OK"))
        except Exception as e:
            log.error(f"  ✗  {e}", exc_info=True)
            summary.append((table_name, 0, f"ERROR: {e}"))

    log.info("\n" + "=" * 60)
    log.info("CLEAN SUMMARY")
    log.info("=" * 60)
    print(tabulate(summary, headers=["Table", "Clean Rows", "Status"], tablefmt="simple"))
    log.info("Step 02 complete.\n")


if __name__ == "__main__":
    run()