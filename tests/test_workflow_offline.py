"""End-to-end runs of the real workflow graph with a scripted model (no network needed)."""
import asyncio
import json

import pytest

from cv_tailor.latex import check_latex
from cv_tailor.workflow import run_application
from tests.fakes import ScriptedLlm, call, say

TEMPLATE = r"""\documentclass{resume}
\name{Test Person}
\begin{document}
{\bf Email: t@example.com}
\begin{rSection}{EXPERIENCE}
\textbf{ML Engineer} \hfill 2024 -- Present\\
\textbf{Acme} [Python, RAG] \hfill \textit{Oulu}
\begin{itemize}
\item Built RAG services
\end{itemize}
\end{rSection}
\end{document}
"""

DRAFT_1 = "# EXPERIENCE\n## ML Engineer | 2024 -- Present\n### Acme [Python, RAG] | Oulu\n- Built RAG services with 10 years of Rust\n"
DRAFT_2 = "# EXPERIENCE\n## ML Engineer | 2024 -- Present\n### Acme [Python, RAG] | Oulu\n- Built RAG services in Python\n"
LETTER = "Dear Hiring Team,\n\n" + "I built RAG services in Python at Acme and want to do the same for you. " * 16 + "\n\nBest regards,\nTest Person"
SHORT_LETTER = "Dear Hiring Team,\n\n" + "I built RAG services in Python at Acme. " * 20 + "\n\nBest regards,\nTest Person"


@pytest.fixture
def setup(tmp_path):
  profile = tmp_path / "profile"
  profile.mkdir()
  (profile / "resume.tex").write_text(TEMPLATE)
  jobs = tmp_path / "jobs"
  jobs.mkdir()
  job = jobs / "ml_engineer.txt"
  job.write_text("ML Engineer at Nordic AI Oy, Oulu. Must have: Python, RAG, Docker.")
  return profile, job, tmp_path / "out"


def run(job, profile, out, llm, max_rounds=3):
  return asyncio.run(run_application(str(job), profile_dir=profile, output_root=out,
                                     make_model=lambda role: llm, max_rounds=max_rounds, log=lambda *_: None))


def job_round_1(job):
  return [
      call("read_job_posting", source=str(job)),
      call("cv_agent", request="What in the candidate's background matches Python, RAG and Docker?"),
      call("save_cv_draft", cv_markdown=DRAFT_1, company="Nordic AI Oy", job_title="ML Engineer",
           job_keywords=["Python", "RAG", "Docker"]),
      say("NOTES FOR THE COVER LETTER: RAG at Acme."),
  ]


def test_draft_is_sent_back_revised_approved_and_files_are_written(setup):
  profile, job, out = setup
  llm = ScriptedLlm(model="scripted", script={
      "job": job_round_1(job) + [
          call("save_cv_draft", cv_markdown=DRAFT_2, company="Nordic AI Oy", job_title="ML Engineer",
               job_keywords=["Python", "RAG", "Docker"]),
          say("NOTES FOR THE COVER LETTER: RAG in Python at Acme."),
      ],
      "cv_advisor": [say("At Acme the candidate built RAG services in Python (2024 to present). No Docker in the profile.")],
      "cv_reviewer": [
          call("request_changes", feedback="Remove the Rust claim; it is not in the profile.", unsupported_claims=["10 years of Rust"]),
          say("Sent back."),
          call("approve_cv", summary="Every claim is supported by the profile."),
          say("Approved."),
      ],
      "letter": [call("save_cover_letter", letter_markdown=LETTER), say("Letter saved.")],
  })

  folder = run(job, profile, out, llm)

  tex = (folder / "resume.tex").read_text()
  assert check_latex(tex) == []
  assert "{\\bf Email: t@example.com}" in tex
  assert "\\item Built RAG services in Python" in tex
  assert "Rust" not in tex
  assert (folder / "cv.md").read_text() == DRAFT_2
  assert (folder / "cover_letter.md").read_text() == LETTER
  assert "Nordic AI Oy" in (folder / "job_posting.txt").read_text()

  summary = json.loads((folder / "run_summary.json").read_text())
  assert summary["review_rounds"] == 2
  assert summary["approved"] is True
  assert [h["decision"] for h in summary["review_history"]] == ["revise", "approved"]
  assert summary["review_history"][0]["unsupported_claims"] == ["10 years of Rust"]
  assert summary["keyword_coverage"]["missing"] == ["Docker"]
  assert summary["latex_issues"] == []

  # The job agent got the advisor's answer, and its second round carried the reviewer's feedback.
  assert any("No Docker in the profile" in str(r.get("result", "")) for r in llm.tool_results("job"))
  job_round_2_instruction = [s for role, s, _ in llm.requests if role == "job"][-1]
  assert "Remove the Rust claim" in job_round_2_instruction
  # The reviewer saw the draft it had to check.
  reviewer_instruction = [s for role, s, _ in llm.requests if role == "cv_reviewer"][0]
  assert "10 years of Rust" in reviewer_instruction
  assert "TEST PERSON" in reviewer_instruction.upper()


