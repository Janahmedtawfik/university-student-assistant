"""Paths and settings. Secrets come from environment variables or an ignored .env file."""
import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
NLP_DIR = ROOT / "data" / "nlp"            # NLP training and evaluation files
INSTANCE_DIR = Path(os.getenv("INSTANCE_DIR", ROOT / "instance"))  # ignored by git
RESULTS_DIR = ROOT / "results"
GPA_POLICY_PATH = ROOT / "config" / "gpa_policy.json"
REMINDER_DAYS = (7, 3, 1, 0)


def today():
    """Today's date. APP_TODAY=YYYY-MM-DD pins it for demonstrations and tests."""
    pinned = os.getenv("APP_TODAY")
    return date.fromisoformat(pinned) if pinned else date.today()
