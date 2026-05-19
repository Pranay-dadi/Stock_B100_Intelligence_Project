"""
notebooks/01_exploratory_data_analysis.py
Run as: jupyter nbconvert --to notebook --execute notebooks/01_eda.ipynb
Or copy cell by cell into a Jupyter notebook.

Purpose: Understand the data before building anything. 20+ visualizations.
"""

# ─── Setup ────────────────────────────────────────────────────────────────────
import sys, warnings
sys.path.insert(0, '..')
warnings.filterwarnings('ignore')

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import seaborn as sns
from sqlalchemy import text
from etl.utils import get_engine

sns.set_theme(style='whitegrid', palette='muted', font_scale=1.1)
engine = get_engine()
print("✓ Connected to warehouse")

# ─── Load Data ────────────────────────────────────────────────────────────────
with engine.connect() as conn:
    companies = pd.read_sql("SELECT * FROM dim_company", conn)
    sectors   = pd.read_sql("SELECT * FROM dim_sector",  conn)
    years     = pd.read_sql("SELECT * FROM dim_year ORDER BY sort_order", conn)

    pl = pd.read_sql("""
        SELECT pl.*, dy.fiscal_year, dy.year_label, dy.sort_order, dy.is_ttm,
               dc.company_name, ds.sector_name
        FROM fact_profit_loss pl
        JOIN dim_year    dy ON pl.year_id  = dy.year_id
        JOIN dim_company dc ON pl.symbol   = dc.symbol
        LEFT JOIN dim_sector ds ON dc.sector_id = ds.sector_id
        WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
        ORDER BY pl.symbol, dy.sort_order
    """, conn)

    bs = pd.read_sql("""
        SELECT bs.*, dy.fiscal_year, dc.company_name, ds.sector_name
        FROM fact_balance_sheet bs
        JOIN dim_year    dy ON bs.year_id  = dy.year_id
        JOIN dim_company dc ON bs.symbol   = dc.symbol
        LEFT JOIN dim_sector ds ON dc.sector_id = ds.sector_id
        WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
    """, conn)

    cf = pd.read_sql("""
        SELECT cf.*, dy.fiscal_year, dc.company_name, ds.sector_name
        FROM fact_cash_flow cf
        JOIN dim_year    dy ON cf.year_id  = dy.year_id
        JOIN dim_company dc ON cf.symbol   = dc.symbol
        LEFT JOIN dim_sector ds ON dc.sector_id = ds.sector_id
        WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
    """, conn)

    analysis = pd.read_sql("SELECT * FROM fact_analysis", conn)
    scores   = pd.read_sql("""
        SELECT DISTINCT ON (symbol) *
        FROM fact_ml_scores ORDER BY symbol, computed_at DESC
    """, conn)

print(f"Loaded: {len(companies)} companies, {len(pl)} P&L rows, {len(bs)} BS rows")

# ─── VIZ 1: Revenue Distribution ──────────────────────────────────────────────
latest_fy = pl['fiscal_year'].max()
latest_pl  = pl[pl['fiscal_year'] == latest_fy]

fig, axes = plt.subplots(1, 2, figsize=(14, 5))
axes[0].hist(latest_pl['sales'].dropna() / 1000, bins=20, color='steelblue', edgecolor='white')
axes[0].set_xlabel('Revenue (₹ 000 Cr)')
axes[0].set_title(f'Revenue Distribution — FY{latest_fy}')
latest_pl.boxplot(column='sales', ax=axes[1])
axes[1].set_title('Revenue Box Plot')
axes[1].set_ylabel('₹ Cr')
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_01_revenue_dist.png', dpi=120)
plt.show()
print("VIZ 1 ✓")

# ─── VIZ 2 & 3: Top 10 / Bottom 10 by Revenue ────────────────────────────────
top10_rev  = latest_pl.nlargest(10, 'sales')[['company_name', 'sales']]
bot10_rev  = latest_pl.nsmallest(10, 'sales')[['company_name', 'sales']]