def test_round_limit_sends_the_last_draft_on_without_approval(setup):
  profile, job, out = setup
  llm = ScriptedLlm(model="scripted", script={
      "job": job_round_1(job) + [
          call("save_cv_draft", cv_markdown=DRAFT_2, company="Nordic AI Oy", job_title="ML Engineer", job_keywords=["Python"]),
          say("NOTES: v2"),
      ],
      "cv_advisor": [say("Python and RAG at Acme.")],
      "cv_reviewer": [
          call("request_changes", feedback="Shorten it.", unsupported_claims=[]), say("Sent back."),
          call("request_changes", feedback="Still too long.", unsupported_claims=[]), say("Sent back."),
      ],
      "letter": [call("save_cover_letter", letter_markdown=LETTER), say("Saved.")],
  })

  folder = run(job, profile, out, llm, max_rounds=2)

  summary = json.loads((folder / "run_summary.json").read_text())
  assert summary["review_rounds"] == 2
  assert summary["approved"] is False
  assert summary["final_route"] == "limit_reached"
  assert (folder / "cover_letter.md").exists()


def test_cv_agent_cannot_approve_while_only_answering_a_question(setup):
  profile, job, out = setup
  llm = ScriptedLlm(model="scripted", script={
      "job": job_round_1(job) + [
          call("save_cv_draft", cv_markdown=DRAFT_2, company="Nordic AI Oy", job_title="ML Engineer", job_keywords=["Python"]),
          say("NOTES: v2"),
      ],
      "cv_advisor": [call("approve_cv", summary="Looks great!"), say("Python and RAG at Acme.")],
      "cv_reviewer": [
          call("request_changes", feedback="Remove Rust.", unsupported_claims=["10 years of Rust"]), say("Sent back."),
          call("approve_cv", summary="Fine now."), say("Approved."),
      ],
      "letter": [call("save_cover_letter", letter_markdown=LETTER), say("Saved.")],
  })

  folder = run(job, profile, out, llm)

  summary = json.loads((folder / "run_summary.json").read_text())
  assert [h["decision"] for h in summary["review_history"]] == ["revise", "approved"]
  refused = [r for r in llm.tool_results("cv_advisor") if r["name"] == "approve_cv"]
  assert refused and refused[0]["status"] == "error"


def test_round_without_a_saved_draft_can_never_be_approved(setup):
  profile, job, out = setup
  llm = ScriptedLlm(model="scripted", script={
      "job": [
          call("read_job_posting", source=str(job)),
          say("I could not decide."),  # no save_cv_draft in round 1
          call("save_cv_draft", cv_markdown=DRAFT_2, company="Nordic AI Oy", job_title="ML Engineer", job_keywords=["Python"]),
          say("NOTES: v2"),
      ],
      "cv_reviewer": [
          call("approve_cv", summary="Approving anyway."), say("Approved."),
          call("approve_cv", summary="Good."), say("Approved."),
      ],
      "letter": [call("save_cover_letter", letter_markdown=LETTER), say("Saved.")],
  })

  folder = run(job, profile, out, llm)

  summary = json.loads((folder / "run_summary.json").read_text())
  assert [h["route"] for h in summary["review_history"]] == ["revise", "approved"]


