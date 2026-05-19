"""
notebooks/06_trend_analysis_forecasting.py
Purpose: Detect trends and forecast next year's revenue using statistical models.

⚠️  All forecasts are model estimates only — NOT financial advice.
"""

import sys, warnings
sys.path.insert(0, '..')
warnings.filterwarnings('ignore')

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from sklearn.linear_model import LinearRegression
from sqlalchemy import text
from etl.utils import get_engine
from datetime import datetime, timezone

sns.set_theme(style='whitegrid', font_scale=1.1)
engine = get_engine()

with engine.connect() as conn:
    pl = pd.read_sql("""
        SELECT pl.symbol, dy.fiscal_year, dy.sort_order,
               pl.sales, pl.net_profit, dc.company_name
        FROM fact_profit_loss pl
        JOIN dim_year dy ON pl.year_id = dy.year_id
        JOIN dim_company dc ON pl.symbol = dc.symbol
        WHERE dy.is_ttm = FALSE AND dy.is_half_year = FALSE
        ORDER BY pl.symbol, dy.sort_order
    """, conn)

print(f"Loaded {len(pl)} rows, {pl['symbol'].nunique()} companies")

# ─── 1. Trend classification (linear regression on last 5 years) ─────────────
trend_results = []

for sym, grp in pl.groupby('symbol'):
    grp = grp.sort_values('fiscal_year')
    last5 = grp.tail(5).dropna(subset=['sales'])
    if len(last5) < 3:
        continue

    X = np.arange(len(last5)).reshape(-1, 1)
    y = last5['sales'].values

    model = LinearRegression()
    model.fit(X, y)
    slope      = model.coef_[0]
    r_squared  = model.score(X, y)
    avg_sales  = y.mean()
    norm_slope = slope / avg_sales if avg_sales > 0 else 0

    if norm_slope > 0.05:
        trend = 'UP'
    elif norm_slope < -0.05:
        trend = 'DOWN'
    else:
        trend = 'FLAT'

    trend_results.append({
        'symbol':       sym,
        'company_name': grp['company_name'].iloc[0],
        'trend':        trend,
        'slope':        round(slope, 2),
        'norm_slope':   round(norm_slope, 4),
        'r_squared':    round(r_squared, 4),
        'avg_sales_cr': round(avg_sales, 2),
    })

trend_df = pd.DataFrame(trend_results)
print("\n── Trend Distribution ──")
print(trend_df['trend'].value_counts())

fig, ax = plt.subplots(figsize=(8, 5))
trend_df['trend'].value_counts().plot(kind='bar', ax=ax,
    color=['green','orange','red'], edgecolor='white')
ax.set_title('Revenue Trend Classification (Last 5 Years)')
ax.set_xlabel('Trend')
ax.set_ylabel('Number of Companies')
plt.tight_layout()
plt.savefig('../data/powerbi_export/nb06_trend_dist.png', dpi=120)
plt.show()

# ─── 2. Holt-Winters forecast for top 20 companies ───────────────────────────
top20 = pl.groupby('symbol')['sales'].sum().nlargest(20).index.tolist()
forecasts = []

fig, axes = plt.subplots(4, 5, figsize=(22, 16))
axes = axes.flatten()

