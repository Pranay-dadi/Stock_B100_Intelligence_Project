"""
notebooks/02_financial_health_scoring.py
Purpose: Develop and validate the ML health scoring model interactively.
"""

import sys, warnings
sys.path.insert(0, '..')
warnings.filterwarnings('ignore')

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.preprocessing import MinMaxScaler
from sqlalchemy import text
from etl.utils import get_engine

sns.set_theme(style='whitegrid', font_scale=1.1)
engine = get_engine()

# ─── 1. Load data from PostgreSQL ─────────────────────────────────────────────
with engine.connect() as conn:
    pl = pd.read_sql("""
        SELECT pl.symbol, dy.fiscal_year, pl.opm_pct, pl.net_profit_margin_pct,
               pl.interest_coverage, pl.net_profit, pl.sales, pl.dividend_payout_pct, pl.eps
        FROM fact_profit_loss pl
        JOIN dim_year dy ON pl.year_id = dy.year_id
        WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
    """, conn)

    bs = pd.read_sql("""
        SELECT bs.symbol, dy.fiscal_year, bs.debt_to_equity, bs.borrowings,
               bs.equity_capital, bs.reserves, bs.total_assets
        FROM fact_balance_sheet bs
        JOIN dim_year dy ON bs.year_id = dy.year_id
        WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
    """, conn)

    cf = pd.read_sql("""
        SELECT cf.symbol, dy.fiscal_year, cf.operating_activity, cf.free_cash_flow
        FROM fact_cash_flow cf
        JOIN dim_year dy ON cf.year_id = dy.year_id
        WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
    """, conn)

    an = pd.read_sql("SELECT * FROM fact_analysis", conn)
    dc = pd.read_sql("SELECT symbol, company_name, roe_pct, roce_pct FROM dim_company", conn)

print(f"Loaded: {pl['symbol'].nunique()} companies")

# ─── 2. Compute metrics per company ───────────────────────────────────────────
WEIGHTS = {
    'profitability': 0.25,
    'revenue_growth': 0.20,
    'leverage':      0.20,
    'cashflow':      0.15,
    'dividend':      0.10,
    'growth_trend':  0.10,
}

def latest(df, n=3):
    return df.sort_values('fiscal_year', ascending=False).head(n)

features = []
for sym in dc['symbol'].unique():
    pl_s  = pl[pl['symbol'] == sym]
    bs_s  = bs[bs['symbol'] == sym]
    cf_s  = cf[cf['symbol'] == sym]
    an_s  = an[an['symbol'] == sym]

    # Profitability
    opm_med = latest(pl_s)['opm_pct'].median()
    npm_med = latest(pl_s)['net_profit_margin_pct'].median()
    roe_val = dc[dc['symbol']==sym]['roe_pct'].values[0] if len(dc[dc['symbol']==sym]) > 0 else np.nan

    # Growth
    cagr_3y = an_s[an_s['period_label']=='3Y']['compounded_sales_growth_pct'].values
    cagr_3y = float(cagr_3y[0]) if len(cagr_3y) else np.nan

    # Leverage
    latest_de = latest(bs_s, 1)['debt_to_equity'].values
    de = float(latest_de[0]) if len(latest_de) else np.nan

    # Cash Flow
    cf_np_pairs = latest(pl_s.merge(cf_s, on=['symbol','fiscal_year'], how='inner'))
    if not cf_np_pairs.empty and cf_np_pairs['net_profit'].replace(0, np.nan).notna().any():
        ccr = (cf_np_pairs['operating_activity'] / cf_np_pairs['net_profit'].replace(0, np.nan)).median()
    else:
        ccr = np.nan

    # Dividend
    div_years = pl_s[pl_s['fiscal_year'] >= pl_s['fiscal_year'].max() - 4]
    div_avg   = div_years['dividend_payout_pct'].mean()
    div_count = (div_years['dividend_payout_pct'].fillna(0) > 0).sum()

    # Trend (linear regression on sales last 5 years)
    sales_5y = pl_s.sort_values('fiscal_year').tail(5)
    if len(sales_5y) >= 3:
        slope = np.polyfit(range(len(sales_5y)), sales_5y['sales'].fillna(0), 1)[0]
        trend_score_raw = np.clip(slope / sales_5y['sales'].mean() * 100, -1, 1)
    else:
        trend_score_raw = 0

    features.append({
        'symbol': sym,
        'opm_pct': opm_med,
        'npm_pct': npm_med,
        'roe_pct': roe_val,
        'cagr_3y': cagr_3y,
        'debt_to_equity': de,
        'cash_conversion_ratio': ccr,
        'avg_dividend_payout': div_avg,
        'dividend_count_5y': div_count,
        'trend_raw': trend_score_raw,
    })

