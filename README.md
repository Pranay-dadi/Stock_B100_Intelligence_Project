# B100 Intelligence — Nifty 100 Financial Intelligence System

## Prerequisites

Make sure these are installed before starting:

```bash
python3 --version       # needs 3.10+
docker --version        # needs Docker Desktop running
docker-compose --version
psql --version          # PostgreSQL client: sudo apt install postgresql-client
```

---

## Step 0 — Project Setup (one-time)

```bash
# 1. Enter project folder
cd StockProject

# 2. Create virtual environment
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 3. Install Python packages
pip install -r requirements.txt

# 4. Create your .env file
cp config/.env.example config/.env
```

Your `config/.env` should look exactly like this:

```
DB_NAME=b100intel
DB_USER=b100user
DB_PASSWORD=b100pass
DB_HOST=localhost
DB_PORT=5431

SECRET_KEY=your-secret-key-change-this-in-production-use-50-random-chars
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1,0.0.0.0

REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/0
```

```bash
# 5. Place your Excel source files
cp ExcelSheets/*.xlsx data/source/
```

---

## Step 1 — Start Docker Infrastructure

```bash
docker-compose up -d postgres redis
```

Wait ~15 seconds, then verify both are healthy:

```bash
docker-compose ps
```

Expected:
```
NAME            STATUS
b100_postgres   Up X minutes (healthy)
b100_redis      Up X minutes (healthy)
```

> The postgres container auto-creates database b100intel and user b100user
> from docker-compose.yml environment variables.
> Do NOT manually run CREATE USER or CREATE DATABASE.

---

## Step 2 — Load Database Schema

```bash
psql -U b100user -d b100intel -h localhost -p 5431 -f warehouse/schema.sql
```

Enter password `b100pass` when prompted.

Verify all 11 tables were created:

```bash
psql -U b100user -d b100intel -h localhost -p 5431 -c "\dt"
```

Expected — 11 tables listed: dim_company, dim_document, dim_health_label,
dim_sector, dim_year, fact_analysis, fact_balance_sheet, fact_cash_flow,
fact_ml_scores, fact_profit_loss, fact_pros_cons.

---

## Step 3 — Run ETL Pipeline

Run all 4 scripts in order from the project root (not from django_app/):

```bash
python etl/01_extract_from_excel.py
python etl/02_clean_and_transform.py
python etl/03_load_to_warehouse.py
python ml/04_ml_scoring.py
```

Expected final row counts after step 03:
```
dim_company         92
dim_year            42
dim_sector          24
fact_profit_loss  1276
fact_balance_sheet 1312
fact_cash_flow    1187
fact_analysis       20
fact_pros_cons      26
dim_document      1585
```

---

## Step 4 — Run Django Web App (on host)

```bash
cd django_app
python manage.py migrate
python manage.py createsuperuser    # optional, for /admin
python manage.py runserver
```

Open in browser:

| URL | What |
|-----|------|
| http://localhost:8000/ | Home dashboard | OR Click Top Left Button
| http://localhost:8000/companies/ | All companies |
| http://127.0.0.1:8000/sectors/ | All sectors |
| http://localhost:8000/companies/TCS/ | Company detail |
| http://localhost:8000/api/v1/ | REST API |
| http://localhost:8000/api/docs/ | Swagger docs |
| http://localhost:8000/admin/ | Admin panel | - pranaydadi (Username) , dadi@123 (Password)

---

## Step 5 — Run All Services via Docker (optional)

```bash
# DB_HOST must be the service name inside Docker network
sed -i 's/DB_HOST=localhost/DB_HOST=postgres/' config/.env

docker-compose up --build -d
docker-compose ps   # all 5 containers running
```

To go back to running Django on host:
```bash
sed -i 's/DB_HOST=postgres/DB_HOST=localhost/' config/.env
```

---

## Step 6 — Power BI Connection

1. Power BI Desktop → Home → Get Data → PostgreSQL
2. Server: `localhost:5431`  |  Database: `b100intel`
3. User: `b100user`  |  Password: `b100pass`
4. Import all `dim_*` + `fact_*` tables and 4 views
5. See `docs/powerbi_guide.md` for DAX measures and all 7 dashboard specs

