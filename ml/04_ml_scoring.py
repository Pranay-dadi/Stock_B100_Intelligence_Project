#!/usr/bin/env python3
"""
ml/04_ml_scoring.py — v2.0
Compute health scores (0-100) per company + auto pros/cons rule engine.
"""

import sys
from pathlib import Path
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).parent.parent))
from etl.utils import get_engine, get_logger

log = get_logger("04_ml_scoring")

WEIGHTS = {
    'profitability':  0.25,
    'revenue_growth': 0.20,
    'leverage':       0.20,
    'cashflow':       0.15,
    'dividend':       0.10,
    'growth_trend':   0.10,
}


def fetch_data(engine):
    with engine.connect() as conn:
        pl = pd.read_sql("""
            SELECT pl.symbol, dy.fiscal_year, dy.sort_order,
                   pl.sales, pl.net_profit, pl.opm_pct, pl.net_profit_margin_pct,
                   pl.interest_coverage, pl.eps, pl.dividend_payout_pct,
                   pl.interest, pl.operating_profit
            FROM fact_profit_loss pl
            JOIN dim_year dy ON pl.year_id = dy.year_id
            WHERE dy.is_ttm=FALSE AND dy.is_half_year=FALSE
            ORDER BY pl.symbol, dy.sort_order
        """, conn)
        bs = pd.read_sql("""
            SELECT bs.symbol, dy.fiscal_year, dy.sort_order,
                   bs.equity_capital, bs.reserves, bs.borrowings,
                   bs.total_assets, bs.debt_to_equity
            FROM fact_balance_sheet bs
            JOIN dim_year dy ON bs.year_id = dy.year_id
            WHERE dy.is_ttm=FALSE AND dy.is_half_year=FALSE
            ORDER BY bs.symbol, dy.sort_order
        """, conn)
        cf = pd.read_sql("""
            SELECT cf.symbol, dy.fiscal_year, cf.operating_activity, cf.free_cash_flow
            FROM fact_cash_flow cf
            JOIN dim_year dy ON cf.year_id = dy.year_id
            WHERE dy.is_ttm=FALSE AND dy.is_half_year=FALSE
        """, conn)
        an = pd.read_sql("SELECT * FROM fact_analysis", conn)
        dc = pd.read_sql("SELECT symbol, roe_pct, roce_pct FROM dim_company", conn)
        hl = pd.read_sql("SELECT label_id, label_name, min_score, max_score FROM dim_health_label", conn)
    return dict(pl=pl, bs=bs, cf=cf, an=an, dc=dc, hl=hl)


def score_profitability(pl_s, dc_row):
    if pl_s.empty: return 0.0
    latest = pl_s.sort_values('sort_order', ascending=False).head(3)
    opm  = latest['opm_pct'].median()
    npm  = latest['net_profit_margin_pct'].median()
    roe  = float(dc_row.get('roe_pct') or 0)
    return float(np.nanmean([
        np.clip(opm/30,  0, 1) if pd.notna(opm) else 0,
        np.clip(npm/25,  0, 1) if pd.notna(npm) else 0,
        np.clip(roe/25,  0, 1),
    ]) * 100)


def score_revenue_growth(an_s):
    for p in ['3Y','5Y','10Y','TTM']:
        r = an_s[an_s['period_label']==p]
        if not r.empty:
            cagr = float(r.iloc[0].get('compounded_sales_growth_pct') or 0)
            if cagr < 0: return 0.0
            if cagr < 5: return float(np.clip(cagr/5,0,1)*50)
            return float(np.clip(cagr/25,0,1)*100)
    return 0.0


def score_leverage(bs_s):
    if bs_s.empty: return 50.0
    de_vals = bs_s.sort_values('sort_order', ascending=False).head(1)['debt_to_equity'].values
    de = float(de_vals[0]) if len(de_vals) and pd.notna(de_vals[0]) else 0.5
    if de < 0.1: return 100.0
    if de > 2.0: return 0.0
    return float(np.clip(1-((de-0.1)/1.9),0,1)*100)


def score_cashflow(cf_s, pl_s):
    if cf_s.empty or pl_s.empty: return 0.0
    m = cf_s.merge(pl_s[['symbol','fiscal_year','net_profit']], on=['symbol','fiscal_year'])
    m = m[m['net_profit'].notna() & (m['net_profit']!=0)]
    if m.empty: return 0.0
    ccr = (m['operating_activity']/m['net_profit']).clip(-1,3).median()
    return float(np.clip((ccr-0.5)/0.7,0,1)*100)