for i, sym in enumerate(top20):
    grp = pl[pl['symbol'] == sym].sort_values('fiscal_year').dropna(subset=['sales'])
    if len(grp) < 5:
        continue

    ts = grp['sales'].values.astype(float)
    years = grp['fiscal_year'].values

    try:
        hw_model = ExponentialSmoothing(ts, trend='add', seasonal=None,
                                        initialization_method='estimated')
        hw_fit   = hw_model.fit(optimized=True)
        forecast_val = float(hw_fit.forecast(1)[0])
        ci_low  = forecast_val * 0.85
        ci_high = forecast_val * 1.15

    except Exception:
        # Fallback: linear extrapolation
        x = np.arange(len(ts))
        slope, intercept = np.polyfit(x, ts, 1)
        forecast_val = slope * len(ts) + intercept
        ci_low  = forecast_val * 0.85
        ci_high = forecast_val * 1.15

    next_yr = int(years[-1]) + 1
    forecasts.append({
        'symbol':           sym,
        'company_name':     grp['company_name'].iloc[0],
        'last_actual_year': int(years[-1]),
        'last_actual_sales': round(float(ts[-1]), 2),
        'forecast_year':    next_yr,
        'forecast_sales':   round(forecast_val, 2),
        'ci_low':           round(ci_low, 2),
        'ci_high':          round(ci_high, 2),
        'model':            'Holt-Winters',
        'disclaimer':       'MODEL ESTIMATE — NOT FINANCIAL ADVICE',
    })

    ax = axes[i]
    ax.plot(years, ts / 1000, 'b-o', linewidth=1.5, markersize=4, label='Actual')
    ax.plot([years[-1], next_yr], [ts[-1]/1000, forecast_val/1000],
            'r--o', linewidth=1.5, markersize=5, label='Forecast')
    ax.fill_between([years[-1], next_yr],
                    [ts[-1]/1000, ci_low/1000],
                    [ts[-1]/1000, ci_high/1000],
                    alpha=0.2, color='red', label='±15% CI')
    ax.set_title(f'{sym}', fontsize=9)
    ax.set_xlabel('')
    ax.tick_params(labelsize=7)
    ax.annotate('⚠️ Estimate only', xy=(0.02, 0.02), xycoords='axes fraction',
                fontsize=6, color='red')

plt.suptitle('Revenue Forecast FY+1 — Top 20 Companies by Revenue\n'
             '⚠️ Model estimates only — NOT financial advice',
             fontsize=12, color='red', y=1.01)
plt.tight_layout()
plt.savefig('../data/powerbi_export/nb06_forecasts.png', dpi=120, bbox_inches='tight')
plt.show()

forecast_df = pd.DataFrame(forecasts)
print("\n── Forecasts (Top 20) ──")
print(forecast_df[['symbol','last_actual_year','last_actual_sales',
                    'forecast_year','forecast_sales']].to_string(index=False))

# ─── 3. Save to PostgreSQL ────────────────────────────────────────────────────
# Save trend labels
trend_df['computed_at'] = datetime.now(timezone.utc)
try:
    with engine.begin() as conn:
        # Create table if not exists
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS fact_trend_analysis (
                id           BIGSERIAL PRIMARY KEY,
                symbol       VARCHAR(20) NOT NULL,
                trend        VARCHAR(10),
                slope        NUMERIC(18,4),
                norm_slope   NUMERIC(10,6),
                r_squared    NUMERIC(6,4),
                avg_sales_cr NUMERIC(18,2),
                computed_at  TIMESTAMPTZ DEFAULT NOW(),
                UNIQUE(symbol)
            )
        """))
        for _, row in trend_df.iterrows():
            conn.execute(text("""
                INSERT INTO fact_trend_analysis
                    (symbol, trend, slope, norm_slope, r_squared, avg_sales_cr, computed_at)
                VALUES (:symbol, :trend, :slope, :norm_slope, :r_squared, :avg_sales_cr, :computed_at)
                ON CONFLICT (symbol) DO UPDATE SET
                    trend=EXCLUDED.trend, slope=EXCLUDED.slope,
                    norm_slope=EXCLUDED.norm_slope, r_squared=EXCLUDED.r_squared,
                    avg_sales_cr=EXCLUDED.avg_sales_cr, computed_at=EXCLUDED.computed_at
            """), row.to_dict())
    print("✓ Trend labels saved to PostgreSQL (fact_trend_analysis)")
except Exception as e:
    print(f"DB save skipped: {e}")

# Export CSV
trend_df.to_csv('../data/powerbi_export/nb06_trends.csv', index=False)
forecast_df.to_csv('../data/powerbi_export/nb06_forecasts.csv', index=False)
print(f"\n✅ Trends + forecasts exported")
print("⚠️  All forecasts are model estimates — NOT financial advice")
