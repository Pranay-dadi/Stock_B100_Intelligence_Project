"""companies/tasks.py — Celery background tasks."""

import subprocess
import sys
from pathlib import Path
from celery import shared_task
from django.core.cache import cache

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


@shared_task(name="run_full_etl")
def run_full_etl():
    """Run the 3-step ETL pipeline and ML scoring. Scheduled weekly."""
    scripts = [
        PROJECT_ROOT / "etl" / "01_extract_from_excel.py",
        PROJECT_ROOT / "etl" / "02_clean_and_transform.py",
        PROJECT_ROOT / "etl" / "03_load_to_warehouse.py",
        PROJECT_ROOT / "ml"  / "04_ml_scoring.py",
    ]
    results = {}
    for script in scripts:
        proc = subprocess.run(
            [sys.executable, str(script)],
            capture_output=True, text=True
        )
        results[script.name] = {
            "returncode": proc.returncode,
            "stdout":     proc.stdout[-500:],
            "stderr":     proc.stderr[-500:],
        }
        if proc.returncode != 0:
            break

    # Bust all company-detail caches
    cache.clear()
    return results


@shared_task(name="run_ml_scoring_only")
def run_ml_scoring_only():
    """Re-score companies without re-running ETL. Scheduled daily."""
    script = PROJECT_ROOT / "ml" / "04_ml_scoring.py"
    proc = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True, text=True
    )
    cache.clear()
    return {
        "returncode": proc.returncode,
        "stdout":     proc.stdout[-500:],
    }


@shared_task(name="bust_company_cache")
def bust_company_cache(symbol: str):
    cache.delete(f"company_detail_{symbol}")