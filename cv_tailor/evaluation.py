"""Collects run_summary.json files into one results table.

Usage: python -m cv_tailor.evaluation <folder with run folders>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def collect_runs(folder) -> list[dict]:
  """One row per finished run (a sub-folder that has run_summary.json), in folder-name order."""
  rows = []
  for summary_path in sorted(Path(folder).glob("*/run_summary.json")):
    s = json.loads(summary_path.read_text(encoding="utf-8"))
    rows.append({
        "run": summary_path.parent.name,
        "company": s.get("company"),
        "job_title": s.get("job_title"),
        "rounds": s.get("review_rounds"),
        "approved": s.get("approved"),
        "claims_flagged": sum(len(h.get("unsupported_claims", [])) for h in s.get("review_history", [])),
        "keyword_coverage": (s.get("keyword_coverage") or {}).get("ratio"),
        "latex_ok": not s.get("latex_issues"),
        "letter_words": s.get("cover_letter_words"),
        "duration_s": s.get("duration_s"),
        "model_calls": sum((s.get("model_calls") or {}).values()),
    })
  return rows


def _yes(value) -> str:
  return "yes" if value else "no"


def markdown_table(rows: list[dict]) -> str:
  lines = ["| Run | Company | Job | Review rounds | Approved | Claims flagged | Keyword coverage | LaTeX OK "
           "| Letter words | Time | Model calls |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
  for r in rows:
    coverage = "-" if r["keyword_coverage"] is None else f"{r['keyword_coverage']:.0%}"
    duration = "-" if r["duration_s"] is None else f"{r['duration_s']:.0f} s"
    lines.append(f"| {r['run']} | {r['company']} | {r['job_title']} | {r['rounds']} | {_yes(r['approved'])} "
                 f"| {r['claims_flagged']} | {coverage} | {_yes(r['latex_ok'])} | {r['letter_words'] or '-'} "
                 f"| {duration} | {r['model_calls']} |")
  return "\n".join(lines)


if __name__ == "__main__":
  print(markdown_table(collect_runs(sys.argv[1] if len(sys.argv) > 1 else "output")))
