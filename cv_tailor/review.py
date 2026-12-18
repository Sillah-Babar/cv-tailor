"""Deterministic parts of the review step: routing after a review, keyword coverage, and a check
that every date and number in a CV also appears in the profile."""

from __future__ import annotations

import re


def decide_route(decision, rounds_done: int, max_rounds: int) -> str:
  """Where the workflow goes after the CV agent's review.

  'approved' always wins; otherwise the draft goes back for revision until the round
  limit is reached. A missing or unknown decision counts as 'revise' (fail safe).
  """
  if decision == "approved":
    return "approved"
  if rounds_done >= max_rounds:
    return "limit_reached"
  return "revise"


def keyword_coverage(keywords, text: str):
  """(covered, missing, ratio) of job keywords that appear in the text as whole words."""
  covered, missing = [], []
  for keyword in keywords or []:
    k = str(keyword).strip()
    if not k:
      continue
    pattern = r"(?<![A-Za-z0-9])" + re.escape(k) + r"(?![A-Za-z0-9])"
    (covered if re.search(pattern, text, re.IGNORECASE) else missing).append(k)
  total = len(covered) + len(missing)
  return covered, missing, (len(covered) / total if total else None)


_MONTH_YEAR = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?,?\s+(\d{4})\b", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*")


def _month_years(text: str) -> list[tuple[str, str]]:
  """(as written, normalised) for every 'month year' date, e.g. ('January 2025', 'jan 2025')."""
  return [(m.group(0), f"{m.group(1)[:3].lower()} {m.group(2)}") for m in _MONTH_YEAR.finditer(text)]


def _numbers(text: str) -> list[tuple[str, str]]:
  """(as written, normalised) for every number outside a 'month year' date, e.g. ('5,000', '5000')."""
  text = _MONTH_YEAR.sub(" ", text)
  return [(m.group(0), m.group(0).replace(",", "")) for m in _NUMBER.finditer(text)]


def facts_not_in_profile(cv_text: str, profile_text: str) -> list[str]:
  """Dates (month + year) and numbers in the CV that do not appear anywhere in the profile.

  A cheap, deterministic grounding check: invented dates and numbers are among the most common
  fabrications, and unlike skills they can be checked without a model.
  """
  known_dates = {norm for _, norm in _month_years(profile_text)}
  known_numbers = {norm for _, norm in _numbers(profile_text)} | {year for _, norm in _month_years(profile_text)
                                                                 for year in [norm.split()[1]]}
  missing: list[str] = []
  for written, norm in _month_years(cv_text):
    if norm not in known_dates and written not in missing:
      missing.append(written)
  for written, norm in _numbers(cv_text):
    if norm not in known_numbers and written not in missing:
      missing.append(written)
  return missing
