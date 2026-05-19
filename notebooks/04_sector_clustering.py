"""
notebooks/04_sector_clustering.py
Purpose: Unsupervised ML to find clusters of companies with similar financial profiles.
"""

import sys, warnings
sys.path.insert(0, '..')
warnings.filterwarnings('ignore')

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.preprocessing import StandardScaler
from sklearn.cluster import KMeans, DBSCAN
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_score
from sklearn.impute import SimpleImputer
from etl.utils import get_engine

sns.set_theme(style='whitegrid', font_scale=1.1)
engine = get_engine()

# ─── 1. Feature Engineering ───────────────────────────────────────────────────
with engine.connect() as conn:
    pl = pd.read_sql("""
        SELECT pl.symbol,
               AVG(pl.opm_pct) AS avg_opm,
               AVG(pl.net_profit_margin_pct) AS avg_npm,
               AVG(pl.dividend_payout_pct) AS avg_dividend
        FROM fact_profit_loss pl
        JOIN dim_year dy ON pl.year_id = dy.year_id
        WHERE dy.is_ttm = FALSE
          AND dy.is_half_year = FALSE
        GROUP BY pl.symbol
    """, conn)

    dc = pd.read_sql("""
        SELECT symbol, company_name, roe_pct, sector_id
        FROM dim_company
    """, conn)

    ds = pd.read_sql("""
        SELECT sector_id, sector_name
        FROM dim_sector
    """, conn)

    bs = pd.read_sql("""
        SELECT bs.symbol,
               AVG(bs.debt_to_equity) AS avg_de
        FROM fact_balance_sheet bs
        JOIN dim_year dy ON bs.year_id = dy.year_id
        WHERE dy.is_ttm = FALSE
        GROUP BY bs.symbol
    """, conn)

    cf = pd.read_sql("""
        SELECT cf.symbol,
               AVG(
                   CASE
                       WHEN pl.net_profit <> 0
                       THEN cf.operating_activity / pl.net_profit
                   END
               ) AS avg_ccr
        FROM fact_cash_flow cf
        JOIN fact_profit_loss pl
          ON cf.symbol = pl.symbol
         AND cf.year_id = pl.year_id
        JOIN dim_year dy
          ON cf.year_id = dy.year_id
        WHERE dy.is_ttm = FALSE
        GROUP BY cf.symbol
    """, conn)

    an = pd.read_sql("""
        SELECT symbol,
               compounded_sales_growth_pct AS avg_growth_3y
        FROM fact_analysis
        WHERE period_label = '3Y'
    """, conn)

# Merge all datasets
dc = dc.merge(ds, on='sector_id', how='left')

feat = (
    pl.merge(
        dc[['symbol', 'company_name', 'roe_pct', 'sector_name']],
        on='symbol',
        how='inner'
    )
    .merge(bs, on='symbol', how='left')
    .merge(cf, on='symbol', how='left')
    .merge(an, on='symbol', how='left')
)

feature_cols = [
    'avg_opm',
    'avg_npm',
    'roe_pct',
    'avg_growth_3y',
    'avg_de',
    'avg_ccr',
    'avg_dividend'
]

# ─── 2. Data Quality Diagnostics ──────────────────────────────────────────────
print("\n── Missing Values by Feature ──")
print(feat[feature_cols].isna().sum().to_string())

print(f"\nRows before imputation: {feat.shape[0]}")

# Keep rows only if at least 4 of 7 features are present
feat_clean = feat.dropna(thresh=4, subset=feature_cols).copy()

print(f"Rows after minimum-feature filter: {feat_clean.shape[0]}")

if feat_clean.shape[0] < 5:
    raise ValueError(
        f"Only {feat_clean.shape[0]} companies remain after filtering. "
        "Too few for meaningful clustering."
    )

# Impute missing values using median
imputer = SimpleImputer(strategy='median')
feat_clean[feature_cols] = imputer.fit_transform(feat_clean[feature_cols])

print(
    f"Feature matrix: {feat_clean.shape[0]} companies × "
    f"{len(feature_cols)} features"
)

# ─── 3. Normalize ─────────────────────────────────────────────────────────────
scaler = StandardScaler()
X = scaler.fit_transform(feat_clean[feature_cols])

n_samples = X.shape[0]

if n_samples < 3:
    raise ValueError(
        f"Need at least 3 companies for clustering, got {n_samples}"
    )

# ─── 4. K-Means — Elbow Method ────────────────────────────────────────────────
# Silhouette score requires: 2 <= k <= n_samples - 1
max_k = min(10, n_samples - 1)

if max_k < 2:
    raise ValueError(
        f"Not enough samples ({n_samples}) for silhouette analysis."
    )

K_range = list(range(2, max_k + 1))

print(f"Evaluating K values: {K_range}")

inertias = []
silhouettes = []

for k in K_range:
    km = KMeans(
        n_clusters=k,
        random_state=42,
        n_init=20
    )
    labels = km.fit_predict(X)

    inertias.append(km.inertia_)
    silhouettes.append(silhouette_score(X, labels))

# Plot elbow + silhouette
fig, axes = plt.subplots(1, 2, figsize=(14, 5))