def score_dividend(pl_s):
    if pl_s.empty: return 0.0
    last5 = pl_s.sort_values('fiscal_year',ascending=False).head(5)
    div   = last5['dividend_payout_pct'].fillna(0)
    return float(np.nanmean([
        np.clip(div.mean()/40,0,1),
        (div>0).sum()/len(div),
    ])*100)


def score_growth_trend(pl_s):
    last5 = pl_s.sort_values('fiscal_year',ascending=False).head(5).dropna(subset=['sales'])
    if len(last5) < 3: return 50.0
    y = last5['sales'].values
    slope = np.polyfit(range(len(y)), y, 1)[0]
    norm  = slope / (y.mean() or 1)
    return float(np.clip(50+norm*200, 0, 100))


def get_health_label_id(score, hl_df):
    for _, row in hl_df.iterrows():
        if row['min_score'] <= score <= row['max_score']:
            return int(row['label_id'])
    return int(hl_df[hl_df['label_name']=='POOR']['label_id'].iloc[0])


def generate_pros_cons(symbol, pl_s, bs_s, cf_s, an_s):
    insights = []
    now = datetime.now(timezone.utc)

    def add(is_pro, category, text_):
        insights.append(dict(symbol=symbol, is_pro=is_pro, category=category,
                             insight_text=text_, source='ML', confidence=0.9))

    def get_cagr(period, col='compounded_sales_growth_pct'):
        r = an_s[an_s['period_label']==period]
        return float(r.iloc[0][col]) if not r.empty and pd.notna(r.iloc[0][col]) else None

    latest_yr = pl_s['fiscal_year'].max() if not pl_s.empty else None
    latest_pl = pl_s[pl_s['fiscal_year']==latest_yr].iloc[0] if latest_yr else None
    latest_bs = bs_s.sort_values('fiscal_year',ascending=False).head(1)

    cagr_10y = get_cagr('10Y')
    cagr_5y  = get_cagr('5Y')
    pcagr_3y = get_cagr('3Y','compounded_profit_growth_pct')
    roe_ttm  = get_cagr('TTM','roe_pct')

    # PRO: Debt free
    if not latest_bs.empty:
        de = float(latest_bs['debt_to_equity'].values[0] or 0)
        if de < 0.1:
            add(True,'Leverage','Company is almost debt free.')
        if de > 1.5:
            add(False,'Leverage','Stock carries high debt — leverage levels require monitoring')

    # PRO: ROE
    if roe_ttm and roe_ttm > 20:
        add(True,'Returns',f'Company has a good return on equity (ROE) track record: 3 Years ROE {roe_ttm:.1f}%')

    # PRO: Dividend consistency
    if not pl_s.empty:
        last5 = pl_s.sort_values('fiscal_year',ascending=False).head(5)
        avg_div   = last5['dividend_payout_pct'].fillna(0).mean()
        div_count = (last5['dividend_payout_pct'].fillna(0)>30).sum()
        if div_count >= 5 and avg_div > 30:
            add(True,'Dividend',f'Company has been maintaining a healthy dividend payout of {avg_div:.1f}%')

    # PRO: 10Y CAGR
    if cagr_10y and cagr_10y > 15:
        add(True,'Growth',f'Strong long-term revenue growth of {cagr_10y:.1f}% CAGR over 10 years')

    # PRO: Improving OPM 3 years
    if not pl_s.empty and len(pl_s) >= 4:
        opm = pl_s.sort_values('fiscal_year',ascending=False).head(4)['opm_pct'].values
        if len(opm)>=4 and all(pd.notna(v) for v in opm) and opm[0]>opm[1]>opm[2]>opm[3]:
            add(True,'Profitability','Improving operating margins consistently for 3 years')
        if len(opm)>=4 and all(pd.notna(v) for v in opm) and opm[0]<opm[1]<opm[2]<opm[3]:
            add(False,'Profitability','Operating margins have been declining for three consecutive years')

    # PRO: OCF > Net Profit
    if not cf_s.empty and not pl_s.empty:
        m = cf_s.merge(pl_s[['symbol','fiscal_year','net_profit']],on=['symbol','fiscal_year'])
        m = m.sort_values('fiscal_year',ascending=False).head(3)
        if len(m)>=3 and (m['operating_activity']>m['net_profit']).all():
            add(True,'Cash Flow','Strong cash conversion — OCF exceeds reported profits')

    # PRO: Profit CAGR 3Y
    if pcagr_3y and pcagr_3y > 15:
        add(True,'Growth',f'Profit growth accelerated significantly at {pcagr_3y:.1f}% CAGR')

    # CON: Low 5Y growth
    if cagr_5y is not None and cagr_5y < 10:
        add(False,'Growth','Below-average sales growth over past five years')

    # CON: Borrowings spike
    if not bs_s.empty and len(bs_s) >= 2:
        brow = bs_s.sort_values('fiscal_year',ascending=False)
        b0, b1 = brow.iloc[0]['borrowings'], brow.iloc[1]['borrowings']
        if pd.notna(b0) and pd.notna(b1) and b1>0 and b0 > b1*1.5:
            add(False,'Leverage','Borrowings have increased significantly in the recent year')

    # CON: Earnings quality
    if latest_pl is not None and not cf_s.empty and latest_yr:
        lcf = cf_s[cf_s['fiscal_year']==latest_yr]
        if not lcf.empty:
            op_cf = float(lcf['operating_activity'].values[0] or 0)
            net_p = float(latest_pl['net_profit'] or 0)
            if net_p > 0 and (net_p-op_cf) > 0.3*net_p:
                add(False,'Earnings Quality','Earnings quality concern — reported profits exceed actual cash generation')

    # CON: Interest coverage
    if latest_pl is not None:
        ic = latest_pl.get('interest_coverage')
        if pd.notna(ic) and ic < 2:
            add(False,'Debt Service','Low interest coverage ratio — debt repayment risk')

    return insights


