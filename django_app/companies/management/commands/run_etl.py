"""
companies/management/commands/run_etl.py

Usage:
  python manage.py run_etl          # full pipeline
  python manage.py run_etl --step 2 # only step 2
  python manage.py run_etl --ml     # only ML scoring
"""

import subprocess
import sys
from pathlib import Path
from django.core.management.base import BaseCommand

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent

STEPS = {
    1: PROJECT_ROOT / "etl" / "01_extract_from_excel.py",
    2: PROJECT_ROOT / "etl" / "02_clean_and_transform.py",
    3: PROJECT_ROOT / "etl" / "03_load_to_warehouse.py",
    4: PROJECT_ROOT / "ml"  / "04_ml_scoring.py",
}


class Command(BaseCommand):
    help = "Run the B100 ETL pipeline"

    def add_arguments(self, parser):
        parser.add_argument("--step", type=int, choices=[1,2,3,4],
                            help="Run only a specific step (1-4)")
        parser.add_argument("--ml",   action="store_true",
                            help="Run only ML scoring (step 4)")

    def handle(self, *args, **options):
        if options["ml"]:
            steps = [4]
        elif options["step"]:
            steps = [options["step"]]
        else:
            steps = [1, 2, 3, 4]

        for step in steps:
            script = STEPS[step]
            self.stdout.write(self.style.HTTP_INFO(f"\n▶ Running {script.name} …"))
            proc = subprocess.run([sys.executable, str(script)], capture_output=False)
            if proc.returncode != 0:
                self.stderr.write(self.style.ERROR(f"✗ Step {step} failed (exit {proc.returncode})"))
                break
            else:
                self.stdout.write(self.style.SUCCESS(f"✓ Step {step} complete"))

        self.stdout.write(self.style.SUCCESS("\nDone."))