axes[0].plot(K_range, inertias, 'bo-')
axes[0].set_xlabel('Number of Clusters (K)')
axes[0].set_ylabel('Inertia')
axes[0].set_title('Elbow Method')

axes[1].plot(K_range, silhouettes, 'ro-')
axes[1].set_xlabel('Number of Clusters (K)')
axes[1].set_ylabel('Silhouette Score')
axes[1].set_title('Silhouette Score by K')

plt.tight_layout()
plt.savefig('../data/powerbi_export/nb04_elbow.png', dpi=120)
plt.show()

# Best K
best_k = K_range[np.argmax(silhouettes)]
best_sil = max(silhouettes)

print(f"\nBest K by silhouette: {best_k}")
print(f"Best silhouette score: {best_sil:.3f}")

# ─── 5. Final K-Means ─────────────────────────────────────────────────────────
km_final = KMeans(
    n_clusters=best_k,
    random_state=42,
    n_init=20
)

feat_clean['kmeans_cluster'] = km_final.fit_predict(X)

# ─── 6. DBSCAN ────────────────────────────────────────────────────────────────
dbscan = DBSCAN(eps=1.5, min_samples=3)
feat_clean['dbscan_cluster'] = dbscan.fit_predict(X)

db_labels = feat_clean['dbscan_cluster']
n_dbscan = len(set(db_labels)) - (1 if -1 in db_labels.values else 0)
n_noise = (db_labels == -1).sum()

print(f"DBSCAN found {n_dbscan} clusters + {n_noise} noise points")

# ─── 7. PCA Visualization ─────────────────────────────────────────────────────
pca = PCA(n_components=2, random_state=42)
X_2d = pca.fit_transform(X)

feat_clean['pca1'] = X_2d[:, 0]
feat_clean['pca2'] = X_2d[:, 1]

explained = pca.explained_variance_ratio_.sum() * 100
print(f"PCA explained variance: {explained:.1f}%")

fig, axes = plt.subplots(1, 2, figsize=(16, 7))

# K-Means scatter
for c in sorted(feat_clean['kmeans_cluster'].unique()):
    mask = feat_clean['kmeans_cluster'] == c
    axes[0].scatter(
        feat_clean.loc[mask, 'pca1'],
        feat_clean.loc[mask, 'pca2'],
        label=f'Cluster {c}',
        s=60,
        alpha=0.8
    )

for _, row in feat_clean.iterrows():
    axes[0].annotate(
        row['symbol'],
        (row['pca1'], row['pca2']),
        fontsize=5,
        alpha=0.7
    )

axes[0].set_title(f'K-Means Clusters (K={best_k}) — PCA 2D')
axes[0].legend(fontsize=8)

# DBSCAN scatter
if n_dbscan > 0:
    colors_db = feat_clean['dbscan_cluster'].map(
        lambda x: 'grey' if x == -1 else plt.cm.tab10(x / max(n_dbscan, 1))
    )
else:
    colors_db = 'grey'

axes[1].scatter(
    feat_clean['pca1'],
    feat_clean['pca2'],
    c=colors_db,
    s=60,
    alpha=0.8
)

axes[1].set_title('DBSCAN Clusters — PCA 2D')

plt.tight_layout()
plt.savefig('../data/powerbi_export/nb04_clusters_pca.png', dpi=120)
plt.show()

# ─── 8. Cluster Profiles ──────────────────────────────────────────────────────
cluster_profiles = (
    feat_clean.groupby('kmeans_cluster')[feature_cols]
    .mean()
    .round(2)
)

print("\n── Cluster Profiles ──")
print(cluster_profiles.to_string())

# ─── 9. Auto-Label Clusters ───────────────────────────────────────────────────
cluster_labels = {}

for c, row in cluster_profiles.iterrows():
    if row['avg_de'] < 0.3 and row['avg_growth_3y'] > 10:
        cluster_labels[c] = 'High Growth, Low Debt'
    elif row['avg_dividend'] > 25 and row['avg_growth_3y'] < 10:
        cluster_labels[c] = 'Stable Dividend, Moderate Growth'
    elif row['avg_de'] > 1.5:
        cluster_labels[c] = 'High Leverage'
    elif row['avg_opm'] > 25:
        cluster_labels[c] = 'High Margin Premium'
    else:
        cluster_labels[c] = f'Cluster {c}'

feat_clean['cluster_label'] = feat_clean['kmeans_cluster'].map(cluster_labels)

print("\n── Cluster Labels ──")
print(
    feat_clean.groupby('cluster_label')['symbol']
    .count()
    .sort_values(ascending=False)
    .to_string()
)

# ─── 10. Compare with Actual Sectors ──────────────────────────────────────────
cross = pd.crosstab(
    feat_clean['sector_name'],
    feat_clean['cluster_label']
)

print("\n── Sector vs Cluster Crosstab ──")
print(cross.to_string())

# ─── 11. Export ───────────────────────────────────────────────────────────────
export_cols = [
    'symbol',
    'company_name',
    'sector_name',
    'kmeans_cluster',
    'cluster_label',
    'dbscan_cluster',
    'pca1',
    'pca2'
]

feat_clean[export_cols].to_csv(
    '../data/powerbi_export/nb04_clusters.csv',
    index=False
)

print("\n✅ Cluster assignments exported to nb04_clusters.csv")