fig, axes = plt.subplots(1, 2, figsize=(16, 5))
axes[0].barh(top10_rev['company_name'], top10_rev['sales'] / 1000, color='teal')
axes[0].set_title(f'Top 10 by Revenue FY{latest_fy}')
axes[0].set_xlabel('Revenue (₹ 000 Cr)')
axes[1].barh(bot10_rev['company_name'], bot10_rev['sales'] / 1000, color='coral')
axes[1].set_title(f'Bottom 10 by Revenue FY{latest_fy}')
axes[1].set_xlabel('Revenue (₹ 000 Cr)')
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_02_top_bottom_revenue.png', dpi=120)
plt.show()
print("VIZ 2-3 ✓")

# ─── VIZ 4: Top/Bottom 10 by OPM% ────────────────────────────────────────────
top10_opm = latest_pl.nlargest(10, 'opm_pct')[['company_name', 'opm_pct']]
bot10_opm = latest_pl.nsmallest(10, 'opm_pct')[['company_name', 'opm_pct']]

fig, axes = plt.subplots(1, 2, figsize=(16, 5))
axes[0].barh(top10_opm['company_name'], top10_opm['opm_pct'], color='green')
axes[0].set_title(f'Top 10 by OPM% FY{latest_fy}')
axes[1].barh(bot10_opm['company_name'], bot10_opm['opm_pct'], color='red')
axes[1].set_title(f'Bottom 10 by OPM% FY{latest_fy}')
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_04_top_bottom_opm.png', dpi=120)
plt.show()
print("VIZ 4 ✓")

# ─── VIZ 5: Top/Bottom 10 by Net Profit ───────────────────────────────────────
top10_np = latest_pl.nlargest(10,  'net_profit')[['company_name', 'net_profit']]
bot10_np = latest_pl.nsmallest(10, 'net_profit')[['company_name', 'net_profit']]

fig, axes = plt.subplots(1, 2, figsize=(16, 5))
axes[0].barh(top10_np['company_name'], top10_np['net_profit'] / 1000, color='darkgreen')
axes[0].set_title(f'Top 10 by Net Profit FY{latest_fy}')
axes[1].barh(bot10_np['company_name'], bot10_np['net_profit'] / 1000, color='darkred')
axes[1].set_title(f'Bottom 10 by Net Profit')
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_05_top_bottom_np.png', dpi=120)
plt.show()
print("VIZ 5 ✓")

# ─── VIZ 6: Top/Bottom 10 by 3Y Sales CAGR ───────────────────────────────────
cagr_3y = analysis[analysis['period_label'] == '3Y'][['symbol', 'compounded_sales_growth_pct']].dropna()
cagr_3y = cagr_3y.merge(companies[['symbol','company_name']], on='symbol')
top10_cagr = cagr_3y.nlargest(10,  'compounded_sales_growth_pct')
bot10_cagr = cagr_3y.nsmallest(10, 'compounded_sales_growth_pct')

fig, axes = plt.subplots(1, 2, figsize=(16, 5))
axes[0].barh(top10_cagr['company_name'], top10_cagr['compounded_sales_growth_pct'], color='teal')
axes[0].set_title('Top 10 by 3Y Sales CAGR %')
axes[1].barh(bot10_cagr['company_name'], bot10_cagr['compounded_sales_growth_pct'], color='coral')
axes[1].set_title('Bottom 10 by 3Y Sales CAGR %')
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_06_cagr_ranking.png', dpi=120)
plt.show()
print("VIZ 6 ✓")

# ─── VIZ 7: Correlation Matrix ────────────────────────────────────────────────
corr_cols = ['sales', 'net_profit', 'opm_pct', 'net_profit_margin_pct',
             'interest_coverage', 'expense_ratio_pct']
corr_df = latest_pl[corr_cols].dropna()
corr_matrix = corr_df.corr()

fig, ax = plt.subplots(figsize=(10, 8))
mask = np.triu(np.ones_like(corr_matrix, dtype=bool))
sns.heatmap(corr_matrix, mask=mask, annot=True, fmt='.2f',
            cmap='RdYlGn', center=0, ax=ax, square=True)
ax.set_title('Correlation Matrix — Key Financial Metrics')
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_07_correlation.png', dpi=120)
plt.show()
print("VIZ 7 ✓")