---

## Re-running ETL anytime

```bash
# Safe to re-run — idempotent (won't duplicate data)
python etl/01_extract_from_excel.py
python etl/02_clean_and_transform.py
python etl/03_load_to_warehouse.py
python ml/04_ml_scoring.py

# Or via Django management command:
cd django_app
python manage.py run_etl            # full pipeline
python manage.py run_etl --step 3   # single step
python manage.py run_etl --ml       # ML scoring only
```

---

## Common Errors & Fixes

| Error | Fix |
|-------|-----|
| `role "postgres" does not exist` | Don't use CREATE USER — b100user is already the superuser in the Docker image |
| `password authentication failed` | Check config/.env — password must be b100pass |
| `connection refused port 5432` | ETL on host uses port 5431. Ensure DB_PORT=5431 in .env |
| `connection refused port 5431` | Docker not running — run docker-compose up -d postgres redis |
| `KeyError: year` | Update etl/utils.py — year helpers need None guards |
| `NumericValueOutOfRange` | Update etl/03_load_to_warehouse.py — int cast fix |
| Django container restarting | Set DB_HOST=postgres (not localhost) when running inside Docker |


# B100 Intelligence — Corrected DAX Measures Library

> ⚠️ The spec uses several wrong column names. This document has the corrected versions.
>
> Key corrections:
> - `dim_year[year_date]` → does NOT exist. Use `dim_year[fiscal_year]` (INT)
> - `fact_analysis[value_pct]` + `fact_analysis[metric]` → does NOT exist
> - `dim_company[roe_percentage]` → is `dim_company[roe_pct]`
> - `fact_ml_scores[health_label]` → does NOT exist as text column
> - `DATEADD` requires a proper date column — use fiscal_year arithmetic instead
> - `fact_analysis[period_label] = "Last Year"` → correct value is `"TTM"`

Create all measures in a dedicated `_Measures` table:
**Home → Enter Data → name it `_Measures` → Load**

---

## 5.1 Revenue & Growth Measures

```dax
[Total Revenue] =
SUM(fact_profit_loss[sales])
```

```dax
[Total Net Profit] =
SUM(fact_profit_loss[net_profit])
```

```dax
[Avg OPM %] =
CALCULATE(
    AVERAGE(fact_profit_loss[opm_pct]),
    dim_year[is_ttm] = FALSE,
    dim_year[is_half_year] = FALSE
)
```

```dax
[Revenue YoY Growth %] =
VAR CY =
    CALCULATE(MAX(dim_year[fiscal_year]), dim_year[is_ttm] = FALSE)
VAR Current =
    CALCULATE(SUM(fact_profit_loss[sales]),
              dim_year[fiscal_year] = CY, dim_year[is_ttm] = FALSE)
VAR Prior =
    CALCULATE(SUM(fact_profit_loss[sales]),
              dim_year[fiscal_year] = CY - 1, dim_year[is_ttm] = FALSE)
RETURN
IF(NOT ISBLANK(Prior) && Prior <> 0,
   DIVIDE(Current - Prior, ABS(Prior)) * 100,
   BLANK())
```

```dax
[Profit YoY Growth %] =
VAR CY =
    CALCULATE(MAX(dim_year[fiscal_year]), dim_year[is_ttm] = FALSE)
VAR Current =
    CALCULATE(SUM(fact_profit_loss[net_profit]),
              dim_year[fiscal_year] = CY, dim_year[is_ttm] = FALSE)
VAR Prior =
    CALCULATE(SUM(fact_profit_loss[net_profit]),
              dim_year[fiscal_year] = CY - 1, dim_year[is_ttm] = FALSE)
RETURN
IF(NOT ISBLANK(Prior) && Prior <> 0,
   DIVIDE(Current - Prior, ABS(Prior)) * 100,
   BLANK())
```

```dax
[3Y Sales CAGR %] =
CALCULATE(AVERAGE(fact_analysis[compounded_sales_growth_pct]),
          fact_analysis[period_label] = "3Y")
```

