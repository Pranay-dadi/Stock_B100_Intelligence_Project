#!/usr/bin/env python3
"""
ml/04_ml_scoring.py
────────────────────
PURPOSE : Compute a composite financial health score (0–100) per company
          using a weighted multi-factor model. Writes results to fact_ml_scores.

SCORING DIMENSIONS (weights sum to 1.0):
  profitability  0.25  — margins, ROCE, ROE
  growth         0.20  — sales & profit CAGR
  leverage       0.20  — D/E, interest coverage
  cashflow       0.20  — FCF quality, cash conversion
  dividend       0.05  — payout consistency
  trend          0.10  — margin & profit trend (last 3Y vs prior 3Y)

USAGE : python ml/04_ml_scoring.py
"""

import sys
import warnings
from pathlib import Path
from datetime import datetime, timezone

# Suppress RuntimeWarning from nanmean on empty slices — expected for sparse data
warnings.filterwarnings("ignore", category=RuntimeWarning, message="Mean of empty slice")
warnings.filterwarnings("ignore", category=RuntimeWarning, message="Degrees of freedom")

import numpy as np
import pandas as pd
from sklearn.preprocessing import MinMaxScaler
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).parent.parent))
from etl.utils import get_engine, get_logger

log = get_logger("04_ml_scoring")

WEIGHTS = {
    "profitability": 0.25,
    "growth":        0.20,
    "leverage":      0.20,
    "cashflow":      0.20,
    "dividend":      0.05,
    "trend":         0.10,
}

assert abs(sum(WEIGHTS.values()) - 1.0) < 1e-6


# ─── Data Fetching ────────────────────────────────────────────────────────────

def fetch_data(engine) -> dict[str, pd.DataFrame]:
    with engine.connect() as conn:
        pl = pd.read_sql("""
            SELECT pl.symbol, dy.fiscal_year, dy.sort_order,
                   pl.sales, pl.net_profit, pl.opm_pct,
                   pl.interest_coverage, pl.net_profit_margin_pct,
                   pl.eps, pl.dividend_payout_pct, pl.interest
            FROM fact_profit_loss pl
            JOIN dim_year dy ON pl.year_id = dy.year_id
            WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
            ORDER BY pl.symbol, dy.sort_order
        """, conn)

        bs = pd.read_sql("""
            SELECT bs.symbol, dy.fiscal_year,
                   bs.equity_capital, bs.reserves, bs.borrowings,
                   bs.total_assets, bs.debt_to_equity
            FROM fact_balance_sheet bs
            JOIN dim_year dy ON bs.year_id = dy.year_id
            WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
        """, conn)

        cf = pd.read_sql("""
            SELECT cf.symbol, dy.fiscal_year,
                   cf.operating_activity, cf.free_cash_flow, cf.net_cash_flow
            FROM fact_cash_flow cf
            JOIN dim_year dy ON cf.year_id = dy.year_id
            WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
        """, conn)

        an = pd.read_sql("""
            SELECT symbol, period_label,
                   compounded_sales_growth_pct, compounded_profit_growth_pct,
                   stock_price_cagr_pct, roe_pct
            FROM fact_analysis
        """, conn)

        dc = pd.read_sql("SELECT symbol FROM dim_company", conn)
        hl = pd.read_sql(
            "SELECT label_id, label_name, min_score, max_score FROM dim_health_label",
            conn
        )

    return {"pl": pl, "bs": bs, "cf": cf, "an": an, "dc": dc, "hl": hl}


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _safe_nanmean(values: list) -> float:
    """nanmean that returns 0.0 instead of RuntimeWarning on all-NaN/empty input."""
    clean = [v for v in values if v is not None and not np.isnan(v)]
    return float(np.mean(clean)) if clean else 0.0


def _safe_median(series: pd.Series):
    """Return median of a Series, or None if empty/all-NaN."""
    dropped = series.dropna()
    return float(dropped.median()) if not dropped.empty else None


def _safe_mean(series: pd.Series):
    """Return mean of a Series, or None if empty/all-NaN."""
    dropped = series.dropna()
    return float(dropped.mean()) if not dropped.empty else None