feat_df = pd.DataFrame(features)
print(f"Feature matrix shape: {feat_df.shape}")
print(feat_df.describe().round(2))

# ─── 3. Apply Min-Max Normalization per dimension ─────────────────────────────
scaler = MinMaxScaler()

def safe_norm(series, invert=False):
    """Normalize to 0-1, optionally invert (for metrics where lower=better)."""
    arr = series.values.reshape(-1, 1)
    valid = ~np.isnan(arr.flatten())
    result = np.full(len(arr), 0.5)  # default 0.5 for nulls
    if valid.sum() > 1:
        normed = scaler.fit_transform(arr[valid].reshape(-1, 1)).flatten()
        result[valid] = normed
    if invert:
        result = 1 - result
    return result

# Profitability score (0-25)
prof_raw = (
    safe_norm(feat_df['opm_pct']) * 0.4 +
    safe_norm(feat_df['npm_pct']) * 0.3 +
    safe_norm(feat_df['roe_pct']) * 0.3
)
feat_df['profitability_score'] = prof_raw * WEIGHTS['profitability'] * 100

# Revenue growth score (0-20)
growth_raw = safe_norm(feat_df['cagr_3y'].clip(-20, 50))
feat_df['revenue_growth_score'] = growth_raw * WEIGHTS['revenue_growth'] * 100

# Leverage score (0-20) — lower D/E is better
# D/E < 0.1 = full score, D/E > 2 = 0
de_score = feat_df['debt_to_equity'].apply(
    lambda x: 1.0 if pd.isna(x) else max(0, 1 - (min(x, 2) / 2))
)
feat_df['leverage_score'] = de_score * WEIGHTS['leverage'] * 100

# Cash flow score (0-15)
cf_raw = safe_norm(feat_df['cash_conversion_ratio'].clip(-1, 3))
feat_df['cashflow_score'] = cf_raw * WEIGHTS['cashflow'] * 100

# Dividend score (0-10)
div_raw = (
    safe_norm(feat_df['avg_dividend_payout'].fillna(0)) * 0.5 +
    (feat_df['dividend_count_5y'] / 5) * 0.5
)
feat_df['dividend_score'] = div_raw * WEIGHTS['dividend'] * 100

# Growth trend score (0-10)
trend_raw = (feat_df['trend_raw'] + 1) / 2  # scale -1..1 to 0..1
feat_df['growth_trend_score'] = trend_raw * WEIGHTS['growth_trend'] * 100

# Final score
feat_df['overall_score'] = (
    feat_df['profitability_score'] +
    feat_df['revenue_growth_score'] +
    feat_df['leverage_score'] +
    feat_df['cashflow_score'] +
    feat_df['dividend_score'] +
    feat_df['growth_trend_score']
).clip(0, 100).round(2)

feat_df = feat_df.merge(dc[['symbol','company_name']], on='symbol')
feat_df = feat_df.sort_values('overall_score', ascending=False)

print("\nTop 15 companies:")
print(feat_df[['symbol','company_name','overall_score']].head(15).to_string(index=False))

# ─── 4. Visualize distribution ────────────────────────────────────────────────
fig, axes = plt.subplots(1, 2, figsize=(14, 5))
axes[0].hist(feat_df['overall_score'], bins=15, color='steelblue', edgecolor='white')
axes[0].set_title('Distribution of Overall Health Scores')
axes[0].set_xlabel('Score (0–100)')