# ─── VIZ 8: Sector Aggregations ───────────────────────────────────────────────
sector_stats = latest_pl.groupby('sector_name').agg(
    mean_opm=('opm_pct', 'mean'),
    median_opm=('opm_pct', 'median'),
    mean_npm=('net_profit_margin_pct', 'mean'),
    mean_sales=('sales', 'mean'),
    count=('symbol', 'nunique')
).reset_index().sort_values('mean_opm', ascending=False)

fig, axes = plt.subplots(1, 2, figsize=(16, 6))
axes[0].barh(sector_stats['sector_name'], sector_stats['mean_opm'],  color='steelblue', label='Mean')
axes[0].barh(sector_stats['sector_name'], sector_stats['median_opm'], color='orange', alpha=0.6, label='Median')
axes[0].set_title('OPM % by Sector (Mean vs Median)')
axes[0].legend()
axes[1].barh(sector_stats['sector_name'], sector_stats['mean_npm'], color='teal')
axes[1].set_title('Net Profit Margin % by Sector')
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_08_sector_aggregations.png', dpi=120)
plt.show()
print("VIZ 8 ✓")

# ─── VIZ 9: Null Value Heatmap ────────────────────────────────────────────────
null_counts = pl.pivot_table(
    index='symbol', values=['sales','net_profit','opm_pct','interest_coverage'],
    aggfunc=lambda x: x.isna().sum()
)
fig, ax = plt.subplots(figsize=(10, 14))
sns.heatmap(null_counts, cmap='Reds', linewidths=0.3, ax=ax, cbar_kws={'label':'Null Count'})
ax.set_title('Null Value Heatmap per Company')
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_09_null_heatmap.png', dpi=120)
plt.show()
print("VIZ 9 ✓")

# ─── VIZ 10: Year Coverage per Company ────────────────────────────────────────
year_coverage = pl.groupby('symbol')['fiscal_year'].nunique().sort_values(ascending=True)
fig, ax = plt.subplots(figsize=(10, 16))
ax.barh(year_coverage.index, year_coverage.values, color='steelblue')
ax.set_xlabel('Years of Data')
ax.set_title('Year Coverage per Company (P&L records)')
ax.axvline(x=10, color='red', linestyle='--', label='10 year mark')
ax.legend()
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_10_year_coverage.png', dpi=120)
plt.show()
print("VIZ 10 ✓")

# ─── VIZ 11: Sales Growth Rate Distribution ───────────────────────────────────
cagr_5y = analysis[analysis['period_label'] == '5Y']['compounded_sales_growth_pct'].dropna()
fig, ax = plt.subplots(figsize=(10, 5))
ax.hist(cagr_5y, bins=20, color='steelblue', edgecolor='white')
from scipy import stats
mu, sigma = cagr_5y.mean(), cagr_5y.std()
x = np.linspace(cagr_5y.min(), cagr_5y.max(), 100)
ax.plot(x, stats.norm.pdf(x, mu, sigma) * len(cagr_5y) * (cagr_5y.max()-cagr_5y.min())/20,
        'r-', lw=2, label=f'Normal fit μ={mu:.1f}% σ={sigma:.1f}%')
ax.set_xlabel('5Y Sales CAGR %')
ax.set_title('Distribution of 5Y Sales Growth Rates')
ax.legend()
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_11_growth_distribution.png', dpi=120)
plt.show()
_, p = stats.shapiro(cagr_5y.dropna())
print(f"VIZ 11 ✓  Shapiro-Wilk p={p:.4f} — {'NOT normal' if p<0.05 else 'Normal'} distribution")

# ─── VIZ 12: D/E Outlier Analysis ────────────────────────────────────────────
latest_bs = bs[bs['fiscal_year'] == bs['fiscal_year'].max()].dropna(subset=['debt_to_equity'])
Q1, Q3 = latest_bs['debt_to_equity'].quantile([0.25, 0.75])
IQR = Q3 - Q1
outliers = latest_bs[latest_bs['debt_to_equity'] > Q3 + 1.5 * IQR]

