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