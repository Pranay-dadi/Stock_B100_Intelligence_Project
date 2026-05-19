"""
notebooks/05_peer_comparison_engine.py
Purpose: For any given company, find its top 5 peers based on financial similarity.
"""

import sys, warnings
sys.path.insert(0, '..')
warnings.filterwarnings('ignore')

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.preprocessing import StandardScaler
from sklearn.metrics.pairwise import cosine_similarity
from etl.utils import get_engine

sns.set_theme(style='whitegrid', font_scale=1.1)
engine = get_engine()

# ─── 1. Build feature matrix ──────────────────────────────────────────────────
with engine.connect() as conn:
    pl = pd.read_sql("""
        SELECT pl.symbol,
               AVG(pl.opm_pct)                  AS avg_opm,
               AVG(pl.net_profit_margin_pct)     AS avg_npm,
               AVG(pl.dividend_payout_pct)       AS avg_dividend,
               AVG(pl.interest_coverage)         AS avg_ic
        FROM fact_profit_loss pl
        JOIN dim_year dy ON pl.year_id = dy.year_id
        WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
        GROUP BY pl.symbol
    """, conn)

    dc = pd.read_sql("SELECT symbol, company_name, roe_pct, sector_id FROM dim_company", conn)
    ds = pd.read_sql("SELECT sector_id, sector_name FROM dim_sector", conn)

    bs = pd.read_sql("""
        SELECT symbol, AVG(debt_to_equity) AS avg_de, AVG(total_assets) AS avg_assets
        FROM fact_balance_sheet bs
        JOIN dim_year dy ON bs.year_id = dy.year_id
        WHERE dy.is_ttm = FALSE GROUP BY symbol
    """, conn)

    cf = pd.read_sql("""
        SELECT cf.symbol, AVG(cf.free_cash_flow) AS avg_fcf
        FROM fact_cash_flow cf
        JOIN dim_year dy ON cf.year_id = dy.year_id
        WHERE dy.is_ttm = FALSE GROUP BY cf.symbol
    """, conn)

    an = pd.read_sql("""
        SELECT symbol, compounded_sales_growth_pct AS cagr_3y,
               compounded_profit_growth_pct AS profit_cagr_3y
        FROM fact_analysis WHERE period_label = '3Y'
    """, conn)

dc = dc.merge(ds, on='sector_id', how='left')
feat = (pl.merge(dc[['symbol','company_name','roe_pct','sector_name']], on='symbol')
          .merge(bs, on='symbol', how='left')
          .merge(cf, on='symbol', how='left')
          .merge(an, on='symbol', how='left'))

feature_cols = ['avg_opm','avg_npm','roe_pct','cagr_3y','profit_cagr_3y',
                'avg_de','avg_fcf','avg_dividend','avg_ic']
feat_clean = feat.dropna(subset=feature_cols).copy().reset_index(drop=True)
print(f"Feature matrix: {len(feat_clean)} companies × {len(feature_cols)} features")

# ─── 2. Normalize ─────────────────────────────────────────────────────────────
scaler = StandardScaler()
X = scaler.fit_transform(feat_clean[feature_cols])

# ─── 3. Compute cosine similarity ─────────────────────────────────────────────
sim_matrix = cosine_similarity(X)
sim_df = pd.DataFrame(sim_matrix,
                      index=feat_clean['symbol'].values,
                      columns=feat_clean['symbol'].values)

# ─── 4. Top 5 peers for each company ─────────────────────────────────────────
peer_map = {}
for sym in sim_df.index:
    scores = sim_df[sym].drop(sym).sort_values(ascending=False)
    peer_map[sym] = scores.head(5).index.tolist()

peer_df = pd.DataFrame([
    {'symbol': sym, 'rank': i+1, 'peer_symbol': peer,
     'similarity_score': round(sim_df.loc[sym, peer], 4)}
    for sym, peers in peer_map.items()
    for i, peer in enumerate(peers)
])
peer_df = peer_df.merge(dc[['symbol','company_name']], on='symbol')
peer_df = peer_df.merge(dc[['symbol','company_name']].rename(
    columns={'symbol':'peer_symbol','company_name':'peer_name'}), on='peer_symbol')

# ─── 5. Validate ──────────────────────────────────────────────────────────────
print("\n── Validation ──")
validate = ['TCS', 'HDFCBANK', 'WIPRO', 'ADANIPOWER', 'APOLLOHOSP']
for sym in validate:
    if sym in peer_map:
        peers = peer_map[sym]
        names = [dc[dc['symbol']==p]['company_name'].values[0]
                 if len(dc[dc['symbol']==p]) else p for p in peers]
        print(f"{sym:15s} → {', '.join(peers)}")
    else:
        print(f"{sym:15s} → Not in feature matrix (missing data)")

# ─── 6. Visualize similarity heatmap for IT sector ───────────────────────────
it_syms = dc[dc['sector_name']=='IT']['symbol'].tolist()
it_syms = [s for s in it_syms if s in sim_df.index]

if len(it_syms) >= 2:
    it_sim = sim_df.loc[it_syms, it_syms]
    fig, ax = plt.subplots(figsize=(10, 8))
    sns.heatmap(it_sim, annot=True, fmt='.2f', cmap='YlOrRd', ax=ax, square=True)
    ax.set_title('Cosine Similarity Matrix — IT Sector Companies')
    plt.tight_layout()
    plt.savefig('../data/powerbi_export/nb05_it_similarity.png', dpi=120)
    plt.show()
    print("VIZ: IT sector similarity heatmap ✓")

# ─── 7. Export peer mapping ───────────────────────────────────────────────────
peer_df.to_csv('../data/peer_mapping.csv', index=False)
peer_df.to_csv('../data/powerbi_export/peer_mapping.csv', index=False)
print(f"\n✅ Peer mapping exported: {len(peer_df)} pairs → data/peer_mapping.csv")
