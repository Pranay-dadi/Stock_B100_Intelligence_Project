"""
companies/tasks.py — Celery scheduled tasks
All 6 tasks per project spec Section 7.3
"""

import subprocess
import sys
from pathlib import Path
from celery import shared_task
from django.core.cache import cache

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _run(script_path: Path) -> dict:
    proc = subprocess.run(
        [sys.executable, str(script_path)],
        capture_output=True, text=True
    )
    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout[-1000:],
        "stderr": proc.stderr[-500:],
    }


# ── Task 1: ETL Pipeline (scripts 02 + 03 only — daily 1AM) ─────────────────
@shared_task(name="run_etl_pipeline", bind=True, max_retries=2)
def run_etl_pipeline(self):
    """Daily 1:00 AM — Clean and load warehouse (steps 02 and 03)."""
    results = {}
    for step, script in [
        ("02_clean", PROJECT_ROOT / "etl" / "02_clean_and_transform.py"),
        ("03_load",  PROJECT_ROOT / "etl" / "03_load_to_warehouse.py"),
    ]:
        result = _run(script)
        results[step] = result
        if result["returncode"] != 0:
            raise self.retry(exc=RuntimeError(f"{step} failed"), countdown=300)
    return results


# ── Task 2: Score All Companies (daily 2AM) ───────────────────────────────────
@shared_task(name="score_all_companies", bind=True, max_retries=2)
def score_all_companies(self):
    """Daily 2:00 AM — Recalculate health scores for all 100 companies."""
    result = _run(PROJECT_ROOT / "ml" / "04_ml_scoring.py")
    if result["returncode"] != 0:
        raise self.retry(exc=RuntimeError("Scoring failed"), countdown=300)
    return result


# ── Task 3: Generate Pros/Cons (daily 2:30AM) — included in ml scoring ───────
@shared_task(name="generate_pros_cons")
def generate_pros_cons():
    """Daily 2:30 AM — Re-run pros/cons rule engine.
    Note: ml/04_ml_scoring.py already generates pros/cons.
    This task re-runs scoring to refresh pros/cons only."""
    return score_all_companies.apply_async().get(timeout=600)


# ── Task 4: Detect Anomalies (weekly Sunday) ──────────────────────────────────
@shared_task(name="detect_anomalies")
def detect_anomalies():
    """Weekly Sunday — Z-score anomaly detection across all fact tables."""
    result = _run(PROJECT_ROOT / "notebooks" / "03_anomaly_detection.py")
    return result


# ── Task 5: Detect Trends (weekly Sunday) ────────────────────────────────────
@shared_task(name="detect_trends")
def detect_trends():
    """Weekly Sunday — Linear regression trend analysis for all companies."""
    result = _run(PROJECT_ROOT / "notebooks" / "06_trend_analysis_forecasting.py")
    return result


# ── Task 6: Invalidate Cache (after score tasks) ─────────────────────────────
@shared_task(name="invalidate_cache")
def invalidate_cache():
    """After score tasks — Clear Redis cache for all company data."""
    cache.clear()
    return {"status": "cache cleared"}


# ── Full pipeline convenience task ───────────────────────────────────────────
@shared_task(name="run_full_etl_and_score")
def run_full_etl_and_score():
    """Full pipeline: extract → clean → load → score → cache bust."""
    results = {}
    for step, script in [
        ("01_extract", PROJECT_ROOT / "etl" / "01_extract_from_excel.py"),
        ("02_clean",   PROJECT_ROOT / "etl" / "02_clean_and_transform.py"),
        ("03_load",    PROJECT_ROOT / "etl" / "03_load_to_warehouse.py"),
        ("04_score",   PROJECT_ROOT / "ml"  / "04_ml_scoring.py"),
    ]:
        result = _run(script)
        results[step] = result
        if result["returncode"] != 0:
            break
    cache.clear()
    results["cache"] = "cleared"
    return results