```dax
[5Y Sales CAGR %] =
CALCULATE(AVERAGE(fact_analysis[compounded_sales_growth_pct]),
          fact_analysis[period_label] = "5Y")
```

```dax
[10Y Sales CAGR %] =
CALCULATE(AVERAGE(fact_analysis[compounded_sales_growth_pct]),
          fact_analysis[period_label] = "10Y")
```

---

## 5.2 Profitability Measures

```dax
[Net Profit Margin %] =
DIVIDE(SUM(fact_profit_loss[net_profit]), SUM(fact_profit_loss[sales])) * 100
```

```dax
[Avg ROE %] =
AVERAGE(dim_company[roe_pct])
```

```dax
[ROE Last Year] =
CALCULATE(AVERAGE(fact_analysis[roe_pct]),
          fact_analysis[period_label] = "TTM")
```

```dax
[Interest Coverage Ratio] =
DIVIDE(SUM(fact_profit_loss[operating_profit]),
       SUM(fact_profit_loss[interest]))
```

```dax
[Expense Ratio %] =
DIVIDE(SUM(fact_profit_loss[expenses]), SUM(fact_profit_loss[sales])) * 100
```

---

## 5.3 Balance Sheet & Leverage Measures

```dax
[Avg Debt to Equity] =
CALCULATE(AVERAGE(fact_balance_sheet[debt_to_equity]),
          dim_year[is_ttm] = FALSE)
```

```dax
[Latest Debt to Equity] =
CALCULATE(
    AVERAGE(fact_balance_sheet[debt_to_equity]),
    dim_year[fiscal_year] = CALCULATE(MAX(dim_year[fiscal_year]),
                                       dim_year[is_ttm] = FALSE)
)
```

```dax
[Total Borrowings] =
SUM(fact_balance_sheet[borrowings])
```

```dax
[Equity Ratio] =
DIVIDE(
    SUM(fact_balance_sheet[equity_capital]) + SUM(fact_balance_sheet[reserves]),
    SUM(fact_balance_sheet[total_assets])
)
```

```dax
[Debt Free Flag] =
IF([Latest Debt to Equity] < 0.1, "Debt Free", "Has Debt")
```

---

## 5.4 Cash Flow Measures

```dax
[Free Cash Flow] =
SUM(fact_cash_flow[free_cash_flow])
```

```dax
[Cash Conversion Ratio] =
DIVIDE(SUM(fact_cash_flow[operating_activity]),
       SUM(fact_profit_loss[net_profit]))
```

```dax
[Positive FCF Years Count] =
COUNTROWS(FILTER(fact_cash_flow, fact_cash_flow[free_cash_flow] > 0))
```

---

## 5.5 Dividend Measures

```dax
[Avg Dividend Payout %] =
CALCULATE(AVERAGE(fact_profit_loss[dividend_payout_pct]),
          dim_year[is_ttm] = FALSE)
```

```dax
[Consistent Dividend Payer] =
VAR YearsWithDividend =
    COUNTROWS(FILTER(fact_profit_loss, fact_profit_loss[dividend_payout_pct] > 0))
VAR TotalYears = COUNTROWS(fact_profit_loss)
RETURN
IF(DIVIDE(YearsWithDividend, TotalYears) >= 0.8, "Yes", "No")
```

---

## 5.6 ML Score Measures

```dax
[Latest Health Score] =
CALCULATE(
    MAX(fact_ml_scores[overall_score]),
    FILTER(fact_ml_scores,
           fact_ml_scores[computed_at] = CALCULATE(MAX(fact_ml_scores[computed_at])))
)
```

```dax
[Health Label] =
SWITCH(TRUE(),
    [Latest Health Score] >= 85, "EXCELLENT",
    [Latest Health Score] >= 70, "GOOD",
    [Latest Health Score] >= 50, "AVERAGE",
    [Latest Health Score] >= 35, "WEAK",
    "POOR"
)
```

```dax
[Health Score Color] =
SWITCH([Health Label],
    "EXCELLENT", "#2ECC71",
    "GOOD",      "#82E0AA",
    "AVERAGE",   "#F7DC6F",
    "WEAK",      "#F0A500",
    "POOR",      "#E74C3C",
    "#CCCCCC"
)
```

