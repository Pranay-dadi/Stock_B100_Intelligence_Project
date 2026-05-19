"""
notebooks/03_anomaly_detection.py
Purpose: Find unusual financial patterns using Z-score and Isolation Forest.
"""

import sys, warnings
sys.path.insert(0, '..')
warnings.filterwarnings('ignore')

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from scipy import stats
from sklearn.ensemble import IsolationForest
from sqlalchemy import text
from etl.utils import get_engine

sns.set_theme(style='whitegrid', font_scale=1.1)
engine = get_engine()

with engine.connect() as conn:
    pl = pd.read_sql("""
        SELECT pl.symbol, dy.fiscal_year, dy.year_label,
               pl.sales, pl.net_profit, pl.operating_profit, pl.opm_pct,
               dc.company_name, ds.sector_name
        FROM fact_profit_loss pl
        JOIN dim_year dy ON pl.year_id = dy.year_id
        JOIN dim_company dc ON pl.symbol = dc.symbol
        LEFT JOIN dim_sector ds ON dc.sector_id = ds.sector_id
        WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
        ORDER BY pl.symbol, dy.sort_order
    """, conn)

    bs = pd.read_sql("""
        SELECT bs.symbol, dy.fiscal_year, bs.borrowings, bs.debt_to_equity
        FROM fact_balance_sheet bs
        JOIN dim_year dy ON bs.year_id = dy.year_id
        WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
    """, conn)

print(f"Loaded {len(pl)} P&L rows across {pl['symbol'].nunique()} companies")

# ─── 1. Z-Score Anomaly Detection ─────────────────────────────────────────────
ZSCORE_THRESHOLD = 2.5
anomaly_flags = []

for sym, grp in pl.groupby('symbol'):
    grp = grp.sort_values('fiscal_year').copy()
    for col in ['sales', 'net_profit', 'operating_profit']:
        vals = grp[col].dropna()
        if len(vals) < 4:
            continue
        z_scores = np.abs(stats.zscore(vals))
        anomalous_rows = grp.loc[vals.index[z_scores > ZSCORE_THRESHOLD]]
        for _, row in anomalous_rows.iterrows():
            anomaly_flags.append({
                'symbol':       sym,
                'company_name': row['company_name'],
                'fiscal_year':  row['fiscal_year'],
                'metric':       col,
                'value':        row[col],
                'z_score':      float(z_scores[vals.index == row.name].values[0]),
                'method':       'Z-Score',
            })

anomaly_df = pd.DataFrame(anomaly_flags)
print(f"\nZ-Score anomalies found: {len(anomaly_df)}")
print(anomaly_df.groupby('metric')['symbol'].count())

# ─── 2. Isolation Forest ──────────────────────────────────────────────────────
feature_cols = ['sales', 'net_profit', 'operating_profit', 'opm_pct']
iso_input = pl[['symbol','fiscal_year'] + feature_cols].dropna()
iso_input_scaled = iso_input[feature_cols].copy()

iso_model = IsolationForest(contamination=0.05, random_state=42, n_estimators=100)
iso_input['anomaly_score'] = iso_model.fit_predict(iso_input_scaled)
iso_input['anomaly_raw']   = iso_model.score_samples(iso_input_scaled)

iso_anomalies = iso_input[iso_input['anomaly_score'] == -1].copy()
iso_anomalies = iso_anomalies.merge(pl[['symbol','fiscal_year','company_name']], on=['symbol','fiscal_year'])

print(f"\nIsolation Forest anomalies: {len(iso_anomalies)}")
print(iso_anomalies.groupby('symbol').size().sort_values(ascending=False).head(10))

# ─── 3. Compare methods ────────────────────────────────────────────────────────
zscore_syms = set(anomaly_df['symbol'].unique())
iso_syms    = set(iso_anomalies['symbol'].unique())
both_syms   = zscore_syms & iso_syms
print(f"\nCompanies flagged by both methods: {len(both_syms)}")
print(sorted(both_syms))

# ─── 4. Visualize anomalies on timeline ───────────────────────────────────────
top_anomalous = anomaly_df.groupby('symbol').size().nlargest(6).index.tolist()

fig, axes = plt.subplots(2, 3, figsize=(18, 10))
axes = axes.flatten()

for i, sym in enumerate(top_anomalous):
    sym_data   = pl[pl['symbol'] == sym].sort_values('fiscal_year')
    sym_anoms  = anomaly_df[anomaly_df['symbol'] == sym]
    ax = axes[i]
    ax.plot(sym_data['fiscal_year'], sym_data['sales'], 'b-o', linewidth=1.5, label='Sales')
    for _, arow in sym_anoms[sym_anoms['metric'] == 'sales'].iterrows():
        ax.axvline(x=arow['fiscal_year'], color='red', linestyle='--', alpha=0.7)
        ax.annotate(f"Z={arow['z_score']:.1f}", (arow['fiscal_year'], arow['value']),
                    fontsize=7, color='red')
    ax.set_title(f"{sym} — Sales Anomalies")
    ax.set_xlabel('Fiscal Year')
    ax.set_ylabel('Sales (₹ Cr)')

plt.tight_layout()
plt.savefig('../data/powerbi_export/nb03_anomaly_timeline.png', dpi=120)
plt.show()
print("VIZ: Anomaly timeline ✓")

# ─── 5. Known events cross-reference ─────────────────────────────────────────
print("\n── Cross-reference with known events ──")
known_events = {
    2020: 'COVID-19 — hospitality, aviation, retail impacted',
    2022: 'Adani short-sell event — potential spike in Adani stocks',
    2023: 'Rising interest rates — banking sector impact',
}
for yr, note in known_events.items():
    flagged = anomaly_df[anomaly_df['fiscal_year'] == yr]['symbol'].unique()
    if len(flagged):
        print(f"FY{yr} ({note}):")
        print(f"  Flagged: {list(flagged)}")

# ─── 6. Export anomaly flags ──────────────────────────────────────────────────
anomaly_df['method'] = 'Z-Score'
iso_out = iso_anomalies.rename(columns={'anomaly_raw':'z_score'})[
    ['symbol','fiscal_year','z_score']
].copy()
iso_out['method'] = 'IsolationForest'
iso_out['metric'] = 'multivariate'
combined = pd.concat([anomaly_df, iso_out], ignore_index=True)
combined.to_csv('../data/powerbi_export/nb03_anomaly_flags.csv', index=False)
print(f"\n✅ {len(combined)} anomaly flags exported to nb03_anomaly_flags.csv")
