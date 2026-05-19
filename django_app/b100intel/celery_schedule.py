"""
b100intel/celery_schedule.py
Add this to settings.py:  from b100intel.celery_schedule import CELERY_BEAT_SCHEDULE
"""
from celery.schedules import crontab

CELERY_BEAT_SCHEDULE = {
    "run_etl_pipeline": {
        "task":     "run_etl_pipeline",
        "schedule": crontab(hour=1, minute=0),
        "options":  {"expires": 3600},
    },
    "score_all_companies": {
        "task":     "score_all_companies",
        "schedule": crontab(hour=2, minute=0),
        "options":  {"expires": 3600},
    },
    "generate_pros_cons": {
        "task":     "generate_pros_cons",
        "schedule": crontab(hour=2, minute=30),
        "options":  {"expires": 3600},
    },
    "detect_anomalies": {
        "task":     "detect_anomalies",
        "schedule": crontab(hour=0, minute=0, day_of_week="sunday"),
    },
    "detect_trends": {
        "task":     "detect_trends",
        "schedule": crontab(hour=0, minute=30, day_of_week="sunday"),
    },
    "invalidate_cache": {
        "task":     "invalidate_cache",
        "schedule": crontab(hour=3, minute=0),
    },
}