def run():
    log.info("="*60)
    log.info("STEP 04 — ML Scoring + Auto Pros/Cons v2.0")
    log.info("="*60)

    engine = get_engine()
    data   = fetch_data(engine)
    pl, bs, cf, an, dc, hl = (data['pl'],data['bs'],data['cf'],
                               data['an'],data['dc'],data['hl'])

    computed_at = datetime.now(timezone.utc)
    score_rows  = []
    pros_cons   = []

    for symbol in dc['symbol'].unique():
        pl_s = pl[pl['symbol']==symbol]
        bs_s = bs[bs['symbol']==symbol]
        cf_s = cf[cf['symbol']==symbol]
        an_s = an[an['symbol']==symbol]
        dc_row = dc[dc['symbol']==symbol].iloc[0].to_dict() if len(dc[dc['symbol']==symbol]) else {}

        prof  = score_profitability(pl_s, dc_row)
        grow  = score_revenue_growth(an_s)
        lev   = score_leverage(bs_s)
        cf_sc = score_cashflow(cf_s, pl_s)
        div   = score_dividend(pl_s)
        trend = score_growth_trend(pl_s)

        overall = round(float(np.clip(
            prof*WEIGHTS['profitability'] + grow*WEIGHTS['revenue_growth'] +
            lev*WEIGHTS['leverage'] + cf_sc*WEIGHTS['cashflow'] +
            div*WEIGHTS['dividend'] + trend*WEIGHTS['growth_trend'],
            0, 100)), 2)

        score_rows.append({
            'symbol': symbol, 'computed_at': computed_at,
            'overall_score': overall,
            'profitability_score': round(prof,2), 'growth_score': round(grow,2),
            'leverage_score': round(lev,2),       'cashflow_score': round(cf_sc,2),
            'dividend_score': round(div,2),        'trend_score': round(trend,2),
            'health_label_id': get_health_label_id(overall, hl),
            'model_version': 'v2.0',
        })
        pros_cons.extend(generate_pros_cons(symbol, pl_s, bs_s, cf_s, an_s))

    scores_df   = pd.DataFrame(score_rows)
    proscons_df = pd.DataFrame(pros_cons)

    with engine.begin() as conn:
        scores_df.to_sql('fact_ml_scores', conn, if_exists='append', index=False, method='multi')
        conn.execute(text("DELETE FROM fact_pros_cons WHERE source='ML'"))
        if not proscons_df.empty:
            proscons_df.to_sql('fact_pros_cons', conn, if_exists='append', index=False, method='multi')

    log.info(f"\nScored {len(scores_df)} companies, {len(proscons_df)} insights generated.")

    from tabulate import tabulate
    top10 = scores_df.sort_values('overall_score',ascending=False).head(10)
    print(tabulate(top10[['symbol','overall_score','profitability_score',
                           'growth_score','leverage_score','cashflow_score']],
                   headers='keys', tablefmt='simple', floatfmt='.1f', showindex=False))
    log.info("\nStep 04 complete.\n")


if __name__ == "__main__":
    run()