"""The orchestration: an ADK Workflow graph.

    START -> job_agent -> start_review -> cv_agent -> review_gate --revise--------> job_agent
                                                                  |-approved------> cover_letter_agent
                                                                  '-limit_reached-> cover_letter_agent

    cover_letter_agent -> letter_gate --retry--> cover_letter_agent
                                      '-done---> finalize

The LLM agents do the creative and judging work; the small function nodes (start_review,
review_gate, letter_gate, finalize) make the control decisions deterministically.
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from google.adk.agents.context import Context
from google.adk.runners import InMemoryRunner
from google.adk.workflow import START, FunctionNode, Workflow
from google.genai import types

from . import config
from .agents import build_agents, default_model
from .tools import cached_profile
from .latex import check_latex
from .profile import load_profile
from .review import decide_route, facts_not_in_profile, keyword_coverage

APP_NAME = "cv_tailor"
MAX_LETTER_ATTEMPTS = 2


# ----------------------------------------------------------------------- function nodes --

def start_review(ctx: Context):
  """Opens a review: the CV agent switches to reviewer mode and gets the draft to check."""
  state = ctx.state
  state["reviewing"] = True
  state["review_decision"] = None
  state["unsupported_claims"] = []
  if not state.get("draft_saved_this_round"):
    return ("The job agent did not save a CV draft in this round. Call request_changes and ask it to "
            "write the CV and save it with save_cv_draft.")
  return (f"Please review CV draft #{state.get('draft_number')} for the {state.get('job_title')} "
          f"position at {state.get('company')}.")


def review_gate(ctx: Context):
  """Closes the review and routes: back to the job agent, or on to the cover letter."""
  state = ctx.state
  rounds = state.get("review_rounds", 0) + 1
  saved = bool(state.get("draft_saved_this_round"))
  decision = state.get("review_decision") if saved else None
  route = decide_route(decision, rounds, state.get("max_rounds", config.MAX_REVIEW_ROUNDS))
  if not saved:
    state["review_feedback"] = "No CV draft was saved in the last round. Write the CV and save it with save_cv_draft."
  history = list(state.get("review_history", []))
  history.append({
      "round": rounds,
      "draft_number": state.get("draft_number", 0),
      "decision": decision,
      "route": route,
      "unsupported_claims": list(state.get("unsupported_claims", [])) if decision == "revise" else [],
      "feedback": state.get("review_feedback") if decision != "approved" else state.get("review_summary"),
  })
  state["review_history"] = history
  state["review_rounds"] = rounds
  state["reviewing"] = False
  state["draft_saved_this_round"] = False
  state["final_route"] = route
  ctx.route = route
  return {"review_round": rounds, "decision": decision, "route": route}


def letter_gate(ctx: Context):
  """Checks that the cover letter was saved; if not, the letter agent gets one more turn."""
  state = ctx.state
  attempts = state.get("letter_attempts", 0) + 1
  state["letter_attempts"] = attempts
  saved = state.get("cover_letter_words") is not None
  route = "done" if saved or attempts >= MAX_LETTER_ATTEMPTS else "retry"
  ctx.route = route
  return {"letter_attempt": attempts, "letter_saved": saved, "route": route}


def finalize(ctx: Context):
  """Writes run_summary.json with the measurable results of the run."""
  state = ctx.state
  out = Path(state["output_dir"])
  covered, missing, ratio = keyword_coverage(state.get("job_keywords", []), state.get("cv_markdown", ""))
  tex = out / "resume.tex"
  summary = {
      "job_source": state.get("job_source"),
      "company": state.get("company"),
      "job_title": state.get("job_title"),
      "review_rounds": state.get("review_rounds", 0),
      "max_rounds": state.get("max_rounds"),
      "final_route": state.get("final_route"),
      "approved": state.get("final_route") == "approved",
      "review_history": state.get("review_history", []),
      "keyword_coverage": {"keywords": state.get("job_keywords", []), "covered": covered, "missing": missing,
                           "ratio": None if ratio is None else round(ratio, 3)},
      "facts_not_in_profile": facts_not_in_profile(state.get("cv_markdown", ""),
                                                   cached_profile(state["profile_dir"]).text),
      "latex_issues": check_latex(tex.read_text(encoding="utf-8")) if tex.exists() else ["resume.tex was not written"],
      "cover_letter_saved": (out / "cover_letter.md").exists(),
      "cover_letter_words": state.get("cover_letter_words"),
      "job_warnings": state.get("job_warnings", []),
      "drafts_saved": state.get("draft_number", 0),
  }
  (out / "run_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
  return {"summary_file": str(out / "run_summary.json"), "approved": summary["approved"]}


def build_workflow(make_model=default_model, model_calls: Counter | None = None) -> Workflow:
  cv_agent, job_agent, cover_letter_agent = build_agents(make_model, model_calls)
  start = FunctionNode(func=start_review, name="start_review")
  gate = FunctionNode(func=review_gate, name="review_gate")
  letter_check = FunctionNode(func=letter_gate, name="letter_gate")
  done = FunctionNode(func=finalize, name="finalize")
  return Workflow(
      name="cv_tailor_workflow",
      edges=[
          (START, job_agent, start, cv_agent, gate),
          (gate, {"revise": job_agent, "approved": cover_letter_agent, "limit_reached": cover_letter_agent}),
          (cover_letter_agent, letter_check),
          (letter_check, {"retry": cover_letter_agent, "done": done}),
      ],
  )


# ------------------------------------------------------------------------------ logging --

class ConversationLog:
  """Writes every message, tool call and routing decision to conversation_log.md."""

  def __init__(self, path: Path, echo=print):
    self.path, self.echo = path, echo
    path.write_text(f"# Conversation log\n\nStarted {datetime.now():%Y-%m-%d %H:%M:%S}\n\n", encoding="utf-8")

  def write(self, who: str, text: str) -> None:
    line = f"**[{who}]** {text}"
    self.echo(line)
    with self.path.open("a", encoding="utf-8") as f:
      f.write(line + "\n\n")

  @staticmethod
  def _short(value, limit: int) -> str:
    s = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return s if len(s) <= limit else s[:limit] + f" ... [{len(s) - limit} more characters]"

  def event(self, event) -> None:
    author = event.author or "?"
    for part in (event.content.parts if event.content and event.content.parts else []):
      if part.thought:
        continue
      if part.text and part.text.strip():
        self.write(author, part.text.strip())
      if part.function_call:
        fc = part.function_call
        if fc.name == "cv_agent":
          self.write(f"{author} -> cv_agent", (fc.args or {}).get("request", self._short(fc.args, 2000)))
        else:
          self.write(author, f"calls `{fc.name}` {self._short(fc.args, 1500)}")
      if part.function_response:
        fr = part.function_response
        result = fr.response or {}
        if fr.name == "cv_agent":
          self.write(f"cv_agent -> {author}", str(result.get("result", result)))
        else:
          self.write(author, f"`{fr.name}` returned {self._short(result, 600)}")
    output = getattr(event, "output", None)
    if output is not None and not event.content:
      self.write("workflow", self._short(output, 600))


# --------------------------------------------------------------------------------- run --

def _slug(source: str) -> str:
  """A short folder name for a job: the link without its scheme, or a file's name without its folder."""
  source = source.strip().lower()
  if re.match(r"^https?://", source):
    text = re.sub(r"^https?://(www\.)?", "", source)
  else:
    text = Path(source).stem
  return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:60] or "job"


