"""Collecting run summaries into one results table (used for the evaluation in the report)."""
import json

from cv_tailor.evaluation import collect_runs, markdown_table


def write_run(folder, name, **summary):
    run = folder / name
    run.mkdir(parents=True)
    (run / "run_summary.json").write_text(json.dumps(summary))
    return run


SUMMARY = dict(
    company="Aurora Health", job_title="ML Engineer", review_rounds=2, approved=True,
    review_history=[{"round": 1, "unsupported_claims": ["10 years of Rust"]}, {"round": 2, "unsupported_claims": []}],
    keyword_coverage={"ratio": 0.818, "missing": ["model registry"]}, latex_issues=[],
    cover_letter_words=268, duration_s=97.3, model_calls={"job_agent": 5, "cv_agent": 6, "cover_letter_agent": 3},
)


def test_collect_runs_reads_every_summary_in_order(tmp_path):
    write_run(tmp_path, "20261218-1500-b", **{**SUMMARY, "company": "Kide"})
    write_run(tmp_path, "20261218-1400-a", **SUMMARY)
    (tmp_path / "unfinished-run").mkdir()
    rows = collect_runs(tmp_path)
    assert [r["company"] for r in rows] == ["Aurora Health", "Kide"]
    assert rows[0] == {
        "run": "20261218-1400-a", "company": "Aurora Health", "job_title": "ML Engineer", "rounds": 2,
        "approved": True, "claims_flagged": 1, "keyword_coverage": 0.818, "latex_ok": True,
        "letter_words": 268, "duration_s": 97.3, "model_calls": 14,
    }


def test_markdown_table_has_a_row_per_run(tmp_path):
    write_run(tmp_path, "run-a", **SUMMARY)
    table = markdown_table(collect_runs(tmp_path))
    lines = table.splitlines()
    assert lines[0].startswith("| Run | Company | Job |")
    assert lines[2] == "| run-a | Aurora Health | ML Engineer | 2 | yes | 1 | 82% | yes | 268 | 97 s | 14 |"
