"""CV Tailor: tailor a CV (Overleaf LaTeX) and write a cover letter for a job posting.

Usage:
  python run.py --job https://www.reaktor.com/careers/machine-learning-engineer
  python run.py --job sample_data/jobs/aurora_health_ml_engineer.txt
  python run.py --job <link1> --job <link2>          # several postings, one after the other
  python run.py --profile sample_data/profile --job ...   # choose the profile folder

Each posting is a separate run of the multi-agent workflow, with its own output folder.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=UserWarning)

from cv_tailor import config  # noqa: E402
from cv_tailor.workflow import run_application  # noqa: E402


def main() -> int:
  parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  parser.add_argument("--job", action="append", required=True, help="job posting link (http/https) or text file; repeatable")
  parser.add_argument("--profile", default=None, help=f"profile folder (default: {config.PROFILE_DIR})")
  parser.add_argument("--out", default=None, help=f"output folder (default: {config.OUTPUT_DIR})")
  parser.add_argument("--max-rounds", type=int, default=None, help=f"max CV review rounds (default: {config.MAX_REVIEW_ROUNDS})")
  parser.add_argument("--quiet", action="store_true", help="do not print the conversation")
  args = parser.parse_args()

  if not config.LEHMUS_API_KEY:
    print("LEHMUS_API_KEY is missing. Copy .env.example to .env and add your key.", file=sys.stderr)
    return 2
  failures = 0
  for job in args.job:
    print(f"\n=== {job} ===")
    try:
      folder = asyncio.run(run_application(job, profile_dir=args.profile, output_root=args.out,
                                           max_rounds=args.max_rounds, log=(lambda *_: None) if args.quiet else print))
      print(f"Done: {folder}")
    except Exception as e:  # noqa: BLE001 - report and continue with the next posting
      failures += 1
      print(f"Failed: {type(e).__name__}: {e}", file=sys.stderr)
  return 1 if failures else 0


if __name__ == "__main__":
  sys.exit(main())