def test_invalid_cv_markdown_is_reported_back_to_the_job_agent(setup):
  profile, job, out = setup
  llm = ScriptedLlm(model="scripted", script={
      "job": [
          call("read_job_posting", source=str(job)),
          call("save_cv_draft", cv_markdown="Stray text before any section", company="Nordic AI Oy",
               job_title="ML Engineer", job_keywords=["Python"]),
          call("save_cv_draft", cv_markdown=DRAFT_2, company="Nordic AI Oy", job_title="ML Engineer", job_keywords=["Python"]),
          say("NOTES: fixed"),
      ],
      "cv_reviewer": [call("approve_cv", summary="Good."), say("Approved.")],
      "letter": [call("save_cover_letter", letter_markdown=LETTER), say("Saved.")],
  })

  folder = run(job, profile, out, llm)

  saves = [r for r in llm.tool_results("job") if r["name"] == "save_cv_draft"]
  assert saves[0]["status"] == "error"
  assert saves[1]["status"] == "ok"
  assert (folder / "cv.md").read_text() == DRAFT_2


def test_job_file_outside_allowed_folders_is_refused(setup, tmp_path):
  profile, job, out = setup
  secret = tmp_path / "secret.txt"
  secret.write_text("password")
  llm = ScriptedLlm(model="scripted", script={
      "job": [call("read_job_posting", source=str(secret)), call("read_job_posting", source=str(job)),
              call("save_cv_draft", cv_markdown=DRAFT_2, company="Nordic AI Oy", job_title="ML Engineer", job_keywords=["Python"]),
              say("NOTES")],
      "cv_reviewer": [call("approve_cv", summary="Good."), say("Approved.")],
      "letter": [call("save_cover_letter", letter_markdown=LETTER), say("Saved.")],
  })

  run(job, profile, out, llm)

  reads = [r for r in llm.tool_results("job") if r["name"] == "read_job_posting"]
  assert reads[0]["status"] == "error"
  assert reads[1]["status"] == "ok"


def test_cover_letter_agent_is_told_the_candidate_name(setup):
  profile, job, out = setup
  llm = ScriptedLlm(model="scripted", script={
      "job": [call("read_job_posting", source=str(job)),
              call("save_cv_draft", cv_markdown=DRAFT_2, company="Nordic AI Oy", job_title="ML Engineer", job_keywords=["Python"]),
              say("NOTES")],
      "cv_reviewer": [call("approve_cv", summary="Good."), say("Approved.")],
      "letter": [call("save_cover_letter", letter_markdown=LETTER), say("Saved.")],
  })
  run(job, profile, out, llm)
  letter_instruction = [s for role, s, _ in llm.requests if role == "letter"][0]
  assert "Test Person" in letter_instruction


def test_too_short_cover_letter_is_sent_back(setup):
  profile, job, out = setup
  llm = ScriptedLlm(model="scripted", script={
      "job": [call("read_job_posting", source=str(job)),
              call("save_cv_draft", cv_markdown=DRAFT_2, company="Nordic AI Oy", job_title="ML Engineer", job_keywords=["Python"]),
              say("NOTES")],
      "cv_reviewer": [call("approve_cv", summary="Good."), say("Approved.")],
      "letter": [call("save_cover_letter", letter_markdown=SHORT_LETTER), call("save_cover_letter", letter_markdown=LETTER), say("Saved.")],
  })
  folder = run(job, profile, out, llm)
  saves = [r for r in llm.tool_results("letter") if r["name"] == "save_cover_letter"]
  assert [r["status"] for r in saves] == ["error", "ok"]
  assert (folder / "cover_letter.md").read_text() == LETTER


