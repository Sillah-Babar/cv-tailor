"""Settings from the environment (.env). No secrets in code."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _path(value: str | None, default: Path) -> Path:
  if not value:
    return default
  p = Path(value).expanduser()
  return p if p.is_absolute() else ROOT / p


LEHMUS_BASE_URL = os.environ.get("LEHMUS_BASE_URL", "https://api.lehmus-ai.oulu.fi/v1")
LEHMUS_API_KEY = os.environ.get("LEHMUS_API_KEY", "")

GEMMA_4_31B = "jwwqblcgkizlhxjjbkcp"
MODELS = {
    "cv": os.environ.get("CV_AGENT_MODEL", GEMMA_4_31B),
    "job": os.environ.get("JOB_AGENT_MODEL", GEMMA_4_31B),
    "letter": os.environ.get("COVER_LETTER_AGENT_MODEL", GEMMA_4_31B),
}

MAX_REVIEW_ROUNDS = int(os.environ.get("MAX_REVIEW_ROUNDS", "3"))
PROFILE_DIR = _path(os.environ.get("PROFILE_DIR"), ROOT / "sample_data" / "profile")
OUTPUT_DIR = _path(os.environ.get("OUTPUT_DIR"), ROOT / "output")
# Local job files may only be read from these folders (plus the folder of a file given on the command line).
JOB_DIRS = [ROOT / "sample_data" / "jobs", ROOT / "jobs"]