fig, ax = plt.subplots(figsize=(12, 5))
ax.bar(latest_bs['company_name'], latest_bs['debt_to_equity'], color='lightblue', label='Normal')
ax.bar(outliers['company_name'], outliers['debt_to_equity'], color='red', label='Outlier')
ax.axhline(y=Q3 + 1.5 * IQR, color='red', linestyle='--', label=f'IQR fence ({Q3+1.5*IQR:.1f})')
ax.set_xticklabels(latest_bs['company_name'], rotation=90, fontsize=7)
ax.set_title('D/E Ratio — Outlier Detection')
ax.legend()
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_12_de_outliers.png', dpi=120)
plt.show()
print(f"VIZ 12 ✓  {len(outliers)} D/E outliers: {list(outliers['symbol'].values)}")

# ─── VIZ 13: OPM% Outliers ───────────────────────────────────────────────────
Q1, Q3 = latest_pl['opm_pct'].quantile([0.25, 0.75])
IQR = Q3 - Q1
opm_outliers = latest_pl[
    (latest_pl['opm_pct'] > Q3 + 1.5 * IQR) |
    (latest_pl['opm_pct'] < Q1 - 1.5 * IQR)
]
print(f"VIZ 13 ✓  OPM% outliers: {list(opm_outliers['symbol'].values)}")

# ─── VIZ 14: Sector Company Count ────────────────────────────────────────────
sc = companies.merge(sectors, on='sector_id', how='left')
sector_count = sc.groupby('sector_name').size().sort_values(ascending=False)

fig, ax = plt.subplots(figsize=(12, 5))
ax.bar(sector_count.index, sector_count.values, color='steelblue')
ax.set_xticklabels(sector_count.index, rotation=45, ha='right')
ax.set_title('Company Count by Sector')
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_14_sector_count.png', dpi=120)
plt.show()
print("VIZ 14 ✓")

# ─── VIZ 15: ML Score Distribution ───────────────────────────────────────────
fig, axes = plt.subplots(1, 2, figsize=(14, 5))
axes[0].hist(scores['overall_score'], bins=15, color='steelblue', edgecolor='white')
axes[0].set_title('ML Health Score Distribution')
axes[0].set_xlabel('Score (0–100)')

label_map = {r['label_id']: r['label_name'] for _, r in
             pd.read_sql("SELECT label_id, label_name FROM dim_health_label", engine).iterrows()}
colors = {'EXCELLENT':'#27AE60','GOOD':'#2ECC71','AVERAGE':'#F39C12','WEAK':'#E67E22','POOR':'#E74C3C'}

with engine.connect() as conn:
    hl = pd.read_sql("SELECT * FROM dim_health_label", conn)

scores['label'] = scores['health_label_id'].map(dict(zip(hl['label_id'], hl['label_name'])))
lcount = scores['label'].value_counts()
axes[1].bar(lcount.index, lcount.values,
            color=[colors.get(l,'grey') for l in lcount.index])
axes[1].set_title('Companies by Health Label')

plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_15_score_dist.png', dpi=120)
plt.show()
print("VIZ 15 ✓")

# ─── VIZ 16: Revenue Trend (Nifty 100 aggregate) ─────────────────────────────
agg = pl.groupby('fiscal_year').agg(
    total_sales=('sales', 'sum'),
    total_np=('net_profit', 'sum')
).reset_index()

fig, ax1 = plt.subplots(figsize=(12, 5))
ax2 = ax1.twinx()
ax1.bar(agg['fiscal_year'], agg['total_sales'] / 1e6, color='steelblue', alpha=0.7, label='Total Revenue')
ax2.plot(agg['fiscal_year'], agg['total_np'] / 1e6, 'r-o', label='Total Net Profit')
ax1.set_xlabel('Fiscal Year')
ax1.set_ylabel('Revenue (₹ Mn Cr)')
ax2.set_ylabel('Net Profit (₹ Mn Cr)')
ax1.set_title('Nifty 100 Aggregate Revenue & Profit Trend')
ax1.legend(loc='upper left')
ax2.legend(loc='upper right')
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_16_aggregate_trend.png', dpi=120)
plt.show()
print("VIZ 16 ✓")

# ─── VIZ 17: Sector OPM% Heatmap ─────────────────────────────────────────────
sector_opm = pl[pl['fiscal_year'] >= pl['fiscal_year'].max() - 9].groupby(
    ['sector_name', 'fiscal_year'])['opm_pct'].mean().unstack(fill_value=np.nan)