label_colors = {'EXCELLENT':'#27AE60','GOOD':'#2ECC71','AVERAGE':'#F39C12','WEAK':'#E67E22','POOR':'#E74C3C'}
def get_label(s):
    if s >= 85: return 'EXCELLENT'
    if s >= 70: return 'GOOD'
    if s >= 50: return 'AVERAGE'
    if s >= 35: return 'WEAK'
    return 'POOR'

feat_df['label'] = feat_df['overall_score'].apply(get_label)
lc = feat_df['label'].value_counts()
axes[1].bar(lc.index, lc.values, color=[label_colors[l] for l in lc.index])
axes[1].set_title('Companies by Health Label')
plt.tight_layout()
plt.savefig('../data/powerbi_export/nb02_score_dist.png', dpi=120)
plt.show()

# ─── 5. Cross-validate 5 well-known companies ─────────────────────────────────
validate_syms = ['TCS', 'HDFCBANK', 'WIPRO', 'ADANIPOWER', 'APOLLOHOSP']
val_df = feat_df[feat_df['symbol'].isin(validate_syms)][
    ['symbol', 'company_name', 'overall_score', 'label',
     'profitability_score', 'revenue_growth_score', 'leverage_score',
     'cashflow_score', 'dividend_score', 'growth_trend_score']
]
print("\n── Cross-validation (well-known companies) ──")
print(val_df.to_string(index=False))

fig, ax = plt.subplots(figsize=(12, 6))
bar_data = val_df.set_index('symbol')[
    ['profitability_score','revenue_growth_score','leverage_score',
     'cashflow_score','dividend_score','growth_trend_score']
]
bar_data.plot(kind='bar', ax=ax, colormap='tab10')
ax.set_title('Score Breakdown — Cross-Validation Companies')
ax.set_ylabel('Score')
ax.legend(loc='upper right', fontsize=8)
plt.tight_layout()
plt.savefig('../data/powerbi_export/nb02_crossval.png', dpi=120)
plt.show()

# ─── 6. Sensitivity analysis ──────────────────────────────────────────────────
print("\n── Sensitivity Analysis ──")
base_order = feat_df[['symbol','overall_score']].copy()

weight_variants = {
    'Base':       {'profitability':0.25,'revenue_growth':0.20,'leverage':0.20,'cashflow':0.15,'dividend':0.10,'growth_trend':0.10},
    '+Leverage':  {'profitability':0.20,'revenue_growth':0.15,'leverage':0.35,'cashflow':0.15,'dividend':0.05,'growth_trend':0.10},
    '+Profitability': {'profitability':0.40,'revenue_growth':0.20,'leverage':0.15,'cashflow':0.10,'dividend':0.05,'growth_trend':0.10},
    '+Growth':    {'profitability':0.20,'revenue_growth':0.35,'leverage':0.15,'cashflow':0.15,'dividend':0.05,'growth_trend':0.10},
}

sensitivity = {}
for variant, wts in weight_variants.items():
    alt_score = (
        feat_df['profitability_score']    / WEIGHTS['profitability']    * wts['profitability'] +
        feat_df['revenue_growth_score']   / WEIGHTS['revenue_growth']   * wts['revenue_growth'] +
        feat_df['leverage_score']         / WEIGHTS['leverage']         * wts['leverage'] +
        feat_df['cashflow_score']         / WEIGHTS['cashflow']         * wts['cashflow'] +
        feat_df['dividend_score']         / WEIGHTS['dividend']         * wts['dividend'] +
        feat_df['growth_trend_score']     / WEIGHTS['growth_trend']     * wts['growth_trend']
    ).clip(0, 100)
    sensitivity[variant] = alt_score.values

sens_df = pd.DataFrame(sensitivity, index=feat_df['symbol'])
print("\nTop 10 rank stability across weight variants:")
print(sens_df.rank(ascending=False).head(10).to_string())

# ─── 7. Export final scores ───────────────────────────────────────────────────
out_cols = ['symbol', 'company_name', 'overall_score', 'label',
            'profitability_score', 'revenue_growth_score', 'leverage_score',
            'cashflow_score', 'dividend_score', 'growth_trend_score']
feat_df[out_cols].to_csv('../data/powerbi_export/nb02_health_scores.csv', index=False)
print("\n✅ Scores exported to data/powerbi_export/nb02_health_scores.csv")