# ─── Feature Engineering ──────────────────────────────────────────────────────

def score_profitability(pl_s: pd.DataFrame, bs_s: pd.DataFrame, dc_row) -> float:
    if pl_s.empty:
        return 0.0
    latest = pl_s.sort_values("sort_order", ascending=False).head(3)

    opm  = _safe_median(latest["opm_pct"])
    npm  = _safe_median(latest["net_profit_margin_pct"])
    ic   = _safe_median(latest["interest_coverage"])
    roe  = dc_row.get("roe_pct",  0) or 0
    roce = dc_row.get("roce_pct", 0) or 0

    opm_sc  = float(np.clip(opm  / 30, 0, 1)) if opm  is not None else None
    npm_sc  = float(np.clip(npm  / 25, 0, 1)) if npm  is not None else None
    ic_sc   = float(np.clip(ic   / 10, 0, 1)) if ic   is not None else None
    roe_sc  = float(np.clip(roe  / 25, 0, 1))
    roce_sc = float(np.clip(roce / 25, 0, 1))

    raw = _safe_nanmean([opm_sc, npm_sc, ic_sc, roe_sc, roce_sc])
    return float(np.clip(raw * 100, 0, 100))


def score_growth(an_s: pd.DataFrame) -> float:
    if an_s.empty:
        return 0.0
    pref_order = ["5Y", "3Y", "10Y", "TTM"]
    best = None
    for p in pref_order:
        row = an_s[an_s["period_label"] == p]
        if not row.empty:
            best = row.iloc[0]
            break
    if best is None:
        return 0.0

    sg  = best.get("compounded_sales_growth_pct",  0) or 0
    pg  = best.get("compounded_profit_growth_pct", 0) or 0
    roe = best.get("roe_pct", 0) or 0

    sg_sc  = float(np.clip(sg  / 20, 0, 1))
    pg_sc  = float(np.clip(pg  / 20, 0, 1))
    roe_sc = float(np.clip(roe / 25, 0, 1))

    return float(_safe_nanmean([sg_sc, pg_sc, roe_sc]) * 100)


def score_leverage(pl_s: pd.DataFrame, bs_s: pd.DataFrame) -> float:
    if bs_s.empty:
        return 50.0  # neutral if no data
    latest_bs = bs_s.sort_values("fiscal_year", ascending=False).head(3)

    d2e = _safe_median(latest_bs["debt_to_equity"])
    ic  = _safe_median(pl_s["interest_coverage"]) if not pl_s.empty else None

    d2e_sc = float(np.clip(1 - (d2e / 5), 0, 1)) if d2e is not None else None
    ic_sc  = float(np.clip(ic  / 10,      0, 1)) if ic  is not None else None

    return float(_safe_nanmean([d2e_sc, ic_sc]) * 100)


def score_cashflow(cf_s: pd.DataFrame, pl_s: pd.DataFrame) -> float:
    if cf_s.empty:
        return 0.0
    latest_cf = cf_s.sort_values("fiscal_year", ascending=False).head(3)

    fcf  = _safe_median(latest_cf["free_cash_flow"])
    oper = _safe_median(latest_cf["operating_activity"])

    median_sales = _safe_median(pl_s["sales"]) if not pl_s.empty else None
    if not median_sales:
        median_sales = 1.0

    fcf_sc  = float(np.clip((fcf  / median_sales) / 0.15, 0, 1)) if fcf  is not None else None
    oper_sc = float(np.clip((oper / median_sales) / 0.15, 0, 1)) if oper is not None else None

    return float(_safe_nanmean([fcf_sc, oper_sc]) * 100)


def score_dividend(pl_s: pd.DataFrame) -> float:
    if pl_s.empty:
        return 0.0
    div_col = "dividend_payout_pct"
    if div_col not in pl_s.columns:
        return 0.0
    latest  = pl_s.sort_values("sort_order", ascending=False).head(5)
    payouts = latest[div_col].dropna()
    if payouts.empty:
        return 0.0
    median_payout = float(payouts.median())
    consistency   = payouts.count() / 5
    payout_sc     = float(np.clip(median_payout / 40, 0, 1))
    return float(_safe_nanmean([payout_sc, consistency]) * 100)