async def run_application(job_source: str, profile_dir=None, output_root=None, make_model=None,
                          max_rounds: int | None = None, log=print) -> Path:
  """Runs the whole workflow for one job posting and returns the output folder."""
  profile_dir = Path(profile_dir or config.PROFILE_DIR).resolve()
  load_profile(profile_dir)  # fail early with a clear message
  output_root = Path(output_root or config.OUTPUT_DIR)
  out = output_root / f"{datetime.now():%Y%m%d-%H%M%S}-{_slug(job_source)}"
  suffix = 1
  while out.exists():
    suffix += 1
    out = out.with_name(f"{out.name}-{suffix}")
  out.mkdir(parents=True)

  is_url = re.match(r"^https?://", job_source.strip(), re.IGNORECASE) is not None
  allowed = [] if is_url else [str(Path(job_source).expanduser().resolve().parent)]
  model_calls: Counter = Counter()
  workflow = build_workflow(make_model or default_model, model_calls)
  runner = InMemoryRunner(node=workflow, app_name=APP_NAME)
  session = await runner.session_service.create_session(
      app_name=APP_NAME, user_id="candidate",
      state={"profile_dir": str(profile_dir), "output_dir": str(out), "job_source": job_source,
             "allowed_job_dirs": allowed, "max_rounds": max_rounds or config.MAX_REVIEW_ROUNDS})
  message = types.Content(role="user", parts=[types.Part.from_text(
      text=f"Tailor the candidate's CV and write a cover letter for this job posting: {job_source}")])

  conversation = ConversationLog(out / "conversation_log.md", echo=log)
  conversation.write("user", message.parts[0].text)
  started = time.time()
  async for event in runner.run_async(user_id="candidate", session_id=session.id, new_message=message):
    conversation.event(event)
  elapsed = round(time.time() - started, 1)

  summary_path = out / "run_summary.json"
  if summary_path.exists():
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["duration_s"] = elapsed
    summary["model_calls"] = dict(model_calls)
    summary["models"] = {"cv_agent": config.MODELS["cv"], "job_agent": config.MODELS["job"],
                         "cover_letter_agent": config.MODELS["letter"]}
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
  conversation.write("system", f"finished in {elapsed} s; results in {out}")
  return out