```dax
[Companies with Excellent Health] =
CALCULATE(DISTINCTCOUNT(fact_ml_scores[symbol]),
          fact_ml_scores[overall_score] >= 85)
```

```dax
[Companies Needing Attention] =
CALCULATE(DISTINCTCOUNT(fact_ml_scores[symbol]),
          fact_ml_scores[overall_score] < 35)
```

---

## Quick Reference — Spec Errors vs Correct Names

| Spec (Wrong) | Correct | Note |
|---|---|---|
| `dim_year[year_date]` | `dim_year[fiscal_year]` | year_date column doesn't exist |
| `DATEADD(dim_year[year_date],...)` | `fiscal_year = CY - 1` arithmetic | No date column — use INT math |
| `fact_analysis[value_pct]` | `fact_analysis[compounded_sales_growth_pct]` | Pivoted table, separate columns |
| `fact_analysis[metric]` | Not needed — separate columns per metric | — |
| `dim_company[roe_percentage]` | `dim_company[roe_pct]` | Column suffix is _pct |
| `fact_ml_scores[health_label]` | Join `dim_health_label[label_name]` | Text label not stored in fact table |
| `period_label = "Last Year"` | `period_label = "TTM"` | Actual value in data |
| `LASTDATE(fact_ml_scores[computed_at])` | Filter by MAX(computed_at) | LASTDATE needs proper date table |

## Execution of notebooks -
Install extra Python packages needed by notebooks -
source .venv/bin/activate
pip install statsmodels scikit-learn scipy seaborn matplotlib plotly

Execute notebooks from notebooks directory in sequential manner.

Notebook 01 — EDA (20 visualizations)~3 min
python 01_exploratory_data_analysis.py

Saves 20 chart PNGs to data/powerbi_export/ — revenue distribution, top/bottom 10s, correlation matrix, null heatmap, sector OPM heatmap, outlier detection, growth scatter, D/E trends

Notebook 02 — Health scoring validation~2 min
python 02_financial_health_scoring.py

Cross-validates TCS, HDFCBANK, WIPRO, ADANIPOWER, APOLLOHOSP scores. Runs sensitivity analysis on weights. Exports nb02_health_scores.csv

Notebook 03 — Anomaly detection~2 min
python 03_anomaly_detection.py

Z-score + Isolation Forest. Cross-references COVID 2020, Adani 2022. Exports nb03_anomaly_flags.csv

Notebook 04 — Sector clustering~2 min
python 04_sector_clustering.py

K-Means (elbow method) + DBSCAN + PCA 2D scatter. Auto-labels clusters: "High Growth Low Debt", "Stable Dividend" etc. Exports nb04_clusters.csv

Notebook 05 — Peer comparison engine~1 min
python 05_peer_comparison_engine.py

Cosine similarity — finds top 5 financial peers per company. Validates TCS→INFY/WIPRO. Exports data/peer_mapping.csv (used by Django API + Power BI)

Notebook 06 — Trend analysis + forecasting~3 min
python 06_trend_analysis_forecasting.py 

Classifies each company UP/FLAT/DOWN. Holt-Winters forecast for top 20 companies. Saves fact_trend_analysis table to PostgreSQL. All forecasts labelled "MODEL ESTIMATE — NOT FINANCIAL ADVICE"

## Celery scheduled tasks

Start Celery worker (new terminal)keep running
cd django_app
celery -A b100intel worker --loglevel=info

Start Celery beat scheduler (another terminal)keep running
cd django_app
celery -A b100intel beat --loglevel=info

Schedules: ETL daily 1AM · Scoring daily 2AM · Pros/cons daily 2:30AM · Anomalies weekly Sunday · Trends weekly Sunday · Cache clear daily 3AM

Test tasks manually (optional)from Django shell
cd django_app && python manage.py shell
>>> from companies.tasks import score_all_companies, invalidate_cache
>>> score_all_companies.delay()   # queues the task
>>> invalidate_cache.delay()       # clears Redis cache