def score_trend(pl_s: pd.DataFrame) -> float:
    if len(pl_s) < 6:
        return 50.0
    sorted_pl = pl_s.sort_values("sort_order", ascending=False)

    recent3 = _safe_mean(sorted_pl.head(3)["opm_pct"])
    prior3  = _safe_mean(sorted_pl.iloc[3:6]["opm_pct"])

    if recent3 is None or prior3 is None or prior3 == 0:
        return 50.0

    trend_ratio = (recent3 - prior3) / abs(prior3)
    return float(np.clip(50 + trend_ratio * 100, 0, 100))


def get_health_label_id(score: float, hl_df: pd.DataFrame) -> int:
    for _, row in hl_df.iterrows():
        if row["min_score"] <= score <= row["max_score"]:
            return int(row["label_id"])
    return int(hl_df[hl_df["label_name"] == "POOR"]["label_id"].iloc[0])


# ─── Main ─────────────────────────────────────────────────────────────────────

def run():
    log.info("=" * 60)
    log.info("STEP 04 — ML Company Health Scoring")
    log.info("=" * 60)

    engine = get_engine()
    data   = fetch_data(engine)
    pl, bs, cf, an, dc, hl = (
        data["pl"], data["bs"], data["cf"],
        data["an"], data["dc"], data["hl"],
    )

    # Company metadata (roe, roce)
    with engine.connect() as conn:
        comp_meta = pd.read_sql(
            "SELECT symbol, roe_pct, roce_pct FROM dim_company", conn
        ).set_index("symbol")

    computed_at = datetime.now(timezone.utc)
    results = []

    for symbol in dc["symbol"].unique():
        pl_s   = pl[pl["symbol"] == symbol]
        bs_s   = bs[bs["symbol"] == symbol]
        cf_s   = cf[cf["symbol"] == symbol]
        an_s   = an[an["symbol"] == symbol]
        dc_row = comp_meta.loc[symbol].to_dict() if symbol in comp_meta.index else {}

        scores = {
            "profitability": score_profitability(pl_s, bs_s, dc_row),
            "growth":        score_growth(an_s),
            "leverage":      score_leverage(pl_s, bs_s),
            "cashflow":      score_cashflow(cf_s, pl_s),
            "dividend":      score_dividend(pl_s),
            "trend":         score_trend(pl_s),
        }

        overall = sum(scores[k] * WEIGHTS[k] for k in scores)
        overall = round(float(np.clip(overall, 0, 100)), 2)
        health_label_id = get_health_label_id(overall, hl)

        results.append({
            "symbol":              symbol,
            "computed_at":         computed_at,
            "overall_score":       overall,
            "profitability_score": round(scores["profitability"], 2),
            "growth_score":        round(scores["growth"],        2),
            "leverage_score":      round(scores["leverage"],      2),
            "cashflow_score":      round(scores["cashflow"],      2),
            "dividend_score":      round(scores["dividend"],      2),
            "trend_score":         round(scores["trend"],         2),
            "health_label_id":     health_label_id,
            "model_version":       "v1.0",
        })

    scores_df = pd.DataFrame(results)

    # Delete existing rows before inserting so re-runs stay clean (no duplicates)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM fact_ml_scores"))
        scores_df.to_sql("fact_ml_scores", conn, if_exists="append",
                         index=False, method="multi")

    log.info(f"\nScored {len(scores_df)} companies.")

    # Print top 10
    top10 = scores_df.sort_values("overall_score", ascending=False).head(10)
    from tabulate import tabulate
    log.info("\nTop 10 by Overall Score:")
    print(tabulate(
        top10[["symbol", "overall_score", "profitability_score",
               "growth_score", "leverage_score", "cashflow_score"]],
        headers="keys", tablefmt="simple", floatfmt=".1f", showindex=False
    ))

    dist = scores_df["overall_score"].describe()
    log.info(f"\nScore distribution:\n{dist.to_string()}")
    log.info("Step 04 complete.\n")


if __name__ == "__main__":
    run()