def test_keywords_and_claims_sent_as_one_string_are_split_into_items(setup):
  # Gemma sometimes sends a list argument as one comma-separated string.
  profile, job, out = setup
  llm = ScriptedLlm(model="scripted", script={
      "job": [call("read_job_posting", source=str(job)),
              call("save_cv_draft", cv_markdown=DRAFT_1, company="Nordic AI Oy", job_title="ML Engineer",
                   job_keywords="Python, RAG; Docker"),
              say("NOTES"),
              call("save_cv_draft", cv_markdown=DRAFT_2, company="Nordic AI Oy", job_title="ML Engineer",
                   job_keywords="Python, RAG; Docker"),
              say("NOTES v2")],
      "cv_reviewer": [call("request_changes", feedback="Remove Rust.", unsupported_claims="10 years of Rust"),
                      say("Sent back."),
                      call("approve_cv", summary="Good."), say("Approved.")],
      "letter": [call("save_cover_letter", letter_markdown=LETTER), say("Saved.")],
  })
  folder = run(job, profile, out, llm)
  summary = json.loads((folder / "run_summary.json").read_text())
  assert summary["keyword_coverage"]["keywords"] == ["Python", "RAG", "Docker"]
  assert summary["keyword_coverage"]["missing"] == ["Docker"]
  assert summary["review_history"][0]["unsupported_claims"] == ["10 years of Rust"]


def approved_cv_script(job):
  return {
      "job": [call("read_job_posting", source=str(job)),
              call("save_cv_draft", cv_markdown=DRAFT_2, company="Nordic AI Oy", job_title="ML Engineer",
                   job_keywords=["Python"]),
              say("NOTES")],
      "cv_reviewer": [call("approve_cv", summary="Good."), say("Approved.")],
  }


def test_letter_agent_that_ends_without_saving_gets_one_more_turn(setup):
  profile, job, out = setup
  llm = ScriptedLlm(model="scripted", script={
      **approved_cv_script(job),
      "letter": [say(LETTER),  # writes the letter as its answer but never saves it
                 call("save_cover_letter", letter_markdown=LETTER), say("Saved.")],
  })
  folder = run(job, profile, out, llm)
  assert (folder / "cover_letter.md").read_text() == LETTER
  retry_instruction = [s for role, s, _ in llm.requests if role == "letter"][-1]
  assert "was not saved" in retry_instruction
  assert json.loads((folder / "run_summary.json").read_text())["cover_letter_saved"] is True


def test_run_ends_after_two_letter_attempts_without_a_saved_letter(setup):
  profile, job, out = setup
  llm = ScriptedLlm(model="scripted", script={
      **approved_cv_script(job),
      "letter": [say("A letter."), say("Another letter.")],  # a third attempt would run out of script
  })
  folder = run(job, profile, out, llm)
  assert not (folder / "cover_letter.md").exists()
  assert json.loads((folder / "run_summary.json").read_text())["cover_letter_saved"] is False


def test_dates_and_numbers_missing_from_the_profile_go_to_the_reviewer_and_the_summary(setup):
  profile, job, out = setup
  draft = DRAFT_2 + "- Served 5,000 users since Dec 2023\n"
  llm = ScriptedLlm(model="scripted", script={
      "job": [call("read_job_posting", source=str(job)),
              call("save_cv_draft", cv_markdown=draft, company="Nordic AI Oy", job_title="ML Engineer",
                   job_keywords=["Python"]),
              say("NOTES")],
      "cv_reviewer": [call("approve_cv", summary="Fine."), say("Approved.")],
      "letter": [call("save_cover_letter", letter_markdown=LETTER), say("Saved.")],
  })
  folder = run(job, profile, out, llm)
  reviewer_instruction = [s for role, s, _ in llm.requests if role == "cv_reviewer"][0]
  assert "Dec 2023, 5,000" in reviewer_instruction
  summary = json.loads((folder / "run_summary.json").read_text())
  assert summary["facts_not_in_profile"] == ["Dec 2023", "5,000"]


@pytest.mark.parametrize("source,expected", [
    ("sample_data/jobs/aurora_health_ml_engineer.txt", "aurora-health-ml-engineer"),
    ("https://www.reaktor.com/careers/machine-learning-engineer", "reaktor-com-careers-machine-learning-engineer"),
])
def test_output_folder_is_named_after_the_job(source, expected):
  from cv_tailor.workflow import _slug
  assert _slug(source) == expected