fig, ax = plt.subplots(figsize=(14, 8))
sns.heatmap(sector_opm, annot=True, fmt='.1f', cmap='RdYlGn', ax=ax,
            linewidths=0.3, cbar_kws={'label':'Avg OPM %'})
ax.set_title('Sector Avg OPM% — Last 10 Years')
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_17_sector_opm_heatmap.png', dpi=120)
plt.show()
print("VIZ 17 ✓")

# ─── VIZ 18: FCF Quality Scatter ─────────────────────────────────────────────
latest_cf = cf[cf['fiscal_year'] == cf['fiscal_year'].max()]
latest_merge = latest_cf.merge(latest_pl[['symbol','net_profit']], on='symbol', how='inner')

fig, ax = plt.subplots(figsize=(10, 7))
ax.scatter(latest_merge['net_profit'], latest_merge['operating_activity'],
           alpha=0.7, color='teal', s=60)
for _, row in latest_merge.iterrows():
    ax.annotate(row['symbol'], (row['net_profit'], row['operating_activity']),
                fontsize=6, alpha=0.8)
ax.axline((0,0), slope=1, color='red', linestyle='--', label='CF = Profit line')
ax.set_xlabel('Net Profit (₹ Cr)')
ax.set_ylabel('Operating Cash Flow (₹ Cr)')
ax.set_title(f'Earnings Quality: OCF vs Net Profit FY{latest_fy}')
ax.legend()
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_18_fcf_quality.png', dpi=120)
plt.show()
print("VIZ 18 ✓")

# ─── VIZ 19: CAGR Scatter (5Y Sales vs Profit) ───────────────────────────────
cagr_compare = analysis[analysis['period_label'] == '5Y'][
    ['symbol', 'compounded_sales_growth_pct', 'compounded_profit_growth_pct']
].dropna()
cagr_compare = cagr_compare.merge(companies[['symbol','company_name']], on='symbol')

fig, ax = plt.subplots(figsize=(10, 7))
ax.scatter(cagr_compare['compounded_sales_growth_pct'],
           cagr_compare['compounded_profit_growth_pct'],
           alpha=0.7, color='steelblue', s=60)
for _, r in cagr_compare.iterrows():
    ax.annotate(r['symbol'], (r['compounded_sales_growth_pct'], r['compounded_profit_growth_pct']),
                fontsize=6, alpha=0.7)
ax.axvline(x=10, color='red', linestyle='--', alpha=0.5)
ax.axhline(y=10, color='red', linestyle='--', alpha=0.5)
ax.set_xlabel('5Y Sales CAGR %')
ax.set_ylabel('5Y Profit CAGR %')
ax.set_title('Growth Quadrant: 5Y Sales vs Profit CAGR')
ax.text(15, 35, 'Quality Growth\n(Top-Right)', color='green', fontsize=9)
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_19_cagr_scatter.png', dpi=120)
plt.show()
print("VIZ 19 ✓")

# ─── VIZ 20: D/E Trend by Sector ─────────────────────────────────────────────
sector_de = bs[bs['fiscal_year'] >= bs['fiscal_year'].max() - 5].groupby(
    ['sector_name', 'fiscal_year'])['debt_to_equity'].mean().reset_index()

fig, ax = plt.subplots(figsize=(13, 6))
for sector, grp in sector_de.groupby('sector_name'):
    ax.plot(grp['fiscal_year'], grp['debt_to_equity'], marker='o', label=sector, linewidth=1.5)
ax.axhline(y=1.0, color='red', linestyle='--', label='D/E = 1.0')
ax.set_xlabel('Fiscal Year')
ax.set_ylabel('Avg D/E Ratio')
ax.set_title('Debt-to-Equity Trend by Sector (Last 5 Years)')
ax.legend(loc='upper right', fontsize=7)
plt.tight_layout()
plt.savefig('../data/powerbi_export/viz_20_de_sector_trend.png', dpi=120)
plt.show()
print("VIZ 20 ✓")

print("\n✅ All 20 visualizations complete. Saved to data/powerbi_export/")
